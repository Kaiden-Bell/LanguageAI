"""Request dependencies: database connection, authentication, CSRF."""

import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db
from .security import hash_token

SESSION_COOKIE = "languageai_session"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def get_db(request: Request):
    # check_same_thread=False: FastAPI may run the dependency and the endpoint on different
    # worker threads, but a connection is only ever used by one request at a time.
    state = request.app.state
    if state.visits:  # the public demo: every visitor has their own database
        conn = state.visits.connect(request)
    else:
        conn = db.connect(state.settings.db_path, check_same_thread=False)
    try:
        yield conn
    finally:
        conn.close()


def get_model(request: Request):
    state = request.app.state
    return state.visits.model(request, state.model) if state.visits else state.model


def get_grammar(request: Request):
    return request.app.state.grammar


def get_speech(request: Request):
    return request.app.state.speech


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    must_change_password: bool
    csrf_token: str
    auth_session_id: int


_bearer = HTTPBearer(auto_error=False, description="An API key from Settings, starting with sr_")


def api_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer), conn=Depends(get_db)) -> int:
    """The id of the user whose API key this is. Cookies don't count here, so no CSRF check is needed."""
    row = conn.execute("SELECT id, user_id FROM api_keys WHERE key_hash = ?",
                       (hash_token(credentials.credentials),)).fetchone() if credentials else None
    if row is None:
        raise HTTPException(401, "Missing or invalid API key.", headers={"WWW-Authenticate": "Bearer"})
    with conn:
        conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (db.utc_timestamp(), row["id"]))
    return row["user_id"]


def current_user(request: Request, conn=Depends(get_db)) -> CurrentUser:
    """Authenticated user (may still owe a password change). Enforces CSRF on unsafe methods."""
    token = request.cookies.get(SESSION_COOKIE)
    row = None
    if token:
        row = conn.execute(
            "SELECT u.id, u.username, u.must_change_password, s.id AS auth_session_id, s.csrf_token"
            " FROM auth_sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?",
            (hash_token(token), db.utc_timestamp()),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Not signed in.")
    if request.method not in _SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent.encode(), row["csrf_token"].encode()):
            raise HTTPException(403, "Missing or invalid CSRF token.")
    return CurrentUser(
        id=row["id"],
        username=row["username"],
        must_change_password=bool(row["must_change_password"]),
        csrf_token=row["csrf_token"],
        auth_session_id=row["auth_session_id"],
    )


def ready_user(user: CurrentUser = Depends(current_user)) -> CurrentUser:
    """Authenticated user who has already replaced the bootstrap password."""
    if user.must_change_password:
        raise HTTPException(403, "Password change required.")
    return user
