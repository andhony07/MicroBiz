"""CSV bank statement parser with delimiter sniffing, date disambiguation, balance validation, and UTR extraction."""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional
from zoneinfo import ZoneInfo

from dateutil import parser as date_parser

from app.core.config import get_settings
from app.core.exceptions import ValidationError
from app.integrations.bank_statements.base import (
    ParsedStatementRow,
    StatementParseError,
    StatementParseResult,
    StatementParser,
)

IST = ZoneInfo("Asia/Kolkata")
UTR_REGEX = re.compile(r"\b(?:UTR|RRN|UPI)[/\-:\s]*([A-Z0-9]{10,22})\b|\b(\d{12})\b", re.IGNORECASE)
SLASH_DATE_REGEX = re.compile(r"^(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})(?:\s.*)?$")

DATE_ALIASES = ("txn date", "transaction date", "date", "posting date", "value date")
VALUE_DATE_ALIASES = ("value date", "val date", "settlement date")
DESC_ALIASES = ("description", "narration", "particulars", "remarks", "details")
CREDIT_ALIASES = ("credit", "credit amount", "deposit", "deposit amt", "cr")
DEBIT_ALIASES = ("debit", "debit amount", "withdrawal", "withdrawal amt", "dr")
AMOUNT_ALIASES = ("amount", "txn amount", "transaction amount")
TYPE_ALIASES = ("type", "dr/cr", "cr/dr", "txn type")
UTR_ALIASES = ("utr", "utr/ref", "reference", "ref no", "cheque/ref no", "rrn")
BALANCE_ALIASES = ("balance", "closing balance", "running balance", "available balance", "bal")

SUPPORTED_DELIMITERS = (",", ";", "\t", "|")


def _clean_decimal(raw: Optional[str]) -> Decimal:
    val, _, _ = _parse_decimal_strict(raw)
    return val if val is not None else Decimal("0.00")


def _parse_decimal_strict(
    raw: Optional[str],
) -> tuple[Optional[Decimal], bool, Optional[str]]:
    """Parse monetary value strictly, distinguishing blank markers from malformed tokens."""
    if raw is None:
        return None, False, None
    cleaned = str(raw).strip()
    if not cleaned or cleaned in {"-", "--", "NA", "N/A"}:
        return None, False, None

    is_negative = False
    is_credit_suffix = False
    upper = cleaned.upper()
    if upper.endswith("DR"):
        is_negative = True
        cleaned = cleaned[:-2].strip()
    elif upper.endswith("CR"):
        is_credit_suffix = True
        cleaned = cleaned[:-2].strip()

    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()
    elif cleaned.startswith("-"):
        is_negative = True
        cleaned = cleaned[1:].strip()
    elif cleaned.startswith("+"):
        cleaned = cleaned[1:].strip()

    cleaned = cleaned.replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").replace("Rs", "").strip()
    if not cleaned:
        return None, False, None
    try:
        val = abs(Decimal(cleaned).quantize(Decimal("0.01")))
        return val, is_negative and not is_credit_suffix, None
    except (InvalidOperation, ValueError):
        return None, False, f"Malformed monetary amount '{raw}'"


def _parse_ist_datetime(
    raw: Optional[str], date_format: str = "auto_dmy"
) -> tuple[Optional[datetime], bool, Optional[str]]:
    """Parse transaction/value dates, flagging ambiguous numeric DD/MM vs MM/DD dates."""
    if not raw or not str(raw).strip():
        return None, False, None
    date_str = str(raw).strip()

    is_ambiguous = False
    m = SLASH_DATE_REGEX.match(date_str)
    if m and date_format == "auto_dmy":
        first, second = int(m.group(1)), int(m.group(2))
        if 1 <= first <= 12 and 1 <= second <= 12 and first != second:
            is_ambiguous = True

    dayfirst = date_format != "mdy"
    yearfirst = date_format == "ymd"
    try:
        dt = date_parser.parse(date_str, dayfirst=dayfirst, yearfirst=yearfirst)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt, is_ambiguous, None
    except (ValueError, TypeError, OverflowError):
        return None, False, f"Unparseable date '{date_str}'"


