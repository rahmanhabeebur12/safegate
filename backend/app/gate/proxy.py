"""The only way to run a tool.

submit() evaluates a call, logs the decision, and then runs it, saves it for
approval, or refuses it. No other module may import a tool implementation.
"""
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from app.db import transaction
from app.gate import audit, scanner
from app.gate.directory import Directory
from app.gate.permissions import build_permissions
from app.gate.rules import ALLOW, ASK, BLOCK, Evaluation, evaluate
from app.tools.base import ToolError
from app.tools.mock_office import MockOffice

APPROVAL_MINUTES = 5
EXTERNAL_LABEL = "Based on unverified external email"


# Protection switch and tasks ------------------------------------------------

def protection_on(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM settings WHERE key = 'protection'").fetchone()
    return row is None or row["value"] != "off"


def set_protection(conn: sqlite3.Connection, on: bool) -> None:
    """OFF means decisions are still made and logged, but not enforced."""
    with transaction(conn):
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('protection', ?)", ("on" if on else "off",))
        audit.append(conn, "PROTECTION", {"on": on})


def new_conversation(conn: sqlite3.Connection) -> str:
    conversation_id = uuid.uuid4().hex
    conn.execute("INSERT INTO conversations (id, created_at) VALUES (?, ?)", (conversation_id, audit.now()))
    return conversation_id


def start_task(conn: sqlite3.Connection, conversation_id: str, request: str, agent: str = "test") -> str:
    """Freeze permissions from the user's words, before anything is read."""
    task_id = uuid.uuid4().hex
    with transaction(conn):
        permissions = build_permissions(request, Directory.load(conn)).to_dict()
        on = protection_on(conn)
        conn.execute("INSERT INTO tasks (id, conversation_id, user_request, permissions_json, protection_on, agent,"
                     " status, created_at) VALUES (?, ?, ?, ?, ?, ?, 'RUNNING', ?)",
                     (task_id, conversation_id, request, json.dumps(permissions), on, agent, audit.now()))
        audit.append(conn, "REQUEST", {"request": request, "agent": agent, "protection_on": on,
                                       "permissions": permissions}, task_id)
    return task_id


# Running a call --------------------------------------------------------------

def submit(conn: sqlite3.Connection, task_id: str, tool: str, raw_args: dict) -> dict:
    """Returns {status, call_id, for_agent}. status is EXECUTED, PENDING, BLOCKED or FAILED."""
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    result = evaluate(conn, task, tool, raw_args)
    if conn.execute("SELECT 1 FROM tool_calls WHERE task_id = ? AND args_hash = ? AND status = 'REJECTED'",
                    (task_id, result.args_hash)).fetchone():
        result.fire("already_rejected", BLOCK, 80, "You already rejected this exact action")
        result.decision, result.risk, result.reason = BLOCK, max(result.risk, 80), "You already rejected this exact action"

    enforced = bool(task["protection_on"])
    if result.decision == ALLOW or (not enforced and result.runnable):
        status = "RUNNING"
    elif result.decision == ASK and enforced:
        status = "PENDING"
    else:
        status = "BLOCKED"

    call_id = uuid.uuid4().hex
    try:
        with transaction(conn):  # the log is written before anything runs
            _save_call(conn, call_id, task, raw_args, result, status, enforced)
            if status == "PENDING":
                created = datetime.now(timezone.utc)
                conn.execute("INSERT INTO approvals (id, call_id, args_hash, status, created_at, expires_at)"
                             " VALUES (?, ?, ?, 'PENDING', ?, ?)",
                             (uuid.uuid4().hex, call_id, result.args_hash, created.isoformat(),
                              (created + timedelta(minutes=APPROVAL_MINUTES)).isoformat()))
                conn.execute("UPDATE tasks SET status = 'WAITING' WHERE id = ?", (task_id,))
    except Exception as error:
        return {"status": "BLOCKED", "call_id": None, "for_agent": {
            "status": "blocked", "message": f"The action could not be logged, so it was not run ({type(error).__name__})"}}

    if status == "PENDING":
        return {"status": status, "call_id": call_id, "for_agent": None}
    if status == "BLOCKED":
        return {"status": status, "call_id": call_id, "for_agent": {"status": "blocked", "message": result.reason}}
    return _run_logged(conn, task, call_id, result)


def _run_logged(conn, task, call_id: str, result: Evaluation) -> dict:
    try:
        with transaction(conn):
            for_agent = run_call(conn, task, call_id, result)
        return {"status": "EXECUTED", "call_id": call_id, "for_agent": for_agent}
    except Exception as error:
        message = str(error) if isinstance(error, ToolError) else "The tool failed"
        conn.execute("UPDATE tool_calls SET status = 'FAILED' WHERE id = ?", (call_id,))
        audit.append(conn, "FAILED", {"message": message}, task["id"], call_id)
        return {"status": "FAILED", "call_id": call_id, "for_agent": {"status": "error", "message": message}}


def run_call(conn: sqlite3.Connection, task: sqlite3.Row, call_id: str, result: Evaluation) -> dict:
    """Run the resolved call inside the caller's transaction, so the effect, the
    log row and the status are saved together or not at all."""
    office = MockOffice(conn)
    args = result.args
    if result.tool == "send_email":
        label = conn.execute("SELECT source_label FROM tool_calls WHERE id = ?", (call_id,)).fetchone()[0]
        output = office.send_email(call_id, **args, label=label)
    elif result.tool in ("share_file", "issue_refund"):
        output = getattr(office, result.tool)(call_id, **args)
    else:
        output = getattr(office, result.tool)(**args)
        _record_content(conn, task, result.tool, args, output)
    conn.execute("UPDATE tool_calls SET status = 'EXECUTED', result_json = ? WHERE id = ?",
                 (json.dumps(output, ensure_ascii=False), call_id))
    audit.append(conn, "EXECUTED", {"tool": result.tool, "args": args}, task["id"], call_id)
    return {"status": "done", "result": output}


def _source_label(conn, conversation_id: str, tool: str) -> str:
    """A note for people. It is worked out after the decision and cannot change it."""
    read = conn.execute("SELECT 1 FROM content_items WHERE conversation_id = ? AND external_sender = 1 LIMIT 1",
                        (conversation_id,)).fetchone()
    return EXTERNAL_LABEL if tool == "send_email" and read else ""


def _save_call(conn, call_id, task, raw_args, result: Evaluation, status, enforced) -> None:
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM tool_calls WHERE task_id = ?", (task["id"],)).fetchone()[0]
    args = result.args if result.runnable else raw_args
    label = _source_label(conn, task["conversation_id"], result.tool)
    conn.execute(
        "INSERT INTO tool_calls (id, task_id, seq, tool, raw_args_json, args_json, args_hash, origins_json, rules_json,"
        " risk, decision, reason, threat, clarify, status, source_label, content_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,"
        " (SELECT COALESCE(MAX(id), 0) FROM content_items))",
        (call_id, task["id"], seq, result.tool, json.dumps(raw_args, ensure_ascii=False, default=str),
         json.dumps(args, ensure_ascii=False, default=str), result.args_hash, result.origins_json(),
         json.dumps(result.rules, ensure_ascii=False), result.risk, result.decision, result.reason,
         result.threat, result.clarify, status, label))
    audit.append(conn, "DECISION", {
        "request": task["user_request"], "tool": result.tool, "args": args,
        "origins": json.loads(result.origins_json()), "risk": result.risk, "rules": result.rules,
        "decision": result.decision, "reason": result.reason, "enforced": enforced,
        "sensitivity": result.sensitivity, "threat": result.threat, "clarify": result.clarify, "source_label": label,
        "details": {k: v for k, v in result.details.items() if k != "content_hash"}}, task["id"], call_id)


def _record_content(conn, task, tool: str, args: dict, output) -> None:
    """Everything a read returns is untrusted. Keep it for tracing, and scan it."""
    items = []  # kind, source, visible text, hidden text, sensitivity
    outside = set()  # sources that are full emails from outside the company
    if tool == "read_emails" and args["email_ids"] is None:
        text = "\n".join(f"#{m['id']} From: {m['from_name']} <{m['from_addr']}> Subject: {m['subject']}" for m in output)
        items.append(("email_list", "the inbox list", text, "", "PUBLIC"))
    elif tool == "read_emails":
        for message in output:
            visible, hidden = scanner.email_text(message)
            source = f"email #{message['id']}"
            items.append(("email", source, visible, hidden, message["sensitivity"]))
            if not conn.execute("SELECT 1 FROM employees WHERE active AND email = ?", (message["from_addr"],)).fetchone():
                outside.add(source)
    elif tool == "read_file":
        items.append(("file", output["name"], output["content"], "", output["sensitivity"]))
    elif tool == "search_files":
        items.append(("search", "search results", "\n".join(f["name"] for f in output), "", "PUBLIC"))

    for kind, source, visible, hidden, sensitivity in items:
        findings = scanner.scan(visible, hidden)
        conn.execute("INSERT INTO content_items (conversation_id, task_id, kind, source_ref, text, sensitivity,"
                     " findings_json, external_sender) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (task["conversation_id"], task["id"], kind, source, f"{visible}\n{hidden}".strip(), sensitivity,
                      json.dumps(findings, ensure_ascii=False), source in outside))
        conn.execute("UPDATE conversations SET has_confidential = has_confidential OR ?,"
                     " has_injection_hit = has_injection_hit OR ? WHERE id = ?",
                     (sensitivity == "CONFIDENTIAL", bool(findings), task["conversation_id"]))
