"""Bank statement reconciliation schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ColumnMapping(BaseModel):
    date_col: Optional[str] = None
    value_date_col: Optional[str] = None
    description_col: Optional[str] = None
    credit_col: Optional[str] = None
    debit_col: Optional[str] = None
    amount_col: Optional[str] = None
    type_col: Optional[str] = None
    utr_col: Optional[str] = None
    balance_col: Optional[str] = None


class CSVPreviewRowOut(BaseModel):
    row_number: int
    transaction_date: Optional[datetime]
    value_date: Optional[datetime] = None
    description: str
    utr_reference: Optional[str]
    direction: str
    amount: Decimal
    balance: Optional[Decimal] = None
    classification: str


class CSVParseErrorOut(BaseModel):
    row_number: int
    message: str


class CSVPreviewOut(BaseModel):
    headers: list[str]
    detected_mapping: dict[str, Optional[str]]
    delimiter: str = ","
    date_format: str = "auto_dmy"
    ambiguous_date_rows: int = 0
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    total_credits: Decimal = Decimal("0.00")
    total_debits: Decimal = Decimal("0.00")
    balance_consistent: Optional[bool] = None
    balance_discrepancy: Optional[Decimal] = None
    total_rows: int
    preview_rows: list[CSVPreviewRowOut]
    errors: list[CSVParseErrorOut]


class ReconciliationRecordOut(BaseModel):
    id: UUID
    batch_id: UUID
    row_number: int
    transaction_date: Optional[datetime]
    value_date: Optional[datetime] = None
    description: str
    utr_reference: Optional[str]
    direction: str
    amount: Decimal
    balance: Optional[Decimal] = None
    classification: str
    match_status: str
    matched_transaction_id: Optional[UUID]
    candidate_transaction_ids: list[str] = Field(default_factory=list)
    confidence_score: Decimal
    match_reason: Optional[str] = None
    review_note: Optional[str] = None
    ledger_status: str = "awaiting_review"
    ledger_entry_id: Optional[UUID] = None
    exclusion_reason: Optional[str] = None
    reviewed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ReconciliationBatchOut(BaseModel):
    id: UUID
    store_id: UUID
    receiving_account_id: Optional[UUID] = None
    filename: str
    source_format: str
    total_rows: int
    matched_count: int
    unmatched_credits_count: int
    outgoing_count: int
    reversal_count: int
    duplicate_count: int
    ambiguous_count: int = 0
    error_count: int = 0
    opening_balance: Optional[Decimal] = None
    closing_balance: Optional[Decimal] = None
    status: str
    column_mapping: dict[str, Any]
    summary: dict[str, Any]
    created_at: datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ReconciliationReviewAction(BaseModel):
    action: Literal["confirm_new", "confirm_match", "mark_other_incoming", "reject", "ignore"]
    matched_transaction_id: Optional[UUID] = None
    classification: Optional[
        Literal["customer_payment", "other_incoming", "refund", "reversal", "unknown_credit"]
    ] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class ReconciliationLedgerClassifyRequest(BaseModel):
    decision: Literal["approve_expense", "approve_income", "exclude", "resolve_duplicate"]
    category: Optional[str] = Field(default=None, min_length=2, max_length=60)
    counterparty_name: Optional[str] = Field(default=None, max_length=150)
    description: Optional[str] = Field(default=None, max_length=1000)
    reason: Optional[str] = Field(default=None, max_length=500)
