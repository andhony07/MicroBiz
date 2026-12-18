"""Stage 4 business logic: expense categories, daily cash closing, and suppliers/bills/payments."""

import re
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.ledger import FinancialLedgerEntry
from app.models.operations import (
    DailyCashClosing,
    ExpenseCategory,
    Supplier,
    SupplierBill,
    SupplierPayment,
)
from app.models.store import Store
from app.schemas.operations import (
    DailyCashClosingCreate,
    DailyCashPreviewOut,
    ExpenseCategoryCreate,
    ExpenseCategoryOut,
    ExpenseCategoryUpdate,
    SupplierBillCreate,
    SupplierBillOut,
    SupplierCreate,
    SupplierOut,
    SupplierPaymentCreate,
    SupplierPaymentOut,
    SupplierUpdate,
)
from app.services.audit_service import record_audit_event

ZERO = Decimal("0.00")

DEFAULT_EXPENSE_CATEGORIES: list[tuple[str, str, str]] = [
    ("Rent", "rent", "Shop or godown rent"),
    ("Electricity", "electricity", "Electricity bills"),
    ("Water", "water", "Water supply and utility"),
    ("Transport", "transport", "Transport, freight, and delivery"),
    ("Inventory Purchases", "inventory_purchases", "Stock and merchandise purchases"),
    ("Staff Payments", "staff_payments", "Staff wages and salaries"),
    ("Maintenance", "maintenance", "Shop repairs and equipment maintenance"),
    ("Packaging", "packaging", "Bags, boxes, and packaging supplies"),
    ("Utilities", "utilities", "Internet, phone, and general utilities"),
    ("Other", "other", "Miscellaneous business expenses"),
]


def _slugify_category(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    if len(slug) < 2:
        raise ValidationError("Category name must contain at least 2 alphanumeric characters")
    return slug[:60]


def ensure_default_expense_categories(db: Session, *, store_id: uuid.UUID) -> None:
    """Idempotently seed default store-scoped expense categories if store has none."""
    existing_count = db.scalar(
        select(func.count(ExpenseCategory.id)).where(ExpenseCategory.store_id == store_id)
    )
    if existing_count and existing_count > 0:
        return
    for name, slug, desc in DEFAULT_EXPENSE_CATEGORIES:
        db.add(
            ExpenseCategory(
                store_id=store_id,
                name=name,
                slug=slug,
                description=desc,
                is_default=True,
                is_active=True,
            )
        )
    db.commit()


def list_expense_categories(
    db: Session, *, store_id: uuid.UUID, include_inactive: bool = False
) -> list[ExpenseCategoryOut]:
    ensure_default_expense_categories(db, store_id=store_id)
    stmt = select(ExpenseCategory).where(ExpenseCategory.store_id == store_id)
    if not include_inactive:
        stmt = stmt.where(ExpenseCategory.is_active.is_(True))
    cats = list(db.scalars(stmt.order_by(ExpenseCategory.is_default.desc(), ExpenseCategory.name.asc())).all())

    usage_rows = db.execute(
        select(FinancialLedgerEntry.category, func.count(FinancialLedgerEntry.id))
        .where(
            FinancialLedgerEntry.store_id == store_id,
            FinancialLedgerEntry.deleted_at.is_(None),
        )
        .group_by(FinancialLedgerEntry.category)
    ).all()
    usage_map = {row[0]: int(row[1]) for row in usage_rows}

    all_usage_rows = db.execute(
        select(FinancialLedgerEntry.category, func.count(FinancialLedgerEntry.id))
        .where(FinancialLedgerEntry.store_id == store_id)
        .group_by(FinancialLedgerEntry.category)
    ).all()
    all_usage_map = {row[0]: int(row[1]) for row in all_usage_rows}

    result: list[ExpenseCategoryOut] = []
    for c in cats:
        out = ExpenseCategoryOut.model_validate(c)
        out.usage_count = usage_map.get(c.slug, 0)
        out.can_delete = (all_usage_map.get(c.slug, 0) == 0) and (not c.is_default)
        result.append(out)
    return result


def create_expense_category(
    db: Session, *, store: Store, user_id: uuid.UUID, data: ExpenseCategoryCreate
) -> ExpenseCategoryOut:
    ensure_default_expense_categories(db, store_id=store.id)
    slug = _slugify_category(data.name)
    existing = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.store_id == store.id,
            ExpenseCategory.slug == slug,
        )
    )
    if existing:
        raise ConflictError(f"Expense category '{data.name.strip()}' already exists")

    cat = ExpenseCategory(
        store_id=store.id,
        name=data.name.strip(),
        slug=slug,
        description=data.description.strip(),
        is_default=False,
        is_active=True,
    )
    db.add(cat)
    db.flush()
    record_audit_event(
        db,
        action="expense_category.created",
        resource_type="expense_category",
        resource_id=str(cat.id),
        store_id=store.id,
        user_id=user_id,
        details={"name": cat.name, "slug": cat.slug},
        commit=False,
    )
    db.commit()
    db.refresh(cat)
    return ExpenseCategoryOut.model_validate(cat)


