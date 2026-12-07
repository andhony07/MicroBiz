"""Store profile and receiving bank/UPI account schemas."""

import re
from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

UPI_VPA_REGEX = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32}$")
IFSC_REGEX = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def _validate_upi(v: str) -> str:
    v = v.strip()
    if not UPI_VPA_REGEX.match(v):
        raise ValueError("Invalid UPI ID format (expected handle@bank, e.g. name@okaxis)")
    return v


def _validate_ifsc(v: str) -> str:
    v = v.strip().upper()
    if v and not IFSC_REGEX.match(v):
        raise ValueError("Invalid IFSC code format (expected 11 chars, e.g. SBIN0001234)")
    return v


def _validate_last4(v: str) -> str:
    v = v.strip()
    if v and (len(v) != 4 or not v.isdigit()):
        raise ValueError("account_number_last4 must be exactly 4 digits")
    return v


def _validate_mcc(v: Optional[str]) -> Optional[str]:
    if v is None or v.strip() == "":
        return None
    v = v.strip()
    if not (v.isdigit() and len(v) == 4):
        raise ValueError("Merchant Category Code (MCC) must be a 4-digit bank-issued code")
    return v


class StoreCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    business_type: str = Field(default="Grocery Store", max_length=80)
    address: Optional[str] = Field(default=None, max_length=500)
    phone: Optional[str] = Field(default=None, max_length=20)
    gstin: Optional[str] = Field(default=None, max_length=20)
    demo_mode_enabled: bool = True


class StoreUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    business_type: Optional[str] = Field(default=None, max_length=80)
    address: Optional[str] = Field(default=None, max_length=500)
    phone: Optional[str] = Field(default=None, max_length=20)
    gstin: Optional[str] = Field(default=None, max_length=20)
    demo_mode_enabled: Optional[bool] = None


class StoreOut(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    business_type: str
    address: Optional[str]
    phone: Optional[str]
    gstin: Optional[str]
    logo_path: Optional[str]
    timezone: str
    currency: str
    demo_mode_enabled: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ReceivingAccountCreate(BaseModel):
    account_label: str = Field(min_length=2, max_length=120)
    account_holder_name: str = Field(min_length=2, max_length=150)
    upi_id: str = Field(min_length=5, max_length=120)
    bank_name: str = Field(default="", max_length=120)
    account_number_last4: str = Field(default="", max_length=4)
    ifsc_code: str = Field(default="", max_length=15)
    merchant_category_code: Optional[str] = Field(default=None, max_length=10)
    is_verified: bool = False
    is_primary: bool = False

    @field_validator("upi_id")
    @classmethod
    def validate_upi_id(cls, v: str) -> str:
        return _validate_upi(v)

    @field_validator("ifsc_code")
    @classmethod
    def validate_ifsc(cls, v: str) -> str:
        return _validate_ifsc(v)

    @field_validator("account_number_last4")
    @classmethod
    def validate_last4(cls, v: str) -> str:
        return _validate_last4(v)

    @field_validator("merchant_category_code")
    @classmethod
    def validate_mcc(cls, v: Optional[str]) -> Optional[str]:
        return _validate_mcc(v)


class ReceivingAccountUpdate(BaseModel):
    account_label: Optional[str] = Field(default=None, min_length=2, max_length=120)
    account_holder_name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    upi_id: Optional[str] = Field(default=None, min_length=5, max_length=120)
    bank_name: Optional[str] = Field(default=None, max_length=120)
    account_number_last4: Optional[str] = Field(default=None, max_length=4)
    ifsc_code: Optional[str] = Field(default=None, max_length=15)
    merchant_category_code: Optional[str] = Field(default=None, max_length=10)
    is_verified: Optional[bool] = None
    is_primary: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("account_label", "account_holder_name", "bank_name")
    @classmethod
    def strip_text_fields(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if v is not None else None

    @field_validator("upi_id")
    @classmethod
    def validate_upi_id(cls, v: Optional[str]) -> Optional[str]:
        return _validate_upi(v) if v is not None else None

    @field_validator("ifsc_code")
    @classmethod
    def validate_ifsc(cls, v: Optional[str]) -> Optional[str]:
        return _validate_ifsc(v) if v is not None else None

    @field_validator("account_number_last4")
    @classmethod
    def validate_last4(cls, v: Optional[str]) -> Optional[str]:
        return _validate_last4(v) if v is not None else None

    @field_validator("merchant_category_code")
    @classmethod
    def validate_mcc(cls, v: Optional[str]) -> Optional[str]:
        return _validate_mcc(v)


class ReceivingAccountOut(BaseModel):
    id: UUID
    store_id: UUID
    account_label: str
    account_holder_name: str
    upi_id: str
    bank_name: str
    account_number_last4: str
    ifsc_code: str
    merchant_category_code: Optional[str]
    is_verified: bool
    is_primary: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
