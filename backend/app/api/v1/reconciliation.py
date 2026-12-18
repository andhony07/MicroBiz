"""Bank statement CSV import and reconciliation API endpoints."""

import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from pathlib import Path
from app.core.config import get_settings
from app.core.exceptions import NotFoundError, ValidationError
from app.integrations.bank_statements.csv_parser import CSVStatementParser
from app.models.auth import User
from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.store import Store
from app.schemas.reconciliation import (
    CSVPreviewOut,
    ReconciliationBatchOut,
    ReconciliationLedgerClassifyRequest,
    ReconciliationRecordOut,
    ReconciliationReviewAction,
)
from app.services.reconciliation_service import (
    classify_reconciliation_record_to_ledger,
    import_and_reconcile_csv,
    preview_csv_statement,
    review_reconciliation_record,
)

router = APIRouter(prefix="/reconciliation", tags=["Bank Statement Reconciliation"])


@router.get("/batches", response_model=list[ReconciliationBatchOut])
def list_batches(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ReconciliationBatchOut]:
    """List imported bank statement batches."""
    batches = db.scalars(
        select(ReconciliationBatch)
        .where(ReconciliationBatch.store_id == store.id)
        .order_by(ReconciliationBatch.created_at.desc())
    ).all()
    return [ReconciliationBatchOut.model_validate(b) for b in batches]


@router.post("/preview-headers")
async def preview_csv_headers(
    file: UploadFile = File(...),
    _: User = Depends(require_role("owner")),
) -> dict[str, list[str]]:
    """Inspect CSV column headers before importing so owner can map columns if needed."""
    ext = Path(file.filename or "").suffix.lower()
    if ext != ".csv":
        raise ValidationError("Only .csv bank statement files are supported")
    content = await file.read()
    if len(content) > get_settings().max_upload_bytes:
        raise ValidationError("File exceeds maximum allowed upload size")
    parser = CSVStatementParser()
    return {"headers": parser.detect_headers(content)}


@router.post("/preview", response_model=CSVPreviewOut)
async def preview_statement(
    file: UploadFile = File(...),
    column_mapping_json: Optional[str] = Form(default=None),
    date_format: str = Form(default="auto_dmy"),
    _: User = Depends(require_role("owner")),
) -> CSVPreviewOut:
    """Preview detected headers, column mapping, parsed rows, balances, and parse errors before import."""
    content = await file.read()
    mapping = json.loads(column_mapping_json) if column_mapping_json else None
    return preview_csv_statement(
        filename=file.filename or "statement.csv",
        content=content,
        column_mapping=mapping,
        date_format=date_format,
    )


@router.post("/import", response_model=ReconciliationBatchOut, status_code=status.HTTP_201_CREATED)
async def import_statement(
    file: UploadFile = File(...),
    column_mapping_json: Optional[str] = Form(default=None),
    receiving_account_id: Optional[UUID] = Form(default=None),
    date_format: str = Form(default="auto_dmy"),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ReconciliationBatchOut:
    """Upload a bank statement CSV, parse rows, and run reconciliation matching."""
    content = await file.read()
    mapping = json.loads(column_mapping_json) if column_mapping_json else None
    batch = import_and_reconcile_csv(
        db,
        store=store,
        user_id=current_user.id,
        filename=file.filename or "statement.csv",
        content=content,
        column_mapping=mapping,
        receiving_account_id=receiving_account_id,
        date_format=date_format,
    )
    return ReconciliationBatchOut.model_validate(batch)


@router.get("/batches/{batch_id}/records", response_model=list[ReconciliationRecordOut])
def get_batch_records(
    batch_id: UUID,
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ReconciliationRecordOut]:
    """List parsed statement records for a batch."""
    batch = db.scalar(
        select(ReconciliationBatch).where(
            ReconciliationBatch.id == batch_id,
            ReconciliationBatch.store_id == store.id,
        )
    )
    if not batch:
        raise NotFoundError("Reconciliation batch not found")

    records = db.scalars(
        select(ReconciliationRecord)
        .where(ReconciliationRecord.batch_id == batch.id)
        .order_by(ReconciliationRecord.row_number.asc())
    ).all()
    return [ReconciliationRecordOut.model_validate(r) for r in records]


@router.post(
    "/batches/{batch_id}/records/{record_id}/review",
    response_model=ReconciliationRecordOut,
)
def review_record(
    batch_id: UUID,
    record_id: UUID,
    payload: ReconciliationReviewAction,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ReconciliationRecordOut:
    """Review and confirm/classify an imported statement row."""
    rec = review_reconciliation_record(
        db,
        store=store,
        batch_id=batch_id,
        record_id=record_id,
        user_id=current_user.id,
        review=payload,
    )
    return ReconciliationRecordOut.model_validate(rec)


@router.post(
    "/batches/{batch_id}/records/{record_id}/classify-ledger",
    response_model=ReconciliationRecordOut,
)
def classify_record_to_ledger(
    batch_id: UUID,
    record_id: UUID,
    payload: ReconciliationLedgerClassifyRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> ReconciliationRecordOut:
    """Approve a statement row into the Financial Ledger, exclude it, or resolve a duplicate."""
    rec = classify_reconciliation_record_to_ledger(
        db,
        store=store,
        batch_id=batch_id,
        record_id=record_id,
        user_id=current_user.id,
        payload=payload,
    )
    return ReconciliationRecordOut.model_validate(rec)
