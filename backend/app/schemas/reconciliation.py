"""Bank statement reconciliation schemas."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ColumnMapping(BaseModel):
    date_col: str
    description_col: str
    credit_col: Optional[str] = None
    debit_col: Optional[str] = None
    amount_col: Optional[str] = None
    type_col: Optional[str] = None
    utr_col: Optional[str] = None


class ReconciliationRecordOut(BaseModel):
    id: UUID
    batch_id: UUID
    row_number: int
    transaction_date: Optional[datetime]
    description: str
    utr_reference: Optional[str]
    direction: str
    amount: Decimal
    classification: str
    match_status: str
    matched_transaction_id: Optional[UUID]
    confidence_score: Decimal
    reviewed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ReconciliationBatchOut(BaseModel):
    id: UUID
    store_id: UUID
    filename: str
    source_format: str
    total_rows: int
    matched_count: int
    unmatched_credits_count: int
    outgoing_count: int
    reversal_count: int
    duplicate_count: int
    status: str
    column_mapping: dict[str, Any]
    summary: dict[str, Any]
    created_at: datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ReconciliationReviewAction(BaseModel):
    action: Literal["confirm_new", "confirm_match", "mark_other_incoming", "ignore"]
    matched_transaction_id: Optional[UUID] = None
    classification: Optional[
        Literal["customer_payment", "other_incoming", "refund", "reversal", "unknown_credit"]
    ] = None
    notes: Optional[str] = Field(default=None, max_length=500)
