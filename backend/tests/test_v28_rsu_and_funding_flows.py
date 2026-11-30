"""v2.8.0 tests: Google RSU / Schwab cross-check and complete my529 / 401k / IRA funding attribution."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _post_csv(c: TestClient, csrf: str, acc_id: str, csv_text: str) -> None:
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


def test_google_rsu_vesting_and_complete_my529_401k_ira_attribution(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v28_rsu_funding", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        def _mk_acc(payload: dict) -> dict:
            r = c.post("/api/v1/accounts/manual", headers={"X-CSRF-Token": csrf}, json=payload)
            assert r.status_code == 201, r.text
            return r.json()

        checking = _mk_acc(
            {
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
            }
        )
        schwab = _mk_acc(
            {
                "institution_id": "schwab",
                "name": "Charles Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
            }
        )
        # my529 stored as depository (testing classification regardless of account_class!)
        my529 = _mk_acc(
            {
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 500_000,
            }
        )
        vanguard_401k = _mk_acc(
            {
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
            }
        )
        vanguard_roth = _mk_acc(
            {
                "institution_id": "vanguard",
                "name": "Vanguard Roth IRA",
                "account_class": "retirement",
                "account_subtype": "roth",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
            }
        )

        # Checking: +$10k Payroll, -$1k MY529 UTAH CONTRIB, -$700 VANGUARD ROTH IRA CONTRIB
        _post_csv(
            c,
            csrf,
            checking["id"],
            "Date,Description,Amount\n"
            "2026-04-01,GUSTO PAYROLL DIRECT DEP,10000.00\n"
            "2026-04-05,MY529 UTAH CONTRIB,-1000.00\n"
            "2026-04-06,VANGUARD ROTH IRA CONTRIB,-700.00\n",
        )

        # Schwab: +$8k GOOGLE RSU VESTING (marked internal_transfer=True to verify it still surfaces!)
        _post_csv(
            c,
            csrf,
            schwab["id"],
            "Date,Description,Amount\n"
            "2026-04-10,GOOGLE RSU VESTING,8000.00\n",
        )
        schwab_txs = c.get(f"/api/v1/transactions?account_id={schwab['id']}").json()["items"]
        rsu_tx = schwab_txs[0]
        c.patch(
            f"/api/v1/transactions/{rsu_tx['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"is_internal_transfer": True},
        )

        # Vanguard 401(k): +$2k contribution deposit
        _post_csv(
            c,
            csrf,
            vanguard_401k["id"],
            "Date,Description,Amount\n"
            "2026-04-15,401K EMPLOYER & EMPLOYEE CONTRIB,2000.00\n",
        )

        res = c.get("/api/v1/cashflow/summary?scope=household&month=2026-04")
        assert res.status_code == 200, res.text
        summary = res.json()

        # Total income = $10k Payroll + $8k Google RSU + $2k 401k = $20k; Expense = $0 (my529 & Roth IRA excluded!)
        assert summary["income_minor"] == 2_000_000
        assert summary["expense_minor"] == 0
        assert summary["net_cashflow_minor"] == 2_000_000

        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}

        # Level 0 Income: dedicated "RSU / Equity Vesting" node
        assert "RSU / Equity Vesting" in nodes_by_label
        assert nodes_by_label["RSU / Equity Vesting"]["level"] == 0
        assert nodes_by_label["RSU / Equity Vesting"]["amount_minor"] == 800_000
        assert rsu_tx["id"] in nodes_by_label["RSU / Equity Vesting"]["tx_ids"]

        # Level 3 under Investments & Savings: Charles Schwab, Vanguard 401(k), my529 Plan, Vanguard Roth IRA
        assert nodes_by_label["Charles Schwab"]["amount_minor"] == 800_000
        assert rsu_tx["id"] in nodes_by_label["Charles Schwab"]["tx_ids"]

        assert nodes_by_label["Vanguard 401(k)"]["amount_minor"] == 200_000
        assert len(nodes_by_label["Vanguard 401(k)"]["tx_ids"]) == 1

        assert nodes_by_label["my529 Plan"]["amount_minor"] == 100_000
        assert len(nodes_by_label["my529 Plan"]["tx_ids"]) == 1

        assert nodes_by_label["Vanguard Roth IRA"]["amount_minor"] == 70_000
        assert len(nodes_by_label["Vanguard Roth IRA"]["tx_ids"]) == 1

        from app.services.analytics.cashflow_sankey import _verify_sankey_balance_sheet

        # Remaining retained cash = $20k - ($8k + $2k + $1k + $700) = $8,300 routed to depository bank account
        assert "Unallocated Cash" not in nodes_by_label
        assert any(n["amount_minor"] == 830_000 and n.get("account_id") for n in summary["sankey_nodes"])
        assert _verify_sankey_balance_sheet(summary["sankey_nodes"], summary["sankey_links"])["ok"]

        # Account Flow graph also surfaces RSU / Equity Vesting -> Charles Schwab with strict column invariants
        af_nodes = {n["label"]: n for n in summary["account_flow_nodes"]}
        af_by_id = {n["id"]: n for n in summary["account_flow_nodes"]}
        assert "RSU / Equity Vesting" in af_nodes
        assert af_nodes["RSU / Equity Vesting"]["level"] == 0
        assert af_nodes["RSU / Equity Vesting"]["amount_minor"] == 800_000
        assert "Charles Schwab" in af_nodes
        assert af_nodes["Charles Schwab"]["level"] == 3
        assert "my529 Plan" in af_nodes
        assert af_nodes["my529 Plan"]["level"] == 3
        assert "Vanguard Roth IRA" in af_nodes
        assert af_nodes["Vanguard Roth IRA"]["level"] == 3
        assert "af-ret-cash" not in af_by_id
        ret_nodes = [n for n in summary["account_flow_nodes"] if n["id"].startswith("af-ret-")]
        assert all(n.get("account_id") and "(Ending Cash)" in n["label"] for n in ret_nodes)
        for l in summary["account_flow_links"]:
            s_node, d_node = af_by_id[l["source"]], af_by_id[l["target"]]
            if s_node["kind"] == "source":
                assert s_node["level"] == 0 and d_node["kind"] == "account"
            if d_node["kind"] in ("category", "external_payment"):
                assert d_node["level"] == 4 and s_node["kind"] == "account"


def test_schwab_stock_plan_gsu_rs_lapse_and_moneylink_classify_as_rsu(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v291_gsu_schwab", deployment_mode="local")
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
                "current_balance_minor": 500_000,
            },
        ).json()
        schwab = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Charles Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 3_000_000,
            },
        ).json()

        # Bank deposit: CHARLES SCHWAB RSU VESTING ($4,000)
        _post_csv(
            c,
            csrf,
            chk["id"],
            "Date,Description,Amount\n"
            "2026-05-05,CHARLES SCHWAB RSU VESTING,4000.00\n",
        )
        # Schwab brokerage: Stock Plan Activity GOOGL ($5,000) + GSU RS Lapse ($6,000)
        _post_csv(
            c,
            csrf,
            schwab["id"],
            "Date,Description,Amount\n"
            "2026-05-10,Stock Plan Activity GOOGL,5000.00\n"
            "2026-05-15,GSU RS Lapse,6000.00\n",
        )

        res = c.get("/api/v1/cashflow/summary?scope=household&month=2026-05")
        assert res.status_code == 200, res.text
        summary = res.json()

        assert summary["income_minor"] == 1_500_000
        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}
        assert "Other Income" not in nodes_by_label
        assert nodes_by_label["RSU / Equity Vesting"]["amount_minor"] == 1_500_000
        assert nodes_by_label["Charles Schwab"]["amount_minor"] == 1_100_000
