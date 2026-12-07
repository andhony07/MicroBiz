"""Integration & security tests for receiving account editing, verification invalidation, and QR refresh."""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.qr_report_audit import AuditLog
from app.schemas.store import StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store


def test_owner_edit_receiving_account_invalidates_verification_and_updates_qr(
    client, db_session, auth_headers, store_and_account
):
    store, account = store_and_account
    assert account.is_verified is True

    # 1. Invalid UPI ID rejected
    bad_resp = client.patch(
        f"/api/v1/stores/current/accounts/{account.id}",
        headers=auth_headers,
        json={"upi_id": "invalid-upi-format"},
    )
    assert bad_resp.status_code == 422

    # 2. Forging is_verified=True while changing UPI ID rejected
    forge_resp = client.patch(
        f"/api/v1/stores/current/accounts/{account.id}",
        headers=auth_headers,
        json={"upi_id": "newname@okicici", "is_verified": True},
    )
    assert forge_resp.status_code == 422

    # 3. Changing only account_label preserves is_verified=True
    label_resp = client.patch(
        f"/api/v1/stores/current/accounts/{account.id}",
        headers=auth_headers,
        json={"account_label": "Renamed Counter Account"},
    )
    assert label_resp.status_code == 200
    assert label_resp.json()["is_verified"] is True
    assert label_resp.json()["account_label"] == "Renamed Counter Account"

    # 4. Changing UPI ID & beneficiary name persists and revokes is_verified
    edit_resp = client.patch(
        f"/api/v1/stores/current/accounts/{account.id}",
        headers=auth_headers,
        json={
            "account_holder_name": "Lakshmi Devi Updated",
            "upi_id": "  lakshmi.updated@okicici  ",
            "bank_name": "ICICI Bank",
        },
    )
    assert edit_resp.status_code == 200
    body = edit_resp.json()
    assert body["upi_id"] == "lakshmi.updated@okicici"
    assert body["account_holder_name"] == "Lakshmi Devi Updated"
    assert body["is_verified"] is False

    # 5. Re-fetch confirms persistence
    list_resp = client.get("/api/v1/stores/current/accounts", headers=auth_headers)
    assert list_resp.status_code == 200
    fetched = next(a for a in list_resp.json() if a["id"] == str(account.id))
    assert fetched["upi_id"] == "lakshmi.updated@okicici"
    assert fetched["is_verified"] is False

    # 6. Audit log recorded
    audit = db_session.scalar(
        select(AuditLog)
        .where(
            AuditLog.store_id == store.id,
            AuditLog.action == "receiving_account.updated",
            AuditLog.resource_id == str(account.id),
        )
        .order_by(AuditLog.created_at.desc())
    )
    assert audit is not None
    assert audit.details["verification_invalidated"] is True
    assert "upi_id" in audit.details["updated_fields"]

    # 7. New QR uses updated UPI ID and warns about unverified account
    qr_resp = client.post(
        "/api/v1/qr/generate",
        headers=auth_headers,
        json={
            "receiving_account_id": str(account.id),
            "label": "Updated Counter QR",
            "qr_mode": "static",
            "transaction_note": "Grocery",
            "save_config": True,
        },
    )
    assert qr_resp.status_code == 200
    validation = qr_resp.json()["validation"]
    assert "pa=lakshmi.updated%40okicici" in validation["upi_uri"]
    assert any("not marked verified" in w.lower() or "not yet marked verified" in w.lower() for w in validation["warnings"])


def test_cross_tenant_and_staff_cannot_edit_receiving_account(
    client, db_session, owner_user, store_and_account
):
    _, account = store_and_account

    # Staff cannot edit
    staff_role = db_session.scalar(select(Role).where(Role.name == "staff"))
    staff = User(
        email="staffedit@test.example.com",
        full_name="Staff",
        password_hash=hash_password("StaffPass!123"),
        role_id=staff_role.id,
        is_active=True,
    )
    db_session.add(staff)
    db_session.commit()

    staff_tok = client.post(
        "/api/v1/auth/login",
        json={"email": "staffedit@test.example.com", "password": "StaffPass!123"},
    ).json()["access_token"]
    assert (
        client.patch(
            f"/api/v1/stores/current/accounts/{account.id}",
            headers={"Authorization": f"Bearer {staff_tok}"},
            json={"account_label": "Hacked"},
        ).status_code
        == 403
    )

    # Another store owner cannot edit Store A's account
    owner_b = ensure_owner_role_and_user(
        db_session,
        email="ownerb_edit@test.example.com",
        password="OwnerBPass!123",
        full_name="Owner B",
    )
    create_or_get_store(
        db_session,
        owner_id=owner_b.id,
        data=StoreCreate(name="Store B", business_type="Grocery Store"),
    )
    tok_b = client.post(
        "/api/v1/auth/login",
        json={"email": "ownerb_edit@test.example.com", "password": "OwnerBPass!123"},
    ).json()["access_token"]
    assert (
        client.patch(
            f"/api/v1/stores/current/accounts/{account.id}",
            headers={"Authorization": f"Bearer {tok_b}"},
            json={"account_label": "Cross Tenant"},
        ).status_code
        == 404
    )
