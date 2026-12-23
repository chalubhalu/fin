"""Synthetic tests for v3.24.0: Holistic Persistent Advisor Memory, Cross-Thread Continuity & Alembic 0009 (SEC-01)."""

from __future__ import annotations

from pathlib import Path

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AdvisorMessage, AdvisorThread, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.advisor_memory_service import extract_and_learn_from_turn, list_memories


def test_v3240_advisor_memory_crud_ownership_learning_and_cross_thread_injection(tmp_path: Path, monkeypatch) -> None:
    """Verify REST CRUD, private ownership isolation, deterministic turn learning + deduplication, and cross-thread context injection."""
    monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
    app = create_app(Settings(data_dir=tmp_path / "vault_v3240_mem", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3240 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # 1. REST POST / GET / PATCH / DELETE
        r_create = c.post(
            "/api/v1/advisor/memories",
            headers={"X-CSRF-Token": csrf},
            json={
                "content": "Always keep $150,000 in liquid T-bills as our emergency reserve",
                "category": "preference",
                "is_pinned": True,
                "scope": "household",
            },
        )
        assert r_create.status_code == 201, r_create.text
        mem = r_create.json()
        mem_id = mem["id"]
        assert mem["category"] == "preference"
        assert mem["is_pinned"] is True
        assert mem["source_kind"] == "user_explicit"

        r_list = c.get("/api/v1/advisor/memories")
        assert r_list.status_code == 200
        assert len(r_list.json()["memories"]) == 1

        r_patch = c.patch(
            f"/api/v1/advisor/memories/{mem_id}",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Always keep $200,000 in liquid SGOV T-bills", "category": "goal"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["content"] == "Always keep $200,000 in liquid SGOV T-bills"
        assert r_patch.json()["category"] == "goal"

        # Add a private memory for Alex
        r_priv = c.post(
            "/api/v1/advisor/memories",
            headers={"X-CSRF-Token": csrf},
            json={
                "content": "Private note: considering sabbatical in 2028",
                "category": "career_income",
                "scope": "private",
            },
        )
        assert r_priv.status_code == 201
        priv_id = r_priv.json()["id"]

        # Create partner Sam -> Sam sees household memory, CANNOT see or delete Alex's private memory
        c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf},
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "partnerpassword123",
                "role": "partner",
            },
        )
        with TestClient(app, base_url="http://127.0.0.1:8420") as c_sam:
            c_sam.post(
                "/api/v1/vault/unlock",
                json={"email": "sam@example.com", "passphrase": "partnerpassword123"},
            )
            sam_csrf = c_sam.get("/api/v1/auth/csrf").json()["csrf_token"]
            sam_mems = c_sam.get("/api/v1/advisor/memories").json()["memories"]
            sam_ids = {m["id"] for m in sam_mems}
            assert mem_id in sam_ids
            assert priv_id not in sam_ids
            r_forbid = c_sam.delete(f"/api/v1/advisor/memories/{priv_id}", headers={"X-CSRF-Token": sam_csrf})
            assert r_forbid.status_code == 404

        # 2. Automatic turn learning + deduplication + cross-thread memory injection
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3240")

            # Seed prior thread 1
            t1 = AdvisorThread(
                household_id=alex.household_id,
                user_id=alex.id,
                title="RSU Vesting Plan",
                scope="household",
                context_preset="tax",
            )
            db.add(t1)
            db.flush()
            db.add(
                AdvisorMessage(
                    thread_id=t1.id,
                    household_id=alex.household_id,
                    user_id=alex.id,
                    role="user",
                    content="We decided to sell all vested RSUs immediately upon vesting and retire by age 52.",
                )
            )
            db.add(
                AdvisorMessage(
                    thread_id=t1.id,
                    household_id=alex.household_id,
                    user_id=alex.id,
                    role="assistant",
                    content="Selling RSUs at vest avoids concentration risk and keeps your age-52 plan on track.",
                )
            )
            db.commit()

            learned1 = extract_and_learn_from_turn(
                db,
                ctx,
                thread_id=t1.id,
                user_message="We decided to sell all vested RSUs immediately upon vesting and retire by age 52.",
                assistant_reply="",
                scope="household",
            )
            assert len(learned1) >= 2
            learned_keys = {m["memory_key"] for m in learned1}
            assert "decision:rsu_vesting_policy" in learned_keys
            assert "goal:retirement_target" in learned_keys

            # Calling again with updated retirement target deduplicates on goal:retirement_target
            count_before = len(list_memories(db, ctx, scope="household"))
            extract_and_learn_from_turn(
                db,
                ctx,
                thread_id=t1.id,
                user_message="Actually, our goal is to retire at age 50.",
                assistant_reply="",
                scope="household",
            )
            all_after = list_memories(db, ctx, scope="household")
            ret_mems = [m for m in all_after if m["memory_key"] == "goal:retirement_target"]
            assert len(ret_mems) == 1
            assert "50" in ret_mems[0]["content"]
            assert len(all_after) <= count_before + 1

            # Create thread 2 -> build_financial_context_snapshot injects BOTH persistent memory & prior thread 1 at top of SOURCES
            t2 = AdvisorThread(
                household_id=alex.household_id,
                user_id=alex.id,
                title="2026 Tax Check",
                scope="household",
                context_preset="all",
            )
            db.add(t2)
            db.commit()

            ctx_text, _tags, srcs, _metrics = build_financial_context_snapshot(
                db,
                ctx,
                scope="household",
                context_preset="all",
                query="How should I allocate my next bonus?",
                current_thread_id=t2.id,
            )
            assert srcs[0]["title"] == "Advisor Memory & Prior Conversations"
            assert "PERSISTENT MEMORY:" in ctx_text
            assert "Always keep $200,000 in liquid SGOV T-bills" in ctx_text
            assert "PRIOR CONVERSATIONS:" in ctx_text
            assert "RSU Vesting Plan" in ctx_text

        # 3. Soft delete removes memory from active list
        r_del = c.delete(f"/api/v1/advisor/memories/{mem_id}", headers={"X-CSRF-Token": csrf})
        assert r_del.status_code == 200
        assert r_del.json() == {"id": mem_id, "deleted": True}
        remaining_ids = {m["id"] for m in c.get("/api/v1/advisor/memories").json()["memories"]}
        assert mem_id not in remaining_ids