def update_expense_category(
    db: Session,
    *,
    store: Store,
    category_id: uuid.UUID,
    user_id: uuid.UUID,
    data: ExpenseCategoryUpdate,
) -> ExpenseCategoryOut:
    cat = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.id == category_id,
            ExpenseCategory.store_id == store.id,
        )
    )
    if not cat:
        raise NotFoundError("Expense category not found")

    if data.name is not None:
        cat.name = data.name.strip()
    if data.description is not None:
        cat.description = data.description.strip()
    if data.is_active is not None:
        cat.is_active = data.is_active

    record_audit_event(
        db,
        action="expense_category.updated",
        resource_type="expense_category",
        resource_id=str(cat.id),
        store_id=store.id,
        user_id=user_id,
        details={"name": cat.name, "is_active": cat.is_active},
        commit=False,
    )
    db.commit()
    db.refresh(cat)
    return ExpenseCategoryOut.model_validate(cat)


def delete_expense_category(
    db: Session, *, store: Store, category_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    cat = db.scalar(
        select(ExpenseCategory).where(
            ExpenseCategory.id == category_id,
            ExpenseCategory.store_id == store.id,
        )
    )
    if not cat:
        raise NotFoundError("Expense category not found")

    used_count = db.scalar(
        select(func.count(FinancialLedgerEntry.id)).where(
            FinancialLedgerEntry.store_id == store.id,
            FinancialLedgerEntry.category == cat.slug,
        )
    )
    if used_count and used_count > 0:
        raise ConflictError(
            "Category is already used by ledger entries; archive/deactivate it instead of deleting"
        )

    db.delete(cat)
    record_audit_event(
        db,
        action="expense_category.deleted",
        resource_type="expense_category",
        resource_id=str(category_id),
        store_id=store.id,
        user_id=user_id,
        details={"slug": cat.slug},
        commit=False,
    )
    db.commit()


# --- Daily Cash Closing ---
def _compute_day_cash_totals(
    db: Session, *, store_id: uuid.UUID, business_date: date
) -> tuple[Decimal, Decimal]:
    rows = list(
        db.scalars(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.store_id == store_id,
                FinancialLedgerEntry.entry_date == business_date,
                FinancialLedgerEntry.payment_method == "cash",
                FinancialLedgerEntry.status == "recorded",
                FinancialLedgerEntry.deleted_at.is_(None),
            )
        ).all()
    )
    cash_in = ZERO
    cash_out = ZERO
    for r in rows:
        amt = Decimal(r.amount).quantize(Decimal("0.01"))
        if r.entry_type == "income":
            cash_in += amt
        elif r.entry_type == "expense":
            cash_out += amt
    return cash_in.quantize(Decimal("0.01")), cash_out.quantize(Decimal("0.01"))


