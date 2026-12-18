"""Store profile and receiving bank/UPI account management."""

import io
import uuid
from pathlib import Path
from typing import Optional

from PIL import Image, UnidentifiedImageError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.models.notification import NotificationPreference
from app.models.provider import PaymentProvider
from app.models.qr_report_audit import QRConfiguration
from app.models.store import ReceivingAccount, Store
from app.schemas.store import (
    ReceivingAccountCreate,
    ReceivingAccountUpdate,
    StoreCreate,
    StoreUpdate,
)
from app.services.audit_service import record_audit_event


def create_or_get_store(
    db: Session, *, owner_id: uuid.UUID, data: StoreCreate
) -> Store:
    """Create the owner's store profile and default provider/notification settings."""
    existing = db.scalar(
        select(Store).where(Store.owner_id == owner_id, Store.deleted_at.is_(None))
    )
    if existing:
        return existing

    store = Store(
        owner_id=owner_id,
        name=data.name.strip(),
        business_type=data.business_type.strip(),
        address=data.address,
        phone=data.phone,
        gstin=data.gstin,
        demo_mode_enabled=data.demo_mode_enabled,
    )
    db.add(store)
    db.flush()

    # Initialize default payment providers (never fake active bank API)
    default_providers = [
        ("statement_import", "Bank Statement CSV Import", "active"),
        ("manual_reconciliation", "Manual Transaction Reconciliation", "active"),
        ("bank_api", "Official Bank / Aggregator API", "unconfigured"),
        ("android_companion", "Android Notification Companion (Future Extension)", "unconfigured"),
    ]
    for code, display, status in default_providers:
        db.add(
            PaymentProvider(
                store_id=store.id,
                provider_code=code,
                display_name=display,
                status=status,
            )
        )

    db.add(NotificationPreference(store_id=store.id))
    record_audit_event(
        db,
        action="store.created",
        resource_type="store",
        resource_id=str(store.id),
        store_id=store.id,
        user_id=owner_id,
        details={"name": store.name},
        commit=False,
    )
    db.commit()
    db.refresh(store)
    return store


def update_store(
    db: Session, *, store: Store, user_id: uuid.UUID, data: StoreUpdate
) -> Store:
    """Update store profile fields."""
    updates = data.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(store, field, value)
    record_audit_event(
        db,
        action="store.updated",
        resource_type="store",
        resource_id=str(store.id),
        store_id=store.id,
        user_id=user_id,
        details={"updated_fields": list(updates.keys())},
        commit=False,
    )
    db.commit()
    db.refresh(store)
    return store


def list_receiving_accounts(db: Session, *, store_id: uuid.UUID) -> list[ReceivingAccount]:
    """List active receiving accounts for a store."""
    return list(
        db.scalars(
            select(ReceivingAccount)
            .where(
                ReceivingAccount.store_id == store_id,
                ReceivingAccount.deleted_at.is_(None),
            )
            .order_by(ReceivingAccount.is_primary.desc(), ReceivingAccount.created_at.asc())
        ).all()
    )


def create_receiving_account(
    db: Session,
    *,
    store: Store,
    user_id: uuid.UUID,
    data: ReceivingAccountCreate,
) -> ReceivingAccount:
    """Register a receiving UPI/bank account configured by the owner."""
    if data.is_primary:
        existing_primary = db.scalars(
            select(ReceivingAccount).where(
                ReceivingAccount.store_id == store.id,
                ReceivingAccount.is_primary.is_(True),
                ReceivingAccount.deleted_at.is_(None),
            )
        ).all()
        for acc in existing_primary:
            acc.is_primary = False

    account = ReceivingAccount(
        store_id=store.id,
        account_label=data.account_label.strip(),
        account_holder_name=data.account_holder_name.strip(),
        upi_id=data.upi_id.strip(),
        bank_name=data.bank_name.strip(),
        account_number_last4=data.account_number_last4.strip(),
        ifsc_code=data.ifsc_code.strip().upper(),
        merchant_category_code=data.merchant_category_code,
        is_verified=data.is_verified,
        is_primary=data.is_primary,
    )
    db.add(account)
    db.flush()

    record_audit_event(
        db,
        action="receiving_account.created",
        resource_type="receiving_account",
        resource_id=str(account.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "account_label": account.account_label,
            "upi_id": account.upi_id,
            "is_verified": account.is_verified,
        },
        commit=False,
    )
    db.commit()
    db.refresh(account)
    return account


