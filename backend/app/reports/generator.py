"""CSV and PDF report generator with Indian currency formatting and IST timestamps."""

import csv
import io
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notification import NotificationJob
from app.models.qr_report_audit import Report
from app.models.reconciliation import ReconciliationBatch
from app.models.store import Store
from app.models.transaction import Transaction
from app.utils.csv_safety import sanitize_csv_cell

IST = ZoneInfo("Asia/Kolkata")


def format_inr(amount: Decimal) -> str:
    """Format Decimal in Indian numbering system (e.g. INR 1,23,456.00)."""
    q = amount.quantize(Decimal("0.01"))
    sign = "-" if q < 0 else ""
    s = f"{abs(q):.2f}"
    whole, frac = s.split(".")
    if len(whole) <= 3:
        formatted = whole
    else:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted = ",".join(groups) + "," + last3
    return f"{sign}INR {formatted}.{frac}"


def _resolve_bounds(
    report_type: str, date_from: Optional[date], date_to: Optional[date]
) -> tuple[datetime, datetime]:
    today = datetime.now(IST).date()
    if date_from and date_to:
        d1, d2 = min(date_from, date_to), max(date_from, date_to)
    elif report_type == "daily":
        d1 = d2 = today
    elif report_type == "weekly":
        d1, d2 = today - timedelta(days=6), today
    elif report_type == "monthly":
        d1, d2 = today.replace(day=1), today
    else:
        d1, d2 = today - timedelta(days=29), today

    start_utc = datetime.combine(d1, time.min, tzinfo=IST).astimezone(timezone.utc)
    end_utc = datetime.combine(d2, time.max, tzinfo=IST).astimezone(timezone.utc)
    return start_utc, end_utc


def generate_report(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    report_type: str,
    export_format: str,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    include_demo: bool = False,
) -> tuple[Report, bytes, str]:
    """Generate a report in CSV, PDF, or JSON and persist report metadata."""
    start_utc, end_utc = _resolve_bounds(report_type, date_from, date_to)
    generated_at_ist = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")
    range_label = (
        f"{start_utc.astimezone(IST).strftime('%d %b %Y')} to "
        f"{end_utc.astimezone(IST).strftime('%d %b %Y')}"
    )

    headers: list[str] = []
    rows: list[list[str]] = []
    summary_totals: dict[str, Any] = {}

    if report_type == "reconciliation":
        headers = ["Batch File", "Total Rows", "Matched", "Unmatched Credits", "Reversals", "Duplicates", "Created (IST)"]
        batches = db.scalars(
            select(ReconciliationBatch).where(
                ReconciliationBatch.store_id == store.id,
                ReconciliationBatch.created_at >= start_utc,
                ReconciliationBatch.created_at <= end_utc,
            )
        ).all()
        for b in batches:
            rows.append([
                sanitize_csv_cell(b.filename),
                str(b.total_rows),
                str(b.matched_count),
                str(b.unmatched_credits_count),
                str(b.reversal_count),
                str(b.duplicate_count),
                b.created_at.astimezone(IST).strftime("%Y-%m-%d %H:%M"),
            ])
        summary_totals = {"batches": len(batches)}
    elif report_type == "notification":
        headers = ["Channel", "Event", "Status", "Attempts", "Error", "Created (IST)"]
        jobs = db.scalars(
            select(NotificationJob).where(
                NotificationJob.store_id == store.id,
                NotificationJob.created_at >= start_utc,
                NotificationJob.created_at <= end_utc,
            )
        ).all()
        for j in jobs:
            rows.append([
                j.channel,
                j.event_type,
                j.status,
                str(j.attempt_count),
                sanitize_csv_cell((j.last_error or "")[:80]),
                j.created_at.astimezone(IST).strftime("%Y-%m-%d %H:%M"),
            ])
        summary_totals = {
            "total_jobs": len(jobs),
            "sent": sum(1 for j in jobs if j.status in {"sent", "delivered"}),
            "failed": sum(1 for j in jobs if j.status == "failed"),
        }
    else:
        headers = ["Internal Ref", "UTR", "Amount", "Status", "Type", "Evidence", "Time (IST)"]
        stmt = select(Transaction).where(
            Transaction.store_id == store.id,
            Transaction.deleted_at.is_(None),
            Transaction.transaction_timestamp >= start_utc,
            Transaction.transaction_timestamp <= end_utc,
        )
        if not include_demo:
            stmt = stmt.where(Transaction.is_demo.is_(False))
        if report_type == "refund_reversal":
            stmt = stmt.where(Transaction.status.in_(["refunded", "reversed"]))
        txns = db.scalars(stmt.order_by(Transaction.transaction_timestamp.desc())).all()

        confirmed_total = Decimal("0.00")
        pending_total = Decimal("0.00")
        reversed_total = Decimal("0.00")
        for t in txns:
            amt = Decimal(t.amount).quantize(Decimal("0.01"))
            if t.status in {"confirmed", "settled"} and t.payment_type == "customer_payment":
                confirmed_total += amt
            elif t.status in {"pending", "detected"}:
                pending_total += amt
            elif t.status in {"reversed", "refunded"}:
                reversed_total += amt
            rows.append([
                sanitize_csv_cell(t.internal_reference),
                sanitize_csv_cell(t.external_utr or "-"),
                format_inr(amt),
                t.status,
                t.payment_type,
                t.evidence_source,
                t.transaction_timestamp.astimezone(IST).strftime("%Y-%m-%d %H:%M"),
            ])
        summary_totals = {
            "transaction_count": len(txns),
            "confirmed_revenue_inr": format_inr(confirmed_total),
            "pending_amount_inr": format_inr(pending_total),
            "reversed_refunded_inr": format_inr(reversed_total),
        }

    report = Report(
        store_id=store.id,
        generated_by=user_id,
        report_type=report_type,
        export_format=export_format,
        date_from=start_utc,
        date_to=end_utc,
        parameters={"include_demo": include_demo},
        summary_totals=summary_totals,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    if export_format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Store", sanitize_csv_cell(store.name)])
        writer.writerow(["Report Type", report_type])
        writer.writerow(["Date Range", range_label])
        writer.writerow(["Generated At", generated_at_ist])
        for k, v in summary_totals.items():
            writer.writerow([k, str(v)])
        writer.writerow([])
        writer.writerow(headers)
        writer.writerows(rows)
        return report, buf.getvalue().encode("utf-8"), "text/csv"

    if export_format == "pdf":
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4)
        styles = getSampleStyleSheet()
        elements = [
            Paragraph(f"PayTrack - {store.name}", styles["Title"]),
            Paragraph(f"Report: {report_type.replace('_', ' ').title()}", styles["Heading2"]),
            Paragraph(f"Date Range: {range_label} | Generated: {generated_at_ist}", styles["Normal"]),
            Spacer(1, 12),
        ]
        for k, v in summary_totals.items():
            elements.append(Paragraph(f"<b>{k}:</b> {v}", styles["Normal"]))
        elements.append(Spacer(1, 12))

        table_data = [headers] + (rows[:100] if rows else [["No records in selected range"] + [""] * (len(headers) - 1)])
        tbl = Table(table_data, repeatRows=1)
        tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ])
        )
        elements.append(tbl)
        doc.build(elements)
        return report, buf.getvalue(), "application/pdf"

    import json
    payload = {
        "store": store.name,
        "report_type": report_type,
        "date_range": range_label,
        "generated_at": generated_at_ist,
        "summary": summary_totals,
        "headers": headers,
        "rows": rows,
    }
    return report, json.dumps(payload, indent=2).encode("utf-8"), "application/json"
