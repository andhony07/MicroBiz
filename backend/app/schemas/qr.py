"""QR Studio schemas with strict UPI intent validation."""

from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


class QRGenerateRequest(BaseModel):
    receiving_account_id: UUID
    label: str = Field(min_length=2, max_length=120)
    qr_mode: Literal["static", "fixed_amount"] = "static"
    fixed_amount: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"), le=Decimal("100000.00"))
    transaction_note: str = Field(default="", max_length=80)
    reference_prefix: str = Field(default="PT", min_length=1, max_length=20)
    transaction_ref: Optional[str] = Field(default=None, max_length=35)
    include_logo: bool = True
    brand_color: str = Field(default="#0F172A", pattern=r"^#[0-9A-Fa-f]{6}$")
    save_config: bool = True

    @field_validator("fixed_amount")
    @classmethod
    def quantize_amount(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        if v is not None:
            return v.quantize(Decimal("0.01"))
        return v

    @model_validator(mode="after")
    def check_fixed_amount_mode(self) -> "QRGenerateRequest":
        if self.qr_mode == "fixed_amount" and self.fixed_amount is None:
            raise ValueError("fixed_amount is required when qr_mode is 'fixed_amount'")
        if self.qr_mode == "static" and self.fixed_amount is not None:
            raise ValueError("fixed_amount must be omitted for 'static' QR mode")
        return self


class QRValidationResult(BaseModel):
    is_valid: bool
    upi_uri: str
    receiving_upi_id: str
    beneficiary_name: str
    currency: str = "INR"
    amount: Optional[Decimal] = None
    merchant_category_code: Optional[str] = None
    warnings: list[str] = Field(default_factory=list)


class QRConfigurationOut(BaseModel):
    id: UUID
    store_id: UUID
    receiving_account_id: UUID
    label: str
    qr_mode: str
    fixed_amount: Optional[Decimal]
    transaction_note: str
    reference_prefix: str
    include_logo: bool
    brand_color: str
    upi_uri: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}
