"""Pytest fixtures for isolated backend unit, integration, and security tests."""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "1000")
os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"

from app.core.database import Base, get_db
from app.main import create_app
from app.schemas.store import ReceivingAccountCreate, StoreCreate
from app.services.auth_service import ensure_owner_role_and_user
from app.services.store_service import create_or_get_store, create_receiving_account


@pytest.fixture()
def db_session(tmp_path):
    db_path = tmp_path / "test_paytrack.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session):
    app = create_app()

    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def owner_user(db_session: Session):
    return ensure_owner_role_and_user(
        db_session,
        email="owner@test.example.com",
        password="TestOwnerPassword!123",
        full_name="Test Owner",
    )


@pytest.fixture()
def auth_headers(client: TestClient, owner_user):
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "TestOwnerPassword!123"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def store_and_account(db_session: Session, owner_user):
    store = create_or_get_store(
        db_session,
        owner_id=owner_user.id,
        data=StoreCreate(
            name="Test Kirana Store",
            business_type="Grocery Store",
            demo_mode_enabled=True,
        ),
    )
    account = create_receiving_account(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=ReceivingAccountCreate(
            account_label="Mother Primary Account",
            account_holder_name="Lakshmi Devi",
            upi_id="lakshmidevi@okaxis",
            bank_name="Axis Bank",
            account_number_last4="4321",
            ifsc_code="UTIB0000123",
            is_verified=True,
            is_primary=True,
        ),
    )
    return store, account
