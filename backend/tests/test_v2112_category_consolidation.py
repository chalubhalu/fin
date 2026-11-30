"""v2.11.2 tests: Canonical category normalization & idempotent DB consolidation."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.migrate import consolidate_similar_categories
from app.db.models import Account, CategorizationRule, Category, CategoryBudgetConfig, Transaction, User
from app.main import create_app
from app.services.category_normalizer import canonical_category_name
from app.services.plaid_service import _resolve_category
from app.services.statement_scanner import suggest_category
from tests.conftest import init_and_get_csrf


def test_canonical_category_normalizer_and_emitters(tmp_path: Path) -> None:
    assert canonical_category_name("Dining") == "Dining & Coffee"
    assert canonical_category_name("Food   And  Drink") == "Dining & Coffee"
    assert canonical_category_name("Utilities") == "Housing & Utilities"
    assert canonical_category_name("Rent And Utilities") == "Housing & Utilities"
    assert canonical_category_name("Healthcare") == "Healthcare & HSA"
    assert canonical_category_name("Medical") == "Healthcare & HSA"
    assert canonical_category_name("General Merchandise") == "Shopping"
    assert canonical_category_name("Transfer") == "Internal Transfer"

    assert suggest_category("STARBUCKS COFFEE #123", -550) == "Dining & Coffee"
    assert suggest_category("PG&E ELECTRIC", -12000) == "Housing & Utilities"
    assert suggest_category("CVS PHARMACY", -2500) == "Healthcare & HSA"

    settings = Settings(data_dir=tmp_path / "v2112_emitters", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            cache: dict[str, Category] = {}
            cat = _resolve_category(db, user.household_id, "Food And Drink", False, cache)
            assert cat.name == "Dining & Coffee"
            cat2 = _resolve_category(db, user.household_id, "Dining", False, cache)
            assert cat2.id == cat.id


def test_consolidate_similar_categories_merges_fk_and_budget_configs(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2112_consolidate", deployment_mode="local")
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
                "visibility": "household",
            },
        ).json()

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id

            # Seed duplicate dining categories (reuse seeded canonical if present + two aliases)
            c_canon = db.scalar(
                select(Category).where(Category.household_id == hh, Category.name == "Dining & Coffee")
            )
            if c_canon is None:
                c_canon = Category(household_id=hh, name="Dining & Coffee", group_type="expense")
                db.add(c_canon)
            c_dining = Category(household_id=hh, name="Dining", group_type="expense")
            c_food = Category(household_id=hh, name="Food And Drink", group_type="expense")

            # Seed other alias categories
            c_util = Category(household_id=hh, name="Utilities", group_type="expense")
            c_rent = Category(household_id=hh, name="Rent And Utilities", group_type="expense")
            c_hc = Category(household_id=hh, name="Healthcare", group_type="expense")
            c_med = Category(household_id=hh, name="Medical", group_type="expense")
            c_gm = Category(household_id=hh, name="General Merchandise", group_type="expense")
            c_xfer = Category(household_id=hh, name="Transfer", group_type="transfer")
            db.add_all([c_dining, c_food, c_util, c_rent, c_hc, c_med, c_gm, c_xfer])
            db.flush()

            tx_d = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_d1",
                posted_date=date(2026, 4, 1),
                amount_minor=-1200,
                currency="USD",
                status="posted",
                merchant_raw="CAFE",
                merchant_normalized="CAFE",
                description_raw="CAFE",
                category_id=c_dining.id,
            )
            tx_f = Transaction(
                household_id=hh,
                account_id=chk["id"],
                idempotency_fingerprint="fp_f1",
                posted_date=date(2026, 4, 2),
                amount_minor=-2500,
                currency="USD",
                status="posted",
                merchant_raw="BISTRO",
                merchant_normalized="BISTRO",
                description_raw="BISTRO",
                category_id=c_food.id,
            )
            rule = CategorizationRule(
                household_id=hh,
                name="Coffee Rule",
                match_field="merchant",
                match_operator="contains",
                match_value="coffee",
                assign_category_id=c_dining.id,
            )
            cfg_canon = CategoryBudgetConfig(
                household_id=hh,
                month="2026-04",
                category_id=c_canon.id,
                bucket="wants",
                target_minor=30_000,
            )
            cfg_dining = CategoryBudgetConfig(
                household_id=hh,
                month="2026-04",
                category_id=c_dining.id,
                bucket="wants",
                target_minor=20_000,
            )
            cfg_food_other_month = CategoryBudgetConfig(
                household_id=hh,
                month="2026-05",
                category_id=c_food.id,
                bucket="wants",
                target_minor=15_000,
            )
            db.add_all([tx_d, tx_f, rule, cfg_canon, cfg_dining, cfg_food_other_month])
            db.commit()
            canon_id = c_canon.id

        with app.state.vault_runtime.engine.begin() as conn:
            merged = consolidate_similar_categories(conn)
            assert merged >= 4
            # Idempotent second run
            assert consolidate_similar_categories(conn) == 0

        with Session(app.state.vault_runtime.engine) as db:
            all_names = {c.name for c in db.scalars(select(Category).where(Category.household_id == hh))}
            assert "Dining & Coffee" in all_names
            assert "Dining" not in all_names
            assert "Food And Drink" not in all_names
            assert "Housing & Utilities" in all_names
            assert "Utilities" not in all_names
            assert "Rent And Utilities" not in all_names
            assert "Healthcare & HSA" in all_names
            assert "Healthcare" not in all_names
            assert "Medical" not in all_names
            assert "Shopping" in all_names
            assert "General Merchandise" not in all_names
            assert "Internal Transfer" in all_names
            assert "Transfer" not in all_names

            for fp in ("fp_d1", "fp_f1"):
                tx = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == fp))
                assert tx is not None and tx.category_id == canon_id

            reloaded_rule = db.scalar(select(CategorizationRule).where(CategorizationRule.name == "Coffee Rule"))
            assert reloaded_rule is not None and reloaded_rule.assign_category_id == canon_id

            apr_cfgs = list(
                db.scalars(
                    select(CategoryBudgetConfig).where(
                        CategoryBudgetConfig.household_id == hh,
                        CategoryBudgetConfig.month == "2026-04",
                        CategoryBudgetConfig.category_id == canon_id,
                    )
                )
            )
            assert len(apr_cfgs) == 1
            assert apr_cfgs[0].target_minor == 50_000

            may_cfg = db.scalar(
                select(CategoryBudgetConfig).where(
                    CategoryBudgetConfig.household_id == hh,
                    CategoryBudgetConfig.month == "2026-05",
                )
            )
            assert may_cfg is not None and may_cfg.category_id == canon_id and may_cfg.target_minor == 15_000
