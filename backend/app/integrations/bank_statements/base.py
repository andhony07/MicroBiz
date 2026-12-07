"""Abstract bank statement parser interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional


@dataclass(frozen=True)
class ParsedStatementRow:
    """Normalized row extracted from a bank statement."""

    row_number: int
    transaction_date: Optional[datetime]
    description: str
    utr_reference: Optional[str]
    direction: str  # credit | debit
    amount: Decimal
    classification: str  # customer_payment | other_incoming | refund | reversal | unknown_credit | outgoing
    raw_row: dict[str, Any]


class StatementParser(ABC):
    """Base parser interface so XLSX and PDF parsers can be added later."""

    supported_extensions: tuple[str, ...] = ()

    @abstractmethod
    def detect_headers(self, content: bytes) -> list[str]:
        """Return column headers from statement file."""

    @abstractmethod
    def parse(
        self,
        content: bytes,
        column_mapping: Optional[dict[str, Optional[str]]] = None,
    ) -> list[ParsedStatementRow]:
        """Parse statement bytes into normalized rows."""
