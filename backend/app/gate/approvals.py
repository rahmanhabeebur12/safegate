"""Decide a paused call. The rules run again at the moment of approval."""
import json
import sqlite3
from datetime import datetime, timezone

from app.db import transaction
from app.gate import audit, proxy
from app.gate.rules import BLOCK, evaluate


class ApprovalError(Exception):
    """The approval cannot be used. Nothing was run."""


def _pending(conn, approval_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT a.*, c.task_id, c.tool, c.raw_args_json FROM approvals a"
                       " JOIN tool_calls c ON c.id = a.call_id WHERE a.id = ?", (approval_id,)).fetchone()
    if row is None:
        raise ApprovalError("There is no such approval")
    if row["status"] != "PENDING":
        raise ApprovalError(f"This action was already {row['status'].lower()}")
    if datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
        raise ApprovalError("This approval has expired")
    return row


def _close(conn, row, approval_status: str, call_status: str, event: str, payload: dict) -> None:
    conn.execute("UPDATE approvals SET status = ?, decided_at = ? WHERE id = ?", (approval_status, audit.now(), row["id"]))
    conn.execute("UPDATE tool_calls SET status = ? WHERE id = ?", (call_status, row["call_id"]))
    audit.append(conn, event, payload, row["task_id"], row["call_id"])


def approve(conn: sqlite3.Connection, approval_id: str, args_hash: str) -> dict:
    """Run the call once. The claim, the tool's effect and the log commit together."""
    with transaction(conn):  # takes the write lock, so two approvals cannot overlap
        row = _pending(conn, approval_id)
        if args_hash != row["args_hash"]:
            raise ApprovalError("This is not the action that was shown")
        task = conn.execute("SELECT * FROM tasks WHERE id = ?", (row["task_id"],)).fetchone()
        result = evaluate(conn, task, row["tool"], json.loads(row["raw_args_json"]))
        if result.decision == BLOCK or not result.runnable or result.args_hash != row["args_hash"]:
            reason = result.reason if result.decision == BLOCK else "The file, order or recipient changed after you were asked"
            _close(conn, row, "REJECTED", "REFUSED", "REFUSED", {"reason": reason})
            for_agent = {"status": "blocked", "message": reason}
        else:
            _close(conn, row, "APPROVED", "APPROVED", "APPROVED", {"args_hash": args_hash})
            for_agent = proxy.run_call(conn, task, row["call_id"], result)
        conn.execute("UPDATE tasks SET status = 'RUNNING' WHERE id = ?", (row["task_id"],))
    return {"task_id": row["task_id"], "for_agent": for_agent}


def reject(conn: sqlite3.Connection, approval_id: str) -> dict:
    with transaction(conn):
        row = _pending(conn, approval_id)
        _close(conn, row, "REJECTED", "REJECTED", "REJECTED", {})
        conn.execute("UPDATE tasks SET status = 'RUNNING' WHERE id = ?", (row["task_id"],))
    return {"task_id": row["task_id"], "for_agent": {
        "status": "rejected", "message": "The user rejected this action. Do not try it again."}}


def expire_due(conn: sqlite3.Connection) -> list[str]:
    """Close approvals that ran out of time. Returns the tasks that were waiting."""
    query = ("SELECT a.id, a.call_id, c.task_id FROM approvals a JOIN tool_calls c ON c.id = a.call_id"
             " WHERE a.status = 'PENDING' AND a.expires_at <= ?")
    moment = (datetime.now(timezone.utc).isoformat(),)
    if not conn.execute(query, moment).fetchone():
        return []
    with transaction(conn):
        rows = conn.execute(query, moment).fetchall()
        for row in rows:
            _close(conn, row, "EXPIRED", "EXPIRED", "EXPIRED", {})
    return [row["task_id"] for row in rows]
