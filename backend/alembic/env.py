"""SQLCipher-safe Alembic environment (ADR-006).

Requires an already-unlocked SQLCipher SQLAlchemy Connection in
``config.attributes["connection"]``. Never opens plaintext SQLite files.
"""

from __future__ import annotations

from alembic import context

from app.db import models  # noqa: F401
from app.db.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Offline mode is disabled for encrypted SQLCipher vaults."""
    raise RuntimeError("Offline Alembic migrations are disabled for encrypted SQLCipher vaults.")


def run_migrations_online() -> None:
    """Run migrations against the unlocked SQLCipher Connection."""
    connection = config.attributes.get("connection")
    if connection is None:
        raise RuntimeError("Alembic requires an unlocked SQLCipher connection in config.attributes['connection'].")

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
