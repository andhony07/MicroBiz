"""Pydantic schemas for Stage 4: expense categories, daily cash closing, and suppliers."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --- Expense Categories ---
class ExpenseCategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(default="", max_length=255)


class ExpenseCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=60)
    description: Optional[str] = Field(default=None, max_length=255)
    is_active: Optional[bool] = None


class ExpenseCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    name: str
    slug: str
    description: str
    is_default: bool
    is_active: bool
    usage_count: int = 0
    can_delete: bool = True
    created_at: datetime


# --- Daily Cash Closing ---
class DailyCashClosingCreate(BaseModel):
    business_date: date
    opening_cash: Decimal = Field(ge=Decimal("0.00"), le=Decimal("100000000.00"))
    actual_counted_cash: Decimal = Field(ge=Decimal("0.00"), le=Decimal("100000000.00"))
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("opening_cash", "actual_counted_cash")
    @classmethod
    def quantize_money(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))


class DailyCashClosingReopenRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class DailyCashPreviewOut(BaseModel):
    business_date: date
    cash_income: Decimal
    cash_expenses: Decimal
    suggested_opening_cash: Decimal
    already_closed: bool


class DailyCashClosingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    closed_by: UUID
    reopened_by: Optional[UUID]
    business_date: date
    opening_cash: Decimal
    cash_income_snapshot: Decimal
    cash_expenses_snapshot: Decimal
    expected_closing_cash: Decimal
    actual_counted_cash: Decimal
    cash_variance: Decimal
    status: str
    notes: Optional[str]
    reopen_reason: Optional[str]
    closed_at: datetime
    reopened_at: Optional[datetime]


# --- Suppliers, Bills & Payments ---
class SupplierCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=255)
    upi_id: Optional[str] = Field(default=None, max_length=120)
    gstin: Optional[str] = Field(default=None, max_length=20)
    address: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)


class SupplierUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=255)
    upi_id: Optional[str] = Field(default=None, max_length=120)
    gstin: Optional[str] = Field(default=None, max_length=20)
    address: Optional[str] = Field(default=None, max_length=500)
    notes: Optional[str] = Field(default=None, max_length=1000)
    is_active: Optional[bool] = None


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    name: str
    phone: Optional[str]
    email: Optional[str]
    upi_id: Optional[str]
    gstin: Optional[str]
    address: Optional[str]
    notes: Optional[str]
    is_active: bool
    outstanding_dues: Decimal = Decimal("0.00")
    open_bills_count: int = 0
    created_at: datetime


class SupplierBillCreate(BaseModel):
    supplier_id: UUID
    bill_number: Optional[str] = Field(default=None, max_length=80)
    bill_date: date
    due_date: Optional[date] = None
    total_amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("100000000.00"))
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("total_amount")
    @classmethod
    def quantize_amount(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))


class SupplierBillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    supplier_id: UUID
    supplier_name: str = ""
    bill_number: Optional[str]
    bill_date: date
    due_date: Optional[date]
    total_amount: Decimal
    paid_amount: Decimal
    outstanding_amount: Decimal = Decimal("0.00")
    status: str
    notes: Optional[str]
    created_at: datetime


class SupplierPaymentCreate(BaseModel):
    bill_id: UUID
    payment_date: date
    payment_method: Literal["cash", "digital"]
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("100000000.00"))
    reference: Optional[str] = Field(default=None, max_length=100)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("amount")
    @classmethod
    def quantize_amount(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))


class SupplierPaymentReverseRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class SupplierPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    supplier_id: UUID
    supplier_name: str = ""
    bill_id: UUID
    bill_number: Optional[str] = None
    ledger_entry_id: Optional[UUID]
    payment_date: date
    payment_method: str
    amount: Decimal
    reference: Optional[str]
    notes: Optional[str]
    status: str
    reversal_reason: Optional[str]
    reversed_at: Optional[datetime]
    created_at: datetime
