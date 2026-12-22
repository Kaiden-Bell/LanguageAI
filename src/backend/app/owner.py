"""The owner account. There is no sign-up, so the first run has to create it."""

import logging
import secrets
import sqlite3

from .security import hash_password

OWNER_USERNAME = "owner"


def bootstrap_owner(conn: sqlite3.Connection) -> str | None:
    """On first run, create the owner with a random one-time password and return it."""
    if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return None
    password = secrets.token_urlsafe(16)
    with conn:
        conn.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (OWNER_USERNAME, hash_password(password)),
        )
    return password


def announce_bootstrap(password: str) -> None:
    logging.getLogger("uvicorn.error").warning(
        "\n=== First run: sign in as '%s' with password '%s' ===\n"
        "You will be asked to change it immediately. This is shown only once.",
        OWNER_USERNAME,
        password,
    )
