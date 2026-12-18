"""Independent financial analytics engine with Asia/Kolkata timezone and Decimal precision."""

import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.reconciliation import ReconciliationBatch, ReconciliationRecord
from app.models.transaction import Transaction
from app.schemas.analytics import (
    AnalyticsKPIs,
    AnalyticsOverviewOut,
    HourlyPoint,
    PaymentMethodBreakdownPoint,
    StatusDistributionPoint,
    TimeSeriesPoint,
)

IST = ZoneInfo("Asia/Kolkata")
CONFIRMED_STATUSES = frozenset({"confirmed", "settled"})
PENDING_STATUSES = frozenset({"pending", "detected"})
ZERO = Decimal("0.00")


def _to_ist(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def _ist_day_bounds(d: date) -> tuple[datetime, datetime]:
    start_ist = datetime.combine(d, time.min, tzinfo=IST)
    end_ist = datetime.combine(d, time.max, tzinfo=IST)
    return start_ist.astimezone(timezone.utc), end_ist.astimezone(timezone.utc)


def resolve_date_range(
    preset: str = "30d",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    now_ist: Optional[datetime] = None,
) -> tuple[date, date]:
    """Resolve preset or custom date range in Asia/Kolkata calendar dates."""
    today = (now_ist or datetime.now(IST)).date()
    if preset == "today":
        return today, today
    if preset == "yesterday":
        y = today - timedelta(days=1)
        return y, y
    if preset == "7d":
        return today - timedelta(days=6), today
    if preset == "90d":
        return today - timedelta(days=89), today
    if preset == "custom" and date_from and date_to:
        return min(date_from, date_to), max(date_from, date_to)
    return today - timedelta(days=29), today


def compute_analytics_overview(
    db: Session,
    *,
    store_id: uuid.UUID,
    preset: str = "30d",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    include_demo: bool = False,
    now_ist: Optional[datetime] = None,
) -> AnalyticsOverviewOut:
    """Compute all KPIs and chart series from persisted transactions using Decimal arithmetic."""
    ref_now = now_ist or datetime.now(IST)
    today = ref_now.date()
    yesterday = today - timedelta(days=1)
    week_start = today - timedelta(days=today.weekday())  # Monday in IST
    month_start = today.replace(day=1)

    range_start, range_end = resolve_date_range(preset, date_from, date_to, ref_now)
    period_days = (range_end - range_start).days + 1
    prev_end = range_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=period_days - 1)

    stmt = select(Transaction).where(
        Transaction.store_id == store_id,
        Transaction.deleted_at.is_(None),
    )
    if not include_demo:
        stmt = stmt.where(Transaction.is_demo.is_(False))

    all_txns = list(db.scalars(stmt).all())

    # Global KPI accumulators (IST calendar boundaries)
    today_rev = ZERO
    yesterday_rev = ZERO
    week_rev = ZERO
    month_rev = ZERO

    # Range-scoped accumulators
    confirmed_amounts: list[Decimal] = []
    pending_amt = ZERO
    reversed_amt = ZERO
    refunded_amt = ZERO
    reversed_cnt = 0
    refunded_cnt = 0
    reconcilable_cnt = 0
    reconciled_cnt = 0

    daily_totals: dict[date, Decimal] = defaultdict(lambda: ZERO)
    daily_counts: dict[date, int] = defaultdict(int)
    weekly_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    weekly_counts: dict[str, int] = defaultdict(int)
    monthly_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    monthly_counts: dict[str, int] = defaultdict(int)
    hourly_totals: dict[int, Decimal] = defaultdict(lambda: ZERO)
    hourly_counts: dict[int, int] = defaultdict(int)
    dow_totals: dict[int, Decimal] = defaultdict(lambda: ZERO)
    dow_counts: dict[int, int] = defaultdict(int)
    status_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    status_counts: dict[str, int] = defaultdict(int)
    method_totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    method_counts: dict[str, int] = defaultdict(int)

    current_period_rev = ZERO
    previous_period_rev = ZERO

    for txn in all_txns:
        ts_ist = _to_ist(txn.transaction_timestamp)
        d = ts_ist.date()
        amt = Decimal(txn.amount).quantize(Decimal("0.01"))
        is_confirmed_sale = (
            txn.status in CONFIRMED_STATUSES and txn.payment_type == "customer_payment"
        )

        # Today / Yesterday / Week / Month confirmed revenue
        if is_confirmed_sale:
            if d == today:
                today_rev += amt
            elif d == yesterday:
                yesterday_rev += amt
            if week_start <= d <= today:
                week_rev += amt
            if month_start <= d <= today:
                month_rev += amt

        # Previous comparison period
        if is_confirmed_sale and prev_start <= d <= prev_end:
            previous_period_rev += amt

        # Active selected range
        if range_start <= d <= range_end:
            status_totals[txn.status] += amt
            status_counts[txn.status] += 1

            if txn.status in PENDING_STATUSES:
                pending_amt += amt
            elif txn.status == "reversed":
                reversed_amt += amt
                reversed_cnt += 1
            elif txn.status == "refunded":
                refunded_amt += amt
                refunded_cnt += 1

            if txn.payment_type == "customer_payment" and txn.status in CONFIRMED_STATUSES | PENDING_STATUSES:
                reconcilable_cnt += 1
                if txn.reconciliation_status in {"matched", "manual_reviewed"}:
                    reconciled_cnt += 1

            if is_confirmed_sale:
                current_period_rev += amt
                confirmed_amounts.append(amt)
                method_totals[txn.evidence_source] += amt
                method_counts[txn.evidence_source] += 1
                daily_totals[d] += amt
                daily_counts[d] += 1

                iso_year, iso_week, _ = d.isocalendar()
                wk_key = f"{iso_year}-W{iso_week:02d}"
                weekly_totals[wk_key] += amt
                weekly_counts[wk_key] += 1

                mo_key = d.strftime("%Y-%m")
                monthly_totals[mo_key] += amt
                monthly_counts[mo_key] += 1

                hourly_totals[ts_ist.hour] += amt
                hourly_counts[ts_ist.hour] += 1

                dow_totals[d.weekday()] += amt
                dow_counts[d.weekday()] += 1

    total_confirmed_count = len(confirmed_amounts)
    avg_val = (
        (sum(confirmed_amounts, ZERO) / Decimal(total_confirmed_count)).quantize(Decimal("0.01"))
        if total_confirmed_count > 0
        else ZERO
    )
    highest_val = max(confirmed_amounts) if confirmed_amounts else ZERO
    lowest_val = min(confirmed_amounts) if confirmed_amounts else ZERO

    # Build continuous daily series across selected range
    daily_series: list[TimeSeriesPoint] = []
    cursor = range_start
    while cursor <= range_end:
        rev = daily_totals[cursor]
        cnt = daily_counts[cursor]
        d_avg = (rev / Decimal(cnt)).quantize(Decimal("0.01")) if cnt > 0 else ZERO
        daily_series.append(
            TimeSeriesPoint(
                label=cursor.strftime("%d %b"),
                revenue=rev,
                transaction_count=cnt,
                average_value=d_avg,
            )
        )
        cursor += timedelta(days=1)

    weekly_series = [
        TimeSeriesPoint(
            label=wk,
            revenue=weekly_totals[wk],
            transaction_count=weekly_counts[wk],
            average_value=(
                (weekly_totals[wk] / Decimal(weekly_counts[wk])).quantize(Decimal("0.01"))
                if weekly_counts[wk] > 0
                else ZERO
            ),
        )
        for wk in sorted(weekly_totals.keys())
    ]

    monthly_series = [
        TimeSeriesPoint(
            label=mo,
            revenue=monthly_totals[mo],
            transaction_count=monthly_counts[mo],
            average_value=(
                (monthly_totals[mo] / Decimal(monthly_counts[mo])).quantize(Decimal("0.01"))
                if monthly_counts[mo] > 0
                else ZERO
            ),
        )
        for mo in sorted(monthly_totals.keys())
    ]

    hourly_distribution = [
        HourlyPoint(
            hour=h,
            label=f"{h:02d}:00",
            revenue=hourly_totals[h],
            count=hourly_counts[h],
        )
        for h in range(24)
    ]

    status_distribution = [
        StatusDistributionPoint(status=st, count=status_counts[st], amount=status_totals[st])
        for st in ["pending", "detected", "confirmed", "settled", "failed", "reversed", "refunded"]
        if status_counts[st] > 0
    ]

    method_breakdown = [
        PaymentMethodBreakdownPoint(
            method=m,
            count=method_counts[m],
            amount=method_totals[m],
        )
        for m in sorted(method_totals.keys())
        if method_counts[m] > 0
    ]

    # Unmatched / unreviewed statement credits across live imported batches
    unmatched_records = list(
        db.scalars(
            select(ReconciliationRecord)
            .join(ReconciliationBatch, ReconciliationRecord.batch_id == ReconciliationBatch.id)
            .where(
                ReconciliationBatch.store_id == store_id,
                ReconciliationRecord.direction == "credit",
                ReconciliationRecord.match_status.in_(["unmatched", "suggested_match", "ambiguous"]),
            )
        ).all()
    )
    unmatched_credits_count = len(unmatched_records)
    unmatched_credits_amount = sum(
        (Decimal(r.amount).quantize(Decimal("0.01")) for r in unmatched_records), ZERO
    )
    reconciliation_rate_pct = (
        (Decimal(reconciled_cnt) / Decimal(reconcilable_cnt) * Decimal("100")).quantize(
            Decimal("0.01")
        )
        if reconcilable_cnt > 0
        else ZERO
    )

    dow_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    day_of_week_activity = [
        TimeSeriesPoint(
            label=dow_names[idx],
            revenue=dow_totals[idx],
            transaction_count=dow_counts[idx],
            average_value=(
                (dow_totals[idx] / Decimal(dow_counts[idx])).quantize(Decimal("0.01"))
                if dow_counts[idx] > 0
                else ZERO
            ),
        )
        for idx in range(7)
    ]

    if previous_period_rev > ZERO:
        growth_pct = (
            ((current_period_rev - previous_period_rev) / previous_period_rev) * Decimal("100")
        ).quantize(Decimal("0.01"))
    elif current_period_rev > ZERO:
        growth_pct = Decimal("100.00")
    else:
        growth_pct = ZERO

    kpis = AnalyticsKPIs(
        today_confirmed_revenue=today_rev,
        yesterday_confirmed_revenue=yesterday_rev,
        this_week_revenue=week_rev,
        this_month_revenue=month_rev,
        total_confirmed_transactions=total_confirmed_count,
        average_transaction_value=avg_val,
        highest_transaction=highest_val,
        lowest_transaction=lowest_val,
        pending_verification_amount=pending_amt,
        reversed_amount=reversed_amt,
        refunded_amount=refunded_amt,
        reversed_count=reversed_cnt,
        refunded_count=refunded_cnt,
        unmatched_credits_count=unmatched_credits_count,
        unmatched_credits_amount=unmatched_credits_amount,
        reconciliation_rate_pct=reconciliation_rate_pct,
        include_demo=include_demo,
    )

    return AnalyticsOverviewOut(
        kpis=kpis,
        daily_series=daily_series,
        weekly_series=weekly_series,
        monthly_series=monthly_series,
        hourly_distribution=hourly_distribution,
        status_distribution=status_distribution,
        method_breakdown=method_breakdown,
        day_of_week_activity=day_of_week_activity,
        previous_period_revenue=previous_period_rev,
        current_period_revenue=current_period_rev,
        period_growth_pct=growth_pct,
    )
