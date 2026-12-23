"""افزودن ستون is_admin به جدول customers (SQLite). از روی پوشه back-end اجرا شود:

    python -c "exec(open(r'<path>/scripts/add_is_admin.py').read())"

یا کپی کنید به scripts/ و اجرا کنید.
"""

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[1] / "attarihub.db"


def add_is_admin_column(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    # بررسی وجود ستون
    cursor.execute("PRAGMA table_info(customers)")
    columns = [row[1] for row in cursor.fetchall()]
    if "is_admin" not in columns:
        cursor.execute("ALTER TABLE customers ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        print("is_admin column added")
    else:
        print("is_admin column already exists")
    conn.commit()
    conn.close()


if __name__ == "__main__":
    add_is_admin_column(DB_PATH)
    print(f"Done. DB: {DB_PATH}")
