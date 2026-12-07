"""Transaction management, idempotency, status transitions, and demo-mode isolation."""

import csv
import io
import random
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.models.store import ReceivingAccount, Store
from app.models.transaction import Transaction, TransactionEvidence
from app.schemas.transaction import (
    PaginatedTransactionsOut,
    TransactionCreate,
    TransactionOut,
    TransactionStatusUpdate,
)
from app.services.audit_service import record_audit_event

IST = ZoneInfo("Asia/Kolkata")

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "pending": {"detected", "confirmed", "settled", "failed", "reversed"},
    "detected": {"confirmed", "settled", "failed", "reversed"},
    "confirmed": {"settled", "reversed", "refunded"},
    "settled": {"reversed", "refunded"},
    "failed": set(),
    "reversed": set(),
    "refunded": set(),
}


def generate_internal_reference() -> str:
    """Generate a unique internal PayTrack reference."""
    now_ist = datetime.now(IST)
    short_hex = uuid.uuid4().hex[:6].upper()
    return f"PT-{now_ist.strftime('%Y%m%d')}-{short_hex}"


def create_transaction(
    db: Session,
    *,
    store: Store,
    user_id: Optional[uuid.UUID],
    data: TransactionCreate,
    is_demo: bool = False,
    evidence_payload: Optional[dict] = None,
    signature_verified: bool = False,
) -> Transaction:
    """Create a transaction with strict duplicate/idempotency protection and audit trail."""
    if data.idempotency_key:
        existing_idem = db.scalar(
            select(Transaction).where(
                Transaction.store_id == store.id,
                Transaction.idempotency_key == data.idempotency_key,
            )
        )
        if existing_idem:
            raise ConflictError("Duplicate transaction: idempotency_key already exists")

    if data.external_utr:
        existing_utr = db.scalar(
            select(Transaction).where(
                Transaction.store_id == store.id,
                Transaction.external_utr == data.external_utr.strip(),
                Transaction.is_demo == is_demo,
            )
        )
        if existing_utr:
            raise ConflictError(f"Duplicate transaction: UTR '{data.external_utr}' already exists")

    if data.receiving_account_id:
        acc = db.scalar(
            select(ReceivingAccount).where(
                ReceivingAccount.id == data.receiving_account_id,
                ReceivingAccount.store_id == store.id,
                ReceivingAccount.deleted_at.is_(None),
            )
        )
        if not acc:
            raise NotFoundError("Receiving account not found for this store")

    txn_ts = data.transaction_timestamp or datetime.now(timezone.utc)
    notes = data.notes
    if is_demo:
        prefix = "DEMO DATA – NOT A REAL PAYMENT."
        notes = f"{prefix} {notes}".strip() if notes else prefix

    txn = Transaction(
        store_id=store.id,
        receiving_account_id=data.receiving_account_id,
        internal_reference=generate_internal_reference(),
        external_utr=data.external_utr.strip() if data.external_utr else None,
        idempotency_key=data.idempotency_key,
        amount=data.amount.quantize(Decimal("0.01")),
        currency="INR",
        transaction_timestamp=txn_ts,
        status=data.status,
        payment_type=data.payment_type,
        evidence_source="demo_synthetic" if is_demo else data.evidence_source,
        provider_reference=data.provider_reference,
        customer_reference=data.customer_reference,
        reconciliation_status="matched"
        if data.status in {"confirmed", "settled"} and not is_demo
        else "unreconciled",
        is_demo=is_demo,
        notes=notes,
    )
    db.add(txn)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Duplicate transaction constraint violated") from exc

    db.add(
        TransactionEvidence(
            transaction_id=txn.id,
            evidence_type="synthetic_seed" if is_demo else data.evidence_source,
            source_name="PayTrack Demo Engine" if is_demo else data.evidence_source,
            raw_reference=txn.external_utr or txn.internal_reference,
            signature_verified=signature_verified,
            payload_json=evidence_payload
            or {"amount": str(txn.amount), "status": txn.status, "is_demo": is_demo},
        )
    )

    record_audit_event(
        db,
        action="transaction.created",
        resource_type="transaction",
        resource_id=str(txn.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "internal_reference": txn.internal_reference,
            "amount": str(txn.amount),
            "status": txn.status,
            "is_demo": is_demo,
        },
        commit=False,
    )
    db.commit()
    db.refresh(txn)
    return txn


