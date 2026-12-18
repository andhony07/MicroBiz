"""Financial analytics API endpoints."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.engine import compute_analytics_overview
from app.analytics.microbiz_intelligence import compute_microbiz_dashboard
from app.api.deps import get_owner_store
from app.core.database import get_db
from app.models.store import Store
from app.schemas.analytics import AnalyticsOverviewOut, MicroBizDashboardOut

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview", response_model=AnalyticsOverviewOut)
def get_analytics_overview(
    preset: str = Query(default="30d", pattern="^(today|yesterday|7d|30d|90d|custom)$"),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    include_demo: bool = Query(default=False),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewOut:
    """Compute verified financial KPIs and time-series charts in Asia/Kolkata timezone."""
    return compute_analytics_overview(
        db,
        store_id=store.id,
        preset=preset,
        date_from=date_from,
        date_to=date_to,
        include_demo=include_demo,
    )


@router.get("/microbiz-dashboard", response_model=MicroBizDashboardOut)
def get_microbiz_dashboard(
    preset: str = Query(default="30d", pattern="^(today|yesterday|7d|30d|90d|custom)$"),
    date_from: Optional[date] = Query(default=None),
    date_to: Optional[date] = Query(default=None),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> MicroBizDashboardOut:
    """Compute unified MicroBiz financial intelligence (income, expenses, trends, reconciliation, insights)."""
    return compute_microbiz_dashboard(
        db,
        store_id=store.id,
        preset=preset,
        date_from=date_from,
        date_to=date_to,
    )