def _extract_utr(description: str, explicit_utr: Optional[str]) -> Optional[str]:
    if explicit_utr and explicit_utr.strip() and explicit_utr.strip() not in {"-", "--", "NA"}:
        return explicit_utr.strip()[:80]
    match = UTR_REGEX.search(description or "")
    if match:
        return (match.group(1) or match.group(2)).upper()
    return None


def _classify_row(direction: str, description: str) -> str:
    desc_lower = (description or "").lower()
    if direction == "debit":
        if any(k in desc_lower for k in ("refund", "chargeback")):
            return "refund"
        if any(k in desc_lower for k in ("rev/", "reversal", "reversed")):
            return "reversal"
        return "outgoing"

    # Credit row: NEVER blindly assume every credit is a grocery customer payment
    if any(k in desc_lower for k in ("reversal", "rev/", "failed", "returned", "bounce")):
        return "reversal"
    if any(k in desc_lower for k in ("interest", "salary", "neft", "rtgs", "dividend", "cashback", "self")):
        return "other_incoming"
    return "unknown_credit"


class CSVStatementParser(StatementParser):
    """Parser for Indian bank CSV statements with delimiter auto-detection & balance checks."""

    supported_extensions = (".csv",)

    def _decode(self, content: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValidationError("Unable to decode CSV file; please export as UTF-8 CSV")

    def _detect_delimiter(self, text: str) -> str:
        sample_lines = [ln for ln in text.splitlines()[:25] if ln.strip()]
        if not sample_lines:
            return ","
        # Prefer consistent delimiter splitting into >= 3 columns
        best_delim = ","
        best_score = -1
        for delim in SUPPORTED_DELIMITERS:
            counts = [len(ln.split(delim)) for ln in sample_lines]
            multi_col_lines = sum(1 for c in counts if c >= 3)
            score = multi_col_lines * 100 + (1 if delim == "," else 0)
            if multi_col_lines > 0 and score > best_score:
                best_score = score
                best_delim = delim
        if best_score > 0:
            return best_delim
        try:
            dialect = csv.Sniffer().sniff("\n".join(sample_lines), delimiters="".join(SUPPORTED_DELIMITERS))
            return dialect.delimiter if dialect.delimiter in SUPPORTED_DELIMITERS else ","
        except csv.Error:
            return ","

    def _find_header_and_metadata(
        self, text: str, delimiter: str
    ) -> tuple[int, list[str], Optional[Decimal], Optional[Decimal]]:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        opening_bal: Optional[Decimal] = None
        closing_bal: Optional[Decimal] = None

        for idx, row in enumerate(rows):
            joined = " ".join(c.strip() for c in row if c)
            low_joined = joined.lower()
            if "opening balance" in low_joined and opening_bal is None:
                for cell in row:
                    val, _, err = _parse_decimal_strict(cell)
                    if val is not None and err is None:
                        opening_bal = val
            if "closing balance" in low_joined and closing_bal is None:
                for cell in row:
                    val, _, err = _parse_decimal_strict(cell)
                    if val is not None and err is None:
                        closing_bal = val

            cleaned = [c.strip() for c in row if c is not None]
            non_empty = [c for c in cleaned if c]
            if len(non_empty) >= 3:
                row_low = " ".join(c.lower() for c in non_empty)
                if any(
                    kw in row_low
                    for kw in ("date", "narration", "description", "particular", "amount", "credit", "debit", "utr")
                ):
                    return idx, cleaned, opening_bal, closing_bal

        for idx, row in enumerate(rows):
            cleaned = [c.strip() for c in row if c is not None]
            if len([c for c in cleaned if c]) >= 3:
                return idx, cleaned, opening_bal, closing_bal
        raise ValidationError("CSV file has no recognizable header row")

    def detect_headers(self, content: bytes) -> list[str]:
        text = self._decode(content)
        delimiter = self._detect_delimiter(text)
        _, headers, _, _ = self._find_header_and_metadata(text, delimiter=delimiter)
        return headers

    def _auto_map_columns(self, headers: list[str]) -> dict[str, Optional[str]]:
        lower_map = {h.lower().strip(): h for h in headers if h}

        def find_col(aliases: tuple[str, ...], exclude: Optional[str] = None) -> Optional[str]:
            for alias in aliases:
                if alias in lower_map and lower_map[alias] != exclude:
                    return lower_map[alias]
            for h_low, h_orig in lower_map.items():
                if h_orig != exclude and any(alias in h_low for alias in aliases):
                    return h_orig
            return None

        date_col = find_col(DATE_ALIASES)
        value_date_col = find_col(VALUE_DATE_ALIASES, exclude=date_col)
        return {
            "date_col": date_col,
            "value_date_col": value_date_col,
            "description_col": find_col(DESC_ALIASES),
            "credit_col": find_col(CREDIT_ALIASES),
            "debit_col": find_col(DEBIT_ALIASES),
            "amount_col": find_col(AMOUNT_ALIASES),
            "type_col": find_col(TYPE_ALIASES),
            "utr_col": find_col(UTR_ALIASES),
            "balance_col": find_col(BALANCE_ALIASES),
        }

    def parse_with_metadata(
        self,
        content: bytes,
        column_mapping: Optional[dict[str, Optional[str]]] = None,
        date_format: str = "auto_dmy",
    ) -> StatementParseResult:
        settings = get_settings()
        text = self._decode(content)
        lines = text.splitlines()
        if not lines:
            raise ValidationError("Uploaded CSV statement is empty")

        delimiter = self._detect_delimiter(text)
        header_idx, headers, opening_bal, closing_bal = self._find_header_and_metadata(
            text, delimiter=delimiter
        )
        mapping = self._auto_map_columns(headers)
        if column_mapping:
            for k, v in column_mapping.items():
                if v:
                    mapping[k] = v

        if not mapping.get("date_col") or not mapping.get("description_col"):
            raise ValidationError(
                "Could not identify Date and Description columns. Please specify column mapping."
            )

        all_csv_rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        data_rows = all_csv_rows[header_idx + 1 :]
        if len(data_rows) > settings.max_csv_rows:
            raise ValidationError(
                f"CSV statement exceeds maximum allowed row limit of {settings.max_csv_rows} rows"
            )

        parsed: list[ParsedStatementRow] = []
        errors: list[StatementParseError] = []
        ambiguous_date_rows = 0
        total_credits = Decimal("0.00")
        total_debits = Decimal("0.00")

        for offset, values in enumerate(data_rows):
            row_number = header_idx + 2 + offset
            if not values or not any(str(v or "").strip() for v in values):
                continue

            raw_row: dict[str, str] = {}
            for col_i, h in enumerate(headers):
                if h:
                    raw_row[h] = values[col_i] if col_i < len(values) else ""

            joined_low = " ".join(v.lower() for v in raw_row.values() if v)
            if "closing balance" in joined_low and closing_bal is None:
                for val_cell in raw_row.values():
                    b_val, _, b_err = _parse_decimal_strict(val_cell)
                    if b_val is not None and b_err is None:
                        closing_bal = b_val
                continue
            if "opening balance" in joined_low and opening_bal is None:
                for val_cell in raw_row.values():
                    b_val, _, b_err = _parse_decimal_strict(val_cell)
                    if b_val is not None and b_err is None:
                        opening_bal = b_val
                continue

            txn_date, is_ambig, date_err = _parse_ist_datetime(
                raw_row.get(mapping["date_col"] or ""), date_format=date_format
            )
            if date_err:
                errors.append(StatementParseError(row_number=row_number, message=date_err, raw_row=raw_row))
                continue
            if is_ambig:
                ambiguous_date_rows += 1

            value_date: Optional[datetime] = None
            if mapping.get("value_date_col"):
                value_date, _, vdate_err = _parse_ist_datetime(
                    raw_row.get(mapping["value_date_col"] or ""), date_format=date_format
                )
                if vdate_err:
                    errors.append(StatementParseError(row_number=row_number, message=vdate_err, raw_row=raw_row))
                    continue

            description = str(raw_row.get(mapping["description_col"] or "", "") or "").strip()

            credit_val: Optional[Decimal] = None
            debit_val: Optional[Decimal] = None
            if mapping.get("credit_col"):
                credit_val, _, cr_err = _parse_decimal_strict(raw_row.get(mapping["credit_col"] or ""))
                if cr_err:
                    errors.append(StatementParseError(row_number=row_number, message=cr_err, raw_row=raw_row))
                    continue
            if mapping.get("debit_col"):
                debit_val, _, dr_err = _parse_decimal_strict(raw_row.get(mapping["debit_col"] or ""))
                if dr_err:
                    errors.append(StatementParseError(row_number=row_number, message=dr_err, raw_row=raw_row))
                    continue

            if credit_val and credit_val > Decimal("0.00") and debit_val and debit_val > Decimal("0.00"):
                errors.append(
                    StatementParseError(
                        row_number=row_number,
                        message="Row contains non-zero values in both Credit and Debit columns",
                        raw_row=raw_row,
                    )
                )
                continue

            direction = "credit"
            amount = credit_val or Decimal("0.00")
            if debit_val and debit_val > Decimal("0.00"):
                direction = "debit"
                amount = debit_val
            elif amount == Decimal("0.00") and mapping.get("amount_col"):
                raw_amt_str = raw_row.get(mapping["amount_col"] or "", "")
                amt_val, is_neg, amt_err = _parse_decimal_strict(raw_amt_str)
                if amt_err:
                    errors.append(StatementParseError(row_number=row_number, message=amt_err, raw_row=raw_row))
                    continue
                amount = amt_val or Decimal("0.00")
                type_val = str(raw_row.get(mapping.get("type_col") or "", "") or "").lower()
                if is_neg or "dr" in type_val or "debit" in type_val:
                    direction = "debit"

            if amount <= Decimal("0.00"):
                errors.append(
                    StatementParseError(
                        row_number=row_number,
                        message="Row has zero or missing transaction amount",
                        raw_row=raw_row,
                    )
                )
                continue

            if direction == "credit":
                total_credits += amount
            else:
                total_debits += amount

            balance_val: Optional[Decimal] = None
            if mapping.get("balance_col"):
                b_parsed, b_neg, b_err = _parse_decimal_strict(raw_row.get(mapping["balance_col"] or ""))
                if b_err:
                    errors.append(StatementParseError(row_number=row_number, message=b_err, raw_row=raw_row))
                    continue
                if b_parsed is not None:
                    balance_val = -b_parsed if b_neg else b_parsed

            explicit_utr = raw_row.get(mapping["utr_col"] or "") if mapping.get("utr_col") else None
            utr = _extract_utr(description, explicit_utr)
            classification = _classify_row(direction, description)

            parsed.append(
                ParsedStatementRow(
                    row_number=row_number,
                    transaction_date=txn_date,
                    value_date=value_date,
                    description=description,
                    utr_reference=utr,
                    direction=direction,
                    amount=amount,
                    balance=balance_val,
                    classification=classification,
                    raw_row=raw_row,
                )
            )

        if not parsed:
            if errors:
                raise ValidationError(
                    f"No valid transaction rows found ({len(errors)} error(s): {errors[0].message})"
                )
            raise ValidationError("No valid transaction rows found in CSV statement")

        if closing_bal is None and parsed[-1].balance is not None:
            closing_bal = parsed[-1].balance

        balance_consistent: Optional[bool] = None
        balance_discrepancy: Optional[Decimal] = None
        if opening_bal is not None and closing_bal is not None:
            expected_closing = (opening_bal + total_credits - total_debits).quantize(Decimal("0.01"))
            balance_discrepancy = (closing_bal - expected_closing).quantize(Decimal("0.01"))
            balance_consistent = balance_discrepancy == Decimal("0.00")

        return StatementParseResult(
            headers=headers,
            detected_mapping=mapping,
            rows=parsed,
            errors=errors,
            opening_balance=opening_bal,
            closing_balance=closing_bal,
            delimiter=delimiter,
            ambiguous_date_rows=ambiguous_date_rows,
            balance_consistent=balance_consistent,
            balance_discrepancy=balance_discrepancy,
            total_credits=total_credits.quantize(Decimal("0.01")),
            total_debits=total_debits.quantize(Decimal("0.01")),
        )

    def parse(
        self,
        content: bytes,
        column_mapping: Optional[dict[str, Optional[str]]] = None,
    ) -> list[ParsedStatementRow]:
        return self.parse_with_metadata(content, column_mapping=column_mapping).rows
