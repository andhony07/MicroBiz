"""Unified financial ledger API endpoints."""

from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.store import Store
from app.schemas.ledger import (
    LedgerEntryCreate,
    LedgerEntryOut,
    LedgerEntryReverseRequest,
    LedgerEntryUpdate,
    LedgerSummaryOut,
    PaginatedLedgerEntriesOut,
)
from app.services.ledger_service import (
    compute_ledger_summary,
    create_ledger_entry,
    get_ledger_entry,
    list_ledger_entries,
    reverse_ledger_entry,
    update_ledger_entry,
)

router = APIRouter(prefix="/ledger", tags=["Financial Ledger"])


@router.get("", response_model=PaginatedLedgerEntriesOut)
def get_ledger_entries(
    search: Optional[str] = Query(default=None, max_length=120),
    entry_type: Optional[str] = Query(default=None, pattern="^(income|expense)$"),
    payment_method: Optional[str] = Query(default=None, pattern="^(cash|digital)$"),
    category: Optional[str] = Query(default=None, max_length=60),
    status_filter: Optional[str] = Query(
        default=None, alias="status", pattern="^(recorded|pending_review|reversed)$"
    ),
    source_type: Optional[str] = Query(
        default=None, pattern="^(manual_entry|imported_statement|system_adjustment)$"
    ),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    include_reversed: bool = Query(default=False),
    sort_by: str = Query(default="entry_date", pattern="^(entry_date|amount|created_at)$"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> PaginatedLedgerEntriesOut:
    """List, search, filter, and paginate store financial ledger entries."""
    return list_ledger_entries(
        db,
        store_id=store.id,
        search=search,
        entry_type=entry_type,
        payment_method=payment_method,
        category=category,
        status=status_filter,
        source_type=source_type,
        date_from=date_from,
        date_to=date_to,
        include_reversed=include_reversed,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )


@router.get("/summary", response_model=LedgerSummaryOut)
def get_ledger_summary(
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    payment_method: Optional[str] = Query(default=None, pattern="^(cash|digital)$"),
    category: Optional[str] = Query(default=None, max_length=60),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerSummaryOut:
    """Compute deterministic income, expense, and net cash movement totals."""
    return compute_ledger_summary(
        db,
        store_id=store.id,
        date_from=date_from,
        date_to=date_to,
        payment_method=payment_method,
        category=category,
    )


@router.post("", response_model=LedgerEntryOut, status_code=status.HTTP_201_CREATED)
def create_entry(
    payload: LedgerEntryCreate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerEntryOut:
    """Record a cash or digital income/expense entry."""
    entry = create_ledger_entry(
        db,
        store=store,
        user_id=current_user.id,
        data=payload,
    )
    return LedgerEntryOut.model_validate(entry)


@router.get("/{entry_id}", response_model=LedgerEntryOut)
def get_entry(
    entry_id: UUID,
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerEntryOut:
    """Retrieve a single financial ledger entry for the active store."""
    entry = get_ledger_entry(db, store_id=store.id, entry_id=entry_id)
    return LedgerEntryOut.model_validate(entry)


@router.patch("/{entry_id}", response_model=LedgerEntryOut)
def patch_entry(
    entry_id: UUID,
    payload: LedgerEntryUpdate,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerEntryOut:
    """Update an eligible manually entered ledger record."""
    entry = update_ledger_entry(
        db,
        store=store,
        entry_id=entry_id,
        user_id=current_user.id,
        data=payload,
    )
    return LedgerEntryOut.model_validate(entry)


@router.post("/{entry_id}/reverse", response_model=LedgerEntryOut)
def reverse_entry(
    entry_id: UUID,
    payload: LedgerEntryReverseRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerEntryOut:
    """Auditably reverse an eligible manually entered ledger record."""
    entry = reverse_ledger_entry(
        db,
        store=store,
        entry_id=entry_id,
        user_id=current_user.id,
        reason=payload.reason,
    )
    return LedgerEntryOut.model_validate(entry)


@router.delete("/{entry_id}", response_model=LedgerEntryOut)
def delete_entry(
    entry_id: UUID,
    reason: str = Query(default="Deleted by store owner", min_length=3, max_length=500),
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> LedgerEntryOut:
    """Soft-delete / reverse an eligible manually entered ledger record."""
    entry = reverse_ledger_entry(
        db,
        store=store,
        entry_id=entry_id,
        user_id=current_user.id,
        reason=reason,
    )
    return LedgerEntryOut.model_validate(entry)
