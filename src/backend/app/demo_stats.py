"""How much the public demo is used: one row of totals a day (UTC), and nothing about any visitor.

A visit is counted when it ends, under the day it started. Kept next to the spending (demo.py).
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from . import db

COLUMNS = {
    "visits": "visits",
    "active_visits": "finished a quiz",
    "quizzes": "quizzes",
    "ai_quizzes": "graded by Claude",
    "devices_at_limit": "used all theirs",
}


def create(path: Path) -> None:
    with closing(db.connect(path)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS demo_days (day TEXT PRIMARY KEY, "
                     + ", ".join(f"{c} INTEGER NOT NULL DEFAULT 0" for c in COLUMNS) + ")")


def add(conn: sqlite3.Connection, day: str, **counts: int) -> None:
    conn.execute("INSERT OR IGNORE INTO demo_days (day) VALUES (?)", (day,))
    for column, count in counts.items():
        conn.execute(f"UPDATE demo_days SET {column} = {column} + ? WHERE day = ?", (count, day))


def count_visit(path: Path, visit: Path) -> None:
    """Add a visit that is about to be deleted."""
    with closing(db.connect(f"file:{visit}?mode=rw", uri=True)) as conn:
        day, quizzes = conn.execute(
            "SELECT day, (SELECT COUNT(*) FROM assessments WHERE status = 'GRADED' AND id > last_sample_quiz)"
            " FROM demo_visit").fetchone()
    with closing(db.connect(path)) as conn, conn:
        add(conn, day, visits=1, active_visits=int(quizzes > 0), quizzes=quizzes)


def report(path: Path, days: int = 30) -> str:
    """The newest days as a table."""
    with closing(db.connect(f"file:{path}?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT * FROM demo_days ORDER BY day DESC LIMIT ?", (days,)).fetchall()
    lines = ["day         " + "  ".join(COLUMNS.values())]
    for r in rows:
        lines.append(f"{r['day']}  " + "  ".join(f"{r[c]:>{len(label)}}" for c, label in COLUMNS.items()))
    return "\n".join(lines)