def preview_daily_cash_closing(
    db: Session, *, store_id: uuid.UUID, business_date: date
) -> DailyCashPreviewOut:
    cash_in, cash_out = _compute_day_cash_totals(
        db, store_id=store_id, business_date=business_date
    )
    existing = db.scalar(
        select(DailyCashClosing).where(
            DailyCashClosing.store_id == store_id,
            DailyCashClosing.business_date == business_date,
        )
    )
    prev_closing = db.scalar(
        select(DailyCashClosing)
        .where(
            DailyCashClosing.store_id == store_id,
            DailyCashClosing.business_date < business_date,
            DailyCashClosing.status == "closed",
        )
        .order_by(DailyCashClosing.business_date.desc())
        .limit(1)
    )
    suggested_open = (
        Decimal(prev_closing.actual_counted_cash).quantize(Decimal("0.01"))
        if prev_closing
        else ZERO
    )
    return DailyCashPreviewOut(
        business_date=business_date,
        cash_income=cash_in,
        cash_expenses=cash_out,
        suggested_opening_cash=suggested_open,
        already_closed=bool(existing and existing.status == "closed"),
    )


def list_daily_cash_closings(
    db: Session, *, store_id: uuid.UUID
) -> list[DailyCashClosing]:
    return list(
        db.scalars(
            select(DailyCashClosing)
            .where(DailyCashClosing.store_id == store_id)
            .order_by(DailyCashClosing.business_date.desc())
            .limit(90)
        ).all()
    )


def create_or_reclose_daily_cash_closing(
    db: Session, *, store: Store, user_id: uuid.UUID, data: DailyCashClosingCreate
) -> DailyCashClosing:
    """Close a business day with an immutable cash snapshot. Rejects duplicate closed dates."""
    existing = db.scalar(
        select(DailyCashClosing).where(
            DailyCashClosing.store_id == store.id,
            DailyCashClosing.business_date == data.business_date,
        )
    )
    if existing and existing.status == "closed":
        raise ConflictError(
            f"Daily cash closing for {data.business_date.isoformat()} is already closed. Reopen it explicitly to adjust."
        )

    cash_in, cash_out = _compute_day_cash_totals(
        db, store_id=store.id, business_date=data.business_date
    )
    expected = (data.opening_cash + cash_in - cash_out).quantize(Decimal("0.01"))
    variance = (data.actual_counted_cash - expected).quantize(Decimal("0.01"))
    now = datetime.now(timezone.utc)

    if existing and existing.status == "reopened":
        existing.opening_cash = data.opening_cash
        existing.cash_income_snapshot = cash_in
        existing.cash_expenses_snapshot = cash_out
        existing.expected_closing_cash = expected
        existing.actual_counted_cash = data.actual_counted_cash
        existing.cash_variance = variance
        existing.status = "closed"
        existing.notes = data.notes.strip() if data.notes else None
        existing.closed_by = user_id
        existing.closed_at = now
        closing = existing
        audit_action = "cash_closing.reclosed"
    else:
        closing = DailyCashClosing(
            store_id=store.id,
            closed_by=user_id,
            business_date=data.business_date,
            opening_cash=data.opening_cash,
            cash_income_snapshot=cash_in,
            cash_expenses_snapshot=cash_out,
            expected_closing_cash=expected,
            actual_counted_cash=data.actual_counted_cash,
            cash_variance=variance,
            status="closed",
            notes=data.notes.strip() if data.notes else None,
            closed_at=now,
        )
        db.add(closing)
        db.flush()
        audit_action = "cash_closing.closed"

    record_audit_event(
        db,
        action=audit_action,
        resource_type="daily_cash_closing",
        resource_id=str(closing.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "business_date": closing.business_date.isoformat(),
            "opening_cash": f"{closing.opening_cash:.2f}",
            "expected_closing_cash": f"{closing.expected_closing_cash:.2f}",
            "actual_counted_cash": f"{closing.actual_counted_cash:.2f}",
            "cash_variance": f"{closing.cash_variance:.2f}",
        },
        commit=False,
    )
    db.commit()
    db.refresh(closing)
    return closing