IDENTITY_SENSITIVE_FIELDS = frozenset({
    "upi_id",
    "account_holder_name",
    "bank_name",
    "account_number_last4",
    "ifsc_code",
    "merchant_category_code",
})


def update_receiving_account(
    db: Session,
    *,
    store: Store,
    account_id: uuid.UUID,
    user_id: uuid.UUID,
    data: ReceivingAccountUpdate,
) -> ReceivingAccount:
    """Update a receiving account, enforcing verification invalidation on identity changes."""
    account = db.scalar(
        select(ReceivingAccount).where(
            ReceivingAccount.id == account_id,
            ReceivingAccount.store_id == store.id,
            ReceivingAccount.deleted_at.is_(None),
        )
    )
    if not account:
        raise NotFoundError("Receiving account not found")

    updates = data.model_dump(exclude_unset=True)
    editing_identity_fields = any(f in updates for f in IDENTITY_SENSITIVE_FIELDS)
    if editing_identity_fields and updates.get("is_verified") is True:
        raise ValidationError(
            "Verification status cannot be granted while editing account details"
        )

    if updates.get("is_primary"):
        others = db.scalars(
            select(ReceivingAccount).where(
                ReceivingAccount.store_id == store.id,
                ReceivingAccount.id != account.id,
                ReceivingAccount.is_primary.is_(True),
            )
        ).all()
        for other in others:
            other.is_primary = False

    changed_fields: list[str] = []
    identity_changed = False
    for k, v in updates.items():
        if k == "is_verified":
            continue
        if getattr(account, k) != v:
            setattr(account, k, v)
            changed_fields.append(k)
            if k in IDENTITY_SENSITIVE_FIELDS:
                identity_changed = True

    verification_invalidated = False
    if identity_changed and account.is_verified:
        account.is_verified = False
        verification_invalidated = True
    elif not editing_identity_fields and "is_verified" in updates:
        if account.is_verified != updates["is_verified"]:
            account.is_verified = updates["is_verified"]
            changed_fields.append("is_verified")

    deactivated_qr_count = 0
    if any(f in changed_fields for f in ("upi_id", "account_holder_name", "merchant_category_code")):
        stale_qrs = db.scalars(
            select(QRConfiguration).where(
                QRConfiguration.receiving_account_id == account.id,
                QRConfiguration.is_active.is_(True),
            )
        ).all()
        for qr_cfg in stale_qrs:
            qr_cfg.is_active = False
            deactivated_qr_count += 1

    record_audit_event(
        db,
        action="receiving_account.updated",
        resource_type="receiving_account",
        resource_id=str(account.id),
        store_id=store.id,
        user_id=user_id,
        details={
            "updated_fields": changed_fields,
            "verification_invalidated": verification_invalidated,
            "deactivated_qr_configs": deactivated_qr_count,
            "result": "success",
        },
        commit=False,
    )
    db.commit()
    db.refresh(account)
    return account


def save_store_logo(
    db: Session, *, store: Store, user_id: uuid.UUID, filename: str, content: bytes
) -> Store:
    """Validate and save store logo image (PNG/JPEG) on disk."""
    ext = Path(filename).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg"}:
        raise ValidationError("Logo must be a PNG or JPEG image")
    if len(content) > 2 * 1024 * 1024:
        raise ValidationError("Logo file size must not exceed 2 MB")

    try:
        with Image.open(io.BytesIO(content)) as img:
            img.verify()
    except (UnidentifiedImageError, Exception) as exc:
        raise ValidationError("Uploaded file is not a valid PNG or JPEG image") from exc

    upload_dir = Path("uploads") / "logos"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / f"{store.id}{ext}"
    target.write_bytes(content)

    store.logo_path = str(target).replace("\\", "/")
    record_audit_event(
        db,
        action="store.logo.uploaded",
        resource_type="store",
        resource_id=str(store.id),
        store_id=store.id,
        user_id=user_id,
        commit=False,
    )
    db.commit()
    db.refresh(store)
    return store
