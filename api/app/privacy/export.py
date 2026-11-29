""" "Export my data" (FR-202): a zip of everything that is the owner's, as JSON, with their
files. It is made when asked and sent straight back; no copy is kept on the server.

Every table with a `user_id` is included unless it is named in `LEFT_OUT`, so that a new
table cannot be forgotten. Passwords, keys, tokens and numbers made by a computer for
searching are never included.
"""

import io
import json
import re
import uuid
import zipfile
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Table, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db import models  # noqa: F401  (every table must be known)
from app.db.base import Base
from app.files.storage import Storage

# Tables with the owner's id that hold nothing of theirs to give back, and why.
LEFT_OUT = {
    "idempotency_keys": "short-lived copies of answers, so that a double tap makes one record",
    "note_chunks": "your notes cut into pieces for searching; the notes themselves are included",
    "profile_embeddings": "numbers computed from your profile for searching",
}
# Never exported: secrets, their fingerprints, and numbers made for searching.
HIDDEN_COLUMNS = frozenset(
    {
        "password_hash",
        "recovery_code_hash",
        "token_hash",
        "secret_encrypted",
        "refresh_token_encrypted",
        "endpoint",
        "p256dh",
        "auth",
        "embedding",
        "embedded_hash",
        "embedded_with",
        "search",
        "content_hash",
        "request_hash",
        "input_hash",
        "numbers_hash",
        "careers_hash",
        "feed_token",
    }
)
# More than this is not made in one answer.
MOST_BYTES = 100 * 1024 * 1024
README = """NxtRole export, made {made}.

data/      one JSON file for each kind of record. Times are in UTC; money is in rupees.
files/     the files you uploaded.

Not included: your password and recovery code, sign-in tokens, access keys, the saved
Google sign-in, alert subscription keys, and numbers computed for searching.
"""


def _columns(table: Table) -> list[Any]:
    return [column for column in table.columns if column.name not in HIDDEN_COLUMNS]


async def _rows(db: AsyncSession, table: Table, *where: Any) -> list[dict[str, Any]]:
    found = await db.execute(select(*_columns(table)).where(*where))
    return [dict(row) for row in found.mappings().all()]


def _jobs_of(user_id: uuid.UUID) -> Any:
    """Jobs the owner added, saved, hid, applied to, scored or made a draft for."""
    tables = Base.metadata.tables
    jobs = tables["jobs"]
    wanted = jobs.c.added_by_user_id == user_id
    for name in ("applications", "user_job_states", "documents", "job_scores", "eval_labels"):
        table = tables[name]
        wanted = wanted | jobs.c.id.in_(select(table.c.job_id).where(table.c.user_id == user_id))
    return wanted


async def tables(db: AsyncSession, user_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    all_tables = Base.metadata.tables
    users, jobs = all_tables["users"], all_tables["jobs"]
    companies, watches = all_tables["companies"], all_tables["company_watches"]
    found = {"account": await _rows(db, users, users.c.id == user_id)}
    for name, table in sorted(all_tables.items()):
        if "user_id" in table.c and name not in LEFT_OUT:
            found[name] = await _rows(db, table, table.c.user_id == user_id)
    found["jobs"] = await _rows(db, jobs, _jobs_of(user_id))
    found["companies"] = await _rows(
        db,
        companies,
        companies.c.id.in_(select(jobs.c.company_id).where(_jobs_of(user_id)))
        | companies.c.id.in_(select(watches.c.company_id).where(watches.c.user_id == user_id)),
    )
    return found


def _safe_name(typed: str) -> str:
    """A file name that cannot leave the folder it is unpacked into."""
    name = re.sub(r"[^\w .()-]+", "_", typed)
    name = re.sub(r"\.{2,}", ".", name).strip(" .")
    return name[-80:] or "file"


async def build(db: AsyncSession, storage: Storage, user_id: uuid.UUID) -> bytes:
    found = await tables(db, user_id)
    out = io.BytesIO()
    size = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", README.format(made=datetime.now(UTC).isoformat()))
        for name, rows in found.items():
            text = json.dumps(rows, indent=2, ensure_ascii=False, default=str)
            size += len(text)
            archive.writestr(f"data/{name}.json", text)
        files = Base.metadata.tables["files"]
        stored = await db.execute(
            select(files.c.id, files.c.original_name, files.c.storage_path).where(
                files.c.user_id == user_id, files.c.status == "ready"
            )
        )
        for file_id, original, path in stored.all():
            data = await storage.read(path)
            if data is None:
                continue
            size += len(data)
            if size > MOST_BYTES:
                raise AppError(
                    "export_too_large",
                    "Your data is too large to export at once. Delete old uploads and try again.",
                    413,
                )
            archive.writestr(f"files/{file_id}-{_safe_name(original)}", data)
    return out.getvalue()
