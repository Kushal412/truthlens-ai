import sqlite3
from pathlib import Path
from flask import current_app


def get_connection():
    db_path = Path(current_app.config["DATABASE_PATH"])
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with get_connection() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS verification_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim TEXT NOT NULL,
                verdict TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0,
                explanation TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        connection.commit()


def save_verification(claim, result):
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO verification_history (claim, verdict, confidence, explanation) VALUES (?, ?, ?, ?)",
            (claim[:2000], result.get("verdict", "unverified"), float(result.get("confidence", 0)), result.get("summary", "")[:4000]),
        )
        connection.commit()


def get_history(limit=20):
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT id, claim, verdict, confidence, explanation, created_at FROM verification_history ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