def test_v3240_alembic_0009_advisor_memory_upgrade_and_downgrade(tmp_path: Path) -> None:
    """Verify Alembic migration 0009_v3240_advisor_memory creates & drops advisor_memories cleanly."""
    db_file = tmp_path / "alembic_v3240.sqlite"
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")

    eng = create_engine(f"sqlite:///{db_file}")
    try:
        with eng.begin() as conn:
            cfg.attributes["connection"] = conn
            alembic_command.upgrade(cfg, "head")
        insp = inspect(eng)
        assert "advisor_memories" in insp.get_table_names()
        cols = {c["name"] for c in insp.get_columns("advisor_memories")}
        for expected in (
            "id",
            "household_id",
            "user_id",
            "scope",
            "category",
            "memory_key",
            "content",
            "confidence",
            "source_kind",
            "source_thread_id",
            "is_pinned",
            "is_active",
            "created_at",
            "updated_at",
            "last_used_at",
        ):
            assert expected in cols
        with eng.begin() as conn:
            cfg.attributes["connection"] = conn
            alembic_command.downgrade(cfg, "0008_v3230_tax_profile_character_and_sched_a")
        assert "advisor_memories" not in inspect(eng).get_table_names()
        with eng.begin() as conn:
            cfg.attributes["connection"] = conn
            alembic_command.upgrade(cfg, "head")
        assert "advisor_memories" in inspect(eng).get_table_names()
    finally:
        eng.dispose()
