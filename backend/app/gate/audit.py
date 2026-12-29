"""Append-only, hash-chained audit log.

Each row's hash covers its content and the previous row's hash, keyed with a
secret from .env. The signed head records how many rows there should be, so
removing the latest rows is noticed too. This makes tampering evident to anyone
holding the secret; it cannot prevent it.
"""
import hashlib
import hmac
import json
import sqlite3
from contextlib import nullcontext
from datetime import datetime, timezone

from app import config
from app.db import transaction

GENESIS = "0" * 64


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _sign(*parts) -> str:
    message = json.dumps(parts, ensure_ascii=False).encode()
    return hmac.new(config.audit_secret(), message, hashlib.sha256).hexdigest()


def _head(seq: int, row_hash: str) -> str:
    return f"{seq}:{_sign('head', seq, row_hash)}"


def append(conn: sqlite3.Connection, event: str, payload: dict,
           task_id: str | None = None, call_id: str | None = None) -> None:
    with nullcontext() if conn.in_transaction else transaction(conn):
        last = conn.execute("SELECT seq, hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        seq, previous = (last["seq"] + 1, last["hash"]) if last else (1, GENESIS)
        row = (seq, now(), event, task_id, call_id, json.dumps(payload, ensure_ascii=False), previous)
        row_hash = _sign(*row)
        conn.execute("INSERT INTO audit_log (seq, ts, event, task_id, call_id, payload_json, prev_hash, hash)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (*row, row_hash))
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('audit_head', ?)", (_head(seq, row_hash),))


def verify(conn: sqlite3.Connection) -> dict:
    previous, expected = GENESIS, 1
    for row in conn.execute("SELECT seq, ts, event, task_id, call_id, payload_json, prev_hash, hash"
                            " FROM audit_log ORDER BY seq"):
        values = tuple(row)
        if row["seq"] != expected or row["prev_hash"] != previous or not hmac.compare_digest(_sign(*values[:-1]), row["hash"]):
            return {"ok": False, "rows": expected - 1, "bad_row": expected,
                    "message": f"Row {expected} was changed, removed or reordered"}
        previous, expected = row["hash"], expected + 1
    rows = expected - 1
    head = conn.execute("SELECT value FROM settings WHERE key = 'audit_head'").fetchone()
    if (head is None and rows) or (head and head["value"] != _head(rows, previous)):
        return {"ok": False, "rows": rows, "bad_row": expected, "message": f"Rows after {rows} are missing"}
    return {"ok": True, "rows": rows, "bad_row": None, "message": f"All {rows} rows are intact"}
