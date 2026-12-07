"""Security tests: auth, RBAC, lockout, session revocation, secret redaction, upload validation."""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.auth import Role, User


def test_security_headers_and_auth_lockout(client, owner_user):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers["X-Content-Type-Options"] == "nosniff"
    assert health.headers["X-Frame-Options"] == "DENY"

    # Trigger lockout with 5 failed login attempts
    for _ in range(5):
        r = client.post(
            "/api/v1/auth/login",
            json={"email": "owner@test.example.com", "password": "WrongPassword!"},
        )
        assert r.status_code == 401

    locked = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "TestOwnerPassword!123"},
    )
    assert locked.status_code == 401
    assert "locked" in locked.json()["error"]["message"].lower()


def test_session_revocation_and_refresh_rotation(client, owner_user):
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "TestOwnerPassword!123"},
    )
    tokens = login_resp.json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200

    # Logout revokes access token
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401

    # Refresh token rotation
    ref_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert ref_resp.status_code == 200
    # Reusing old refresh token must fail
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reuse.status_code == 401


def test_rbac_blocks_staff_from_owner_routes(client, db_session, owner_user):
    staff_role = db_session.scalar(select(Role).where(Role.name == "staff"))
    staff_user = User(
        email="staff@test.example.com",
        full_name="Staff Member",
        password_hash=hash_password("StaffPassword!123"),
        role_id=staff_role.id,
        is_active=True,
    )
    db_session.add(staff_user)
    db_session.commit()

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@test.example.com", "password": "StaffPassword!123"},
    )
    staff_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    resp = client.get("/api/v1/stores/current", headers=staff_headers)
    assert resp.status_code == 403


def test_secret_redaction_and_malicious_file_upload(client, auth_headers, store_and_account):
    # Configure provider secret and verify raw secret is never returned
    cfg_resp = client.put(
        "/api/v1/providers/configure",
        headers=auth_headers,
        json={
            "provider_code": "bank_api",
            "status": "active",
            "secrets": {"client_secret": "super-secret-bank-token-9876"},
        },
    )
    assert cfg_resp.status_code == 200
    body_text = cfg_resp.text
    assert "super-secret-bank-token-9876" not in body_text
    assert "9876" in body_text

    # Reject non-CSV executable upload
    bad_upload = client.post(
        "/api/v1/reconciliation/import",
        headers=auth_headers,
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert bad_upload.status_code == 422
