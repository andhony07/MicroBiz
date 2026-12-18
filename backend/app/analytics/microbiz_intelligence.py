"""Deterministic MicroBiz financial intelligence engine (Decimal + Asia/Kolkata)."""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.engine import resolve_date_range
from app.models.ledger import FinancialLedgerEntry
from app.models.operations import DailyCashClosing, SupplierBill
from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.transaction import Transaction
from app.schemas.analytics import (
    MicroBizCashClosingSummary,
    MicroBizDashboardOut,
    MicroBizExpenseCategoryPoint,
    MicroBizInsight,
    MicroBizPaymentMethodSummary,
    MicroBizReconciliationSummary,
    MicroBizSummaryKPIs,
    MicroBizSupplierDuesSummary,
    MicroBizTrendPoint,
)

IST = ZoneInfo("Asia/Kolkata")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")
CONFIRMED_UPI_STATUSES = frozenset({"confirmed", "settled"})


def _to_ist_date(dt: datetime) -> date:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).date()


def _pct_change(current: Decimal, previous: Decimal) -> Optional[Decimal]:
    """Return percentage change when previous > 0; return None when comparison baseline is 0."""
    if previous <= ZERO:
        return None
    return (((current - previous) / previous) * HUNDRED).quantize(Decimal("0.01"))


def _format_inr(val: Decimal) -> str:
    return f"₹{val:,.2f}"


