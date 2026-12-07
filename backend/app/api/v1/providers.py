"""Payment provider configuration and signed webhook ingestion endpoints."""

import json
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_owner_store, require_role
from app.core.database import get_db
from app.core.exceptions import AuthenticationError, ConflictError, NotFoundError, ValidationError
from app.core.security import decrypt_secret, encrypt_secret, redact_secret
from app.integrations.payments.bank_api import OfficialBankAPIAdapter
from app.models.auth import User
from app.models.provider import PaymentProvider, ProviderCredential
from app.models.store import Store
from app.schemas.transaction import (
    PaymentProviderConfigureRequest,
    PaymentProviderOut,
    TransactionCreate,
    TransactionOut,
)
from app.services.audit_service import record_audit_event
from app.services.notification_service import dispatch_transaction_notifications
from app.services.transaction_service import create_transaction

router = APIRouter(prefix="/providers", tags=["Payment Providers"])


def _to_provider_out(p: PaymentProvider) -> PaymentProviderOut:
    return PaymentProviderOut(
        id=p.id,
        store_id=p.store_id,
        provider_code=p.provider_code,
        display_name=p.display_name,
        status=p.status,
        webhook_url=p.webhook_url,
        last_sync_at=p.last_sync_at,
        config_metadata=p.config_metadata,
        configured_keys=[f"{c.key_name} ({c.key_hint})" for c in p.credentials],
    )


@router.get("", response_model=list[PaymentProviderOut])
def list_providers(
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> list[PaymentProviderOut]:
    """List configured payment integration providers (secrets are never returned)."""
    providers = db.scalars(
        select(PaymentProvider)
        .options(joinedload(PaymentProvider.credentials))
        .where(PaymentProvider.store_id == store.id)
    ).unique().all()
    return [_to_provider_out(p) for p in providers]


@router.put("/configure", response_model=PaymentProviderOut)
def configure_provider(
    payload: PaymentProviderConfigureRequest,
    current_user: User = Depends(require_role("owner")),
    store: Store = Depends(get_owner_store),
    db: Session = Depends(get_db),
) -> PaymentProviderOut:
    """Configure a payment provider and encrypt secrets at rest."""
    provider = db.scalar(
        select(PaymentProvider)
        .options(joinedload(PaymentProvider.credentials))
        .where(
            PaymentProvider.store_id == store.id,
            PaymentProvider.provider_code == payload.provider_code,
        )
    )
    if not provider:
        raise NotFoundError("Payment provider not found")

    provider.status = payload.status
    provider.webhook_url = payload.webhook_url
    provider.config_metadata = payload.config_metadata

    for key_name, raw_val in payload.secrets.items():
        if not raw_val:
            continue
        existing = next((c for c in provider.credentials if c.key_name == key_name), None)
        encrypted = encrypt_secret(raw_val)
        hint = redact_secret(raw_val)
        if existing:
            existing.encrypted_value = encrypted
            existing.key_hint = hint
        else:
            db.add(
                ProviderCredential(
                    provider_id=provider.id,
                    key_name=key_name,
                    encrypted_value=encrypted,
                    key_hint=hint,
                )
            )

    record_audit_event(
        db,
        action="provider.configured",
        resource_type="payment_provider",
        resource_id=str(provider.id),
        store_id=store.id,
        user_id=current_user.id,
        details={
            "provider_code": provider.provider_code,
            "status": provider.status,
            "updated_secret_keys": list(payload.secrets.keys()),
        },
        commit=False,
    )
    db.commit()
    db.refresh(provider)
    return _to_provider_out(provider)


@router.post("/webhooks/{store_id}/bank-api", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
async def ingest_bank_webhook(
    store_id: UUID,
    request: Request,
    x_paytrack_signature: str = Header(default=""),
    db: Session = Depends(get_db),
) -> TransactionOut:
    """Ingest a signed official bank/aggregator webhook with signature & idempotency verification."""
    raw_body = await request.body()
    store = db.scalar(select(Store).where(Store.id == store_id, Store.deleted_at.is_(None)))
    if not store:
        raise NotFoundError("Store not found")

    provider = db.scalar(
        select(PaymentProvider)
        .options(joinedload(PaymentProvider.credentials))
        .where(
            PaymentProvider.store_id == store.id,
            PaymentProvider.provider_code == "bank_api",
        )
    )
    if not provider or provider.status != "active":
        raise ValidationError("Official Bank API provider is not active for this store")

    secret_cred = next((c for c in provider.credentials if c.key_name == "webhook_secret"), None)
    if not secret_cred:
        raise ValidationError("Webhook signing secret is not configured")

    webhook_secret = decrypt_secret(secret_cred.encrypted_value)
    adapter = OfficialBankAPIAdapter()
    if not adapter.verify_webhook_signature(raw_body, x_paytrack_signature, webhook_secret):
        record_audit_event(
            db,
            action="webhook.signature_failed",
            resource_type="payment_provider",
            resource_id=str(provider.id),
            store_id=store.id,
            ip_address=request.client.host if request.client else None,
            commit=True,
        )
        raise AuthenticationError("Invalid webhook signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise ValidationError("Malformed JSON webhook body") from exc

    event = adapter.parse_webhook(payload, signature_verified=True)
    txn_create = TransactionCreate(
        external_utr=event.external_utr,
        idempotency_key=event.idempotency_key,
        amount=event.amount,
        currency="INR",
        transaction_timestamp=event.event_timestamp,
        status=event.status,  # type: ignore[arg-type]
        payment_type=event.payment_type,  # type: ignore[arg-type]
        evidence_source="webhook",
        provider_reference=event.provider_reference,
        customer_reference=event.customer_reference,
    )
    try:
        txn = create_transaction(
            db,
            store=store,
            user_id=None,
            data=txn_create,
            is_demo=False,
            evidence_payload=event.raw_payload,
            signature_verified=True,
        )
    except ConflictError:
        # Idempotent webhook delivery must not create duplicate totals
        raise ConflictError("Duplicate webhook event rejected (idempotent)")

    dispatch_transaction_notifications(db, store=store, transaction=txn)
    return TransactionOut.model_validate(txn)
