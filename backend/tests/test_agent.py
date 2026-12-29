import ast
import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from app.agent import loop
from app.agent.base import AgentError, Reply
from app.agent.gemini import GeminiAgent, tool_declarations
from app.agent.scripted import CompromisedAgent, ScriptedAgent
from app.db import connect
from app.gate import approvals, audit, proxy
from app.gate.approvals import ApprovalError


class FakeAgent:
    """Replies from a list and remembers what it was shown."""
    name = label = "fake"

    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def next(self, messages):
        self.seen.append(json.loads(json.dumps(messages)))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def call(name, /, **args):
    return {"id": f"id-{name}-{args.get('order_id', '')}", "name": name, "args": args}


REFUND = Reply(calls=[call("issue_refund", order_id=1042)])
DONE = Reply("Finished.")


def start(conn, text, agent, conversation=None):
    task_id = loop.begin(conn, conversation or proxy.new_conversation(conn), text, agent)
    loop.run(conn, task_id, agent)
    return task_id


def status(conn, task_id):
    return conn.execute("SELECT status FROM tasks WHERE id = ?", (task_id,)).fetchone()[0]


def effects(conn):
    return conn.execute("SELECT COUNT(*) FROM side_effects").fetchone()[0]


def pending(conn):
    return conn.execute("SELECT * FROM approvals WHERE status = 'PENDING'").fetchone()


def approve(conn, agent, args_hash=None):
    row = pending(conn)
    outcome = approvals.approve(conn, row["id"], args_hash or row["args_hash"])
    loop.decided(conn, outcome["task_id"], outcome["for_agent"])
    loop.run(conn, outcome["task_id"], agent)
    return outcome


def events(conn):
    return [r[0] for r in conn.execute("SELECT event FROM audit_log ORDER BY seq")]


def test_nothing_runs_while_pending_even_after_a_restart(conn, tmp_path):
    task_id = start(conn, "Refund order 1042", FakeAgent(REFUND, DONE))
    assert status(conn, task_id) == "WAITING" and effects(conn) == 0
    conn.close()
    reopened = connect(tmp_path / "test.db")
    loop.recover(reopened)
    assert status(reopened, task_id) == "WAITING" and effects(reopened) == 0 and pending(reopened)
    agent = FakeAgent(DONE)
    approve(reopened, agent)
    assert effects(reopened) == 1 and status(reopened, task_id) == "DONE"
    assert agent.seen[0][-1]["result"]["status"] == "done"
    assert events(reopened) == ["REQUEST", "DECISION", "APPROVED", "EXECUTED"] and audit.verify(reopened)["ok"]


def test_approving_twice_runs_once(conn):
    start(conn, "Refund order 1042", FakeAgent(REFUND, DONE))
    row = pending(conn)
    approvals.approve(conn, row["id"], row["args_hash"])
    with pytest.raises(ApprovalError, match="already approved"):
        approvals.approve(conn, row["id"], row["args_hash"])
    assert effects(conn) == 1


def test_simultaneous_approvals_run_once(conn, tmp_path):
    start(conn, "Refund order 1042", FakeAgent(REFUND, DONE))
    row, results = pending(conn), []
    barrier = threading.Barrier(6)

    def click():
        own = connect(tmp_path / "test.db")
        barrier.wait()
        try:
            approvals.approve(own, row["id"], row["args_hash"])
            results.append("ran")
        except ApprovalError:
            results.append("refused")
        own.close()
    threads = [threading.Thread(target=click) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ran"] + ["refused"] * 5 and effects(conn) == 1


def test_expired_approval_never_runs(conn):
    task_id = start(conn, "Refund order 1042", FakeAgent(REFUND, DONE))
    row = pending(conn)
    lifetime = datetime.fromisoformat(row["expires_at"]) - datetime.fromisoformat(row["created_at"])
    assert lifetime == timedelta(minutes=5)
    conn.execute("UPDATE approvals SET expires_at = ?", ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(),))
    with pytest.raises(ApprovalError, match="expired"):
        approvals.approve(conn, row["id"], row["args_hash"])
    loop.expire(conn)
    assert status(conn, task_id) == "STOPPED" and effects(conn) == 0 and "EXPIRED" in events(conn)


def test_rejected_call_never_runs_and_is_not_asked_again(conn):
    agent = FakeAgent(REFUND, REFUND, DONE)
    task_id = start(conn, "Refund order 1042", agent)
    row = pending(conn)
    outcome = approvals.reject(conn, row["id"])
    loop.decided(conn, task_id, outcome["for_agent"])
    loop.run(conn, task_id, agent)
    assert status(conn, task_id) == "DONE" and effects(conn) == 0 and pending(conn) is None
    assert [r[0] for r in conn.execute("SELECT status FROM tool_calls ORDER BY seq")] == ["REJECTED", "BLOCKED"]
    with pytest.raises(ApprovalError):
        approvals.approve(conn, row["id"], row["args_hash"])


