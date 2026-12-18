"""Bank statement CSV import and transaction reconciliation service."""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.integrations.bank_statements.csv_parser import CSVStatementParser
from app.models.ledger import FinancialLedgerEntry
from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.store import ReceivingAccount, Store
from app.models.transaction import Transaction, TransactionEvidence
from app.schemas.reconciliation import (
    CSVParseErrorOut,
    CSVPreviewOut,
    CSVPreviewRowOut,
    ReconciliationLedgerClassifyRequest,
    ReconciliationReviewAction,
)
from app.services.audit_service import record_audit_event
from app.services.transaction_service import generate_internal_reference

ALLOWED_STATEMENT_EXTENSIONS = {".csv"}
ALLOWED_DATE_FORMATS = {"auto_dmy", "dmy", "mdy", "ymd"}
REVIEWABLE_MATCH_STATUSES = ("unmatched", "suggested_match", "matched", "ambiguous")


def _validate_csv_upload(filename: str, content: bytes) -> None:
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


def _validate_date_format(date_format: str) -> str:
    if date_format not in ALLOWED_DATE_FORMATS:
        raise ValidationError("Invalid date_format; expected auto_dmy, dmy, mdy, or ymd")
    return date_format


def _resolve_store_receiving_account(
    db: Session, *, store_id: uuid.UUID, receiving_account_id: Optional[uuid.UUID]
) -> Optional[ReceivingAccount]:
    if not receiving_account_id:
        return None
    acc = db.scalar(
        select(ReceivingAccount).where(
            ReceivingAccount.id == receiving_account_id,
            ReceivingAccount.store_id == store_id,
            ReceivingAccount.deleted_at.is_(None),
            ReceivingAccount.is_active.is_(True),
        )
    )
    if not acc:
        raise NotFoundError("Active receiving account not found for this store")
    return acc


def preview_csv_statement(
    *,
    filename: str,
    content: bytes,
    column_mapping: Optional[dict[str, Optional[str]]] = None,
    date_format: str = "auto_dmy",
) -> CSVPreviewOut:
    """Detect delimiter & headers, map columns, validate balances, and preview parsed rows."""
    _validate_csv_upload(filename, content)
    fmt = _validate_date_format(date_format)
    result = CSVStatementParser().parse_with_metadata(
        content, column_mapping=column_mapping, date_format=fmt
    )
    return CSVPreviewOut(
        headers=result.headers,
        detected_mapping=result.detected_mapping,
        delimiter=result.delimiter,
        date_format=fmt,
        ambiguous_date_rows=result.ambiguous_date_rows,
        opening_balance=result.opening_balance,
        closing_balance=result.closing_balance,
        total_credits=result.total_credits,
        total_debits=result.total_debits,
        balance_consistent=result.balance_consistent,
        balance_discrepancy=result.balance_discrepancy,
        total_rows=len(result.rows),
        preview_rows=[
            CSVPreviewRowOut(
                row_number=r.row_number,
                transaction_date=r.transaction_date,
                value_date=r.value_date,
                description=r.description,
                utr_reference=r.utr_reference,
                direction=r.direction,
                amount=r.amount,
                balance=r.balance,
                classification=r.classification,
            )
            for r in result.rows[:25]
        ],
        errors=[
            CSVParseErrorOut(row_number=e.row_number, message=e.message)
            for e in result.errors[:50]
        ],
    )


