"""Settings, API keys: making and revoking them. Needs a browser sign-in, so a key can never make another."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from .. import security
from ..deps import CurrentUser, get_db, ready_user

router = APIRouter(prefix="/api/settings/api-keys", tags=["settings"])


class KeyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class KeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: str
    last_used_at: str | None


class KeyCreated(KeyOut):
    # Shown this once; only its hash is kept.
    key: str


_COLUMNS = "id, name, prefix, created_at, last_used_at"


@router.get("", response_model=list[KeyOut])
def list_keys(user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    return [KeyOut(**dict(r)) for r in conn.execute(
        f"SELECT {_COLUMNS} FROM api_keys WHERE user_id = ? ORDER BY id DESC", (user.id,))]


@router.post("", status_code=201, response_model=KeyCreated)
def create_key(body: KeyIn, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    key = security.new_api_key()
    with conn:
        row = conn.execute(
            f"INSERT INTO api_keys (user_id, name, key_hash, prefix) VALUES (?, ?, ?, ?) RETURNING {_COLUMNS}",
            (user.id, body.name, security.hash_token(key), key[:7])).fetchone()
    return KeyCreated(**dict(row), key=key)


@router.delete("/{key_id}", status_code=204)
def revoke_key(key_id: int, user: CurrentUser = Depends(ready_user), conn=Depends(get_db)):
    with conn:
        if not conn.execute("DELETE FROM api_keys WHERE id = ? AND user_id = ?", (key_id, user.id)).rowcount:
            raise HTTPException(404, "API key not found.")
