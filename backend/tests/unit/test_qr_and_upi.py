"""Unit tests for UPI QR payload builder, validator, and image renderer."""

from decimal import Decimal

import pytest

from app.core.exceptions import ValidationError
from app.qr.renderer import render_printable_layout, render_qr_png
from app.qr.upi import build_upi_intent_uri, validate_upi_intent_uri


def test_build_static_upi_uri(store_and_account):
    _, account = store_and_account
    uri, warnings = build_upi_intent_uri(account=account, transaction_note="Grocery bill")
    assert uri.startswith("upi://pay?")
    assert "pa=lakshmidevi%40okaxis" in uri
    assert "pn=Lakshmi+Devi" in uri
    assert "cu=INR" in uri
    assert "am=" not in uri
    assert "mc=" not in uri  # Never fabricated when not configured
    assert any("Merchant Category Code" in w for w in warnings)

    res = validate_upi_intent_uri(uri, account)
    assert res.is_valid is True
    assert res.amount is None
    assert res.receiving_upi_id == "lakshmidevi@okaxis"


def test_build_fixed_amount_upi_uri_and_render(store_and_account):
    store, account = store_and_account
    uri, _ = build_upi_intent_uri(
        account=account,
        fixed_amount=Decimal("450.50"),
        transaction_note="Rice and Dal",
    )
    assert "am=450.50" in uri

    png = render_qr_png(upi_uri=uri)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"

    a4 = render_printable_layout(
        layout="a4_poster",
        store_name=store.name,
        beneficiary_name=account.account_holder_name,
        upi_id=account.upi_id,
        upi_uri=uri,
        fixed_amount=Decimal("450.50"),
    )
    assert a4[:8] == b"\x89PNG\r\n\x1a\n"

    stand = render_printable_layout(
        layout="counter_stand",
        store_name=store.name,
        beneficiary_name=account.account_holder_name,
        upi_id=account.upi_id,
        upi_uri=uri,
    )
    assert stand[:8] == b"\x89PNG\r\n\x1a\n"


def test_invalid_upi_amount_rejected(store_and_account):
    _, account = store_and_account
    with pytest.raises(ValidationError):
        build_upi_intent_uri(account=account, fixed_amount=Decimal("0.00"))
    with pytest.raises(ValidationError):
        build_upi_intent_uri(account=account, fixed_amount=Decimal("150000.00"))