def update_transaction_status(
    db: Session,
    *,
    store: Store,
    transaction_id: uuid.UUID,
    user_id: uuid.UUID,
    data: TransactionStatusUpdate,
) -> Transaction:
    """Transition transaction status with state-machine validation and audit logging."""
    txn = db.scalar(
        select(Transaction).where(
            Transaction.id == transaction_id,
            Transaction.store_id == store.id,
            Transaction.deleted_at.is_(None),
        )
    )
    if not txn:
        raise NotFoundError("Transaction not found")

    if data.status != txn.status:
        allowed = ALLOWED_STATUS_TRANSITIONS.get(txn.status, set())
        if data.status not in allowed:
            raise ValidationError(
                f"Invalid status transition from '{txn.status}' to '{data.status}'"
            )

    prev_status = txn.status
    txn.status = data.status
    if data.reconciliation_status:
        txn.reconciliation_status = data.reconciliation_status
    if data.external_utr:
        txn.external_utr = data.external_utr.strip()
    if data.notes is not None:
        txn.notes = data.notes

    db.add(
        TransactionEvidence(
            transaction_id=txn.id,
            evidence_type="manual_status_update",
            source_name="Owner Action",
            raw_reference=txn.external_utr or txn.internal_reference,
            signature_verified=False,
            payload_json={"from_status": prev_status, "to_status": data.status},
        )
    )
    record_audit_event(
        db,
        action="transaction.status_updated",
        resource_type="transaction",
        resource_id=str(txn.id),
        store_id=store.id,
        user_id=user_id,
        details={"from": prev_status, "to": data.status},
        commit=False,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Duplicate UTR conflict while updating transaction") from exc
    db.refresh(txn)
    return txn


def list_transactions(
    db: Session,
    *,
    store_id: uuid.UUID,
    search: Optional[str] = None,
    status: Optional[str] = None,
    evidence_source: Optional[str] = None,
    payment_type: Optional[str] = None,
    date_from: Optional[datetime] = None,
    date_to: Optional[datetime] = None,
    include_demo: bool = False,
    sort_by: str = "transaction_timestamp",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedTransactionsOut:
    """Query transactions with search, filters, sorting, and pagination."""
    stmt = select(Transaction).where(
        Transaction.store_id == store_id,
        Transaction.deleted_at.is_(None),
    )
    if not include_demo:
        stmt = stmt.where(Transaction.is_demo.is_(False))
    if status:
        stmt = stmt.where(Transaction.status == status)
    if evidence_source:
        stmt = stmt.where(Transaction.evidence_source == evidence_source)
    if payment_type:
        stmt = stmt.where(Transaction.payment_type == payment_type)
    if date_from:
        stmt = stmt.where(Transaction.transaction_timestamp >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.transaction_timestamp <= date_to)
    if search:
        q = f"%{search.strip()}%"
        conditions = [
            Transaction.internal_reference.ilike(q),
            Transaction.external_utr.ilike(q),
            Transaction.customer_reference.ilike(q),
            Transaction.notes.ilike(q),
        ]
        try:
            amt = Decimal(search.strip())
            conditions.append(Transaction.amount == amt.quantize(Decimal("0.01")))
        except Exception:
            pass
        stmt = stmt.where(or_(*conditions))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    sort_col = (
        Transaction.amount if sort_by == "amount" else Transaction.transaction_timestamp
    )
    order_expr = sort_col.asc() if sort_dir == "asc" else sort_col.desc()

    rows = db.scalars(
        stmt.order_by(order_expr).offset((page - 1) * page_size).limit(page_size)
    ).all()

    total_pages = max(1, (total + page_size - 1) // page_size)
    return PaginatedTransactionsOut(
        items=[TransactionOut.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_transaction_detail(
    db: Session, *, store_id: uuid.UUID, transaction_id: uuid.UUID
) -> Transaction:
    """Fetch a single transaction with its immutable evidence records."""
    txn = db.scalar(
        select(Transaction)
        .options(joinedload(Transaction.evidence_records))
        .where(
            Transaction.id == transaction_id,
            Transaction.store_id == store_id,
            Transaction.deleted_at.is_(None),
        )
    )
    if not txn:
        raise NotFoundError("Transaction not found")
    return txn


def export_transactions_csv(
    db: Session,
    *,
    store_id: uuid.UUID,
    include_demo: bool = False,
) -> str:
    """Export store transactions to CSV string."""
    res = list_transactions(
        db,
        store_id=store_id,
        include_demo=include_demo,
        page=1,
        page_size=5000,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Internal Reference",
        "External UTR",
        "Amount (INR)",
        "Status",
        "Payment Type",
        "Evidence Source",
        "Reconciliation Status",
        "Timestamp (IST)",
        "Is Demo",
        "Notes",
    ])
    for t in res.items:
        ts_ist = t.transaction_timestamp.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([
            t.internal_reference,
            t.external_utr or "",
            f"{t.amount:.2f}",
            t.status,
            t.payment_type,
            t.evidence_source,
            t.reconciliation_status,
            ts_ist,
            "DEMO" if t.is_demo else "LIVE",
            t.notes or "",
        ])
    return buf.getvalue()


def seed_demo_transactions(
    db: Session, *, store: Store, user_id: uuid.UUID, count: int = 25
) -> int:
    """Generate clearly labelled synthetic grocery-store transactions for UI/analytics testing.

    Demo transactions NEVER trigger real SMS/WhatsApp and are strictly tagged is_demo=True.
    """
    if not store.demo_mode_enabled:
        raise ValidationError("Demonstration mode is disabled for this store")

    rng = random.Random(42)
    grocery_amounts = [
        Decimal("35.00"), Decimal("50.00"), Decimal("85.00"), Decimal("120.00"),
        Decimal("165.00"), Decimal("240.00"), Decimal("310.00"), Decimal("450.00"),
        Decimal("620.00"), Decimal("890.00"), Decimal("1250.00"),
    ]
    statuses = ["confirmed", "confirmed", "confirmed", "settled", "settled", "pending", "detected", "reversed"]
    now_ist = datetime.now(IST)
    created = 0

    for i in range(count):
        days_ago = rng.randint(0, 14)
        hour = rng.randint(8, 21)
        minute = rng.randint(0, 59)
        ts = (now_ist - timedelta(days=days_ago)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        ).astimezone(timezone.utc)
        st = rng.choice(statuses)
        amt = rng.choice(grocery_amounts)
        ptype = "reversal" if st == "reversed" else "customer_payment"
        utr = f"DEMO{now_ist.strftime('%y%m%d')}{100000 + i}"

        existing = db.scalar(
            select(Transaction).where(
                Transaction.store_id == store.id,
                Transaction.external_utr == utr,
                Transaction.is_demo.is_(True),
            )
        )
        if existing:
            continue

        txn = Transaction(
            store_id=store.id,
            internal_reference=generate_internal_reference(),
            external_utr=utr,
            amount=amt,
            currency="INR",
            transaction_timestamp=ts,
            status=st,
            payment_type=ptype,
            evidence_source="demo_synthetic",
            customer_reference=f"demo-customer-{i+1}@upi",
            reconciliation_status="matched" if st in {"confirmed", "settled"} else "unreconciled",
            is_demo=True,
            notes="DEMO DATA – NOT A REAL PAYMENT",
        )
        db.add(txn)
        created += 1

    record_audit_event(
        db,
        action="demo.transactions.seeded",
        resource_type="store",
        resource_id=str(store.id),
        store_id=store.id,
        user_id=user_id,
        details={"created_count": created},
        commit=False,
    )
    db.commit()
    return created
