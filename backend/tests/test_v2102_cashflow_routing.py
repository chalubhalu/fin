"""v2.10.2 tests: Owner-aware investment matching, per-tx brokerage transfer dedup, and no 'Income' expense node."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_owner_aware_my529_routing_brokerage_transfer_dedup_and_no_income_expense_node(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2102_routing", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()

        # Partner's my529 created FIRST, User's my529 created SECOND
        partner_529 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "Partner my529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()
        user_529 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "Alex my529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()

        brk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()

        # Assign partner_529 to a different owner_user_id so chk (owned by Alex) prefers user_529
        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO users (id, household_id, email, display_name, password_hash, role, created_at) "
                     "SELECT 'partner-u2', id, 'partner@example.com', 'Partner', 'x', 'member', '2026-01-01T00:00:00Z' FROM households LIMIT 1")
            )
            conn.execute(
                text("UPDATE accounts SET owner_user_id = 'partner-u2' WHERE id = :pid"),
                {"pid": partner_529["id"]},
            )

        def _post_csv(acc_id: str, csv_text: str) -> None:
            prev = c.post(
                "/api/v1/imports/preview",
                headers={"X-CSRF-Token": csrf},
                files={"file": ("txs.csv", csv_text.encode("utf-8"), "text/csv")},
                data={"account_id": acc_id, "preset_id": "stanford_fcu"},
            )
            assert prev.status_code == 200, prev.text
            commit = c.post(
                "/api/v1/imports/commit",
                headers={"X-CSRF-Token": csrf},
                json={"preview_token": prev.json()["preview_token"]},
            )
            assert commit.status_code == 201, commit.text

        # Checking: +$10k Payroll, -$1k ACH Withdrawal MY529, -$2k Transfer out to Brokerage, -$500 outflow categorized as "Income"
        _post_csv(
            chk["id"],
            "Date,Description,Amount\n"
            "2026-08-01,GUSTO PAYROLL DIRECT DEP,10000.00\n"
            "2026-08-05,ACH Withdrawal MY529,-1000.00\n"
            "2026-08-10,Transfer out to Brokerage,-2000.00\n"
            "2026-08-15,State Tax Adjustment,-500.00\n",
        )
        # Brokerage already has ANOTHER positive transaction ($500 deposit on 2026-08-20) -> must NOT lock out the $2k Checking transfer!
        _post_csv(
            brk["id"],
            "Date,Description,Amount\n"
            "2026-08-20,Wire Contribution,500.00\n",
        )

        # Categorize the -$500 outflow under "Income" (group_type="income")
        cats_resp = c.get("/api/v1/categories").json()
        cats = cats_resp.get("categories", cats_resp) if isinstance(cats_resp, dict) else cats_resp
        inc_cat = next((x for x in cats if x["name"].lower() == "income" and x["group_type"] == "income"), None)
        if inc_cat is None:
            with engine.begin() as conn:
                conn.execute(
                    text("INSERT INTO categories (id, household_id, name, group_type, color, is_system) "
                         "SELECT 'cat-inc-1', id, 'Income', 'income', '#10B981', 0 FROM households LIMIT 1")
                )
            inc_cat = {"id": "cat-inc-1"}
        chk_txs = c.get(f"/api/v1/transactions?account_id={chk['id']}").json()["items"]
        tax_adj = next(t for t in chk_txs if t["amount_minor"] == -50_000)
        c.patch(
            f"/api/v1/transactions/{tax_adj['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"category_id": inc_cat["id"]},
        )

        summary = c.get("/api/v1/cashflow/summary?scope=household&month=2026-08").json()

        # 1. Both MY529 ($1k) and Brokerage Transfer ($2k) are excluded from Expenses (only -$500 State Tax Adjustment is expense)
        assert summary["expense_minor"] == 50_000

        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}
        # 2. User's my529 receives $1k, NOT Partner's my529
        assert "Alex my529" in nodes_by_label
        assert nodes_by_label["Alex my529"]["amount_minor"] == 100_000
        assert "Partner my529" not in nodes_by_label

        # 3. Schwab Brokerage receives $500 + $2,000 = $2,500 (not locked out by the $500 positive tx!)
        assert nodes_by_label["Schwab Brokerage"]["amount_minor"] == 250_000

        # 4. Outflow categorized under "Income" NEVER produces an expense node labeled "Income"
        expense_labels = {n["label"] for n in summary["sankey_nodes"] if n["level"] >= 2}
        assert "Income" not in expense_labels
