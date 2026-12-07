"""Standard NPCI UPI payment intent URI builder and validator."""

import re
from decimal import Decimal
from typing import Optional
from urllib.parse import parse_qs, quote_plus, urlparse

from app.core.exceptions import ValidationError
from app.models.store import ReceivingAccount
from app.schemas.qr import QRValidationResult

UPI_VPA_REGEX = re.compile(r"^[a-zA-Z0-9.\-_]{2,64}@[a-zA-Z0-9]{2,32}$")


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

    beneficiary = account.account_holder_name.strip()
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

    if transaction_note.strip():
        params.append(("tn", transaction_note.strip()[:80]))

    if transaction_ref and transaction_ref.strip():
        params.append(("tr", transaction_ref.strip()[:35]))

    if account.merchant_category_code:
        params.append(("mc", account.merchant_category_code.strip()))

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

    if pa != account.upi_id:
        raise ValidationError("QR UPI ID does not match configured receiving account")
    if not pn:
        raise ValidationError("QR beneficiary name (pn) is missing")
    if cu != "INR":
        raise ValidationError("QR currency (cu) must be INR")

    amount: Optional[Decimal] = None
    if am_raw is not None:
        try:
            amount = Decimal(am_raw).quantize(Decimal("0.01"))
        except Exception as exc:
            raise ValidationError("Invalid amount in UPI URI") from exc
        if amount <= Decimal("0.00"):
            raise ValidationError("Amount in UPI URI must be positive")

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