def reopen_daily_cash_closing(
    db: Session,
    *,
    store: Store,
    closing_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
) -> DailyCashClosing:
    closing = db.scalar(
        select(DailyCashClosing).where(
            DailyCashClosing.id == closing_id,
            DailyCashClosing.store_id == store.id,
        )
    )
    if not closing:
        raise NotFoundError("Daily cash closing record not found")
    if closing.status == "reopened":
        raise ConflictError("Daily cash closing is already reopened")

    now = datetime.now(timezone.utc)
    closing.status = "reopened"
    closing.reopen_reason = reason.strip()
    closing.reopened_by = user_id
    closing.reopened_at = now

    record_audit_event(
        db,
        action="cash_closing.reopened",
        resource_type="daily_cash_closing",
        resource_id=str(closing.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "business_date": closing.business_date.isoformat(),
            "reason": closing.reopen_reason,
        },
        commit=False,
    )
    db.commit()
    db.refresh(closing)
    return closing


# --- Suppliers, Bills & Payments ---
def list_suppliers(db: Session, *, store_id: uuid.UUID) -> list[SupplierOut]:
    suppliers = list(
        db.scalars(
            select(Supplier)
            .where(Supplier.store_id == store_id, Supplier.deleted_at.is_(None))
            .order_by(Supplier.name.asc())
        ).all()
    )
    bills = list(
        db.scalars(
            select(SupplierBill).where(
                SupplierBill.store_id == store_id,
                SupplierBill.deleted_at.is_(None),
                SupplierBill.status.in_(["unpaid", "partially_paid"]),
            )
        ).all()
    )
    dues_map: dict[uuid.UUID, Decimal] = {}
    cnt_map: dict[uuid.UUID, int] = {}
    for b in bills:
        outstanding = (Decimal(b.total_amount) - Decimal(b.paid_amount)).quantize(Decimal("0.01"))
        dues_map[b.supplier_id] = (dues_map.get(b.supplier_id, ZERO) + outstanding).quantize(
            Decimal("0.01")
        )
        cnt_map[b.supplier_id] = cnt_map.get(b.supplier_id, 0) + 1

    out_list: list[SupplierOut] = []
    for s in suppliers:
        item = SupplierOut.model_validate(s)
        item.outstanding_dues = dues_map.get(s.id, ZERO)
        item.open_bills_count = cnt_map.get(s.id, 0)
        out_list.append(item)
    return out_list


def create_supplier(
    db: Session, *, store: Store, user_id: uuid.UUID, data: SupplierCreate
) -> SupplierOut:
    existing = db.scalar(
        select(Supplier).where(
            Supplier.store_id == store.id,
            func.lower(Supplier.name) == data.name.strip().lower(),
            Supplier.deleted_at.is_(None),
        )
    )
    if existing:
        raise ConflictError(f"Supplier '{data.name.strip()}' already exists")

    sup = Supplier(
        store_id=store.id,
        name=data.name.strip(),
        phone=data.phone.strip() if data.phone else None,
        email=data.email.strip() if data.email else None,
        upi_id=data.upi_id.strip() if data.upi_id else None,
        gstin=data.gstin.strip().upper() if data.gstin else None,
        address=data.address.strip() if data.address else None,
        notes=data.notes.strip() if data.notes else None,
    )
    db.add(sup)
    db.flush()
    record_audit_event(
        db,
        action="supplier.created",
        resource_type="supplier",
        resource_id=str(sup.id),
        store_id=store.id,
        user_id=user_id,
        details={"name": sup.name},
        commit=False,
    )
    db.commit()
    db.refresh(sup)
    return SupplierOut.model_validate(sup)


