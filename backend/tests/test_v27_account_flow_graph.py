"""v2.7.0 tests: Automated investment flow detection and E2E account-to-account money flow graph."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _assert_dag(nodes: list[dict], links: list[dict]) -> None:
    node_ids = {n["id"] for n in nodes}
    adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
    for link in links:
        src, dst = link["source"], link["target"]
        assert src in node_ids and dst in node_ids
        assert src != dst
        assert link["amount_minor"] > 0
        adj[src].append(dst)

    state: dict[str, int] = {}

    def _dfs(u: str) -> None:
        state[u] = 1
        for v in adj[u]:
            st = state.get(v, 0)
            assert st != 1, f"Cycle detected involving {u} -> {v}"
            if st == 0:
                _dfs(v)
        state[u] = 2

    for nid in node_ids:
        if state.get(nid, 0) == 0:
            _dfs(nid)


def test_v27_multi_hop_investment_flow_and_account_flow_graph(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v27_afg", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        def _mk_acc(payload: dict) -> dict:
            r = c.post("/api/v1/accounts/manual", headers={"X-CSRF-Token": csrf}, json=payload)
            assert r.status_code == 201, r.text
            return r.json()

        sfcu_chk = _mk_acc(
            {
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500_000,
            }
        )
        sfcu_sav = _mk_acc(
            {
                "institution_id": "sfcu",
                "name": "SFCU Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 0,
            }
        )
        rh_sav = _mk_acc(
            {
                "institution_id": "robinhood",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 0,
            }
        )
        rh_brk = _mk_acc(
            {
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 600_000,
            }
        )
        my529 = _mk_acc(
            {
                "institution_id": "my529",
                "name": "my529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 100_000,
            }
        )
        chase_cc = _mk_acc(
            {
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 0,
            }
        )

        # Create Dining category
        cats_resp = c.get("/api/v1/categories").json()
        cats = cats_resp.get("categories", cats_resp) if isinstance(cats_resp, dict) else cats_resp
        dining_cat = next((x for x in cats if "dining" in x["name"].lower() or "food" in x["name"].lower()), None)
        if dining_cat is None:
            dining_cat = c.post(
                "/api/v1/categories",
                headers={"X-CSRF-Token": csrf},
                json={"name": "Dining", "group_type": "expense"},
            ).json()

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

        # SFCU Checking: +$15k Payroll, -$6k to SFCU Savings, -$1k MY529 UTAH, -$3k to Chase Sapphire, -$2.5k Zelle to Alex Landlord
        _post_csv(
            sfcu_chk["id"],
            "Date,Description,Amount\n"
            "2026-03-01,GUSTO PAYROLL DIRECT DEP,15000.00\n"
            "2026-03-02,Transfer to SFCU Savings,-6000.00\n"
            "2026-03-03,MY529 UTAH CONTRIBUTION,-1000.00\n"
            "2026-03-04,CHASE CARD PAYMENT,-3000.00\n"
            "2026-03-06,Zelle payment to Alex Landlord,-2500.00\n",
        )

        # SFCU Savings: +$6k from Checking, -$6k to Robinhood Savings (5-day ACH lag)
        _post_csv(
            sfcu_sav["id"],
            "Date,Description,Amount\n"
            "2026-03-02,Transfer from SFCU Checking,6000.00\n"
            "2026-03-05,ACH TRANSFER TO ROBINHOOD SAVINGS,-6000.00\n",
        )

        # Robinhood Savings: +$6k arrived on 2026-03-10 (5 days later!), -$6k to ROBINHOOD SECURITIES
        _post_csv(
            rh_sav["id"],
            "Date,Description,Amount\n"
            "2026-03-10,ACH DEPOSIT FROM SFCU,6000.00\n"
            "2026-03-11,ACH WITHDRAWAL ROBINHOOD SECURITIES,-6000.00\n",
        )

        # Chase Sapphire: +$3k payment (matches 2026-03-04) + -$3k Dining spend
        _post_csv(
            chase_cc["id"],
            "Date,Description,Amount\n"
            "2026-03-05,PAYMENT THANK YOU,3000.00\n"
            "2026-03-12,BISTRO DINING,-3000.00\n",
        )

        # Match internal transfers (including 5-day ACH lag between SFCU Savings and Robinhood Savings)
        match_res = c.post("/api/v1/transactions/match-transfers", headers={"X-CSRF-Token": csrf})
        assert match_res.status_code == 200, match_res.text
        assert match_res.json()["matched_pairs"] == 3

        # Categorize Dining transaction
        tx_list = c.get(f"/api/v1/transactions?account_id={chase_cc['id']}").json()["items"]
        dining_tx = next(t for t in tx_list if t["amount_minor"] == -300_000)
        c.patch(
            f"/api/v1/transactions/{dining_tx['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"category_id": dining_cat["id"]},
        )

        # Fetch Cashflow Summary for 2026-03
        res = c.get("/api/v1/cashflow/summary?scope=household&month=2026-03")
        assert res.status_code == 200, res.text
        summary = res.json()

        # Standard Cashflow Sankey excludes $6k Robinhood & $1k my529 from Expenses,
        # but INCLUDES $2.5k external Zelle payment in Expenses ($3k Dining + $2.5k Zelle = $5.5k)
        assert summary["income_minor"] == 1_500_000
        assert summary["expense_minor"] == 550_000
        assert summary["net_cashflow_minor"] == 950_000

        sankey_labels = {n["label"]: n["amount_minor"] for n in summary["sankey_nodes"]}
        assert sankey_labels["Investments & Savings"] == 950_000
        assert sankey_labels["Robinhood Brokerage"] == 600_000
        assert sankey_labels["my529"] == 100_000
        assert sankey_labels["External Payments"] == 250_000

        # Account Flow Graph contains full E2E chain with zero cycles
        af_nodes = summary["account_flow_nodes"]
        af_links = summary["account_flow_links"]
        assert len(af_nodes) > 0 and len(af_links) > 0
        _assert_dag(af_nodes, af_links)

        node_by_id = {n["id"]: n for n in af_nodes}
        link_map = {(l["source"], l["target"]): l["amount_minor"] for l in af_links}
        link_types = {(l["source"], l["target"]): l.get("flow_type") for l in af_links}

        # Verify key hops in the E2E chain & strict flow_type differentiation
        assert link_map[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{sfcu_sav['id']}")] == 600_000
        assert link_types[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{sfcu_sav['id']}")] == "own_transfer"
        assert link_map[(f"af-acc-{sfcu_sav['id']}", f"af-acc-{rh_sav['id']}")] == 600_000
        assert link_types[(f"af-acc-{sfcu_sav['id']}", f"af-acc-{rh_sav['id']}")] == "own_transfer"
        assert link_map[(f"af-acc-{rh_sav['id']}", f"af-acc-{rh_brk['id']}")] == 600_000
        assert link_types[(f"af-acc-{rh_sav['id']}", f"af-acc-{rh_brk['id']}")] == "investment"
        assert link_map[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{my529['id']}")] == 100_000
        assert link_types[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{my529['id']}")] == "investment"
        assert link_map[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{chase_cc['id']}")] == 300_000
        assert link_types[(f"af-acc-{sfcu_chk['id']}", f"af-acc-{chase_cc['id']}")] == "own_transfer"
        assert link_map[(f"af-acc-{sfcu_chk['id']}", "af-ext-payments")] == 250_000
        assert link_types[(f"af-acc-{sfcu_chk['id']}", "af-ext-payments")] == "external_payment"

        # Investment accounts do NOT spawn Retained leaf nodes; depository surplus routes to per-bank Ending Cash
        assert f"af-ret-{rh_brk['id']}" not in node_by_id
        assert f"af-ret-{my529['id']}" not in node_by_id
        assert "af-ret-cash" not in node_by_id
        ret_node = node_by_id[f"af-ret-{sfcu_chk['id']}"]
        assert ret_node["label"] == f"{sfcu_chk['name'][:30]} (Ending Cash)"
        assert ret_node["level"] == 4
        assert ret_node["amount_minor"] == 250_000

        # Strict column & flow invariants
        for link in af_links:
            src_n = node_by_id[link["source"]]
            dst_n = node_by_id[link["target"]]
            if src_n["kind"] == "source":
                assert src_n["level"] == 0
                assert dst_n["kind"] == "account"
            if dst_n["kind"] in ("category", "external_payment"):
                assert dst_n["level"] == 4
                assert src_n["kind"] == "account"
