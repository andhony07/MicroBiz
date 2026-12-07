"""Unit tests for financial analytics, Asia/Kolkata boundaries, and Decimal precision."""

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.analytics.engine import compute_analytics_overview
from app.schemas.transaction import TransactionCreate
from app.services.transaction_service import create_transaction

IST = ZoneInfo("Asia/Kolkata")


def test_pending_excluded_and_ist_boundaries_respected(db_session, owner_user, store_and_account):
    store, account = store_and_account

    # Reference time: 2026-12-07 14:00 IST
    now_ist = datetime(2026, 12, 7, 14, 0, tzinfo=IST)

    # 1) Confirmed today at 00:15 IST (= 2026-12-06 18:45 UTC) -> MUST count in TODAY IST
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR001",
            amount=Decimal("100.10"),
            status="confirmed",
            transaction_timestamp=datetime(2026, 12, 7, 0, 15, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 2) Settled today at 10:00 IST -> MUST count in TODAY IST
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR002",
            amount=Decimal("200.20"),
            status="settled",
            transaction_timestamp=datetime(2026, 12, 7, 10, 0, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 3) Pending today -> MUST NOT count in confirmed revenue!
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR003",
            amount=Decimal("999.00"),
            status="pending",
            transaction_timestamp=datetime(2026, 12, 7, 11, 0, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 4) Detected today -> MUST NOT count in confirmed revenue!
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR004",
            amount=Decimal("500.00"),
            status="detected",
            transaction_timestamp=datetime(2026, 12, 7, 11, 30, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 5) Yesterday 23:50 IST -> MUST count in YESTERDAY, not today
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR005",
            amount=Decimal("150.00"),
            status="confirmed",
            transaction_timestamp=datetime(2026, 12, 6, 23, 50, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 6) Reversed transaction -> tracked in reversed_amount, not confirmed revenue
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="UTR006",
            amount=Decimal("75.00"),
            status="reversed",
            payment_type="reversal",
            transaction_timestamp=datetime(2026, 12, 7, 12, 0, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    # 7) Demo transaction -> excluded when include_demo=False
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        is_demo=True,
        data=TransactionCreate(
            external_utr="DEMO001",
            amount=Decimal("5000.00"),
            status="confirmed",
            transaction_timestamp=datetime(2026, 12, 7, 12, 30, tzinfo=IST).astimezone(timezone.utc),
        ),
    )

    overview = compute_analytics_overview(
        db_session,
        store_id=store.id,
        preset="7d",
        include_demo=False,
        now_ist=now_ist,
    )

    # Exact Decimal sum: 100.10 + 200.20 = 300.30 (no float 300.30000000000004)
    assert overview.kpis.today_confirmed_revenue == Decimal("300.30")
    assert overview.kpis.yesterday_confirmed_revenue == Decimal("150.00")
    assert overview.kpis.total_confirmed_transactions == 3
    assert overview.kpis.pending_verification_amount == Decimal("1499.00")
    assert overview.kpis.reversed_amount == Decimal("75.00")
    assert overview.kpis.highest_transaction == Decimal("200.20")
    assert overview.kpis.lowest_transaction == Decimal("100.10")
