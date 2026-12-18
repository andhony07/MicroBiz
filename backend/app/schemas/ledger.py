"""Pydantic schemas for the MicroBiz unified financial ledger."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

LedgerEntryType = Literal["income", "expense"]
LedgerPaymentMethod = Literal["cash", "digital"]
LedgerSourceType = Literal["manual_entry", "imported_statement", "system_adjustment"]
LedgerStatus = Literal["recorded", "pending_review", "reversed"]


class LedgerEntryCreate(BaseModel):
    entry_type: LedgerEntryType
    payment_method: LedgerPaymentMethod
    category: str = Field(min_length=2, max_length=60)
    amount: Decimal = Field(gt=Decimal("0.00"), le=Decimal("10000000.00"))
    currency: Literal["INR"] = "INR"
    entry_date: date
    description: str = Field(default="", max_length=1000)
    counterparty_name: Optional[str] = Field(default=None, max_length=150)
    external_reference: Optional[str] = Field(default=None, max_length=100)
    source_type: LedgerSourceType = "manual_entry"

    @field_validator("amount")
    @classmethod
    def quantize_amount(cls, v: Decimal) -> Decimal:
        return v.quantize(Decimal("0.01"))

    @field_validator("category")
    @classmethod
    def normalize_category(cls, v: str) -> str:
        cleaned = v.strip().lower().replace(" ", "_")
        if len(cleaned) < 2:
            raise ValueError("Category must be at least 2 characters")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: str) -> str:
        return v.strip()


class LedgerEntryUpdate(BaseModel):
    entry_type: Optional[LedgerEntryType] = None
    payment_method: Optional[LedgerPaymentMethod] = None
    category: Optional[str] = Field(default=None, min_length=2, max_length=60)
    amount: Optional[Decimal] = Field(default=None, gt=Decimal("0.00"), le=Decimal("10000000.00"))
    entry_date: Optional[date] = None
    description: Optional[str] = Field(default=None, max_length=1000)
    counterparty_name: Optional[str] = Field(default=None, max_length=150)
    external_reference: Optional[str] = Field(default=None, max_length=100)

    @field_validator("amount")
    @classmethod
    def quantize_amount(cls, v: Optional[Decimal]) -> Optional[Decimal]:
        return v.quantize(Decimal("0.01")) if v is not None else None

    @field_validator("category")
    @classmethod
    def normalize_category(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip().lower().replace(" ", "_")
        if len(cleaned) < 2:
            raise ValueError("Category must be at least 2 characters")
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if v is not None else None


class LedgerEntryReverseRequest(BaseModel):
    reason: str = Field(default="Reversed by store owner", min_length=3, max_length=500)


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    store_id: UUID
    created_by: UUID
    entry_type: str
    payment_method: str
    category: str
    amount: Decimal
    currency: str
    entry_date: date
    description: str
    counterparty_name: Optional[str]
    external_reference: Optional[str]
    source_type: str
    status: str
    linked_transaction_id: Optional[UUID]
    linked_reconciliation_record_id: Optional[UUID]
    reversal_reason: Optional[str]
    reversed_at: Optional[datetime]
    reversed_by: Optional[UUID]
    created_at: datetime
    updated_at: datetime


class PaginatedLedgerEntriesOut(BaseModel):
    items: list[LedgerEntryOut]
    total: int
    page: int
    page_size: int


class CategoryBreakdownItem(BaseModel):
    category: str
    amount: Decimal
    count: int


class LedgerSummaryOut(BaseModel):
    total_recorded_income: Decimal
    total_recorded_expenses: Decimal
    net_cash_movement: Decimal
    cash_income: Decimal
    cash_expenses: Decimal
    digital_income: Decimal
    digital_expenses: Decimal
    expense_by_category: list[CategoryBreakdownItem]
    income_by_category: list[CategoryBreakdownItem]
    recorded_count: int
    pending_review_count: int
    reversed_count: int
