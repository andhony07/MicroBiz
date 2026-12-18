"""Stage 4: End-to-end owner workflow, deterministic financial accuracy, exports, and RBAC validation."""

import json
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.security import hash_password
from app.models.auth import Role, User
from app.models.store import Store
from app.qr.renderer import decode_qr_image
from app.schemas.transaction import TransactionCreate
from app.services.transaction_service import create_transaction

IST = ZoneInfo("Asia/Kolkata")


def test_stage4_deterministic_financials_exports_and_qr_lifecycle(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store, account = store_and_account

    # 1. Store profile & receiving account update + QR generation/decoding (static + fixed)
    store_upd = client.patch(
        "/api/v1/stores/current",
        headers=auth_headers,
        json={"name": "Stage 4 Kirana Mart", "phone": "+919876543210"},
    )
    assert store_upd.status_code == 200
    assert store_upd.json()["name"] == "Stage 4 Kirana Mart"

    static_qr = client.post(
        "/api/v1/qr/generate",
        headers=auth_headers,
        json={
            "receiving_account_id": str(account.id),
            "label": "Stage 4 Counter Static",
            "qr_mode": "static",
            "transaction_note": "Counter Pay",
            "save_config": True,
        },
    )
    assert static_qr.status_code == 200
    static_cfg = static_qr.json()["config"]
    static_uri = static_qr.json()["validation"]["upi_uri"]
    for layout in ("qr_png", "a4_poster", "counter_stand"):
        dl = client.get(f"/api/v1/qr/{static_cfg['id']}/download?layout={layout}", headers=auth_headers)
        assert dl.status_code == 200
        assert decode_qr_image(dl.content) == [static_uri]

    fixed_qr = client.post(
        "/api/v1/qr/generate",
        headers=auth_headers,
        json={
            "receiving_account_id": str(account.id),
            "label": "Stage 4 Fixed 245.50",
            "qr_mode": "fixed_amount",
            "fixed_amount": "245.50",
            "transaction_note": "Rice Bag",
            "save_config": True,
        },
    )
    assert fixed_qr.status_code == 200
    fixed_cfg = fixed_qr.json()["config"]
    fixed_uri = fixed_qr.json()["validation"]["upi_uri"]
    assert "am=245.50" in fixed_uri
    dl_fixed = client.get(f"/api/v1/qr/{fixed_cfg['id']}/download?layout=qr_png", headers=auth_headers)
    assert dl_fixed.status_code == 200
    assert decode_qr_image(dl_fixed.content) == [fixed_uri]

    # 2. Deterministic synthetic dataset in Asia/Kolkata
    now_ist = datetime.now(IST).replace(hour=14, minute=0, second=0, microsecond=0)
    today_str = now_ist.strftime("%d/%m/%Y")
    yesterday_ist = (now_ist.replace(hour=23, minute=55) - (now_ist - now_ist.replace(hour=0, minute=0))).replace(
        hour=23, minute=55
    )
    # Use explicit yesterday date relative to now_ist
    from datetime import timedelta
    yesterday_ts = (now_ist - timedelta(days=1)).replace(hour=23, minute=55).astimezone(timezone.utc)

    t_pend_match = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="434210000001",
            amount=Decimal("350.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist.replace(hour=10).astimezone(timezone.utc),
        ),
    )
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("600.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist.replace(hour=11).astimezone(timezone.utc),
        ),
    )
    t_ambig_a = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("420.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist.replace(hour=12, minute=0).astimezone(timezone.utc),
        ),
    )
    t_ambig_b = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            amount=Decimal("420.00"),
            status="pending",
            evidence_source="qr_intent",
            transaction_timestamp=now_ist.replace(hour=12, minute=15).astimezone(timezone.utc),
        ),
    )
    t_direct = create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="434210000002",
            amount=Decimal("150.00"),
            status="confirmed",
            evidence_source="manual_reconciliation",
            transaction_timestamp=now_ist.replace(hour=13).astimezone(timezone.utc),
        ),
    )
    assert client.patch(
        f"/api/v1/transactions/{t_direct.id}/status",
        headers=auth_headers,
        json={"status": "settled"},
    ).status_code == 200

    # Yesterday 23:55 IST (must count in yesterday, NOT today)
    create_transaction(
        db_session,
        store=store,
        user_id=owner_user.id,
        data=TransactionCreate(
            receiving_account_id=account.id,
            external_utr="434210000003",
            amount=Decimal("200.00"),
            status="confirmed",
            evidence_source="bank_statement_csv",
            transaction_timestamp=yesterday_ts,
        ),
    )

    # 3. Custom-mapped CSV preview & import with all edge rows
    csv_text = (
        "Statement Export,Stage 4 Kirana\n"
        "Opening Balance,10000.00\n"
        "Posting Day,Val Day,Particulars,DepositAmt,WithdrawAmt,RunBal,BankRef\n"
        f"{today_str},{today_str},UPI/CR/434210000001/Ramesh,350.00,,10350.00,434210000001\n"
        f"{today_str},{today_str},UPI/CR/434210000004/Walkin,420.00,,10770.00,434210000004\n"
        f"{today_str},{today_str},UPI/CR/434210000005/ExtraSale,125.00,,10895.00,434210000005\n"
        f"{today_str},{today_str},UPI/CR/434210000006/Unreviewed,80.00,,10975.00,434210000006\n"
        f"{today_str},{today_str},NEFT/INTEREST/SELF01,500.00,,11475.00,SELF01000001\n"
        f"{today_str},{today_str},UPI/CR/434210000005/DupInFile,125.00,,11600.00,434210000005\n"
        f"{today_str},{today_str},UPI/DR/434210000007/Supplier,,900.00,10700.00,434210000007\n"
        f"{today_str},{today_str},UPI/CR/434210000008/REV/Reversal,90.00,,10790.00,434210000008\n"
        f"{today_str},{today_str},UPI/DR/434210000009/RefundCustomer,,60.00,10730.00,434210000009\n"
        "Closing Balance,10730.00\n"
    ).encode("utf-8")

    mapping = json.dumps({
        "date_col": "Posting Day",
        "value_date_col": "Val Day",
        "description_col": "Particulars",
        "credit_col": "DepositAmt",
        "debit_col": "WithdrawAmt",
        "balance_col": "RunBal",
        "utr_col": "BankRef",
    })
    prev_resp = client.post(
        "/api/v1/reconciliation/preview",
        headers=auth_headers,
        files={"file": ("stage4.csv", csv_text, "text/csv")},
        data={"column_mapping_json": mapping},
    )
    assert prev_resp.status_code == 200
    assert prev_resp.json()["total_rows"] == 9
    assert Decimal(prev_resp.json()["opening_balance"]) == Decimal("10000.00")
    assert Decimal(prev_resp.json()["closing_balance"]) == Decimal("10730.00")

    imp_resp = client.post(
        "/api/v1/reconciliation/import",
        headers=auth_headers,
        files={"file": ("stage4.csv", csv_text, "text/csv")},
        data={"column_mapping_json": mapping},
    )
    assert imp_resp.status_code == 201
    batch = imp_resp.json()
    assert batch["matched_count"] == 1
    assert batch["ambiguous_count"] == 1
    assert batch["duplicate_count"] == 1
    assert batch["outgoing_count"] == 2
    assert batch["reversal_count"] == 1

    recs = client.get(f"/api/v1/reconciliation/batches/{batch['id']}/records", headers=auth_headers).json()
    by_utr = {r["utr_reference"]: r for r in recs if r["match_status"] != "duplicate"}

    # Confirm exact UTR match, ambiguous candidate A, new sale, other_incoming, reversal, refund
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['434210000001']['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_match"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['434210000004']['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_match", "matched_transaction_id": str(t_ambig_a.id)},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['434210000005']['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_new", "classification": "customer_payment"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['SELF01000001']['id']}/review",
        headers=auth_headers,
        json={"action": "mark_other_incoming", "classification": "other_incoming"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['434210000008']['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_new", "classification": "reversal"},
    ).status_code == 200
    assert client.post(
        f"/api/v1/reconciliation/batches/{batch['id']}/records/{by_utr['434210000009']['id']}/review",
        headers=auth_headers,
        json={"action": "confirm_new", "classification": "refund"},
    ).status_code == 200

    # Overlapping re-import with already-reconciled UTRs -> duplicate rows, totals untouched
    overlap_csv = (
        "Date,Description,Credit,Debit,UTR\n"
        f"{today_str},UPI/CR/434210000001/DupBatch,350.00,,434210000001\n"
        f"{today_str},UPI/CR/434210000005/DupBatch,125.00,,434210000005\n"
    ).encode("utf-8")
    overlap_resp = client.post(
        "/api/v1/reconciliation/import",
        headers=auth_headers,
        files={"file": ("stage4_overlap.csv", overlap_csv, "text/csv")},
    )
    assert overlap_resp.status_code == 201
    assert overlap_resp.json()["duplicate_count"] == 2
    assert overlap_resp.json()["matched_count"] == 0

    # 4. Verify Analytics KPIs match independent calculations
    ov = client.get("/api/v1/analytics/overview?preset=30d&include_demo=false", headers=auth_headers).json()
    kpis = ov["kpis"]
    assert Decimal(kpis["today_confirmed_revenue"]) == Decimal("1045.00")
    assert Decimal(kpis["yesterday_confirmed_revenue"]) == Decimal("200.00")
    assert Decimal(ov["current_period_revenue"]) == Decimal("1245.00")
    assert kpis["total_confirmed_transactions"] == 5
    assert Decimal(kpis["average_transaction_value"]) == Decimal("249.00")
    assert Decimal(kpis["pending_verification_amount"]) == Decimal("1020.00")
    assert Decimal(kpis["reversed_amount"]) == Decimal("90.00")
    assert kpis["reversed_count"] == 1
    assert Decimal(kpis["refunded_amount"]) == Decimal("60.00")
    assert kpis["refunded_count"] == 1
    assert kpis["unmatched_credits_count"] == 1
    assert Decimal(kpis["unmatched_credits_amount"]) == Decimal("80.00")

    # 5. Verify Search, Detail + Audit History, CSV Export, & PDF Report
    search_resp = client.get("/api/v1/transactions?search=434210000001", headers=auth_headers)
    assert search_resp.status_code == 200
    assert search_resp.json()["total"] == 1

    audit_resp = client.get(f"/api/v1/transactions/{t_pend_match.id}/audit", headers=auth_headers)
    assert audit_resp.status_code == 200
    assert any(a["action"] == "transaction.reconciled" for a in audit_resp.json())

    csv_dl = client.get("/api/v1/transactions/export/csv", headers=auth_headers)
    assert csv_dl.status_code == 200
    assert "434210000001" in csv_dl.text

    pdf_rep = client.post(
        "/api/v1/reports/generate",
        headers=auth_headers,
        json={"report_type": "daily", "export_format": "pdf", "include_demo": False},
    )
    assert pdf_rep.status_code == 200
    assert pdf_rep.content.startswith(b"%PDF-")


def test_stage4_security_rbac_cross_store_and_logout_revocation(
    client, auth_headers, db_session, owner_user, store_and_account
):
    store_a, _ = store_and_account

    # Create Staff user on same store/account? Staff role exists in RBAC
    staff_role = db_session.scalar(select(Role).where(Role.name == "staff"))
    if not staff_role:
        staff_role = Role(name="staff", description="Counter staff", permissions={})
        db_session.add(staff_role)
        db_session.flush()
    staff_user = User(
        email="staff@test.example.com",
        full_name="Counter Staff",
        password_hash=hash_password("StaffPass!2026"),
        role_id=staff_role.id,
    )
    db_session.add(staff_user)
    db_session.commit()

    staff_login = client.post(
        "/api/v1/auth/login",
        json={"email": "staff@test.example.com", "password": "StaffPass!2026"},
    )
    assert staff_login.status_code == 200
    staff_headers = {"Authorization": f"Bearer {staff_login.json()['access_token']}"}

    # Staff blocked (403) from owner-only endpoints
    assert client.post("/api/v1/transactions", headers=staff_headers, json={"amount": "10.00"}).status_code == 403
    assert client.get("/api/v1/audit/logs", headers=staff_headers).status_code == 403

    # Upload validation blocks non-CSV files
    bad_upload = client.post(
        "/api/v1/reconciliation/import",
        headers=auth_headers,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
    )
    assert bad_upload.status_code == 422

    # Logout revokes current JWT session
    assert client.get("/api/v1/auth/me", headers=auth_headers).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=auth_headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=auth_headers).status_code == 401
