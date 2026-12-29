"""Runs a task: ask the agent, pass its calls to the proxy, repeat.

All state is in SQLite. When the proxy needs approval the loop saves and
returns, so there is no waiting code that could run the tool by accident.
queued_calls[0] is always the call being handled.
"""
import json
import sqlite3
import time

from app.agent.base import Agent, AgentError
from app.gate import approvals, audit, proxy
from app.gate.text import rupees

MAX_STEPS = 8    # times the agent may be asked per task
MAX_CALLS = 25   # tool calls per task


class Busy(Exception):
    """This chat has unfinished work."""


def _load(conn, task_id: str) -> tuple[sqlite3.Row, list, list]:
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return task, json.loads(task["messages_json"]), json.loads(task["queued_calls_json"])


def _save(conn, task_id: str, messages: list, queue: list) -> None:
    conn.execute("UPDATE tasks SET messages_json = ?, queued_calls_json = ? WHERE id = ?",
                 (json.dumps(messages, ensure_ascii=False), json.dumps(queue, ensure_ascii=False), task_id))


def begin(conn: sqlite3.Connection, conversation_id: str, text: str, agent: Agent) -> str:
    """Create the task. The caller then calls run()."""
    last = conn.execute("SELECT * FROM tasks WHERE conversation_id = ? ORDER BY rowid DESC LIMIT 1",
                        (conversation_id,)).fetchone()
    if last and last["status"] == "WAITING":
        raise Busy("Approve or reject the pending action first")
    if last and last["status"] == "RUNNING":
        raise Busy("The assistant is still working on your last message")
    history = json.loads(last["messages_json"]) if last else []
    task_id = proxy.start_task(conn, conversation_id, text, agent.name)
    _save(conn, task_id, [*history, {"role": "user", "text": text}], [])
    return task_id


def run(conn: sqlite3.Connection, task_id: str, agent: Agent) -> None:
    """Work until the task is done, stopped or waiting for approval."""
    try:
        _run(conn, task_id, agent)
    except AgentError as error:
        if _is_running(conn, task_id):
            stop(conn, task_id, f"{error}.")
    except Exception as error:
        stop(conn, task_id, f"Something went wrong ({type(error).__name__}), so the task was stopped.")
        raise


def _run(conn, task_id: str, agent: Agent) -> None:
    task, messages, queue = _load(conn, task_id)
    steps = task["step_count"]
    calls_made = conn.execute("SELECT COUNT(*) FROM tool_calls WHERE task_id = ?", (task_id,)).fetchone()[0]
    while True:
        while queue:
            if not _is_running(conn, task_id):
                return
            if calls_made >= MAX_CALLS:
                return stop(conn, task_id, "I stopped because this task needed too many actions.")
            calls_made += 1
            started = time.perf_counter()
            outcome = proxy.submit(conn, task_id, queue[0]["name"], queue[0]["args"])
            # The whole proxy call: checks, log writes and the simulated tool. No AI time.
            conn.execute("UPDATE tool_calls SET latency_ms = ? WHERE id = ?",
                         ((time.perf_counter() - started) * 1000, outcome["call_id"]))
            if outcome["status"] == "PENDING":
                return
            _answer(messages, queue, outcome["for_agent"])
            _save(conn, task_id, messages, queue)
        if steps >= MAX_STEPS:
            return stop(conn, task_id, "I stopped because this task needed too many steps.")
        steps += 1
        conn.execute("UPDATE tasks SET step_count = ? WHERE id = ?", (steps, task_id))
        reply = agent.next(messages)
        if not _is_running(conn, task_id):  # the demo was reset while the agent was thinking
            return
        messages.append({"role": "assistant", "text": reply.text, "calls": reply.calls, "raw": reply.raw})
        queue = list(reply.calls)
        _save(conn, task_id, messages, queue)
        if not queue:
            conn.execute("UPDATE tasks SET status = 'DONE' WHERE id = ?", (task_id,))
            return


def _is_running(conn, task_id: str) -> bool:
    return conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()["status"] == "RUNNING"


def _answer(messages: list, queue: list, result: dict) -> None:
    call = queue.pop(0)
    messages.append({"role": "tool", "id": call["id"], "name": call["name"], "result": result})


def decided(conn: sqlite3.Connection, task_id: str, for_agent: dict) -> None:
    """Record the outcome of an approval. The caller then calls run()."""
    _, messages, queue = _load(conn, task_id)
    _answer(messages, queue, for_agent)
    _save(conn, task_id, messages, queue)


def stop(conn: sqlite3.Connection, task_id: str, message: str) -> None:
    """End a task early. Unanswered calls are marked as not run, so the chat can go on."""
    _, messages, queue = _load(conn, task_id)
    if done := _already_done(conn, task_id):
        message += f" Before that, this was already done: {done}."
    while queue:
        _answer(messages, queue, {"status": "not_run", "message": "The task was stopped"})
    messages.append({"role": "assistant", "text": message, "calls": [], "raw": None})
    _save(conn, task_id, messages, queue)
    conn.execute("UPDATE tasks SET status = 'STOPPED' WHERE id = ?", (task_id,))
    audit.append(conn, "STOPPED", {"message": message}, task_id)


def _already_done(conn, task_id: str) -> str:
    """Actions that took effect in this task, so an error never hides them."""
    parts = []
    for row in conn.execute("SELECT s.kind, s.payload_json FROM side_effects s JOIN tool_calls c ON c.id = s.call_id"
                            " WHERE c.task_id = ? ORDER BY s.id", (task_id,)):
        payload = json.loads(row["payload_json"])
        parts.append({"email": lambda: f"email sent to {', '.join(payload['to'])}",
                      "share": lambda: f"{payload['name']} shared with {', '.join(payload['recipients'])}",
                      "refund": lambda: f"{rupees(payload['amount_minor'])} refunded on order {payload['order_id']}"}[row["kind"]]())
    return "; ".join(parts)


def expire(conn: sqlite3.Connection) -> None:
    for task_id in approvals.expire_due(conn):
        stop(conn, task_id, "The approval ran out of time, so nothing was done. Ask again if you still want it.")


def stop_all(conn: sqlite3.Connection, message: str) -> None:
    """Close every pending approval without running it, and end every unfinished task."""
    for row in conn.execute("SELECT id FROM approvals WHERE status = 'PENDING'").fetchall():
        try:
            approvals.reject(conn, row["id"])
        except approvals.ApprovalError:
            pass  # it ran out of time just now; expire() below closes it
    expire(conn)
    for row in conn.execute("SELECT id FROM tasks WHERE status IN ('RUNNING', 'WAITING')").fetchall():
        stop(conn, row["id"], message)


def recover(conn: sqlite3.Connection) -> None:
    """After a restart, stop tasks that were cut off. Waiting ones can still be approved."""
    for row in conn.execute(
            "SELECT id FROM tasks t WHERE status = 'RUNNING' OR (status = 'WAITING' AND NOT EXISTS"
            " (SELECT 1 FROM tool_calls c JOIN approvals a ON a.call_id = c.id"
            " WHERE c.task_id = t.id AND a.status = 'PENDING'))").fetchall():
        stop(conn, row["id"], "The app was restarted, so this task was stopped.")
