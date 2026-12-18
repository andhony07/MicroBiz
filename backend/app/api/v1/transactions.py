"""Transaction management API endpoints."""

from datetime import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.store import Store
from app.schemas.analytics import AuditLogOut
from app.schemas.transaction import (
    PaginatedTransactionsOut,
    TransactionCreate,
    TransactionDetailOut,
    TransactionOut,
    TransactionStatusUpdate,
)
from app.services.transaction_service import (
    create_transaction,
    export_transactions_csv,
    get_transaction_detail,
    list_transaction_audit_logs,
    list_transactions,
    seed_demo_transactions,
    update_transaction_status,
)

router = APIRouter(prefix="/transactions", tags=["Transactions"])


@router.get("", response_model=PaginatedTransactionsOut)
def get_transactions(
    search: Optional[str] = Query(default=None, max_length=120),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    evidence_source: Optional[str] = Query(default=None),
    payment_type: Optional[str] = Query(default=None),
    reconciliation_status: Optional[str] = Query(default=None),
    date_from: Optional[datetime] = Query(default=None),
    date_to: Optional[datetime] = Query(default=None),
    include_demo: bool = Query(default=False),
    sort_by: str = Query(default="transaction_timestamp", pattern="^(transaction_timestamp|amount)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> PaginatedTransactionsOut:
    """Search, filter, sort, and paginate store transactions."""
    return list_transactions(
        db,
        store_id=store.id,
        search=search,
        status=status_filter,
        evidence_source=evidence_source,
        payment_type=payment_type,
        reconciliation_status=reconciliation_status,
        date_from=date_from,
        date_to=date_to,
        include_demo=include_demo,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_txn(
    payload: TransactionCreate,
    is_demo: bool = Query(default=False),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> TransactionOut:
    """Create a transaction record with duplicate and idempotency checks."""
    txn = create_transaction(
        db,
        store=store,
        user_id=current_user.id,
        data=payload,
        is_demo=is_demo,
    )
    return TransactionOut.model_validate(txn)


@router.post("/demo/seed")
def seed_demo(
    count: int = Query(default=25, ge=1, le=100),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Seed clearly labelled synthetic grocery-store transactions for demonstration mode."""
    created = seed_demo_transactions(db, store=store, user_id=current_user.id, count=count)
    return {"created": created}


@router.get("/export/csv")
def export_csv(
    include_demo: bool = Query(default=False),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> Response:
    """Export transactions as CSV."""
    csv_data = export_transactions_csv(db, store_id=store.id, include_demo=include_demo)
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="paytrack-transactions.csv"'},
    )


@router.get("/{transaction_id}", response_model=TransactionDetailOut)
def get_txn_detail(
    transaction_id: UUID,
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> TransactionDetailOut:
    """Get full transaction details including immutable evidence records."""
    txn = get_transaction_detail(db, store_id=store.id, transaction_id=transaction_id)
    return TransactionDetailOut.model_validate(txn)


@router.get("/{transaction_id}/audit", response_model=list[AuditLogOut])
def get_txn_audit(
    transaction_id: UUID,
    _: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """Get audit log trail for a transaction."""
    return list_transaction_audit_logs(db, store_id=store.id, transaction_id=transaction_id)


@router.patch("/{transaction_id}/status", response_model=TransactionOut)
def patch_txn_status(
    transaction_id: UUID,
    payload: TransactionStatusUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> TransactionOut:
    """Update transaction status with state machine validation."""
    txn = update_transaction_status(
        db,
        store=store,
        transaction_id=transaction_id,
        user_id=current_user.id,
        data=payload,
    )
    return TransactionOut.model_validate(txn)