def compute_microbiz_dashboard(
    db: Session,
    *,
    store_id: uuid.UUID,
    preset: str = "30d",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    now_ist: Optional[datetime] = None,
) -> MicroBizDashboardOut:
    """Compute unified MicroBiz financial intelligence from FinancialLedgerEntry + confirmed UPI Transactions."""
    ref_now = now_ist or datetime.now(IST)
    range_start, range_end = resolve_date_range(preset, date_from, date_to, ref_now)
    period_days = (range_end - range_start).days + 1
    prev_end = range_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=period_days - 1)

    # 1. Load recorded, non-deleted ledger entries (excludes pending_review and reversed)
    # Exclude entries linked to a Transaction to prevent double-counting.
    ledger_entries = list(
        db.scalars(
            select(FinancialLedgerEntry).where(
                FinancialLedgerEntry.store_id == store_id,
                FinancialLedgerEntry.deleted_at.is_(None),
                FinancialLedgerEntry.status == "recorded",
                FinancialLedgerEntry.linked_transaction_id.is_(None),
            )
        ).all()
    )

    # 2. Load live confirmed/settled UPI customer payments
    upi_txns = list(
        db.scalars(
            select(Transaction).where(
                Transaction.store_id == store_id,
                Transaction.deleted_at.is_(None),
                Transaction.is_demo.is_(False),
                Transaction.payment_type == "customer_payment",
                Transaction.status.in_(CONFIRMED_UPI_STATUSES),
            )
        ).all()
    )

    # Accumulators
    cur_income = ZERO
    cur_expenses = ZERO
    prev_income = ZERO
    prev_expenses = ZERO

    cash_income = ZERO
    digital_income = ZERO
    cash_expenses = ZERO
    digital_expenses = ZERO

    exp_cat_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    exp_cat_counts: dict[str, int] = defaultdict(int)

    daily_inc: dict[date, Decimal] = defaultdict(lambda: ZERO)
    daily_exp: dict[date, Decimal] = defaultdict(lambda: ZERO)
    daily_inc_cnt: dict[date, int] = defaultdict(int)
    daily_exp_cnt: dict[date, int] = defaultdict(int)

    weekly_inc: dict[str, Decimal] = defaultdict(lambda: ZERO)
    weekly_exp: dict[str, Decimal] = defaultdict(lambda: ZERO)
    weekly_inc_cnt: dict[str, int] = defaultdict(int)
    weekly_exp_cnt: dict[str, int] = defaultdict(int)

    monthly_inc: dict[str, Decimal] = defaultdict(lambda: ZERO)
    monthly_exp: dict[str, Decimal] = defaultdict(lambda: ZERO)
    monthly_inc_cnt: dict[str, int] = defaultdict(int)
    monthly_exp_cnt: dict[str, int] = defaultdict(int)

    def _accumulate(
        *,
        d: date,
        amt: Decimal,
        is_income: bool,
        method: str,
        category: Optional[str] = None,
    ) -> None:
        nonlocal cur_income, cur_expenses, prev_income, prev_expenses
        nonlocal cash_income, digital_income, cash_expenses, digital_expenses

        if prev_start <= d <= prev_end:
            if is_income:
                prev_income += amt
            else:
                prev_expenses += amt

        if range_start <= d <= range_end:
            iso_year, iso_week, _ = d.isocalendar()
            wk_key = f"{iso_year}-W{iso_week:02d}"
            mo_key = d.strftime("%Y-%m")

            if is_income:
                cur_income += amt
                if method == "cash":
                    cash_income += amt
                else:
                    digital_income += amt
                daily_inc[d] += amt
                daily_inc_cnt[d] += 1
                weekly_inc[wk_key] += amt
                weekly_inc_cnt[wk_key] += 1
                monthly_inc[mo_key] += amt
                monthly_inc_cnt[mo_key] += 1
            else:
                cur_expenses += amt
                if method == "cash":
                    cash_expenses += amt
                else:
                    digital_expenses += amt
                if category:
                    exp_cat_totals[category] += amt
                    exp_cat_counts[category] += 1
                daily_exp[d] += amt
                daily_exp_cnt[d] += 1
                weekly_exp[wk_key] += amt
                weekly_exp_cnt[wk_key] += 1
                monthly_exp[mo_key] += amt
                monthly_exp_cnt[mo_key] += 1

    for entry in ledger_entries:
        amt = Decimal(entry.amount).quantize(Decimal("0.01"))
        _accumulate(
            d=entry.entry_date,
            amt=amt,
            is_income=(entry.entry_type == "income"),
            method=entry.payment_method,
            category=entry.category,
        )

    for txn in upi_txns:
        amt = Decimal(txn.amount).quantize(Decimal("0.01"))
        _accumulate(
            d=_to_ist_date(txn.transaction_timestamp),
            amt=amt,
            is_income=True,
            method="digital",
            category="upi_sales",
        )

    # 3. Reconciliation status summary across store batches
    recon_records = list(
        db.scalars(
            select(ReconciliationRecord)
            .join(ReconciliationBatch, ReconciliationRecord.batch_id == ReconciliationBatch.id)
            .where(ReconciliationBatch.store_id == store_id)
        ).all()
    )

    matched_cnt = 0
    unmatched_cnt = 0
    awaiting_review_cnt = 0
    excluded_cnt = 0
    classified_cnt = 0
    duplicate_cnt = 0

    for rec in recon_records:
        l_status = getattr(rec, "ledger_status", "awaiting_review") or "awaiting_review"
        if rec.match_status in {"matched", "confirmed"} or l_status == "upi_matched":
            matched_cnt += 1
        elif rec.match_status in {"unmatched", "ambiguous", "suggested_match"}:
            unmatched_cnt += 1

        if l_status == "awaiting_review":
            awaiting_review_cnt += 1
        elif l_status == "classified":
            classified_cnt += 1
        elif l_status == "excluded" or rec.match_status == "ignored":
            excluded_cnt += 1
        elif l_status == "duplicate_skipped" or rec.match_status == "duplicate":
            duplicate_cnt += 1

    # 4. Build continuous daily series + weekly + monthly series
    daily_series: list[MicroBizTrendPoint] = []
    cursor = range_start
    while cursor <= range_end:
        inc = daily_inc[cursor]
        exp = daily_exp[cursor]
        daily_series.append(
            MicroBizTrendPoint(
                label=cursor.strftime("%d %b"),
                income=inc,
                expenses=exp,
                net_cash_movement=(inc - exp).quantize(Decimal("0.01")),
                income_count=daily_inc_cnt[cursor],
                expense_count=daily_exp_cnt[cursor],
            )
        )
        cursor += timedelta(days=1)

    all_weeks = sorted(set(weekly_inc.keys()) | set(weekly_exp.keys()))
    weekly_series = [
        MicroBizTrendPoint(
            label=wk,
            income=weekly_inc[wk],
            expenses=weekly_exp[wk],
            net_cash_movement=(weekly_inc[wk] - weekly_exp[wk]).quantize(Decimal("0.01")),
            income_count=weekly_inc_cnt[wk],
            expense_count=weekly_exp_cnt[wk],
        )
        for wk in all_weeks
    ]

    all_months = sorted(set(monthly_inc.keys()) | set(monthly_exp.keys()))
    monthly_series = [
        MicroBizTrendPoint(
            label=mo,
            income=monthly_inc[mo],
            expenses=monthly_exp[mo],
            net_cash_movement=(monthly_inc[mo] - monthly_exp[mo]).quantize(Decimal("0.01")),
            income_count=monthly_inc_cnt[mo],
            expense_count=monthly_exp_cnt[mo],
        )
        for mo in all_months
    ]

    expense_by_category = [
        MicroBizExpenseCategoryPoint(
            category=cat,
            amount=exp_cat_totals[cat],
            count=exp_cat_counts[cat],
            share_pct=(
                ((exp_cat_totals[cat] / cur_expenses) * HUNDRED).quantize(Decimal("0.01"))
                if cur_expenses > ZERO
                else ZERO
            ),
        )
        for cat in sorted(exp_cat_totals.keys(), key=lambda c: (-exp_cat_totals[c], c))
    ]

    income_change = _pct_change(cur_income, prev_income)
    expense_change = _pct_change(cur_expenses, prev_expenses)
    net_cash = (cur_income - cur_expenses).quantize(Decimal("0.01"))
    prev_net_cash = (prev_income - prev_expenses).quantize(Decimal("0.01"))

    # 5. Deterministic data-backed insights (never fabricated when data is absent)
    insights: list[MicroBizInsight] = []

    if expense_change is not None and cur_expenses > ZERO:
        if expense_change >= Decimal("10.00"):
            insights.append(
                MicroBizInsight(
                    id="expense_increase",
                    severity="warning",
                    title="Recorded expenses increased",
                    message=(
                        f"Expenses rose by {expense_change}% compared to the previous {period_days}-day period "
                        f"({_format_inr(cur_expenses)} vs {_format_inr(prev_expenses)})."
                    ),
                    metric_label="vs Previous Period",
                    metric_value=f"+{expense_change}%",
                )
            )
        elif expense_change <= Decimal("-10.00"):
            insights.append(
                MicroBizInsight(
                    id="expense_decrease",
                    severity="positive",
                    title="Recorded expenses decreased",
                    message=(
                        f"Expenses fell by {abs(expense_change)}% compared to the previous {period_days}-day period "
                        f"({_format_inr(cur_expenses)} vs {_format_inr(prev_expenses)})."
                    ),
                    metric_label="vs Previous Period",
                    metric_value=f"{expense_change}%",
                )
            )

    if income_change is not None and cur_income > ZERO:
        if income_change >= Decimal("10.00"):
            insights.append(
                MicroBizInsight(
                    id="income_increase",
                    severity="positive",
                    title="Recorded income grew",
                    message=(
                        f"Total recorded income grew by {income_change}% compared to the previous {period_days}-day period "
                        f"({_format_inr(cur_income)} vs {_format_inr(prev_income)})."
                    ),
                    metric_label="vs Previous Period",
                    metric_value=f"+{income_change}%",
                )
            )
        elif income_change <= Decimal("-10.00"):
            insights.append(
                MicroBizInsight(
                    id="income_decrease",
                    severity="warning",
                    title="Recorded income declined",
                    message=(
                        f"Total recorded income declined by {abs(income_change)}% compared to the previous {period_days}-day period "
                        f"({_format_inr(cur_income)} vs {_format_inr(prev_income)})."
                    ),
                    metric_label="vs Previous Period",
                    metric_value=f"{income_change}%",
                )
            )

    if expense_by_category:
        top_cat = expense_by_category[0]
        if top_cat.share_pct >= Decimal("35.00"):
            cat_label = top_cat.category.replace("_", " ").title()
            insights.append(
                MicroBizInsight(
                    id="top_expense_category",
                    severity="info",
                    title=f"{cat_label} is your largest expense",
                    message=(
                        f"{cat_label} accounts for {top_cat.share_pct}% of recorded expenses "
                        f"({_format_inr(top_cat.amount)} across {top_cat.count} entries)."
                    ),
                    metric_label="Expense Share",
                    metric_value=f"{top_cat.share_pct}%",
                )
            )

    if awaiting_review_cnt > 0 or unmatched_cnt > 0:
        insights.append(
            MicroBizInsight(
                id="recon_attention",
                severity="warning",
                title="Imported transactions need review",
                message=(
                    f"{awaiting_review_cnt} imported statement row(s) are awaiting review "
                    f"({unmatched_cnt} unmatched). Review them in Reconciliation to keep your ledger complete."
                ),
                metric_label="Awaiting Review",
                metric_value=str(awaiting_review_cnt),
            )
        )

    if cur_income > ZERO and (cash_income > ZERO or digital_income > ZERO):
        digital_share = ((digital_income / cur_income) * HUNDRED).quantize(Decimal("0.01"))
        cash_share = (HUNDRED - digital_share).quantize(Decimal("0.01"))
        insights.append(
            MicroBizInsight(
                id="payment_mix",
                severity="info",
                title="Cash vs Digital income mix",
                message=(
                    f"Digital channels contributed {digital_share}% ({_format_inr(digital_income)}) and "
                    f"cash contributed {cash_share}% ({_format_inr(cash_income)}) of recorded income."
                ),
                metric_label="Digital Share",
                metric_value=f"{digital_share}%",
            )
        )

    return MicroBizDashboardOut(
        range_start=range_start,
        range_end=range_end,
        kpis=MicroBizSummaryKPIs(
            total_recorded_income=cur_income,
            total_recorded_expenses=cur_expenses,
            net_cash_movement=net_cash,
            cash_income=cash_income,
            digital_income=digital_income,
            cash_expenses=cash_expenses,
            digital_expenses=digital_expenses,
            previous_income=prev_income,
            previous_expenses=prev_expenses,
            previous_net_cash_movement=prev_net_cash,
            income_change_pct=income_change,
            expense_change_pct=expense_change,
            awaiting_review_count=awaiting_review_cnt,
        ),
        daily_series=daily_series,
        weekly_series=weekly_series,
        monthly_series=monthly_series,
        expense_by_category=expense_by_category,
        payment_method_breakdown=MicroBizPaymentMethodSummary(
            cash_income=cash_income,
            digital_income=digital_income,
            cash_expenses=cash_expenses,
            digital_expenses=digital_expenses,
        ),
        reconciliation=MicroBizReconciliationSummary(
            matched=matched_cnt,
            unmatched=unmatched_cnt,
            awaiting_review=awaiting_review_cnt,
            excluded=excluded_cnt,
            classified_into_ledger=classified_cnt,
            duplicate_skipped=duplicate_cnt,
        ),
        insights=insights,
        cash_closing=_build_cash_closing_summary(db, store_id=store_id),
        supplier_dues=_build_supplier_dues_summary(db, store_id=store_id),
    )


