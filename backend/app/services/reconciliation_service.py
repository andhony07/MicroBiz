"""Bank statement CSV import and transaction reconciliation service."""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.integrations.bank_statements.csv_parser import CSVStatementParser
from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.store import Store
from app.models.transaction import Transaction, TransactionEvidence
from app.schemas.reconciliation import ReconciliationReviewAction
from app.services.audit_service import record_audit_event
from app.services.transaction_service import generate_internal_reference

ALLOWED_STATEMENT_EXTENSIONS = {".csv"}


def import_and_reconcile_csv(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    filename: str,
    content: bytes,
    column_mapping: Optional[dict[str, Optional[str]]] = None,
) -> ReconciliationBatch:
    """Validate, parse, and reconcile a bank statement CSV against live store transactions."""
    settings = get_settings()
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_STATEMENT_EXTENSIONS:
        raise ValidationError("Only .csv bank statement files are currently supported")
    if len(content) == 0:
        raise ValidationError("Uploaded statement file is empty")
    if len(content) > settings.max_upload_bytes:
        raise ValidationError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB"
        )

    file_hash = hashlib.sha256(content).hexdigest()
    existing_batch = db.scalar(
        select(ReconciliationBatch).where(
            ReconciliationBatch.store_id == store.id,
            ReconciliationBatch.file_hash == file_hash,
        )
    )
    if existing_batch:
        raise ConflictError(
            f"This statement file was already imported in batch '{existing_batch.filename}'"
        )

    parser = CSVStatementParser()
    rows = parser.parse(content, column_mapping=column_mapping)

    batch = ReconciliationBatch(
        store_id=store.id,
        uploaded_by=user_id,
        filename=filename[:255],
        file_hash=file_hash,
        source_format="csv",
        total_rows=len(rows),
        status="previewed",
        column_mapping=column_mapping or {},
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    unmatched_credits = 0
    outgoing_count = 0
    reversal_count = 0
    duplicate_count = 0
    seen_utrs_in_file: set[str] = set()
    suggested_txn_ids: set[uuid.UUID] = set()

    # Load live (non-demo) transactions for matching
    live_txns = list(
        db.scalars(
            select(Transaction).where(
                Transaction.store_id == store.id,
                Transaction.is_demo.is_(False),
                Transaction.deleted_at.is_(None),
            )
        ).all()
    )
    utr_to_txn = {t.external_utr: t for t in live_txns if t.external_utr}

    for row in rows:
        match_status = "unmatched"
        matched_txn_id: Optional[uuid.UUID] = None
        confidence = Decimal("0.00")

        if row.direction == "debit":
            outgoing_count += 1
            match_status = "ignored" if row.classification == "outgoing" else "unmatched"
        elif row.classification == "reversal":
            reversal_count += 1

        if row.utr_reference and row.utr_reference in seen_utrs_in_file:
            match_status = "duplicate"
            duplicate_count += 1
        else:
            if row.utr_reference:
                seen_utrs_in_file.add(row.utr_reference)

            if row.utr_reference and row.utr_reference in utr_to_txn:
                matched_txn = utr_to_txn[row.utr_reference]
                if matched_txn.amount == row.amount:
                    match_status = "matched"
                    matched_txn_id = matched_txn.id
                    confidence = Decimal("100.00")
                    matched_count += 1
                else:
                    match_status = "suggested_match"
                    matched_txn_id = matched_txn.id
                    confidence = Decimal("70.00")
            elif row.direction == "credit":
                # Fuzzy suggestion by exact amount and +/- 24h timestamp window (one-to-one)
                for candidate in live_txns:
                    if (
                        candidate.id not in suggested_txn_ids
                        and candidate.amount == row.amount
                        and candidate.reconciliation_status == "unreconciled"
                    ):
                        if row.transaction_date and candidate.transaction_timestamp:
                            c_ts = (
                                candidate.transaction_timestamp.replace(tzinfo=timezone.utc)
                                if candidate.transaction_timestamp.tzinfo is None
                                else candidate.transaction_timestamp
                            )
                            r_ts = (
                                row.transaction_date.replace(tzinfo=timezone.utc)
                                if row.transaction_date.tzinfo is None
                                else row.transaction_date
                            )
                            if abs(c_ts - r_ts) <= timedelta(hours=24):
                                match_status = "suggested_match"
                                matched_txn_id = candidate.id
                                suggested_txn_ids.add(candidate.id)
                                confidence = Decimal("75.00")
                                break
                if match_status == "unmatched":
                    unmatched_credits += 1

        db.add(
            ReconciliationRecord(
                batch_id=batch.id,
                row_number=row.row_number,
                transaction_date=row.transaction_date,
                description=row.description,
                utr_reference=row.utr_reference,
                direction=row.direction,
                amount=row.amount,
                classification=row.classification,
                match_status=match_status,
                matched_transaction_id=matched_txn_id,
                confidence_score=confidence,
                raw_row=row.raw_row,
            )
        )

    batch.matched_count = matched_count
    batch.unmatched_credits_count = unmatched_credits
    batch.outgoing_count = outgoing_count
    batch.reversal_count = reversal_count
    batch.duplicate_count = duplicate_count
    batch.summary = {
        "total_rows": len(rows),
        "matched": matched_count,
        "unmatched_credits": unmatched_credits,
        "outgoing": outgoing_count,
        "reversals": reversal_count,
        "duplicates": duplicate_count,
    }

    record_audit_event(
        db,
        action="reconciliation.batch_imported",
        resource_type="reconciliation_batch",
        resource_id=str(batch.id),
        store_id=store.id,
        user_id=user_id,
        details=batch.summary,
        commit=False,
    )
    db.commit()
    db.refresh(batch)
    return batch


def review_reconciliation_record(
    db: Session,
    *,
    store: Store,
    batch_id: uuid.UUID,
    record_id: uuid.UUID,
    user_id: uuid.UUID,
    review: ReconciliationReviewAction,
) -> ReconciliationRecord:
    """Manually review and confirm/classify an imported statement row."""
    batch = db.scalar(
        select(ReconciliationBatch).where(
            ReconciliationBatch.id == batch_id,
            ReconciliationBatch.store_id == store.id,
        )
    )
    if not batch:
        raise NotFoundError("Reconciliation batch not found")

    rec = db.scalar(
        select(ReconciliationRecord).where(
            ReconciliationRecord.id == record_id,
            ReconciliationRecord.batch_id == batch.id,
        )
    )
    if not rec:
        raise NotFoundError("Reconciliation record not found")

    now = datetime.now(timezone.utc)
    if review.action == "ignore":
        rec.match_status = "ignored"
    elif review.action == "mark_other_incoming":
        rec.classification = review.classification or "other_incoming"
        rec.match_status = "confirmed"
    elif review.action == "confirm_match":
        target_id = review.matched_transaction_id or rec.matched_transaction_id
        if not target_id:
            raise ValidationError("matched_transaction_id is required to confirm a match")
        txn = db.scalar(
            select(Transaction).where(
                Transaction.id == target_id,
                Transaction.store_id == store.id,
                Transaction.is_demo.is_(False),
            )
        )
        if not txn:
            raise NotFoundError("Target live transaction not found")
        txn.status = "confirmed"
        txn.reconciliation_status = "matched"
        if rec.utr_reference and not txn.external_utr:
            txn.external_utr = rec.utr_reference
        db.add(
            TransactionEvidence(
                transaction_id=txn.id,
                evidence_type="bank_statement_csv",
                source_name=batch.filename,
                raw_reference=rec.utr_reference,
                signature_verified=True,
                payload_json=rec.raw_row,
            )
        )
        rec.matched_transaction_id = txn.id
        rec.match_status = "confirmed"
    elif review.action == "confirm_new":
        # Check duplicate UTR before inserting new confirmed live transaction
        if rec.utr_reference:
            dup = db.scalar(
                select(Transaction).where(
                    Transaction.store_id == store.id,
                    Transaction.external_utr == rec.utr_reference,
                    Transaction.is_demo.is_(False),
                )
            )
            if dup:
                raise ConflictError(
                    f"Transaction with UTR '{rec.utr_reference}' already exists"
                )
        classification = review.classification or (
            "customer_payment" if rec.direction == "credit" else "refund"
        )
        status_val = "reversed" if classification == "reversal" else (
            "refunded" if classification == "refund" else "confirmed"
        )
        new_txn = Transaction(
            store_id=store.id,
            internal_reference=generate_internal_reference(),
            external_utr=rec.utr_reference,
            amount=rec.amount,
            currency="INR",
            transaction_timestamp=rec.transaction_date or now,
            status=status_val,
            payment_type=classification,
            evidence_source="bank_statement_csv",
            reconciliation_status="matched",
            is_demo=False,
            notes=review.notes or f"Imported from {batch.filename}",
        )
        db.add(new_txn)
        db.flush()
        db.add(
            TransactionEvidence(
                transaction_id=new_txn.id,
                evidence_type="bank_statement_csv",
                source_name=batch.filename,
                raw_reference=rec.utr_reference,
                signature_verified=True,
                payload_json=rec.raw_row,
            )
        )
        rec.matched_transaction_id = new_txn.id
        rec.classification = classification
        rec.match_status = "confirmed"

    rec.reviewed_by = user_id
    rec.reviewed_at = now
    record_audit_event(
        db,
        action="reconciliation.record_reviewed",
        resource_type="reconciliation_record",
        resource_id=str(rec.id),
        store_id=store.id,
        user_id=user_id,
        details={"action": review.action, "match_status": rec.match_status},
        commit=False,
    )
    db.commit()
    db.refresh(rec)
    return rec
