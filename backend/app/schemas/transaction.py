"""Transaction, evidence, and payment provider schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

TransactionStatus = Literal[
    "pending", "detected", "confirmed", "settled", "failed", "reversed", "refunded"
]
PaymentType = Literal[
    "customer_payment", "other_incoming", "refund", "reversal", "unknown_credit"
]
EvidenceSource = Literal[
    "bank_api",
    "webhook",
    "bank_statement_csv",
    "manual_reconciliation",
    "qr_intent",
    "demo_synthetic",
]
ReconciliationStatus = Literal["unreconciled", "matched", "disputed", "manual_reviewed"]


class TransactionCreate(BaseModel):
    receiving_account_id: Optional[UUID] = None
    external_utr: Optional[str] = Field(default=None, max_length=80)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("10000000.00"))
    currency: Literal["INR"] = "INR"
    transaction_timestamp: Optional[datetime] = None
    status: TransactionStatus = "pending"
    payment_type: PaymentType = "customer_payment"
    evidence_source: EvidenceSource = "manual_reconciliation"
    provider_reference: Optional[str] = Field(default=None, max_length=100)
    customer_reference: Optional[str] = Field(default=None, max_length=120)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("amount")
    @classmethod
    def quantize_amount(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))


class TransactionStatusUpdate(BaseModel):
    status: TransactionStatus
    reconciliation_status: Optional[ReconciliationStatus] = None
    external_utr: Optional[str] = Field(default=None, max_length=80)
    notes: Optional[str] = Field(default=None, max_length=1000)


class TransactionEvidenceOut(BaseModel):
    id: UUID
    transaction_id: UUID
    evidence_type: str
    source_name: str
    raw_reference: Optional[str]
    signature_verified: bool
    payload_json: dict[str, Any]
    recorded_at: datetime

    model_config = {"from_attributes": True}


class TransactionOut(BaseModel):
    id: UUID
    store_id: UUID
    receiving_account_id: Optional[UUID]
    internal_reference: str
    external_utr: Optional[str]
    idempotency_key: Optional[str]
    amount: Decimal
    currency: str
    transaction_timestamp: datetime
    status: str
    payment_type: str
    evidence_source: str
    provider_reference: Optional[str]
    customer_reference: Optional[str]
    reconciliation_status: str
    is_demo: bool
    notes: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TransactionDetailOut(TransactionOut):
    evidence_records: list[TransactionEvidenceOut] = Field(default_factory=list)


class PaginatedTransactionsOut(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int
    total_pages: int


class PaymentProviderOut(BaseModel):
    id: UUID
    store_id: UUID
    provider_code: str
    display_name: str
    status: str
    webhook_url: Optional[str]
    last_sync_at: Optional[datetime]
    config_metadata: dict[str, Any]
    configured_keys: list[str] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class PaymentProviderConfigureRequest(BaseModel):
    provider_code: Literal[
        "bank_api", "statement_import", "manual_reconciliation", "android_companion"
    ]
    status: Literal["active", "unconfigured", "disabled"] = "active"
    webhook_url: Optional[str] = Field(default=None, max_length=255)
    config_metadata: dict[str, Any] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)
