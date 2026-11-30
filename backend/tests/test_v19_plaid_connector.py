"""v1.9.0 tests: Plaid Link, Encrypted Config, Account Reconciliation, Incremental Sync & ITEM_LOGIN_REQUIRED."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.plaid_service import PlaidItemLoginRequired
from tests.conftest import init_and_get_csrf


class FakePlaidTransport:
    def __init__(self) -> None:
        self.fail_login_required = False
        self.calls: list[str] = []

    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(f"{env}:{path}")
        if self.fail_login_required and path in ("/accounts/get", "/transactions/sync"):
            raise PlaidItemLoginRequired("Login credentials expired")
        if path == "/link/token/create":
            return {"link_token": "link-sandbox-synthetic-123", "expiration": "2026-12-31T00:00:00Z"}
        if path == "/item/public_token/exchange":
            return {"access_token": "access-sandbox-synthetic-tok", "item_id": "item-synthetic-001"}
        if path == "/accounts/get":
            return {
                "accounts": [
                    {
                        "account_id": "plaid_chk_1",
                        "name": "Chase Checking",
                        "mask": "4321",
                        "type": "depository",
                        "subtype": "checking",
                        "balances": {"current": 5250.50, "iso_currency_code": "USD"},
                    },
                    {
                        "account_id": "plaid_inv_2",
                        "name": "Schwab Brokerage",
                        "mask": "8888",
                        "type": "investment",
                        "subtype": "brokerage",
                        "balances": {"current": 25000.00, "iso_currency_code": "USD"},
                    },
                ]
            }
        if path == "/transactions/sync":
            return {
                "added": [
                    {
                        "transaction_id": "ptx_1",
                        "account_id": "plaid_chk_1",
                        "amount": 45.25,  # Plaid positive = outflow -> Fin -4525
                        "date": "2026-11-15",
                        "name": "WHOLE FOODS MARKET",
                        "merchant_name": "Whole Foods",
                        "pending": False,
                        "personal_finance_category": {"primary": "FOOD_AND_DRINK"},
                    },
                    {
                        "transaction_id": "ptx_2",
                        "account_id": "plaid_chk_1",
                        "amount": -3500.00,  # Plaid negative = inflow -> Fin +350000
                        "date": "2026-11-01",
                        "name": "ACME PAYROLL",
                        "pending": False,
                        "personal_finance_category": {"primary": "INCOME"},
                    },
                ],
                "modified": [],
                "removed": [],
                "next_cursor": "cursor-v2",
                "has_more": False,
            }
        if path == "/investments/holdings/get":
            return {
                "securities": [{"security_id": "sec_vti", "ticker_symbol": "VTI", "name": "Vanguard Total Stock", "type": "etf"}],
                "holdings": [
                    {
                        "account_id": "plaid_inv_2",
                        "security_id": "sec_vti",
                        "quantity": 100,
                        "institution_price": 250.00,
                        "institution_value": 25000.00,
                        "cost_basis": 20000.00,
                    }
                ],
            }
        return {}


def test_v19_plaid_config_link_reconcile_sync_and_reauth(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v19_vault", deployment_mode="local")
    app = create_app(settings)
    fake_plaid = FakePlaidTransport()
    app.state.plaid_transport = fake_plaid

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Existing checking account ending in 4321 with prior balance
        existing_chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Existing Chase Checking",
                "mask_last4": "4321",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 400_000,
                "visibility": "household",
            },
        ).json()

        # 1. Config save/read masks client_id and never returns secret
        put_cfg = c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        assert put_cfg.status_code == 200
        cfg = put_cfg.json()
        assert cfg["configured"] is True
        assert "secret" not in cfg
        assert cfg["client_id_masked"].startswith("synt")
        assert cfg["max_trial_items"] == 10

        # Read-only product guard
        bad_lt = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"products": ["payment_initiation"]},
        )
        assert bad_lt.status_code == 422

        # 2. Link token -> Exchange -> Discovers 2 accounts (matches 4321 to existing_chk, flags 8888 as new)
        lt = c.post("/api/v1/plaid/link-token", headers={"X-CSRF-Token": csrf}, json={})
        assert lt.status_code == 200
        assert lt.json()["link_token"] == "link-sandbox-synthetic-123"

        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "public-sandbox-synthetic", "institution_name": "Chase & Schwab", "institution_id": "chase"},
        )
        assert ex.status_code == 201, ex.text
        ex_json = ex.json()
        conn_id = ex_json["connection"]["id"]
        by_pid = {d["plaid_account_id"]: d for d in ex_json["discovered_accounts"]}
        assert by_pid["plaid_chk_1"]["suggested_existing_account_id"] == existing_chk["id"]
        assert by_pid["plaid_inv_2"]["suggested_existing_account_id"] is None

        # 3. Finalize: link_existing for 4321 + create_new for 8888
        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={
                "mappings": [
                    {"plaid_account_id": "plaid_chk_1", "action": "link_existing", "existing_account_id": existing_chk["id"]},
                    {"plaid_account_id": "plaid_inv_2", "action": "create_new", "visibility": "household"},
                ]
            },
        )
        assert fin.status_code == 200, fin.text
        fj = fin.json()
        assert fj["linked_count"] == 1
        assert fj["created_count"] == 1
        assert fj["sync_result"]["txns_added"] == 2

        # Verify transactions have inverted signs & real categories
        txs = c.get(f"/api/v1/transactions?account_id={existing_chk['id']}").json()["items"]
        by_desc = {t["description_raw"]: t for t in txs}
        assert by_desc["WHOLE FOODS MARKET"]["amount_minor"] == -4525
        assert by_desc["WHOLE FOODS MARKET"]["category_id"] is not None
        assert by_desc["ACME PAYROLL"]["amount_minor"] == 350_000

        # Verify holdings ingested
        holdings = c.get("/api/v1/portfolio/holdings?scope=household").json()["holdings"]
        assert any(h["symbol"] == "VTI" and h["market_value_minor"] == 2_500_000 for h in holdings)

        # 4. Idempotent re-sync produces 0 duplicate txns
        resync = c.post(f"/api/v1/connections/{conn_id}/sync", headers={"X-CSRF-Token": csrf})
        assert resync.status_code == 200
        assert resync.json()["txns_added"] == 0

        # 5. ITEM_LOGIN_REQUIRED maps cleanly to needs_reauth while preserving accounts
        fake_plaid.fail_login_required = True
        reauth_sync = c.post(f"/api/v1/connections/{conn_id}/sync", headers={"X-CSRF-Token": csrf})
        assert reauth_sync.status_code == 200
        assert reauth_sync.json()["status"] == "needs_reauth"
        assert len(c.get("/api/v1/accounts?scope=household").json()["accounts"]) == 2
        fake_plaid.fail_login_required = False

        # 6. Dual-secret preservation: save production secret, then switch back to sandbox with secret=""
        prod_cfg = c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_prod_secret", "env": "production"},
        )
        assert prod_cfg.status_code == 200
        assert prod_cfg.json()["has_sandbox_secret"] is True
        assert prod_cfg.json()["has_production_secret"] is True

        sw_back = c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "", "secret": "", "env": "sandbox"},
        )
        assert sw_back.status_code == 200
        assert sw_back.json()["env"] == "sandbox"
        assert sw_back.json()["has_sandbox_secret"] is True
        assert sw_back.json()["has_production_secret"] is True

        # 7. Archive-instead-of-delete preserves Plaid token, and /remap restores it
        arch = c.delete(f"/api/v1/connections/{conn_id}", headers={"X-CSRF-Token": csrf})
        assert arch.status_code == 200
        conns_after_arch = c.get("/api/v1/connections").json()["connections"]
        assert next(x for x in conns_after_arch if x["id"] == conn_id)["status"] == "archived"

        remap = c.post(f"/api/v1/plaid/connections/{conn_id}/remap", headers={"X-CSRF-Token": csrf})
        assert remap.status_code == 200, remap.text
        assert remap.json()["connection"]["status"] == "healthy"
        assert len(remap.json()["discovered_accounts"]) == 2

        # 8. Permanent delete hard-deletes
        perm = c.delete(f"/api/v1/connections/{conn_id}?permanent=true", headers={"X-CSRF-Token": csrf})
        assert perm.status_code == 200
        assert not any(x["id"] == conn_id for x in c.get("/api/v1/connections").json()["connections"])


def test_plaid_per_profile_isolation_and_trial_counts(test_settings: Settings) -> None:
    app = create_app(test_settings)
    fake = FakePlaidTransport()
    app.state.plaid_transport = fake

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        me_a = c.get("/api/v1/auth/me").json()
        alex_id = me_a["user"]["id"]

        # Partner A configures their own Plaid account and connects 1 Item
        cfg_a = c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf_a},
            json={"client_id": "client_partner_a", "secret": "secret-partner-a", "env": "sandbox"},
        )
        assert cfg_a.status_code == 200, cfg_a.text
        assert cfg_a.json()["configured"] is True
        assert cfg_a.json()["client_id_masked"] == "clie...er_a"
        assert cfg_a.json()["owner_display_name"]

        ex_a = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf_a},
            json={"public_token": "public-sandbox-a", "institution_name": "Chase A", "institution_id": "ins_a"},
        )
        assert ex_a.status_code == 201, ex_a.text
        assert c.get("/api/v1/plaid/config").json()["item_count"] == 1

        # Enroll Partner B (Sam) and switch to Sam's session
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-passphrase-456",
                "role": "partner",
            },
        )
        assert m_res.status_code == 201, m_res.text
        sam_id = m_res.json()["member"]["id"]

        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        unlock_b = c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        assert unlock_b.status_code == 200, unlock_b.text
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Partner B starts with an unconfigured Plaid profile and 0 Trial Items
        cfg_b0 = c.get("/api/v1/plaid/config").json()
        assert cfg_b0["configured"] is False
        assert cfg_b0["item_count"] == 0
        assert cfg_b0["has_sandbox_secret"] is False
        assert cfg_b0["owner_display_name"] == "Sam"

        # Partner B configures their own independent Plaid account and connects 1 Item
        cfg_b1 = c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf_b},
            json={"client_id": "client_partner_b", "secret": "secret-partner-b", "env": "production"},
        )
        assert cfg_b1.status_code == 200, cfg_b1.text
        assert cfg_b1.json()["configured"] is True
        assert cfg_b1.json()["client_id_masked"] == "clie...er_b"
        assert cfg_b1.json()["env"] == "production"
        assert cfg_b1.json()["has_production_secret"] is True
        assert cfg_b1.json()["has_sandbox_secret"] is False

        ex_b = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf_b},
            json={"public_token": "public-prod-b", "institution_name": "Bank B", "institution_id": "ins_b"},
        )
        assert ex_b.status_code == 201, ex_b.text
        assert c.get("/api/v1/plaid/config").json()["item_count"] == 1

        # Partner A's config & item_count remain isolated and intact
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_b})
        unlock_a = c.post("/api/v1/vault/unlock", json={"user_id": alex_id, "passphrase": "alex-passphrase-123"})
        assert unlock_a.status_code == 200, unlock_a.text
        cfg_a_after = c.get("/api/v1/plaid/config").json()
        assert cfg_a_after["configured"] is True
        assert cfg_a_after["client_id_masked"] == "clie...er_a"
        assert cfg_a_after["env"] == "sandbox"
        assert cfg_a_after["has_sandbox_secret"] is True
        assert cfg_a_after["has_production_secret"] is False
        assert cfg_a_after["item_count"] == 1


def test_plaid_legacy_schema_migration_preserves_owner_keys(tmp_path: Path) -> None:
    import os
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from app.db.migrate import ensure_schema
    from app.db.models import Base, Household, User
    from app.db.repository import ViewerContext
    from app.security.crypto import encrypt_connection_secret
    from app.services.plaid_service import get_plaid_config, load_plaid_credentials

    db_path = tmp_path / "legacy_plaid.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)

    hh_id = "hh-legacy-1"
    user_id = "user-legacy-1"
    rec_id = "plaid-cfg-legacy-1"
    dek = os.urandom(32)

    with Session(engine) as db:
        db.add(Household(id=hh_id, name="Legacy Household", base_currency="USD"))
        db.add(
            User(
                id=user_id,
                household_id=hh_id,
                email="legacy@example.com",
                display_name="Legacy Owner",
                password_hash="synthetic-hash",
                role="owner",
            )
        )
        db.commit()

    # Replace plaid_configs with the v1.9.0 table DDL (no owner_user_id, UNIQUE(household_id))
    blob, nonce = encrypt_connection_secret(
        dek,
        rec_id,
        "plaid_config",
        hh_id,
        {
            "client_id": "legacy_cid_1234",
            "env": "sandbox",
            "secrets": {"sandbox": "legacy-sbx-secret"},
            "secret": "legacy-sbx-secret",
        },
    )
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE plaid_configs"))
        conn.execute(
            text(
                """
                CREATE TABLE plaid_configs (
                    id VARCHAR(36) NOT NULL PRIMARY KEY,
                    household_id VARCHAR(36) NOT NULL UNIQUE REFERENCES households(id) ON DELETE CASCADE,
                    env VARCHAR(24) NOT NULL,
                    client_id_masked VARCHAR(64) NOT NULL,
                    encrypted_secret_blob BLOB NOT NULL,
                    nonce BLOB NOT NULL,
                    updated_at VARCHAR(40) NOT NULL
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO plaid_configs (id, household_id, env, client_id_masked, encrypted_secret_blob, nonce, updated_at)
                VALUES (:id, :hh, 'sandbox', 'lega...1234', :blob, :nonce, '2026-11-28T00:00:00Z')
                """
            ),
            {"id": rec_id, "hh": hh_id, "blob": blob, "nonce": nonce},
        )

    changes = ensure_schema(engine)
    assert "plaid_configs.owner_user_id" in changes

    with Session(engine) as db:
        ctx = ViewerContext(user_id=user_id, household_id=hh_id, session_id="sess-legacy-1")
        cfg = get_plaid_config(db, ctx, dek=dek)
        assert cfg["configured"] is True
        assert cfg["has_sandbox_secret"] is True
        assert cfg["client_id_masked"] == "lega...1234"
        assert cfg["owner_display_name"] == "Legacy Owner"

        creds = load_plaid_credentials(db, ctx, dek)
        assert creds == {"client_id": "legacy_cid_1234", "secret": "legacy-sbx-secret", "env": "sandbox"}


def test_plaid_institution_id_normalization_and_custom_fallback(test_settings: Settings) -> None:
    app = create_app(test_settings)
    fake = FakePlaidTransport()
    app.state.plaid_transport = fake

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )

        # 1. Known institution (Chase / ins_56) -> canonical "chase"
        ex_chase = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-chase", "institution_name": "Chase", "institution_id": "ins_56"},
        )
        assert ex_chase.status_code == 201, ex_chase.text
        assert ex_chase.json()["connection"]["institution_id"] == "chase"

        # 2. Unrecognized Sandbox institution -> "custom" + custom_institution_name preserved on created account
        ex_platypus = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-platypus", "institution_name": "First Platypus Bank", "institution_id": "ins_109508"},
        )
        assert ex_platypus.status_code == 201, ex_platypus.text
        p_json = ex_platypus.json()
        assert p_json["connection"]["institution_id"] == "custom"
        assert p_json["connection"]["display_name"] == "First Platypus Bank"

        fin = c.post(
            f"/api/v1/plaid/connections/{p_json['connection']['id']}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={
                "mappings": [
                    {"plaid_account_id": "plaid_chk_1", "action": "create_new", "visibility": "household"},
                ]
            },
        )
        assert fin.status_code == 200, fin.text
        accts = c.get("/api/v1/accounts").json()["accounts"]
        platypus_acc = next(a for a in accts if a["name"] == "Chase Checking")
        assert platypus_acc["institution_id"] == "custom"
        assert platypus_acc["custom_institution_name"] == "First Platypus Bank"


def test_plaid_institution_logo_fetch_validation_and_propagation(test_settings: Settings) -> None:
    import base64

    # Minimal valid 1x1 PNG (synthetic) and malicious SVG payload
    png_1x1 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
        b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    png_b64 = base64.b64encode(png_1x1).decode("ascii")
    svg_b64 = base64.b64encode(b"<svg><script>alert(1)</script></svg>").decode("ascii")

    class LogoPlaidTransport(FakePlaidTransport):
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/institutions/get_by_id":
                iid = payload.get("institution_id")
                if iid == "ins_56":
                    return {"institution": {"institution_id": iid, "name": "Chase", "logo": png_b64}}
                if iid == "ins_bad_svg":
                    return {"institution": {"institution_id": iid, "name": "Bad Bank", "logo": svg_b64}}
                return {"institution": {"institution_id": iid, "name": "Unknown"}}
            return super().post_json(env, path, payload)

    app = create_app(test_settings)
    app.state.plaid_transport = LogoPlaidTransport()

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )

        # 1. Valid PNG logo is stored on connection, propagated to account, and returned in accounts + transactions
        ex_ok = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-ok", "institution_name": "Chase", "institution_id": "ins_56"},
        )
        assert ex_ok.status_code == 201, ex_ok.text
        conn_ok = ex_ok.json()["connection"]
        expected_url = f"data:image/png;base64,{png_b64}"
        assert conn_ok["logo_data_url"] == expected_url

        conns = c.get("/api/v1/connections").json()["connections"]
        assert next(x for x in conns if x["id"] == conn_ok["id"])["logo_data_url"] == expected_url

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_ok['id']}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "plaid_chk_1", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text

        accts = c.get("/api/v1/accounts").json()["accounts"]
        chk_acc = next(a for a in accts if a["name"] == "Chase Checking")
        assert chk_acc["logo_data_url"] == expected_url

        txs = c.get(f"/api/v1/transactions?account_id={chk_acc['id']}").json()["items"]
        assert len(txs) >= 1
        assert txs[0]["account_logo_data_url"] == expected_url

        # 2. Non-PNG/SVG base64 payload is safely rejected (logo_data_url is None) without failing exchange
        ex_bad = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-bad", "institution_name": "Bad Bank", "institution_id": "ins_bad_svg"},
        )
        assert ex_bad.status_code == 201, ex_bad.text
        assert ex_bad.json()["connection"]["logo_data_url"] is None


def test_plaid_ins11_schwab_vs_ins1_bofa_normalization() -> None:
    from app.services.plaid_service import normalize_institution_id

    assert normalize_institution_id("ins_11", "Charles Schwab") == "schwab"
    assert normalize_institution_id("ins_1", "Bank of America") == "bofa"
    assert normalize_institution_id("ins_11", None) == "schwab"
    assert normalize_institution_id("ins_1", None) == "bofa"


def test_plaid_investments_consent_link_token_and_consent_needed_sync(tmp_path: Path) -> None:
    from app.errors import ApiError

    class ConsentPlaidTransport(FakePlaidTransport):
        def __init__(self) -> None:
            super().__init__()
            self.link_payloads: list[dict[str, Any]] = []

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/link/token/create":
                self.link_payloads.append(dict(payload))
            if path == "/investments/holdings/get":
                raise ApiError(
                    "CONNECTOR_ERROR",
                    "Plaid error (ADDITIONAL_CONSENT_REQUIRED): investments consent required",
                    status_code=502,
                )
            return super().post_json(env, path, payload)

    settings = Settings(data_dir=tmp_path / "v201_consent", deployment_mode="local")
    app = create_app(settings)
    transport = ConsentPlaidTransport()
    app.state.plaid_transport = transport

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )

        # 1. New connection link-token includes optional_products: ["investments", "liabilities"]
        lt_new = c.post("/api/v1/plaid/link-token", headers={"X-CSRF-Token": csrf}, json={})
        assert lt_new.status_code == 200
        assert transport.link_payloads[-1]["products"] == ["transactions"]
        assert transport.link_payloads[-1]["optional_products"] == ["investments", "liabilities"]

        # 2. Exchange + finalize brokerage connection (holdings/get raises ADDITIONAL_CONSENT_REQUIRED)
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-schwab", "institution_name": "Charles Schwab", "institution_id": "ins_11"},
        )
        assert ex.status_code == 201
        conn_id = ex.json()["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "plaid_inv_2", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text
        sync_res = fin.json()["sync_result"]
        assert sync_res["investments_consent_needed"] is True
        assert sync_res["holdings_synced"] == 0

        conns = c.get("/api/v1/connections").json()["connections"]
        conn_dto = next(x for x in conns if x["id"] == conn_id)
        assert "Grant Holdings" in conn_dto["status_message"]

        # 3. Update Mode link-token for brokerage includes additional_consented_products: ["investments"]
        lt_reauth = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id},
        )
        assert lt_reauth.status_code == 200
        assert "access_token" in transport.link_payloads[-1]
        assert "investments" in transport.link_payloads[-1]["additional_consented_products"]