def import_and_reconcile_csv(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    filename: str,
    content: bytes,
    column_mapping: Optional[dict[str, Optional[str]]] = None,
    receiving_account_id: Optional[uuid.UUID] = None,
    date_format: str = "auto_dmy",
) -> ReconciliationBatch:
    """Validate, parse, and reconcile a bank statement CSV against live store transactions."""
    settings = get_settings()
    _validate_csv_upload(filename, content)
    fmt = _validate_date_format(date_format)
    account = _resolve_store_receiving_account(
        db, store_id=store.id, receiving_account_id=receiving_account_id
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

    parse_result = CSVStatementParser().parse_with_metadata(
        content, column_mapping=column_mapping, date_format=fmt
    )
    rows = parse_result.rows

    batch = ReconciliationBatch(
        store_id=store.id,
        receiving_account_id=account.id if account else None,
        uploaded_by=user_id,
        filename=filename[:255],
        file_hash=file_hash,
        source_format="csv",
        total_rows=len(rows),
        status="previewed",
        column_mapping=parse_result.detected_mapping,
        opening_balance=parse_result.opening_balance,
        closing_balance=parse_result.closing_balance,
        error_count=len(parse_result.errors),
    )
    db.add(batch)
    db.flush()

    matched_count = 0
    unmatched_credits = 0
    outgoing_count = 0
    reversal_count = 0
    duplicate_count = 0
    ambiguous_count = 0
    seen_utrs_in_file: set[str] = set()
    suggested_txn_ids: set[uuid.UUID] = set()
    window_hours = settings.reconciliation_window_hours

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

    prior_confirmed_utrs = set(
        db.scalars(
            select(ReconciliationRecord.utr_reference)
            .join(ReconciliationBatch, ReconciliationRecord.batch_id == ReconciliationBatch.id)
            .where(
                ReconciliationBatch.store_id == store.id,
                ReconciliationBatch.id != batch.id,
                ReconciliationRecord.utr_reference.is_not(None),
                ReconciliationRecord.match_status == "confirmed",
            )
        ).all()
    )

    existing_ledger_refs = set(
        db.scalars(
            select(FinancialLedgerEntry.external_reference).where(
                FinancialLedgerEntry.store_id == store.id,
                FinancialLedgerEntry.deleted_at.is_(None),
                FinancialLedgerEntry.status != "reversed",
                FinancialLedgerEntry.external_reference.is_not(None),
            )
        ).all()
    )

    for row in rows:
        match_status = "unmatched"
        ledger_status = "awaiting_review"
        matched_txn_id: Optional[uuid.UUID] = None
        candidate_ids: list[str] = []
        confidence = Decimal("0.00")
        match_reason = ""

        if row.direction == "debit":
            outgoing_count += 1
            if row.classification == "outgoing":
                match_status = "unmatched"
                match_reason = (
                    "Outgoing bank debit — review to classify as business expense or exclude"
                )
            else:
                match_status = "unmatched"
                match_reason = (
                    f"Debit classified as {row.classification} — review manually before classifying"
                )
        elif row.classification == "reversal":
            reversal_count += 1

        is_in_file_dup = bool(row.utr_reference and row.utr_reference in seen_utrs_in_file)
        is_prior_batch_dup = bool(
            row.utr_reference
            and (
                row.utr_reference in prior_confirmed_utrs
                or (
                    row.utr_reference in utr_to_txn
                    and utr_to_txn[row.utr_reference].reconciliation_status
                    in {"matched", "manual_reviewed"}
                )
            )
        )

        if row.utr_reference and (is_in_file_dup or is_prior_batch_dup):
            match_status = "duplicate"
            ledger_status = "duplicate_skipped"
            duplicate_count += 1
            match_reason = (
                "Duplicate UTR already present earlier in this CSV file"
                if is_in_file_dup
                else "UTR already reconciled in a prior batch or confirmed transaction"
            )
        else:
            if row.utr_reference:
                seen_utrs_in_file.add(row.utr_reference)

            if row.utr_reference and row.utr_reference in utr_to_txn:
                matched_txn = utr_to_txn[row.utr_reference]
                candidate_ids = [str(matched_txn.id)]
                wrong_account = bool(
                    account
                    and matched_txn.receiving_account_id
                    and matched_txn.receiving_account_id != account.id
                )
                if wrong_account:
                    match_status = "suggested_match"
                    matched_txn_id = matched_txn.id
                    confidence = Decimal("45.00")
                    match_reason = (
                        "UTR matched, but transaction is assigned to a different receiving account — manual review required"
                    )
                    if row.direction == "credit":
                        unmatched_credits += 1
                elif matched_txn.amount == row.amount:
                    if row.classification in {"reversal", "refund"}:
                        match_status = "suggested_match"
                        matched_txn_id = matched_txn.id
                        suggested_txn_ids.add(matched_txn.id)
                        confidence = Decimal("85.00")
                        match_reason = (
                            f"Exact UTR + amount match with {row.classification} narration — confirm reversal/refund manually"
                        )
                    elif row.direction == "credit":
                        match_status = "matched"
                        matched_txn_id = matched_txn.id
                        suggested_txn_ids.add(matched_txn.id)
                        confidence = Decimal("100.00")
                        matched_count += 1
                        match_reason = "Exact UTR match + exact credit amount"
                else:
                    match_status = "suggested_match"
                    matched_txn_id = matched_txn.id
                    confidence = Decimal("70.00")
                    match_reason = (
                        f"UTR matched, but amount differs (PayTrack INR {matched_txn.amount:.2f} vs bank INR {row.amount:.2f})"
                    )
                    if row.direction == "credit":
                        unmatched_credits += 1
            elif row.direction == "credit":
                row_dt = row.transaction_date or row.value_date
                candidates: list[Transaction] = []
                for candidate in live_txns:
                    if (
                        account
                        and candidate.receiving_account_id
                        and candidate.receiving_account_id != account.id
                    ):
                        continue
                    if (
                        candidate.id not in suggested_txn_ids
                        and candidate.amount == row.amount
                        and candidate.reconciliation_status == "unreconciled"
                    ):
                        if row_dt and candidate.transaction_timestamp:
                            c_ts = (
                                candidate.transaction_timestamp.replace(tzinfo=timezone.utc)
                                if candidate.transaction_timestamp.tzinfo is None
                                else candidate.transaction_timestamp
                            )
                            r_ts = (
                                row_dt.replace(tzinfo=timezone.utc)
                                if row_dt.tzinfo is None
                                else row_dt
                            )
                            if abs(c_ts - r_ts) <= timedelta(hours=window_hours):
                                candidates.append(candidate)
                        else:
                            candidates.append(candidate)

                if len(candidates) == 1:
                    chosen = candidates[0]
                    match_status = "suggested_match"
                    matched_txn_id = chosen.id
                    candidate_ids = [str(chosen.id)]
                    suggested_txn_ids.add(chosen.id)
                    confidence = Decimal("75.00")
                    match_reason = (
                        f"Credit amount + {window_hours}h window matched 1 pending transaction (no UTR match — manual confirmation required)"
                    )
                    unmatched_credits += 1
                elif len(candidates) > 1:
                    match_status = "ambiguous"
                    matched_txn_id = None
                    candidate_ids = [str(c.id) for c in candidates]
                    confidence = Decimal("40.00")
                    ambiguous_count += 1
                    unmatched_credits += 1
                    match_reason = (
                        f"Ambiguous: amount matched {len(candidates)} pending transactions — select exact transaction manually"
                    )
                else:
                    unmatched_credits += 1
                    if row.classification == "reversal":
                        match_reason = "Reversal/failed credit keywords detected in narration — verify manually"
                    elif row.classification == "other_incoming":
                        match_reason = "Non-sale incoming keywords (NEFT/RTGS/Interest/Self) — review before classifying"
                    else:
                        match_reason = "Unmatched incoming bank credit — confirm as customer sale only if verified"

        if (
            row.utr_reference
            and row.utr_reference in existing_ledger_refs
            and match_status != "duplicate"
        ):
            match_reason = (
                f"{match_reason} | Warning: reference already exists in Financial Ledger"
            ).strip(" |")

        db.add(
            ReconciliationRecord(
                batch_id=batch.id,
                row_number=row.row_number,
                transaction_date=row.transaction_date,
                value_date=row.value_date,
                description=row.description,
                utr_reference=row.utr_reference,
                direction=row.direction,
                amount=row.amount,
                balance=row.balance,
                classification=row.classification,
                match_status=match_status,
                ledger_status=ledger_status,
                matched_transaction_id=matched_txn_id,
                candidate_transaction_ids=candidate_ids,
                confidence_score=confidence,
                match_reason=match_reason,
                raw_row=row.raw_row,
            )
        )

    batch.matched_count = matched_count
    batch.unmatched_credits_count = unmatched_credits
    batch.outgoing_count = outgoing_count
    batch.reversal_count = reversal_count
    batch.duplicate_count = duplicate_count
    batch.ambiguous_count = ambiguous_count
    batch.summary = {
        "total_rows": len(rows),
        "matched": matched_count,
        "unmatched_credits": unmatched_credits,
        "outgoing": outgoing_count,
        "reversals": reversal_count,
        "duplicates": duplicate_count,
        "ambiguous": ambiguous_count,
        "error_count": len(parse_result.errors),
        "delimiter": parse_result.delimiter,
        "date_format": fmt,
        "ambiguous_date_rows": parse_result.ambiguous_date_rows,
        "total_credits": f"{parse_result.total_credits:.2f}",
        "total_debits": f"{parse_result.total_debits:.2f}",
        "balance_consistent": parse_result.balance_consistent,
        "balance_discrepancy": (
            f"{parse_result.balance_discrepancy:.2f}"
            if parse_result.balance_discrepancy is not None
            else None
        ),
        "errors": [
            {"row_number": e.row_number, "message": e.message}
            for e in parse_result.errors[:50]
        ],
    }

    # Log only aggregate summary metrics — never raw bank narrations or PII
    record_audit_event(
        db,
        action="reconciliation.batch_imported",
        resource_type="reconciliation_batch",
        resource_id=str(batch.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "receiving_account_id": str(account.id) if account else None,
            "total_rows": len(rows),
            "matched": matched_count,
            "unmatched_credits": unmatched_credits,
            "ambiguous": ambiguous_count,
            "duplicates": duplicate_count,
            "error_count": len(parse_result.errors),
            "balance_consistent": parse_result.balance_consistent,
        },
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
    """Concurrency-safe manual review and confirmation of an imported statement row."""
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

    if rec.match_status not in REVIEWABLE_MATCH_STATUSES:
        raise ConflictError(
            f"Reconciliation record in status '{rec.match_status}' has already been finalized"
        )

    now = datetime.now(timezone.utc)
    notify_txn: Optional[Transaction] = None
    outbox_evt = None

    claim_res = db.execute(
        update(ReconciliationRecord)
        .where(
            ReconciliationRecord.id == rec.id,
            ReconciliationRecord.match_status.in_(REVIEWABLE_MATCH_STATUSES),
        )
        .values(match_status="reviewing")
    )
    if claim_res.rowcount != 1:
        db.rollback()
        raise ConflictError("Reconciliation record was concurrently modified")

    try:
        if review.action == "ignore":
            rec.match_status = "ignored"
            rec.ledger_status = "excluded"
            rec.exclusion_reason = review.notes or "Ignored during reconciliation review"
        elif review.action == "reject":
            rec.match_status = "rejected"
            rec.matched_transaction_id = None
            rec.match_reason = review.notes or "Proposed match rejected by store owner"
        elif review.action == "mark_other_incoming":
            rec.classification = review.classification or "other_incoming"
            rec.match_status = "confirmed"
            rec.match_reason = "Manually classified as non-sale incoming credit (excluded from grocery revenue)"
        elif review.action == "confirm_match":
            target_id = review.matched_transaction_id or rec.matched_transaction_id
            if not target_id:
                raise ValidationError("matched_transaction_id is required to confirm a match")
            txn = db.scalar(
                select(Transaction).where(
                    Transaction.id == target_id,
                    Transaction.store_id == store.id,
                    Transaction.is_demo.is_(False),
                    Transaction.deleted_at.is_(None),
                )
            )
            if not txn:
                raise NotFoundError("Target live transaction not found")

            is_reversal_or_refund = (
                rec.classification in {"reversal", "refund"}
                or review.classification in {"reversal", "refund"}
            )
            if rec.direction == "debit" and not is_reversal_or_refund:
                raise ValidationError(
                    "Debit statement entries cannot confirm incoming customer sales"
                )
            if (
                batch.receiving_account_id
                and txn.receiving_account_id
                and txn.receiving_account_id != batch.receiving_account_id
                and not is_reversal_or_refund
            ):
                raise ValidationError(
                    "Target transaction belongs to a different receiving account than this statement batch"
                )

            if not is_reversal_or_refund and txn.reconciliation_status == "matched":
                raise ConflictError("Target transaction has already been matched and confirmed")

            prev_txn_status = txn.status
            new_status = (
                "reversed"
                if (rec.classification == "reversal" or review.classification == "reversal")
                else "refunded"
                if (rec.classification == "refund" or review.classification == "refund")
                else ("settled" if txn.status == "settled" else "confirmed")
            )
            new_ptype = (
                "reversal"
                if new_status == "reversed"
                else "refund"
                if new_status == "refunded"
                else txn.payment_type
            )

            txn_stmt = update(Transaction).where(
                Transaction.id == txn.id,
                Transaction.store_id == store.id,
            )
            if not is_reversal_or_refund:
                txn_stmt = txn_stmt.where(Transaction.reconciliation_status != "matched")

            upd_values: dict[str, object] = {
                "status": new_status,
                "payment_type": new_ptype,
                "reconciliation_status": "matched",
                "evidence_source": (
                    txn.evidence_source
                    if txn.evidence_source in {"bank_api", "webhook"}
                    else "bank_statement_csv"
                ),
            }
            if batch.receiving_account_id and not txn.receiving_account_id:
                upd_values["receiving_account_id"] = batch.receiving_account_id
            if rec.utr_reference and not txn.external_utr:
                upd_values["external_utr"] = rec.utr_reference

            txn_res = db.execute(txn_stmt.values(**upd_values))
            if txn_res.rowcount != 1:
                raise ConflictError("Target transaction was concurrently reconciled")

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
            record_audit_event(
                db,
                action="transaction.reconciled",
                resource_type="transaction",
                resource_id=str(txn.id),
                store_id=store.id,
                user_id=user_id,
                details={
                    "batch_id": str(batch.id),
                    "record_id": str(rec.id),
                    "new_status": new_status,
                    "utr": rec.utr_reference,
                },
                commit=False,
            )
            rec.matched_transaction_id = txn.id
            rec.match_status = "confirmed"
            rec.ledger_status = "upi_matched"
            if review.classification:
                rec.classification = review.classification
            db.flush()
            db.refresh(txn)
            notify_txn = txn
            if (
                not is_reversal_or_refund
                and prev_txn_status not in {"confirmed", "settled"}
                and txn.status in {"confirmed", "settled"}
            ):
                from app.services.notification_service import (
                    record_payment_confirmed_outbox_event,
                )

                outbox_evt = record_payment_confirmed_outbox_event(
                    db, store=store, transaction=txn, confirmed_at=now
                )

        elif review.action == "confirm_new":
            classification = review.classification or (
                "customer_payment" if rec.direction == "credit" else "refund"
            )
            if rec.direction == "debit" and classification == "customer_payment":
                raise ValidationError(
                    "Debit entries cannot be confirmed as customer sales; classify as refund, reversal, or ignore"
                )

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

            status_val = (
                "reversed"
                if classification == "reversal"
                else "refunded"
                if classification == "refund"
                else "confirmed"
            )
            new_txn = Transaction(
                store_id=store.id,
                receiving_account_id=batch.receiving_account_id,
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
            record_audit_event(
                db,
                action="transaction.created",
                resource_type="transaction",
                resource_id=str(new_txn.id),
                store_id=store.id,
                user_id=user_id,
                details={
                    "internal_reference": new_txn.internal_reference,
                    "source": "bank_statement_csv",
                    "batch_id": str(batch.id),
                    "status": new_txn.status,
                    "amount": str(new_txn.amount),
                },
                commit=False,
            )
            rec.matched_transaction_id = new_txn.id
            rec.classification = classification
            rec.match_status = "confirmed"
            rec.ledger_status = "upi_matched"
            notify_txn = new_txn
            if new_txn.status in {"confirmed", "settled"}:
                from app.services.notification_service import (
                    record_payment_confirmed_outbox_event,
                )

                outbox_evt = record_payment_confirmed_outbox_event(
                    db, store=store, transaction=new_txn, confirmed_at=now
                )

        rec.review_note = review.notes
        rec.reviewed_by = user_id
        rec.reviewed_at = now
        record_audit_event(
            db,
            action="reconciliation.record_reviewed",
            resource_type="reconciliation_record",
            resource_id=str(rec.id),
            store_id=store.id,
            user_id=user_id,
            details={
                "action": review.action,
                "match_status": rec.match_status,
                "classification": rec.classification,
                "matched_transaction_id": str(rec.matched_transaction_id)
                if rec.matched_transaction_id
                else None,
            },
            commit=False,
        )

        remaining = db.scalar(
            select(ReconciliationRecord.id).where(
                ReconciliationRecord.batch_id == batch.id,
                ReconciliationRecord.id != rec.id,
                ReconciliationRecord.match_status.in_(REVIEWABLE_MATCH_STATUSES),
            ).limit(1)
        )
        if remaining is None:
            batch.status = "completed"
            batch.completed_at = now

        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Duplicate UTR or reconciliation conflict occurred") from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(rec)
    if outbox_evt is not None and notify_txn is not None:
        from app.services.notification_service import dispatch_transaction_notifications

        dispatch_transaction_notifications(
            db, store=store, transaction=notify_txn, outbox_event=outbox_evt
        )
    elif notify_txn and notify_txn.status in {"failed", "reversed", "refunded"}:
        from app.services.notification_service import dispatch_transaction_notifications

        dispatch_transaction_notifications(db, store=store, transaction=notify_txn)

    return rec


def classify_reconciliation_record_to_ledger(
    db: Session,
    *,
    store: Store,
    batch_id: uuid.UUID,
    record_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: ReconciliationLedgerClassifyRequest,
) -> ReconciliationRecord:
    """Atomically classify an imported statement row into FinancialLedgerEntry or exclude it."""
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

    if rec.ledger_entry_id is not None or rec.ledger_status == "classified":
        raise ConflictError("This reconciliation record is already linked to a Financial Ledger entry")

    existing_linked = db.scalar(
        select(FinancialLedgerEntry.id).where(
            FinancialLedgerEntry.linked_reconciliation_record_id == rec.id
        )
    )
    if existing_linked is not None:
        raise ConflictError("A Financial Ledger entry already exists for this reconciliation record")

    now = datetime.now(timezone.utc)

    try:
        if payload.decision in {"approve_expense", "approve_income"}:
            if rec.match_status == "duplicate" or rec.ledger_status == "duplicate_skipped":
                raise ConflictError("Duplicate statement rows cannot be approved into the ledger")
            if not payload.category or len(payload.category.strip()) < 2:
                raise ValidationError("Category is required when classifying into the ledger")

            normalized_cat = payload.category.strip().lower().replace(" ", "_")

            if payload.decision == "approve_expense":
                if rec.direction != "debit":
                    raise ValidationError("Only outgoing debit rows can be classified as expenses")
                entry_type = "expense"
            else:
                if rec.direction != "credit":
                    raise ValidationError("Only incoming credit rows can be classified as income")
                if rec.matched_transaction_id is not None or rec.ledger_status == "upi_matched":
                    raise ConflictError(
                        "This credit is already matched to a UPI Transaction and cannot be duplicated in the ledger"
                    )
                entry_type = "income"

            if rec.utr_reference:
                dup_ref = db.scalar(
                    select(FinancialLedgerEntry.id).where(
                        FinancialLedgerEntry.store_id == store.id,
                        FinancialLedgerEntry.external_reference == rec.utr_reference,
                        FinancialLedgerEntry.entry_type == entry_type,
                        FinancialLedgerEntry.deleted_at.is_(None),
                        FinancialLedgerEntry.status != "reversed",
                    )
                )
                if dup_ref is not None:
                    raise ConflictError(
                        f"A Financial Ledger {entry_type} entry with reference '{rec.utr_reference}' already exists"
                    )

            entry_dt = (rec.transaction_date or rec.value_date or now).date()
            desc = (
                payload.description.strip()
                if payload.description and payload.description.strip()
                else (rec.description or f"Imported from {batch.filename}")
            )
            entry = FinancialLedgerEntry(
                store_id=store.id,
                created_by=user_id,
                entry_type=entry_type,
                payment_method="digital",
                category=normalized_cat,
                amount=Decimal(rec.amount).quantize(Decimal("0.01")),
                currency="INR",
                entry_date=entry_dt,
                description=desc,
                counterparty_name=(
                    payload.counterparty_name.strip()
                    if payload.counterparty_name and payload.counterparty_name.strip()
                    else None
                ),
                external_reference=rec.utr_reference,
                source_type="imported_statement",
                status="recorded",
                linked_reconciliation_record_id=rec.id,
            )
            db.add(entry)
            db.flush()

            rec.ledger_entry_id = entry.id
            rec.ledger_status = "classified"
            rec.classification = normalized_cat
            if rec.match_status in REVIEWABLE_MATCH_STATUSES:
                rec.match_status = "confirmed"
            rec.review_note = desc
            rec.reviewed_by = user_id
            rec.reviewed_at = now

            record_audit_event(
                db,
                action="reconciliation.ledger_classified",
                resource_type="reconciliation_record",
                resource_id=str(rec.id),
                store_id=store.id,
                user_id=user_id,
                details={
                    "batch_id": str(batch.id),
                    "ledger_entry_id": str(entry.id),
                    "entry_type": entry_type,
                    "category": normalized_cat,
                    "amount": f"{entry.amount:.2f}",
                },
                commit=False,
            )

        elif payload.decision == "exclude":
            reason = (payload.reason or "").strip()
            if len(reason) < 3:
                raise ValidationError("Exclusion reason must be at least 3 characters")
            if rec.ledger_status == "upi_matched":
                raise ConflictError("UPI-matched transactions cannot be excluded here")

            rec.ledger_status = "excluded"
            rec.exclusion_reason = reason
            rec.review_note = reason
            if rec.match_status in REVIEWABLE_MATCH_STATUSES:
                rec.match_status = "ignored"
            rec.reviewed_by = user_id
            rec.reviewed_at = now

            record_audit_event(
                db,
                action="reconciliation.record_excluded",
                resource_type="reconciliation_record",
                resource_id=str(rec.id),
                store_id=store.id,
                user_id=user_id,
                details={"batch_id": str(batch.id), "reason": reason},
                commit=False,
            )

        elif payload.decision == "resolve_duplicate":
            if rec.match_status != "duplicate" and rec.ledger_status != "duplicate_skipped":
                raise ValidationError("Only duplicate rows can be resolved with resolve_duplicate")
            reason = (payload.reason or "Duplicate confirmed and skipped").strip()
            rec.ledger_status = "excluded"
            rec.exclusion_reason = reason
            rec.review_note = reason
            rec.reviewed_by = user_id
            rec.reviewed_at = now

            record_audit_event(
                db,
                action="reconciliation.duplicate_resolved",
                resource_type="reconciliation_record",
                resource_id=str(rec.id),
                store_id=store.id,
                user_id=user_id,
                details={"batch_id": str(batch.id), "reason": reason},
                commit=False,
            )

        remaining = db.scalar(
            select(ReconciliationRecord.id).where(
                ReconciliationRecord.batch_id == batch.id,
                ReconciliationRecord.id != rec.id,
                ReconciliationRecord.match_status.in_(REVIEWABLE_MATCH_STATUSES),
            ).limit(1)
        )
        if remaining is None:
            batch.status = "completed"
            batch.completed_at = now

        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Duplicate ledger link or reconciliation conflict occurred") from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(rec)
    return rec