def update_supplier(
    db: Session,
    *,
    store: Store,
    supplier_id: uuid.UUID,
    user_id: uuid.UUID,
    data: SupplierUpdate,
) -> SupplierOut:
    sup = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id,
            Supplier.store_id == store.id,
            Supplier.deleted_at.is_(None),
        )
    )
    if not sup:
        raise NotFoundError("Supplier not found")

    for field, val in data.model_dump(exclude_unset=True).items():
        if isinstance(val, str):
            val = val.strip() or None
        setattr(sup, field, val)

    record_audit_event(
        db,
        action="supplier.updated",
        resource_type="supplier",
        resource_id=str(sup.id),
        store_id=store.id,
        user_id=user_id,
        details={"name": sup.name},
        commit=False,
    )
    db.commit()
    db.refresh(sup)
    return SupplierOut.model_validate(sup)


def list_supplier_bills(
    db: Session, *, store_id: uuid.UUID, supplier_id: Optional[uuid.UUID] = None
) -> list[SupplierBillOut]:
    stmt = select(SupplierBill).where(
        SupplierBill.store_id == store_id, SupplierBill.deleted_at.is_(None)
    )
    if supplier_id:
        stmt = stmt.where(SupplierBill.supplier_id == supplier_id)
    bills = list(stmt_rows := db.scalars(stmt.order_by(SupplierBill.bill_date.desc())).all())
    sup_names = {
        s.id: s.name
        for s in db.scalars(select(Supplier).where(Supplier.store_id == store_id)).all()
    }
    res: list[SupplierBillOut] = []
    for b in bills:
        out = SupplierBillOut.model_validate(b)
        out.supplier_name = sup_names.get(b.supplier_id, "")
        out.outstanding_amount = (Decimal(b.total_amount) - Decimal(b.paid_amount)).quantize(
            Decimal("0.01")
        )
        res.append(out)
    return res


def create_supplier_bill(
    db: Session, *, store: Store, user_id: uuid.UUID, data: SupplierBillCreate
) -> SupplierBillOut:
    """Create a payable SupplierBill without creating an immediate cash/ledger expense."""
    sup = db.scalar(
        select(Supplier).where(
            Supplier.id == data.supplier_id,
            Supplier.store_id == store.id,
            Supplier.deleted_at.is_(None),
        )
    )
    if not sup:
        raise NotFoundError("Supplier not found for this store")

    if data.due_date and data.due_date < data.bill_date:
        raise ValidationError("Due date cannot be earlier than bill date")

    bill = SupplierBill(
        store_id=store.id,
        supplier_id=sup.id,
        created_by=user_id,
        bill_number=data.bill_number.strip() if data.bill_number else None,
        bill_date=data.bill_date,
        due_date=data.due_date,
        total_amount=data.total_amount.quantize(Decimal("0.01")),
        paid_amount=ZERO,
        status="unpaid",
        notes=data.notes.strip() if data.notes else None,
    )
    db.add(bill)
    db.flush()
    record_audit_event(
        db,
        action="supplier_bill.created",
        resource_type="supplier_bill",
        resource_id=str(bill.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "supplier_id": str(sup.id),
            "total_amount": f"{bill.total_amount:.2f}",
            "bill_date": bill.bill_date.isoformat(),
        },
        commit=False,
    )
    db.commit()
    db.refresh(bill)
    out = SupplierBillOut.model_validate(bill)
    out.supplier_name = sup.name
    out.outstanding_amount = bill.total_amount
    return out


def list_supplier_payments(
    db: Session, *, store_id: uuid.UUID, supplier_id: Optional[uuid.UUID] = None
) -> list[SupplierPaymentOut]:
    stmt = select(SupplierPayment).where(SupplierPayment.store_id == store_id)
    if supplier_id:
        stmt = stmt.where(SupplierPayment.supplier_id == supplier_id)
    payments = list(db.scalars(stmt.order_by(SupplierPayment.payment_date.desc(), SupplierPayment.created_at.desc())).all())
    sup_names = {
        s.id: s.name
        for s in db.scalars(select(Supplier).where(Supplier.store_id == store_id)).all()
    }
    bill_nums = {
        b.id: b.bill_number
        for b in db.scalars(select(SupplierBill).where(SupplierBill.store_id == store_id)).all()
    }
    res: list[SupplierPaymentOut] = []
    for p in payments:
        out = SupplierPaymentOut.model_validate(p)
        out.supplier_name = sup_names.get(p.supplier_id, "")
        out.bill_number = bill_nums.get(p.bill_id)
        res.append(out)
    return res


