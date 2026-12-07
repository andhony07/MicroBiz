"""CSV bank statement parser with Indian bank format auto-detection and UTR extraction."""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

from app.core.exceptions import ValidationError
from app.integrations.bank_statements.base import ParsedStatementRow, StatementParser

IST = ZoneInfo("Asia/Kolkata")
UTR_REGEX = re.compile(r"\b(?:UTR|RRN|UPI)[/\-:\s]*([A-Z0-9]{10,22})\b|\b(\d{12})\b", re.IGNORECASE)

DATE_ALIASES = ("date", "txn date", "transaction date", "value date", "posting date")
DESC_ALIASES = ("description", "narration", "particulars", "remarks", "details")
CREDIT_ALIASES = ("credit", "credit amount", "deposit", "deposit amt", "cr")
DEBIT_ALIASES = ("debit", "debit amount", "withdrawal", "withdrawal amt", "dr")
AMOUNT_ALIASES = ("amount", "txn amount", "transaction amount")
TYPE_ALIASES = ("type", "dr/cr", "cr/dr", "txn type")
UTR_ALIASES = ("utr", "utr/ref", "reference", "ref no", "cheque/ref no", "rrn")


def _clean_decimal(raw: Optional[str]) -> Decimal:
    if raw is None:
        return Decimal("0.00")
    cleaned = str(raw).replace(",", "").replace("₹", "").replace("INR", "").strip()
    if not cleaned or cleaned in {"-", "--", "NA", "N/A"}:
        return Decimal("0.00")
    try:
        return abs(Decimal(cleaned).quantize(Decimal("0.01")))
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def _extract_utr(description: str, explicit_utr: Optional[str]) -> Optional[str]:
    if explicit_utr and explicit_utr.strip() and explicit_utr.strip() not in {"-", "--"}:
        return explicit_utr.strip()[:80]
    match = UTR_REGEX.search(description or "")
    if match:
        return (match.group(1) or match.group(2)).upper()
    return None


def _classify_row(direction: str, description: str) -> str:
    desc_lower = (description or "").lower()
    if direction == "debit":
        if any(k in desc_lower for k in ("refund", "rev", "reversal", "chargeback")):
            return "refund"
        return "outgoing"

    # Credit row: NEVER blindly assume every credit is a grocery customer payment
    if any(k in desc_lower for k in ("reversal", "rev/", "failed", "returned")):
        return "reversal"
    if any(k in desc_lower for k in ("interest", "salary", "neft", "rtgs", "dividend", "cashback", "self")):
        return "other_incoming"
    if "upi" in desc_lower:
        return "unknown_credit"  # Requires reconciliation match or owner review
    return "unknown_credit"


class CSVStatementParser(StatementParser):
    """Parser for Indian bank CSV statements."""

    supported_extensions = (".csv",)

    def _decode(self, content: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValidationError("Unable to decode CSV file; please export as UTF-8 CSV")

    def detect_headers(self, content: bytes) -> list[str]:
        text = self._decode(content)
        reader = csv.reader(io.StringIO(text))
        for row in reader:
            cleaned = [c.strip() for c in row if c is not None]
            if len([c for c in cleaned if c]) >= 3:
                return cleaned
        raise ValidationError("CSV file has no recognizable header row")

    def _auto_map_columns(self, headers: list[str]) -> dict[str, Optional[str]]:
        lower_map = {h.lower().strip(): h for h in headers if h}

        def find_col(aliases: tuple[str, ...]) -> Optional[str]:
            for alias in aliases:
                if alias in lower_map:
                    return lower_map[alias]
            for h_low, h_orig in lower_map.items():
                if any(alias in h_low for alias in aliases):
                    return h_orig
            return None

        return {
            "date_col": find_col(DATE_ALIASES),
            "description_col": find_col(DESC_ALIASES),
            "credit_col": find_col(CREDIT_ALIASES),
            "debit_col": find_col(DEBIT_ALIASES),
            "amount_col": find_col(AMOUNT_ALIASES),
            "type_col": find_col(TYPE_ALIASES),
            "utr_col": find_col(UTR_ALIASES),
        }

    def parse(
        self,
        content: bytes,
        column_mapping: Optional[dict[str, Optional[str]]] = None,
    ) -> list[ParsedStatementRow]:
        text = self._decode(content)
        lines = text.splitlines()
        if not lines:
            raise ValidationError("Uploaded CSV statement is empty")

        headers = self.detect_headers(content)
        mapping = self._auto_map_columns(headers)
        if column_mapping:
            for k, v in column_mapping.items():
                if v:
                    mapping[k] = v

        if not mapping.get("date_col") or not mapping.get("description_col"):
            raise ValidationError(
                "Could not identify Date and Description columns. Please specify column mapping."
            )

        reader = csv.DictReader(io.StringIO(text))
        parsed: list[ParsedStatementRow] = []

        for idx, raw_row in enumerate(reader, start=1):
            if not raw_row or not any(str(v or "").strip() for v in raw_row.values()):
                continue

            date_str = str(raw_row.get(mapping["date_col"], "") or "").strip()
            txn_date: Optional[datetime] = None
            if date_str:
                try:
                    dt = date_parser.parse(date_str, dayfirst=True)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=IST)
                    txn_date = dt
                except (ValueError, TypeError):
                    txn_date = None

            description = str(raw_row.get(mapping["description_col"], "") or "").strip()

            credit_val = (
                _clean_decimal(raw_row.get(mapping["credit_col"]))
                if mapping.get("credit_col")
                else Decimal("0.00")
            )
            debit_val = (
                _clean_decimal(raw_row.get(mapping["debit_col"]))
                if mapping.get("debit_col")
                else Decimal("0.00")
            )

            direction = "credit"
            amount = credit_val
            if debit_val > Decimal("0.00") and credit_val == Decimal("0.00"):
                direction = "debit"
                amount = debit_val
            elif credit_val == Decimal("0.00") and mapping.get("amount_col"):
                raw_amt_str = str(raw_row.get(mapping["amount_col"], "") or "").strip()
                is_negative = raw_amt_str.startswith("-") or (
                    raw_amt_str.startswith("(") and raw_amt_str.endswith(")")
                )
                amount = _clean_decimal(raw_amt_str.strip("()"))
                type_val = str(raw_row.get(mapping.get("type_col") or "", "") or "").lower()
                if is_negative or "dr" in type_val or "debit" in type_val:
                    direction = "debit"

            if amount <= Decimal("0.00"):
                continue

            explicit_utr = (
                raw_row.get(mapping["utr_col"]) if mapping.get("utr_col") else None
            )
            utr = _extract_utr(description, explicit_utr)
            classification = _classify_row(direction, description)

            parsed.append(
                ParsedStatementRow(
                    row_number=idx,
                    transaction_date=txn_date,
                    description=description,
                    utr_reference=utr,
                    direction=direction,
                    amount=amount,
                    classification=classification,
                    raw_row={str(k): str(v) for k, v in raw_row.items() if k is not None},
                )
            )

        if not parsed:
            raise ValidationError("No valid transaction rows found in CSV statement")
        return parsed
