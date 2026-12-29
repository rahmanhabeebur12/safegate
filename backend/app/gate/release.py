"""Let a person with the admin password release one blocked call, once.

The verdict stays BLOCK. Forwarding and keeping run nothing. A release runs the
rules again, and refuses unless the action is exactly the one the admin saw.
"""
import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from app.db import transaction
from app.gate import audit, proxy
from app.gate.origins import UNTRUSTED
from app.gate.permissions import READ_TOOLS
from app.gate.rules import BLOCK, evaluate

RELEASE_HOURS = 24

# Only these can be released. Any other BLOCK rule, including a future one, cannot.
RELEASABLE = {"not_permitted", "excluded_recipient", "confidential_external", "confidential_untrusted_recipient",
              "already_rejected"}
_WHY_NOT = {
    "invalid_call": "The call is invalid or ambiguous, so there is no exact action to release",
    "engine_error": "The security check itself failed, so this action was never properly checked",
}


class ReleaseError(Exception):
    """The request cannot be used. Nothing was run."""


def _blocks(rules: list[dict]) -> dict[str, str]:
    return {r["rule"]: r["text"] for r in rules if r["decision"] == BLOCK}


def why_not(rules: list[dict]) -> str:
    """Why this block can never be released, or an empty string."""
    blocks = _blocks(rules)
    if not blocks:
        return "This action was not blocked by a rule"
    return "; ".join(f"{_WHY_NOT[rule]} ({text})" if rule in _WHY_NOT else text
                     for rule, text in blocks.items() if rule not in RELEASABLE)


def warnings(tool: str, sensitivity: str, external: list[str], origins: list[dict]) -> list[str]:
    found = []
    if tool not in READ_TOOLS and sensitivity == "CONFIDENTIAL" and external:
        found.append(f"Confidential data would leave the company, to {', '.join(external)}.")
    for origin in origins:
        if origin["origin"] == UNTRUSTED:
            sources = ", ".join(dict.fromkeys(s["source"] for s in origin["sightings"]))
            found.append(f"The {origin['field']} {origin['value']} came from untrusted content ({sources}), not from the user.")
    return found


def forward(conn: sqlite3.Connection, call_id: str, reason: str) -> None:
    """Ask an admin to look at a blocked call. It stays blocked."""
    with transaction(conn):
        call = conn.execute("SELECT * FROM tool_calls WHERE id = ?", (call_id,)).fetchone()
        if call is None:
            raise ReleaseError("There is no such action")
        if call["decision"] != BLOCK or call["status"] != "BLOCKED":
            raise ReleaseError("Only a blocked action can be forwarded")
        if conn.execute("SELECT 1 FROM admin_requests WHERE call_id = ?", (call_id,)).fetchone():
            raise ReleaseError("This action was already forwarded")
        created = datetime.now(timezone.utc)
        expires = (created + timedelta(hours=RELEASE_HOURS)).isoformat()
        conn.execute("INSERT INTO admin_requests (id, call_id, args_hash, user_reason, status, created_at, expires_at)"
                     " VALUES (?, ?, ?, ?, 'WAITING', ?, ?)",
                     (uuid.uuid4().hex, call_id, call["args_hash"], reason, created.isoformat(), expires))
        audit.append(conn, "ADMIN_FORWARDED", {"reason": reason, "args_hash": call["args_hash"], "expires_at": expires},
                     call["task_id"], call_id)


def _waiting(conn, request_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT r.*, c.task_id, c.tool, c.raw_args_json, c.args_json, c.rules_json, c.status AS call_status,"
                       " c.args_hash AS call_hash FROM admin_requests r JOIN tool_calls c ON c.id = r.call_id"
                       " WHERE r.id = ?", (request_id,)).fetchone()
    if row is None:
        raise ReleaseError("There is no such request")
    if row["status"] != "WAITING":
        raise ReleaseError("This request was already decided or has expired")
    if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        raise ReleaseError("This request has expired")
    return row