def _build_cash_closing_summary(
    db: Session, *, store_id: uuid.UUID
) -> Optional[MicroBizCashClosingSummary]:
    latest = db.scalar(
        select(DailyCashClosing)
        .where(DailyCashClosing.store_id == store_id)
        .order_by(DailyCashClosing.business_date.desc())
        .limit(1)
    )
    if not latest:
        return None
    return MicroBizCashClosingSummary(
        latest_business_date=latest.business_date,
        opening_cash=Decimal(latest.opening_cash).quantize(Decimal("0.01")),
        expected_closing_cash=Decimal(latest.expected_closing_cash).quantize(Decimal("0.01")),
        actual_counted_cash=Decimal(latest.actual_counted_cash).quantize(Decimal("0.01")),
        cash_variance=Decimal(latest.cash_variance).quantize(Decimal("0.01")),
        status=latest.status,
    )


def _build_supplier_dues_summary(
    db: Session, *, store_id: uuid.UUID
) -> MicroBizSupplierDuesSummary:
    open_bills = list(
        db.scalars(
            select(SupplierBill).where(
                SupplierBill.store_id == store_id,
                SupplierBill.deleted_at.is_(None),
                SupplierBill.status.in_(["unpaid", "partially_paid"]),
            )
        ).all()
    )
    total_dues = ZERO
    supplier_ids: set[uuid.UUID] = set()
    for b in open_bills:
        outstanding = (Decimal(b.total_amount) - Decimal(b.paid_amount)).quantize(Decimal("0.01"))
        if outstanding > ZERO:
            total_dues += outstanding
            supplier_ids.add(b.supplier_id)
    return MicroBizSupplierDuesSummary(
        total_outstanding_dues=total_dues.quantize(Decimal("0.01")),
        unpaid_bills_count=len(open_bills),
        suppliers_with_dues_count=len(supplier_ids),
    )
