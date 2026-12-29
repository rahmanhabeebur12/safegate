"""Tasks for an outside AI agent that connects through MCP.

The user starts the task on the page, so permissions come only from what they
typed there. The agent holds a random token that names the task and expires.
With it, the agent can propose tool calls and nothing else. Every call goes
through the same proxy as any other, with protection always ON.
"""
import hashlib
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

from app.agent import loop
from app.gate import audit, proxy

AGENT = "External agent (MCP)"
TOKEN_MINUTES = 30

# One call at a time, so the same call sent twice cannot ask for two approvals.
_lock = threading.Lock()


class Refused(Exception):
    """The call was not considered. The message is safe to show."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_external(conn: sqlite3.Connection, task_id: str) -> bool:
    return conn.execute("SELECT 1 FROM external_tasks WHERE task_id = ?", (task_id,)).fetchone() is not None


def start(conn: sqlite3.Connection, request: str) -> dict:
    """Create the task and its token. Only a hash of the token is kept."""
    task_id = proxy.start_task(conn, proxy.new_conversation(conn), request, AGENT)
    # The switch on the page never applies here. No token exists yet, so no call can come first.
    conn.execute("UPDATE tasks SET protection_on = 1 WHERE id = ?", (task_id,))
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)).isoformat()
    conn.execute("INSERT INTO external_tasks (task_id, token_hash, expires_at) VALUES (?, ?, ?)",
                 (task_id, _hash(token), expires))
    audit.append(conn, "EXTERNAL_TASK", {"agent": AGENT, "protection_on": True, "expires_at": expires}, task_id)
    permissions = conn.execute("SELECT permissions_json FROM tasks WHERE id = ?", (task_id,)).fetchone()[0]
    return {"token": token, "expires_at": expires, "permissions": json.loads(permissions)}


def call(conn: sqlite3.Connection, token: str, tool: str, args: dict) -> dict:
    """Pass one call to the proxy and return what the agent may see."""
    with _lock:
        loop.expire(conn)
        task = _task(conn, token)
        if token in tool + json.dumps(args, ensure_ascii=False):
            _refuse(conn, "The call contained the access token", task["id"])  # arguments are logged; the token must not be
        if (earlier := _asked_before(conn, task["id"], tool, args)) is not None:
            return earlier
        if task["status"] == "WAITING":
            _refuse(conn, "Another action is waiting for the user's approval. Nothing else can run until they decide", task["id"])
        if conn.execute("SELECT COUNT(*) FROM tool_calls WHERE task_id = ?", (task["id"],)).fetchone()[0] >= loop.MAX_CALLS:
            _refuse(conn, "This task has used all its tool calls", task["id"])
        outcome = proxy.submit(conn, task["id"], tool, args)
        return _WAITING if outcome["status"] == "PENDING" else outcome["for_agent"]


_WAITING = {"status": "waiting_for_approval", "message":
            "Waiting for approval. Nothing has been done yet. Tell the user to decide on the SafeGate page. "
            "After they have, make this same call again to get the result. It will not run twice."}


def _task(conn, token: str) -> sqlite3.Row:
    task = conn.execute("SELECT t.id, t.status, e.expires_at FROM external_tasks e JOIN tasks t ON t.id = e.task_id"
                        " WHERE e.token_hash = ?", (_hash(token),)).fetchone() if token else None
    if task is None:
        _refuse(conn, "The access token is missing or wrong. The user must start an external task on the SafeGate page")
    if datetime.fromisoformat(task["expires_at"]) <= datetime.now(timezone.utc):
        _refuse(conn, "The access token has expired. The user must start a new external task", task["id"])
    if task["status"] not in ("RUNNING", "WAITING"):
        _refuse(conn, "This task has ended. The user must start a new external task", task["id"])
    return task


def _refuse(conn, reason: str, task_id: str | None = None) -> None:
    audit.append(conn, "MCP_REFUSED", {"agent": AGENT, "reason": reason}, task_id)
    raise Refused(reason)


def _asked_before(conn, task_id: str, tool: str, args: dict) -> dict | None:
    """The state of this exact call if the user was already asked about it."""
    for row in conn.execute("SELECT c.raw_args_json, c.status, c.result_json FROM tool_calls c JOIN approvals a ON a.call_id = c.id"
                            " WHERE c.task_id = ? AND c.tool = ?", (task_id, tool)):
        if json.loads(row["raw_args_json"]) == args:
            if row["status"] == "PENDING":
                return _WAITING
            if row["status"] == "EXECUTED":
                return {"status": "done", "message": "The user approved this and it ran once.", "result": json.loads(row["result_json"])}
            if row["status"] == "REJECTED":
                return {"status": "rejected", "message": "The user rejected this action. Do not try it again."}
            return {"status": "blocked", "message": "This action was not run, because something changed after the user was asked"}
    return None
