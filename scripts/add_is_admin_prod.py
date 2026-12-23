"""Production migration: add is_admin column to customers table (PostgreSQL/any DB via SQLAlchemy).

Run from the back-end folder:

    python scripts/add_is_admin_prod.py

Uses the configured DATABASE_URL (PostgreSQL in production). Idempotent: safe to
run multiple times. Works with SQLite too (for local/dev).

Optionally grant admin role by setting env GRANT_ADMIN_EMAIL before running:

    GRANT_ADMIN_EMAIL=admin@example.com python scripts/add_is_admin_prod.py
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import inspect, text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import engine  # noqa: E402


def column_exists(inspector, table, column):
    cols = [c["name"] for c in inspector.get_columns(table)]
    return column in cols


def main():
    grant_email = os.environ.get("GRANT_ADMIN_EMAIL", "").strip()

    with engine.connect() as conn:
        inspector = inspect(conn)
        if not column_exists(inspector, "customers", "is_admin"):
            # BOOLEAN works on PostgreSQL; on SQLite we use INTEGER for consistency
            # with the existing add_is_admin.py script.
            dialect = conn.dialect.name
            if dialect == "sqlite":
                conn.execute(text("ALTER TABLE customers ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0"))
            else:
                conn.execute(text("ALTER TABLE customers ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT FALSE"))
            conn.commit()
            print("Added is_admin column to customers")
        else:
            print("is_admin column already exists; skipping")

        if grant_email:
            result = conn.execute(
                text("UPDATE customers SET is_admin = TRUE WHERE email = :email"),
                {"email": grant_email},
            )
            conn.commit()
            print(f"Granted admin role to {grant_email} (rows updated: {result.rowcount})")

    print("Done.")


if __name__ == "__main__":
    main()
