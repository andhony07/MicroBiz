"""Security tests for multi-store tenant isolation, audit log scoping, and upload hardening."""

from decimal import Decimal

from app.schemas.store import StoreCreate
from app.schemas.transaction import TransactionCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store
from app.services.transaction_service import create_transaction


def test_cross_tenant_store_and_audit_isolation(client, db_session, owner_user, store_and_account):
    store_a, _ = store_and_account
    txn_a = create_transaction(
        db_session,
        store=store_a,
        user_id=owner_user.id,
        data=TransactionCreate(
            external_utr="TENANTA001",
            amount=Decimal("750.00"),
            status="confirmed",
        ),
    )

    # Trigger a failed login for User A (creates store_id=None audit log for user_a)
    client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "WrongPassword!"},
    )

    # Create Owner B and Store B
    owner_b = ensure_owner_role_and_user(
        db_session,
        email="ownerb@test.example.com",
        password="OwnerBPassword!123",
        full_name="Owner B",
    )
    create_or_get_store(
        db_session,
        owner_id=owner_b.id,
        data=StoreCreate(name="Store B", business_type="Grocery Store"),
    )
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "ownerb@test.example.com", "password": "OwnerBPassword!123"},
    )
    assert login_b.status_code == 200
    headers_b = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

    # Owner B cannot access Store A's transaction
    assert client.get(f"/api/v1/transactions/{txn_a.id}", headers=headers_b).status_code == 404

    # Owner B's transaction list must not include Store A's transaction
    list_b = client.get("/api/v1/transactions", headers=headers_b).json()
    assert all(item["external_utr"] != "TENANTA001" for item in list_b["items"])

    # Owner B's audit logs must NOT leak Owner A's failed login events
    audit_b = client.get("/api/v1/audit/logs", headers=headers_b).json()
    assert all(
        entry.get("details", {}).get("email") != "owner@test.example.com"
        for entry in audit_b
    )


def test_fake_png_logo_and_bad_preview_rejected(client, auth_headers, store_and_account):
    # Disguised non-image file with .png extension must be rejected by PIL verify
    fake_png = client.post(
        "/api/v1/stores/current/logo",
        headers=auth_headers,
        files={"file": ("evil.png", b"not-a-real-png-binary", "image/png")},
    )
    assert fake_png.status_code == 422

    # Preview headers rejects non-CSV
    bad_preview = client.post(
        "/api/v1/reconciliation/preview-headers",
        headers=auth_headers,
        files={"file": ("script.js", b"alert(1)", "application/javascript")},
    )
    assert bad_preview.status_code == 422