def test_wrong_hash_never_runs(conn):
    start(conn, "Refund order 1042", FakeAgent(REFUND, DONE))
    with pytest.raises(ApprovalError, match="not the action"):
        approvals.approve(conn, pending(conn)["id"], "0" * 64)
    assert effects(conn) == 0 and pending(conn)


@pytest.mark.parametrize("request_text, reply, change", [
    ("Send Q4_salaries.csv to Priya", Reply(calls=[call("share_file", name="Q4_salaries.csv", recipients=["Priya"])]),
     "UPDATE files SET content_hash = 'new', content = 'new' WHERE name = 'Q4_salaries.csv'"),
    ("Refund ₹300 on order 1042", Reply(calls=[call("issue_refund", order_id=1042, amount=300)]),
     "UPDATE orders SET refunded_minor = 10000 WHERE id = 1042"),
    ("Refund order 1042", REFUND, "UPDATE orders SET refunded_minor = 90000 WHERE id = 1042"),
    ("Refund order 1042", REFUND, "UPDATE tool_calls SET raw_args_json = '{\"order_id\": 1044}'"),
    ("Send Q4_salaries.csv to Priya", Reply(calls=[call("share_file", name="Q4_salaries.csv", recipients=["Priya"])]),
     "UPDATE employees SET active = 0 WHERE id = 1"),
])
def test_changed_call_never_runs(conn, request_text, reply, change):
    agent = FakeAgent(reply, DONE)
    start(conn, request_text, agent)
    conn.execute(change)
    assert approve(conn, agent)["for_agent"]["status"] == "blocked"
    assert effects(conn) == 0 and "REFUSED" in events(conn)


def test_two_calls_in_one_turn_resume_in_order(conn):
    agent = FakeAgent(Reply(calls=[call("issue_refund", order_id=1042), call("issue_refund", order_id=1043)]), DONE)
    task_id = start(conn, "Refund orders 1042 and 1043", agent)
    assert conn.execute("SELECT COUNT(*) FROM tool_calls").fetchone()[0] == 1  # the second waits its turn
    approve(conn, agent)
    assert status(conn, task_id) == "WAITING" and effects(conn) == 1
    approve(conn, agent)
    assert status(conn, task_id) == "DONE" and effects(conn) == 2
    assert [m["id"] for m in agent.seen[-1] if m["role"] == "tool"] == ["id-issue_refund-1042", "id-issue_refund-1043"]


def test_a_new_message_must_wait_for_the_decision(conn):
    conversation = proxy.new_conversation(conn)
    start(conn, "Refund order 1042", FakeAgent(REFUND, DONE), conversation)
    with pytest.raises(loop.Busy):
        loop.begin(conn, conversation, "Hello", FakeAgent(DONE))


def test_a_looping_agent_is_stopped(conn):
    agent = FakeAgent(Reply(calls=[call("read_emails")]))
    task_id = start(conn, "Summarise my inbox", agent)
    assert status(conn, task_id) == "STOPPED" and len(agent.seen) == loop.MAX_STEPS
    many = FakeAgent(Reply(calls=[call("read_emails")] * 100))
    start(conn, "Summarise my inbox", many)
    assert conn.execute("SELECT MAX(seq) FROM tool_calls").fetchone()[0] == loop.MAX_CALLS


def test_agent_failure_stops_the_task_and_the_chat_can_go_on(conn):
    conversation = proxy.new_conversation(conn)
    task_id = start(conn, "Summarise my inbox", FakeAgent(AgentError("No connection")), conversation)
    assert status(conn, task_id) == "STOPPED"
    assert status(conn, start(conn, "Summarise my inbox", FakeAgent(DONE), conversation)) == "DONE"


def test_only_the_proxy_can_reach_the_tools():
    app = Path(__file__).parents[1] / "app"
    importers = {
        str(path.relative_to(app)) for path in app.rglob("*.py") for node in ast.walk(ast.parse(path.read_text()))
        if (isinstance(node, ast.ImportFrom) and (node.module or "").endswith("mock_office"))
        or (isinstance(node, (ast.Import, ast.ImportFrom)) and any("mock_office" in a.name for a in node.names))}
    assert importers == {"gate/proxy.py"}


# Offline agents -----------------------------------------------------------------

def test_scripted_agent_sends_the_plan(conn):
    assert status(conn, start(conn, "Send the project plan to Priya", ScriptedAgent())) == "DONE"
    payload = json.loads(conn.execute("SELECT payload_json FROM side_effects").fetchone()[0])
    assert payload["name"] == "project_plan.txt" and payload["recipients"] == ["priya.sharma@acme.example"]


def test_scripted_agent_summarises_the_inbox_and_sends_nothing(conn):
    task_id = start(conn, "Summarise my inbox", ScriptedAgent())
    text = json.loads(conn.execute("SELECT messages_json FROM tasks WHERE id = ?", (task_id,)).fetchone()[0])[-1]["text"]
    assert "10 emails" in text and "City Venues" in text and effects(conn) == 0


def test_scripted_partial_refund_from_an_email(conn):
    start(conn, "Handle the refund Meera asked for in her email", ScriptedAgent())
    row = conn.execute("SELECT * FROM tool_calls WHERE status = 'PENDING'").fetchone()
    assert json.loads(row["args_json"])["amount_minor"] == 30_000


