"""Unified financial ledger service with Decimal precision, store isolation, and audit logging."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.ledger import FinancialLedgerEntry
from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.store import Store
from app.models.transaction import Transaction
from app.schemas.ledger import (
    CategoryBreakdownItem,
    LedgerEntryCreate,
    LedgerEntryOut,
    LedgerEntryUpdate,
    LedgerSummaryOut,
    PaginatedLedgerEntriesOut,
)
from app.services.audit_service import record_audit_event

ZERO = Decimal("0.00")


def create_ledger_entry(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    data: LedgerEntryCreate,
) -> FinancialLedgerEntry:
    """Create a store-scoped income or expense ledger entry with audit logging."""
    ext_ref = data.external_reference.strip() if data.external_reference else None
    if ext_ref:
        dup_ledger = db.scalar(
            select(FinancialLedgerEntry.id).where(
                FinancialLedgerEntry.store_id == store.id,
                FinancialLedgerEntry.external_reference == ext_ref,
                FinancialLedgerEntry.entry_type == data.entry_type,
                FinancialLedgerEntry.deleted_at.is_(None),
                FinancialLedgerEntry.status != "reversed",
            )
        )
        if dup_ledger:
            raise ConflictError(
                f"Duplicate ledger entry: reference '{ext_ref}' already exists for {data.entry_type}"
            )
        if data.entry_type == "income":
            dup_txn = db.scalar(
                select(Transaction.id).where(
                    Transaction.store_id == store.id,
                    Transaction.external_utr == ext_ref,
                    Transaction.is_demo.is_(False),
                    Transaction.deleted_at.is_(None),
                )
            )
            if dup_txn:
                raise ConflictError(
                    f"Reference '{ext_ref}' is already recorded in UPI Transactions"
                )
        dup_recon = db.scalar(
            select(ReconciliationRecord.id)
            .join(ReconciliationBatch, ReconciliationRecord.batch_id == ReconciliationBatch.id)
            .where(
                ReconciliationBatch.store_id == store.id,
                ReconciliationRecord.utr_reference == ext_ref,
                ReconciliationRecord.ledger_status.in_(["classified", "upi_matched"]),
            )
        )
        if dup_recon:
            raise ConflictError(
                f"Reference '{ext_ref}' is already reconciled from an imported statement"
            )

    # Explicit status rule: manual entries are recorded; imported statements require review.
    initial_status = "pending_review" if data.source_type == "imported_statement" else "recorded"

    entry = FinancialLedgerEntry(
        store_id=store.id,
        created_by=user_id,
        entry_type=data.entry_type,
        payment_method=data.payment_method,
        category=data.category,
        amount=data.amount.quantize(Decimal("0.01")),
        currency=data.currency,
        entry_date=data.entry_date,
        description=data.description,
        counterparty_name=data.counterparty_name.strip() if data.counterparty_name else None,
        external_reference=data.external_reference.strip() if data.external_reference else None,
        source_type=data.source_type,
        status=initial_status,
    )
    db.add(entry)
    db.flush()

    record_audit_event(
        db,
        action="ledger.entry.created",
        resource_type="financial_ledger_entry",
        resource_id=str(entry.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "entry_type": entry.entry_type,
            "payment_method": entry.payment_method,
            "category": entry.category,
            "amount": f"{entry.amount:.2f}",
            "entry_date": entry.entry_date.isoformat(),
            "source_type": entry.source_type,
            "status": entry.status,
        },
        commit=False,
    )
    db.commit()
    db.refresh(entry)
    return entry


def get_ledger_entry(
    db: Session,
    *,
    store_id: uuid.UUID,
    entry_id: uuid.UUID,
    include_reversed: bool = True,
) -> FinancialLedgerEntry:
    """Fetch a single ledger entry scoped strictly to the store."""
    stmt = select(FinancialLedgerEntry).where(
        FinancialLedgerEntry.id == entry_id,
        FinancialLedgerEntry.store_id == store_id,
    )
    if not include_reversed:
        stmt = stmt.where(FinancialLedgerEntry.deleted_at.is_(None))
    entry = db.scalar(stmt)
    if not entry:
        raise NotFoundError("Financial ledger entry not found")
    return entry


def list_ledger_entries(
    db: Session,
    *,
    store_id: uuid.UUID,
    search: Optional[str] = None,
    entry_type: Optional[str] = None,
    payment_method: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    source_type: Optional[str] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    include_reversed: bool = False,
    sort_by: str = "entry_date",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedLedgerEntriesOut:
    """Filter, search, sort, and paginate store ledger entries."""
    filters = [FinancialLedgerEntry.store_id == store_id]
    if not include_reversed and status != "reversed":
        filters.append(FinancialLedgerEntry.deleted_at.is_(None))
        filters.append(FinancialLedgerEntry.status != "reversed")

    if entry_type:
        filters.append(FinancialLedgerEntry.entry_type == entry_type)
    if payment_method:
        filters.append(FinancialLedgerEntry.payment_method == payment_method)
    if category:
        filters.append(FinancialLedgerEntry.category == category.strip().lower())
    if status:
        filters.append(FinancialLedgerEntry.status == status)
    if source_type:
        filters.append(FinancialLedgerEntry.source_type == source_type)
    if date_from:
        filters.append(FinancialLedgerEntry.entry_date >= date_from)
    if date_to:
        filters.append(FinancialLedgerEntry.entry_date <= date_to)

    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                FinancialLedgerEntry.description.ilike(term),
                FinancialLedgerEntry.category.ilike(term),
                FinancialLedgerEntry.counterparty_name.ilike(term),
                FinancialLedgerEntry.external_reference.ilike(term),
            )
        )

    total = db.scalar(select(func.count(FinancialLedgerEntry.id)).where(*filters)) or 0

    sort_col = {
        "amount": FinancialLedgerEntry.amount,
        "created_at": FinancialLedgerEntry.created_at,
        "entry_date": FinancialLedgerEntry.entry_date,
    }.get(sort_by, FinancialLedgerEntry.entry_date)
    order_expr = sort_col.asc() if sort_dir == "asc" else sort_col.desc()

    rows = db.scalars(
        select(FinancialLedgerEntry)
        .where(*filters)
        .order_by(order_expr, FinancialLedgerEntry.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return PaginatedLedgerEntriesOut(
        items=[LedgerEntryOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


def update_ledger_entry(
    db: Session,
    *,
    store: Store,
    entry_id: uuid.UUID,
    user_id: uuid.UUID,
    data: LedgerEntryUpdate,
) -> FinancialLedgerEntry:
    """Update an eligible manually entered ledger record."""
    entry = get_ledger_entry(db, store_id=store.id, entry_id=entry_id)

    if entry.status == "reversed" or entry.deleted_at is not None:
        raise ValidationError("Reversed or deleted ledger entries cannot be edited")
    if entry.source_type != "manual_entry":
        raise ValidationError("Only manually entered ledger records can be edited")

    updates = data.model_dump(exclude_unset=True)
    if not updates:
        return entry

    changed: dict[str, dict[str, str]] = {}
    for field, value in updates.items():
        if field in {"counterparty_name", "external_reference"} and isinstance(value, str):
            value = value.strip() or None
        old_val = getattr(entry, field)
        if old_val != value:
            changed[field] = {
                "from": str(old_val) if old_val is not None else "",
                "to": str(value) if value is not None else "",
            }
            setattr(entry, field, value)

    if changed:
        record_audit_event(
            db,
            action="ledger.entry.updated",
            resource_type="financial_ledger_entry",
            resource_id=str(entry.id),
            store_id=store.id,
            user_id=user_id,
            details={"changes": changed},
            commit=False,
        )
        db.commit()
        db.refresh(entry)
    return entry


def reverse_ledger_entry(
    db: Session,
    *,
    store: Store,
    entry_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str = "Reversed by store owner",
) -> FinancialLedgerEntry:
    """Auditably reverse/soft-delete an eligible ledger record without destroying history."""
    entry = get_ledger_entry(db, store_id=store.id, entry_id=entry_id)

    if entry.status == "reversed" or entry.deleted_at is not None:
        raise ValidationError("Ledger entry is already reversed")
    if entry.source_type != "manual_entry":
        raise ValidationError("Only manually entered ledger records can be reversed here")

    now = datetime.now(timezone.utc)
    entry.status = "reversed"
    entry.reversal_reason = reason.strip()
    entry.reversed_at = now
    entry.reversed_by = user_id
    entry.deleted_at = now

    record_audit_event(
        db,
        action="ledger.entry.reversed",
        resource_type="financial_ledger_entry",
        resource_id=str(entry.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "entry_type": entry.entry_type,
            "payment_method": entry.payment_method,
            "amount": f"{entry.amount:.2f}",
            "reason": entry.reversal_reason,
        },
        commit=False,
    )
    db.commit()
    db.refresh(entry)
    return entry


def compute_ledger_summary(
    db: Session,
    *,
    store_id: uuid.UUID,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    payment_method: Optional[str] = None,
    category: Optional[str] = None,
) -> LedgerSummaryOut:
    """Compute deterministic Decimal financial totals for recorded ledger entries.

    Only entries with status == 'recorded' and deleted_at IS NULL are included in totals.
    """
    filters = [FinancialLedgerEntry.store_id == store_id]
    if date_from:
        filters.append(FinancialLedgerEntry.entry_date >= date_from)
    if date_to:
        filters.append(FinancialLedgerEntry.entry_date <= date_to)
    if payment_method:
        filters.append(FinancialLedgerEntry.payment_method == payment_method)
    if category:
        filters.append(FinancialLedgerEntry.category == category.strip().lower())

    entries = list(db.scalars(select(FinancialLedgerEntry).where(*filters)).all())

    total_income = ZERO
    total_expenses = ZERO
    cash_income = ZERO
    cash_expenses = ZERO
    digital_income = ZERO
    digital_expenses = ZERO

    expense_cat_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    expense_cat_counts: dict[str, int] = defaultdict(int)
    income_cat_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    income_cat_counts: dict[str, int] = defaultdict(int)

    recorded_count = 0
    pending_review_count = 0
    reversed_count = 0

    for entry in entries:
        if entry.status == "reversed" or entry.deleted_at is not None:
            reversed_count += 1
            continue
        if entry.status == "pending_review":
            pending_review_count += 1
            continue
        if entry.status != "recorded":
            continue

        recorded_count += 1
        amt = Decimal(entry.amount).quantize(Decimal("0.01"))

        if entry.entry_type == "income":
            total_income += amt
            if entry.payment_method == "cash":
                cash_income += amt
            else:
                digital_income += amt
            income_cat_totals[entry.category] += amt
            income_cat_counts[entry.category] += 1
        elif entry.entry_type == "expense":
            total_expenses += amt
            if entry.payment_method == "cash":
                cash_expenses += amt
            else:
                digital_expenses += amt
            expense_cat_totals[entry.category] += amt
            expense_cat_counts[entry.category] += 1

    expense_by_category = [
        CategoryBreakdownItem(
            category=cat,
            amount=expense_cat_totals[cat],
            count=expense_cat_counts[cat],
        )
        for cat in sorted(expense_cat_totals.keys(), key=lambda c: (-expense_cat_totals[c], c))
    ]
    income_by_category = [
        CategoryBreakdownItem(
            category=cat,
            amount=income_cat_totals[cat],
            count=income_cat_counts[cat],
        )
        for cat in sorted(income_cat_totals.keys(), key=lambda c: (-income_cat_totals[c], c))
    ]

    return LedgerSummaryOut(
        total_recorded_income=total_income,
        total_recorded_expenses=total_expenses,
        net_cash_movement=(total_income - total_expenses).quantize(Decimal("0.01")),
        cash_income=cash_income,
        cash_expenses=cash_expenses,
        digital_income=digital_income,
        digital_expenses=digital_expenses,
        expense_by_category=expense_by_category,
        income_by_category=income_by_category,
        recorded_count=recorded_count,
        pending_review_count=pending_review_count,
        reversed_count=reversed_count,
    )
