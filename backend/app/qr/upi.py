"""Standard NPCI UPI payment intent URI builder and validator."""

import re
from decimal import Decimal
from typing import Optional
from urllib.parse import parse_qs, quote_plus, urlparse

from app.core.exceptions import ValidationError
from app.models.store import ReceivingAccount
from app.schemas.qr import QRValidationResult

UPI_VPA_REGEX = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32}$")
MCC_REGEX = re.compile(r"^\d{4}$")
TR_REGEX = re.compile(r"^[a-zA-Z0-9.\-_]{1,35}$")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_upi_text(value: str, max_len: int) -> str:
    """Strip control characters cleanly while preserving UTF-8 & special characters for URL encoding."""
    return _CONTROL_CHARS.sub(" ", value).strip()[:max_len]


def build_upi_intent_uri(
    *,
    account: ReceivingAccount,
    fixed_amount: Optional[Decimal] = None,
    transaction_note: str = "",
    transaction_ref: Optional[str] = None,
) -> tuple[str, list[str]]:
    """Build a standard UPI payment intent URI using only configured account details.

    Never fabricates UPI IDs, beneficiary names, or MCC codes.
    """
    upi_id = account.upi_id.strip()
    if not UPI_VPA_REGEX.match(upi_id):
        raise ValidationError("Configured receiving UPI ID is invalid")

    beneficiary = _sanitize_upi_text(account.account_holder_name, 150)
    if not beneficiary:
        raise ValidationError("Beneficiary name is required on the receiving account")

    params: list[tuple[str, str]] = [
        ("pa", upi_id),
        ("pn", beneficiary),
        ("cu", "INR"),
    ]

    if fixed_amount is not None:
        if fixed_amount <= Decimal("0.00") or fixed_amount > Decimal("100000.00"):
            raise ValidationError("UPI QR fixed amount must be between ₹0.01 and ₹1,00,000.00")
        params.append(("am", f"{fixed_amount.quantize(Decimal('0.01')):.2f}"))

    clean_note = _sanitize_upi_text(transaction_note, 80)
    if clean_note:
        params.append(("tn", clean_note))

    if transaction_ref and transaction_ref.strip():
        clean_ref = transaction_ref.strip()[:35]
        if not TR_REGEX.match(clean_ref):
            raise ValidationError(
                "Transaction reference (tr) must contain only alphanumeric, '.', '-', or '_' characters"
            )
        params.append(("tr", clean_ref))

    if account.merchant_category_code and account.merchant_category_code.strip():
        mcc = account.merchant_category_code.strip()
        if not MCC_REGEX.match(mcc):
            raise ValidationError("Merchant category code (mc) must be a 4-digit code")
        params.append(("mc", mcc))

    query = "&".join(f"{k}={quote_plus(v)}" for k, v in params)
    uri = f"upi://pay?{query}"

    warnings: list[str] = []
    if not account.is_verified:
        warnings.append(
            "Receiving account is not yet marked verified by the owner. Verify with a ₹1 test transfer before printing."
        )
    if not account.merchant_category_code:
        warnings.append(
            "No bank-issued Merchant Category Code (MCC) configured; personal/direct UPI QR will display the bank-verified beneficiary name in customer UPI apps."
        )
    if transaction_ref:
        warnings.append(
            "Transaction reference (tr) is a tracking identifier only and does not provide automatic payment confirmation."
        )

    return uri, warnings


def validate_upi_intent_uri(upi_uri: str, account: ReceivingAccount) -> QRValidationResult:
    """Validate a UPI URI against NPCI format and the configured receiving account."""
    parsed = urlparse(upi_uri)
    if parsed.scheme != "upi" or parsed.netloc != "pay":
        raise ValidationError("Invalid UPI URI scheme; expected upi://pay")

    qs = parse_qs(parsed.query)
    pa = (qs.get("pa") or [""])[0]
    pn = (qs.get("pn") or [""])[0]
    cu = (qs.get("cu") or [""])[0]
    am_raw = (qs.get("am") or [None])[0]
    mc = (qs.get("mc") or [None])[0]
    tr = (qs.get("tr") or [None])[0]

    if pa != account.upi_id or not UPI_VPA_REGEX.match(pa):
        raise ValidationError("QR UPI ID does not match configured receiving account")
    expected_pn = _sanitize_upi_text(account.account_holder_name, 150)
    if not pn or pn != expected_pn:
        raise ValidationError("QR beneficiary name (pn) does not match configured receiving account")
    if cu != "INR":
        raise ValidationError("QR currency (cu) must be INR")
    if mc is not None and not MCC_REGEX.match(mc):
        raise ValidationError("Invalid merchant category code (mc) in UPI URI")
    expected_mcc = (
        account.merchant_category_code.strip() if account.merchant_category_code else None
    )
    if expected_mcc != mc:
        raise ValidationError("QR merchant category code does not match configured account")
    if tr is not None and not TR_REGEX.match(tr):
        raise ValidationError("Invalid transaction reference (tr) in UPI URI")

    amount: Optional[Decimal] = None
    if am_raw is not None:
        try:
            amount = Decimal(am_raw).quantize(Decimal("0.01"))
        except Exception as exc:
            raise ValidationError("Invalid amount in UPI URI") from exc
        if amount <= Decimal("0.00") or amount > Decimal("100000.00"):
            raise ValidationError("Amount in UPI URI must be between ₹0.01 and ₹1,00,000.00")

    warnings: list[str] = []
    if not account.is_verified:
        warnings.append("Receiving account is not marked verified.")

    return QRValidationResult(
        is_valid=True,
        upi_uri=upi_uri,
        receiving_upi_id=pa,
        beneficiary_name=pn,
        currency=cu,
        amount=amount,
        merchant_category_code=mc,
        warnings=warnings,
    )