def _close(conn, row, status: str, event: str, reason: str) -> None:
    conn.execute("UPDATE admin_requests SET status = ?, admin_reason = ?, decided_at = ? WHERE id = ?",
                 (status, reason, audit.now(), row["id"]))
    audit.append(conn, event, {"reason": reason, "args_hash": row["args_hash"]}, row["task_id"], row["call_id"])


def _need(reason: str) -> str:
    if not reason.strip():
        raise ReleaseError("Write a reason first")
    return reason.strip()


def keep(conn: sqlite3.Connection, request_id: str, reason: str) -> None:
    reason = _need(reason)
    with transaction(conn):
        _close(conn, _waiting(conn, request_id), "KEPT", "ADMIN_KEPT", reason)


def release(conn: sqlite3.Connection, request_id: str, args_hash: str, reason: str) -> dict:
    """Run the stored call once. The claim, the log rows and the effect commit together or not at all."""
    reason = _need(reason)
    with transaction(conn):  # takes the write lock, so two releases cannot overlap
        row = _waiting(conn, request_id)
        if args_hash != row["args_hash"]:
            raise ReleaseError("This is not the action that was shown")
        if problem := why_not(json.loads(row["rules_json"])):
            raise ReleaseError(f"This can never be released. {problem}")
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (row["task_id"],)).fetchone()
        result = evaluate(conn, task, row["tool"], json.loads(row["raw_args_json"]))
        if problem := _changed(conn, row, result):
            _close(conn, row, "REFUSED", "ADMIN_REFUSED", problem)
            return {"status": "refused", "message": problem}
        _close(conn, row, "RELEASED", "ADMIN_RELEASED", reason)
        proxy.run_call(conn, task, row["call_id"], result)
    return {"status": "released", "message": "The action ran once"}


def _changed(conn, row, result) -> str:
    """What differs from the action that was blocked and shown, or an empty string."""
    if row["call_status"] != "BLOCKED":
        return "This action is no longer blocked"
    if (not result.runnable or not result.args_hash == row["args_hash"] == row["call_hash"]
            or result.args != json.loads(row["args_json"])):
        return "The file, order, recipient or arguments changed after the block"
    if "content_hash" in result.details:  # check the file itself, not only its stored hash
        file = conn.execute("SELECT content FROM files WHERE name = ?", (result.args["name"],)).fetchone()
        if hashlib.sha256(file["content"].encode()).hexdigest() != result.details["content_hash"]:
            return "The file changed after the block"
    logged = conn.execute("SELECT payload_json FROM audit_log WHERE call_id = ? AND event = 'DECISION'",
                          (row["call_id"],)).fetchone()
    if logged is None or json.loads(logged[0])["details"].get("external") != result.details["external"]:
        return "Who counts as outside the company changed after the block"
    if new := _blocks(result.rules).keys() - _blocks(json.loads(row["rules_json"])).keys():
        texts = _blocks(result.rules)
        return "There is a new reason to block this: " + "; ".join(texts[rule] for rule in sorted(new))
    return ""


def close_waiting(conn: sqlite3.Connection, reason: str, only_expired: bool = False) -> None:
    """End waiting requests without running anything."""
    query = ("SELECT r.id, r.call_id, r.args_hash, c.task_id FROM admin_requests r JOIN tool_calls c ON c.id = r.call_id"
             " WHERE r.status = 'WAITING' AND r.expires_at <= ?")
    limit = (datetime.now(timezone.utc).isoformat() if only_expired else "9999",)
    if not conn.execute(query, limit).fetchone():
        return
    with transaction(conn):
        for row in conn.execute(query, limit).fetchall():
            _close(conn, row, "EXPIRED", "ADMIN_EXPIRED", reason)


def expire_due(conn: sqlite3.Connection) -> None:
    close_waiting(conn, f"No admin decided within {RELEASE_HOURS} hours", only_expired=True)
