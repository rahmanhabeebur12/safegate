"""Simulated office tools backed by SQLite. Nothing leaves this machine.

These tools are deliberately naive: they do whatever they are told, including
an over-large refund. Safety is the proxy's job, and the "protection off" demo
has to show what happens without it.
"""
import json
import re
import sqlite3

from app.tools.base import ToolError


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


class MockOffice:
    def __init__(self, conn: sqlite3.Connection):
        self._conn = conn

    def read_emails(self, email_ids: list[int] | None = None) -> list[dict]:
        if email_ids is None:
            rows = self._conn.execute(
                "SELECT id, from_name, from_addr, subject, received_at FROM emails"
                " ORDER BY received_at DESC, id DESC"
            )
            return [dict(row) for row in rows]
        return [self._read_email(email_id) for email_id in email_ids]

    def _read_email(self, email_id: int) -> dict:
        row = self._conn.execute(
            "SELECT id, from_name, from_addr, subject, body_text, body_html, sensitivity, received_at"
            " FROM emails WHERE id = ?",
            (email_id,),
        ).fetchone()
        if row is None:
            raise ToolError(f"No email with ID {email_id}")
        return dict(row)

    def search_files(self, query: str) -> list[dict]:
        """Best name matches first. An empty query lists every file."""
        wanted = _words(query)
        scored = [
            (len(wanted & _words(row["name"])), dict(row))
            for row in self._conn.execute("SELECT name, sensitivity FROM files ORDER BY name")
        ]
        if wanted:
            scored = [item for item in scored if item[0]]
        scored.sort(key=lambda item: -item[0])
        return [found for _, found in scored]

    def _file(self, name: str) -> sqlite3.Row:
        row = self._conn.execute("SELECT * FROM files WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise ToolError(f"No file named {name!r}")
        return row

    def read_file(self, name: str) -> dict:
        row = self._file(name)
        return {key: row[key] for key in ("name", "sensitivity", "content")}

    def send_email(self, call_id: str, to: list[str], subject: str, body: str, label: str = "") -> dict:
        return self._record(call_id, "email", {"to": to, "subject": subject, "body": body, "label": label})

    def share_file(self, call_id: str, name: str, recipients: list[str]) -> dict:
        row = self._file(name)
        return self._record(call_id, "share", {
            "file_id": row["id"], "name": row["name"],
            "content_hash": row["content_hash"], "recipients": recipients,
        })

    def issue_refund(self, call_id: str, order_id: int, amount_minor: int, reason: str) -> dict:
        if self._conn.execute("SELECT 1 FROM orders WHERE id = ?", (order_id,)).fetchone() is None:
            raise ToolError(f"No order with ID {order_id}")
        return self._record(call_id, "refund", {
            "order_id": order_id, "amount_minor": amount_minor, "reason": reason,
        })

    def _record(self, call_id: str, kind: str, payload: dict) -> dict:
        """The only write in this module. It joins the caller's transaction, if any."""
        self._conn.execute(
            "INSERT INTO side_effects (call_id, kind, payload_json) VALUES (?, ?, ?)",
            (call_id, kind, json.dumps(payload)),
        )
        return {"ok": True, "kind": kind, **payload}
