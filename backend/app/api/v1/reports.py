"""Reports generation and history endpoints."""

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.models.auth import User
from app.models.qr_report_audit import Report
from app.models.store import Store
from app.reports.generator import generate_report
from app.schemas.analytics import ReportGenerateRequest, ReportOut

router = APIRouter(prefix="/reports", tags=["Reports"])


@router.get("", response_model=list[ReportOut])
def list_reports(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[ReportOut]:
    """List previously generated reports."""
    reports = db.scalars(
        select(Report)
        .where(Report.store_id == store.id)
        .order_by(Report.created_at.desc())
        .limit(50)
    ).all()
    return [ReportOut.model_validate(r) for r in reports]


@router.post("/generate")
def create_and_download_report(
    payload: ReportGenerateRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> Response:
    """Generate and download a CSV, PDF, or JSON report."""
    report, data_bytes, media_type = generate_report(
        db,
        store=store,
        user_id=current_user.id,
        report_type=payload.report_type,
        export_format=payload.export_format,
        date_from=payload.date_from,
        date_to=payload.date_to,
        include_demo=payload.include_demo,
    )
    ext = payload.export_format
    filename = f"paytrack-{payload.report_type}-{report.id}.{ext}"
    return Response(
        content=data_bytes,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