def _is_same_payment_payload(
    existing: SupplierPayment,
    data: SupplierPaymentCreate,
    pay_amt: Decimal,
    norm_ref: str | None,
    norm_notes: str | None,
) -> bool:
    return (
        existing.bill_id == data.bill_id
        and existing.payment_date == data.payment_date
        and existing.payment_method == data.payment_method
        and Decimal(existing.amount).quantize(Decimal("0.01")) == pay_amt
        and (existing.reference or None) == norm_ref
        and (existing.notes or None) == norm_notes
    )


def _build_payment_out(db: Session, payment: SupplierPayment) -> SupplierPaymentOut:
    sup = db.scalar(select(Supplier).where(Supplier.id == payment.supplier_id))
    bill = db.scalar(select(SupplierBill).where(SupplierBill.id == payment.bill_id))
    out = SupplierPaymentOut.model_validate(payment)
    out.supplier_name = sup.name if sup else "Supplier"
    out.bill_number = bill.bill_number if bill else None
    return out


def record_supplier_payment(
    db: Session, *, store: Store, user_id: uuid.UUID, data: SupplierPaymentCreate
) -> SupplierPaymentOut:
    """Atomically record a partial/full supplier payment and create ONE expense FinancialLedgerEntry."""
    idem_key = (
        data.idempotency_key.strip()
        if data.idempotency_key and data.idempotency_key.strip()
        else None
    )
    pay_amt = data.amount.quantize(Decimal("0.01"))
    norm_ref = data.reference.strip() if data.reference and data.reference.strip() else None
    norm_notes = data.notes.strip() if data.notes and data.notes.strip() else None

    if idem_key:
        dup = db.scalar(
            select(SupplierPayment).where(
                SupplierPayment.store_id == store.id,
                SupplierPayment.idempotency_key == idem_key,
            )
        )
        if dup:
            if _is_same_payment_payload(dup, data, pay_amt, norm_ref, norm_notes):
                return _build_payment_out(db, dup)
            raise ConflictError(
                "Duplicate supplier payment: idempotency_key already used with a different payload"
            )

    bill = db.scalar(
        select(SupplierBill).where(
            SupplierBill.id == data.bill_id,
            SupplierBill.store_id == store.id,
            SupplierBill.deleted_at.is_(None),
        )
    )
    if not bill:
        raise NotFoundError("Supplier bill not found")
    if bill.status == "cancelled":
        raise ValidationError("Cannot record payment against a cancelled bill")

    sup = db.scalar(select(Supplier).where(Supplier.id == bill.supplier_id))
    sup_name = sup.name if sup else "Supplier"

    outstanding = (Decimal(bill.total_amount) - Decimal(bill.paid_amount)).quantize(Decimal("0.01"))
    if pay_amt > outstanding:
        raise ValidationError(
            f"Payment amount (₹{pay_amt:.2f}) exceeds remaining bill balance (₹{outstanding:.2f})"
        )

    try:
        desc = f"Payment to {sup_name}"
        if bill.bill_number:
            desc += f" (Bill {bill.bill_number})"
        if norm_notes:
            desc += f" — {norm_notes}"

        ledger_entry = FinancialLedgerEntry(
            store_id=store.id,
            created_by=user_id,
            entry_type="expense",
            payment_method=data.payment_method,
            category="supplier_payment",
            amount=pay_amt,
            currency="INR",
            entry_date=data.payment_date,
            description=desc,
            counterparty_name=sup_name,
            external_reference=norm_ref,
            source_type="manual_entry",
            status="recorded",
        )
        db.add(ledger_entry)
        db.flush()

        payment = SupplierPayment(
            store_id=store.id,
            supplier_id=bill.supplier_id,
            bill_id=bill.id,
            created_by=user_id,
            ledger_entry_id=ledger_entry.id,
            idempotency_key=idem_key,
            payment_date=data.payment_date,
            payment_method=data.payment_method,
            amount=pay_amt,
            reference=norm_ref,
            notes=norm_notes,
            status="recorded",
        )
        db.add(payment)

        bill.paid_amount = (Decimal(bill.paid_amount) + pay_amt).quantize(Decimal("0.01"))
        bill.status = "paid" if bill.paid_amount >= Decimal(bill.total_amount) else "partially_paid"
        db.flush()

        record_audit_event(
            db,
            action="supplier_payment.recorded",
            resource_type="supplier_payment",
            resource_id=str(payment.id),
            store_id=store.id,
            user_id=user_id,
            details={
                "bill_id": str(bill.id),
                "ledger_entry_id": str(ledger_entry.id),
                "amount": f"{pay_amt:.2f}",
                "payment_method": data.payment_method,
                "bill_status": bill.status,
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if idem_key:
            dup = db.scalar(
                select(SupplierPayment).where(
                    SupplierPayment.store_id == store.id,
                    SupplierPayment.idempotency_key == idem_key,
                )
            )
            if dup:
                if _is_same_payment_payload(dup, data, pay_amt, norm_ref, norm_notes):
                    return _build_payment_out(db, dup)
                raise ConflictError(
                    "Duplicate supplier payment: idempotency_key already used with a different payload"
                ) from exc
        raise ConflictError("Duplicate payment constraint violated") from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(payment)
    out = SupplierPaymentOut.model_validate(payment)
    out.supplier_name = sup_name
    out.bill_number = bill.bill_number
    return out


def reverse_supplier_payment(
    db: Session,
    *,
    store: Store,
    payment_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
) -> SupplierPaymentOut:
    """Atomically reverse a supplier payment, restore bill balance, and reverse its ledger entry."""
    payment = db.scalar(
        select(SupplierPayment).where(
            SupplierPayment.id == payment_id,
            SupplierPayment.store_id == store.id,
        )
    )
    if not payment:
        raise NotFoundError("Supplier payment not found")
    if payment.status == "reversed":
        raise ConflictError("Supplier payment is already reversed")

    bill = db.scalar(
        select(SupplierBill).where(
            SupplierBill.id == payment.bill_id,
            SupplierBill.store_id == store.id,
        )
    )
    if not bill:
        raise NotFoundError("Linked supplier bill not found")

    now = datetime.now(timezone.utc)
    clean_reason = reason.strip()

    try:
        payment.status = "reversed"
        payment.reversal_reason = clean_reason
        payment.reversed_at = now
        payment.reversed_by = user_id

        new_paid = max(
            ZERO, (Decimal(bill.paid_amount) - Decimal(payment.amount)).quantize(Decimal("0.01"))
        )
        bill.paid_amount = new_paid
        bill.status = "unpaid" if new_paid == ZERO else "partially_paid"

        if payment.ledger_entry_id:
            ledger_entry = db.scalar(
                select(FinancialLedgerEntry).where(
                    FinancialLedgerEntry.id == payment.ledger_entry_id,
                    FinancialLedgerEntry.store_id == store.id,
                )
            )
            if ledger_entry and ledger_entry.status != "reversed":
                ledger_entry.status = "reversed"
                ledger_entry.reversal_reason = f"Supplier payment reversed: {clean_reason}"
                ledger_entry.reversed_at = now
                ledger_entry.reversed_by = user_id
                ledger_entry.deleted_at = now

        record_audit_event(
            db,
            action="supplier_payment.reversed",
            resource_type="supplier_payment",
            resource_id=str(payment.id),
            store_id=store.id,
            user_id=user_id,
            details={
                "bill_id": str(bill.id),
                "amount": f"{payment.amount:.2f}",
                "reason": clean_reason,
            },
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(payment)
    sup = db.scalar(select(Supplier).where(Supplier.id == payment.supplier_id))
    out = SupplierPaymentOut.model_validate(payment)
    out.supplier_name = sup.name if sup else ""
    out.bill_number = bill.bill_number
    return out
