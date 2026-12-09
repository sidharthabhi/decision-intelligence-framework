"""Bring the database schema up to date.

    python scripts/migrate.py

Databases created by v2.0 (tables made by create_all() on startup) have no
alembic_version table. Those are stamped at the baseline revision first, so
`upgrade head` only adds what is new instead of failing on existing tables.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app.database import engine  # noqa: E402

BASELINE = "0001"


def main() -> None:
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    tables = set(inspect(engine).get_table_names())
    if "users" in tables and "alembic_version" not in tables:
        print(f"Existing v2.0 database found — stamping at baseline {BASELINE}")
        command.stamp(cfg, BASELINE)
    command.upgrade(cfg, "head")
    print("Database schema is up to date.")


if __name__ == "__main__":
    main()
