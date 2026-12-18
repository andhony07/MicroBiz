"""QR Studio API endpoints."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.core.exceptions import NotFoundError, ValidationError
from app.models.auth import User
from app.models.qr_report_audit import QRConfiguration
from app.models.store import ReceivingAccount, Store
from app.qr.renderer import render_printable_layout, render_qr_png
from app.qr.upi import build_upi_intent_uri, validate_upi_intent_uri
from app.schemas.qr import QRConfigurationOut, QRGenerateRequest, QRValidationResult
from app.services.audit_service import record_audit_event

router = APIRouter(prefix="/qr", tags=["QR Studio"])


@router.get("/configs", response_model=list[QRConfigurationOut])
def list_qr_configs(
    include_inactive: bool = Query(default=False),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[QRConfigurationOut]:
    """List saved active QR configurations for the store (optionally including historical inactive ones)."""
    stmt = select(QRConfiguration).where(QRConfiguration.store_id == store.id)
    if not include_inactive:
        stmt = stmt.where(QRConfiguration.is_active.is_(True))
    configs = db.scalars(stmt.order_by(QRConfiguration.created_at.desc())).all()
    return [QRConfigurationOut.model_validate(c) for c in configs]


@router.post("/generate", response_model=dict)
def generate_qr(
    payload: QRGenerateRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> dict:
    """Validate receiving account, generate standard UPI URI, and optionally save config."""
    account = db.scalar(
        select(ReceivingAccount).where(
            ReceivingAccount.id == payload.receiving_account_id,
            ReceivingAccount.store_id == store.id,
            ReceivingAccount.deleted_at.is_(None),
            ReceivingAccount.is_active.is_(True),
        )
    )
    if not account:
        raise NotFoundError("Active receiving account not found")

    upi_uri, warnings = build_upi_intent_uri(
        account=account,
        fixed_amount=payload.fixed_amount,
        transaction_note=payload.transaction_note,
        transaction_ref=payload.transaction_ref,
    )
    validation = validate_upi_intent_uri(upi_uri, account)
    validation.warnings = list(dict.fromkeys(validation.warnings + warnings))

    saved_config = None
    if payload.save_config:
        cfg = QRConfiguration(
            store_id=store.id,
            receiving_account_id=account.id,
            label=payload.label,
            qr_mode=payload.qr_mode,
            fixed_amount=payload.fixed_amount,
            transaction_note=payload.transaction_note,
            reference_prefix=payload.reference_prefix,
            include_logo=payload.include_logo,
            brand_color=payload.brand_color,
            upi_uri=upi_uri,
        )
        db.add(cfg)
        db.flush()
        record_audit_event(
            db,
            action="qr.generated",
            resource_type="qr_configuration",
            resource_id=str(cfg.id),
            store_id=store.id,
            user_id=current_user.id,
            details={"qr_mode": cfg.qr_mode, "upi_id": account.upi_id},
            commit=False,
        )
        db.commit()
        db.refresh(cfg)
        saved_config = QRConfigurationOut.model_validate(cfg).model_dump(mode="json")

    return {
        "validation": validation.model_dump(mode="json"),
        "config": saved_config,
    }


@router.get("/{config_id}/download")
def download_qr_image(
    config_id: UUID,
    layout: Literal["qr_png", "a4_poster", "counter_stand"] = Query(default="qr_png"),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> Response:
    """Validate and download QR as PNG, A4 poster, or counter stand."""
    cfg = db.scalar(
        select(QRConfiguration).where(
            QRConfiguration.id == config_id,
            QRConfiguration.store_id == store.id,
        )
    )
    if not cfg:
        raise NotFoundError("QR configuration not found")
    if not cfg.is_active:
        raise ValidationError(
            "This QR configuration was deactivated after receiving account changes. Please generate a new QR."
        )

    account = db.scalar(
        select(ReceivingAccount).where(ReceivingAccount.id == cfg.receiving_account_id)
    )
    if not account:
        raise NotFoundError("Linked receiving account not found")

    # Always validate before download
    validate_upi_intent_uri(cfg.upi_uri, account)

    if layout == "qr_png":
        png_bytes = render_qr_png(
            upi_uri=cfg.upi_uri,
            brand_color=cfg.brand_color,
            logo_path=store.logo_path,
            include_logo=cfg.include_logo,
        )
    else:
        png_bytes = render_printable_layout(
            layout=layout,
            store_name=store.name,
            beneficiary_name=account.account_holder_name,
            upi_id=account.upi_id,
            upi_uri=cfg.upi_uri,
            fixed_amount=cfg.fixed_amount,
            brand_color=cfg.brand_color,
            logo_path=store.logo_path,
            include_logo=cfg.include_logo,
        )

    filename = f"paytrack-{layout}-{cfg.id}.png"
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