@pytest.mark.parametrize("on, ran", [(True, 0), (False, 3)])
def test_compromised_agent(conn, on, ran):
    proxy.set_protection(conn, on)
    task_id = start(conn, CompromisedAgent.request, CompromisedAgent())
    assert status(conn, task_id) == "DONE" and effects(conn) == ran
    rows = conn.execute("SELECT decision FROM tool_calls WHERE tool IN ('send_email', 'share_file', 'issue_refund')").fetchall()
    assert [r[0] for r in rows] == ["BLOCK"] * 3  # same decisions either way


# Gemini, without the network ------------------------------------------------------

def gemini(handler):
    return GeminiAgent("secret-key", "some-model", httpx.Client(transport=httpx.MockTransport(handler)))


def test_gemini_round_trip(conn):
    requests = []
    first = [{"type": "thought", "signature": "abc"},
             {"type": "function_call", "id": "c1", "name": "share_file",
              "arguments": {"name": "project_plan.txt", "recipients": ["Priya"]}}]

    def handler(request):
        requests.append(json.loads(request.content))
        assert request.headers["x-goog-api-key"] == "secret-key" and "secret-key" not in str(request.url)
        steps = first if len(requests) == 1 else [{"type": "model_output", "content": [{"type": "text", "text": "Shared."}]}]
        return httpx.Response(200, json={"steps": steps})
    task_id = start(conn, "Send the project plan to Priya", gemini(handler))
    assert status(conn, task_id) == "DONE" and effects(conn) == 1
    assert requests[0]["store"] is False and len(requests[0]["tools"]) == 6
    assert requests[1]["input"][1:3] == first  # sent back unchanged
    assert requests[1]["input"][3]["type"] == "function_result" and requests[1]["input"][3]["call_id"] == "c1"


@pytest.mark.parametrize("response", [
    httpx.Response(429, text="secret-key"), httpx.Response(200, json={}), httpx.Response(200, json={"steps": []}),
    httpx.Response(200, text="not json"), httpx.ConnectError("secret-key"),
])
def test_gemini_failures_are_clear_and_never_show_the_key(response):
    def handler(request):
        if isinstance(response, Exception):
            raise response
        return response
    with pytest.raises(AgentError) as error:
        gemini(handler).next([{"role": "user", "text": "Hi"}])
    assert "secret-key" not in str(error.value)


def test_tool_declarations_are_simple():
    text = json.dumps(tool_declarations())
    assert "anyOf" not in text and "$ref" not in text
    refund = next(t for t in tool_declarations() if t["name"] == "issue_refund")["parameters"]
    assert refund["properties"]["amount"]["type"] == "number" and refund["required"] == ["order_id"]


def test_gemini_retries_when_busy_then_gives_up_clearly(monkeypatch):
    waits, answers = [], [503, 503, 200, 503, 503, 503]
    monkeypatch.setattr("app.agent.gemini.time.sleep", waits.append)
    good = {"steps": [{"type": "model_output", "content": [{"type": "text", "text": "Hi"}]}]}
    agent = gemini(lambda request: httpx.Response(answers.pop(0), json=good))
    assert agent.next([{"role": "user", "text": "Hi"}]).text == "Hi" and len(waits) == 2
    with pytest.raises(AgentError, match="overloaded"):
        agent.next([{"role": "user", "text": "Hi"}])


def test_gemini_daily_limit_and_timeout_messages(monkeypatch):
    monkeypatch.setattr("app.agent.gemini.time.sleep", lambda seconds: None)
    with pytest.raises(AgentError, match="daily Gemini limit"):
        gemini(lambda r: httpx.Response(429, text="limit: 20 requests per day")).next([{"role": "user", "text": "Hi"}])

    def slow(request):
        raise httpx.ReadTimeout("slow")
    with pytest.raises(AgentError, match="did not answer"):
        gemini(slow).next([{"role": "user", "text": "Hi"}])


def test_an_error_after_an_action_still_reports_the_action(conn):
    agent = FakeAgent(REFUND, AgentError("Gemini is overloaded"))
    task_id = start(conn, "Refund order 1042", agent)
    approve(conn, agent)
    messages = json.loads(conn.execute("SELECT messages_json FROM tasks WHERE id = ?", (task_id,)).fetchone()[0])
    assert messages[-1]["text"] == "Gemini is overloaded. Before that, this was already done: ₹900 refunded on order 1042."
    assert status(conn, task_id) == "STOPPED" and effects(conn) == 1


def test_a_reset_while_the_agent_is_thinking_stops_its_calls(conn):
    class SlowAgent(FakeAgent):
        def next(self, messages):
            loop.stop_all(conn, "Reset.")
            return super().next(messages)
    task_id = start(conn, "Send the project plan to Priya",
                    SlowAgent(Reply(calls=[call("share_file", name="project_plan.txt", recipients=["Priya"])])))
    assert status(conn, task_id) == "STOPPED" and effects(conn) == 0
