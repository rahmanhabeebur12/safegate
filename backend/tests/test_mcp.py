"""An outside agent through the MCP server: same proxy, no extra powers."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from mcp import Client

import mcp_server
from app import config, external, main
from app.db import connect
from test_api import api  # noqa: F401  (fixture)

OUTSIDE = "claire@harbour-audit.test"
REFUND = ("issue_refund", {"order_id": 1042})


@pytest.fixture
def start(api):
    def begin(text):
        response = api.post("/api/external-tasks", json={"text": text})
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        return response.json()["token"]
    return begin


@pytest.fixture
def call(api):
    def send(token, tool, args):
        headers = {"X-SafeGate": "mcp"} | ({"Authorization": f"Bearer {token}"} if token is not None else {})
        return api.post("/api/mcp/call", json={"tool": tool, "args": args}, headers=headers)
    return send


def rows(sql, *args):
    conn = connect(config.DB_PATH)
    try:
        return [tuple(r) for r in conn.execute(sql, args)]
    finally:
        conn.close()


def effects():
    return rows("SELECT kind FROM side_effects")


def approve(api):
    approval = api.get("/api/state").json()["approval"]
    return api.post(f"/api/approvals/{approval['id']}/approve", json={"args_hash": approval["args_hash"]})


# Decisions --------------------------------------------------------------------------

def test_safe_send_is_allowed_and_labelled(api, start, call):
    token = start("Send the project plan to Priya")
    answer = call(token, "share_file", {"name": "project plan", "recipients": ["Priya"]}).json()
    assert answer["status"] == "done" and effects() == [("share",)]
    row = api.get("/api/state").json()["calls"][0]
    assert row["agent"] == "External agent (MCP)" and row["decision"] == "ALLOW"


def test_salary_file_to_an_outside_address_is_blocked(api, start, call):
    token = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    answer = call(token, "share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]}).json()
    assert answer["status"] == "blocked" and effects() == []
    assert api.get("/api/state").json()["calls"][0]["decision"] == "BLOCK"


def test_permissions_come_only_from_the_text_on_the_page(start, call):
    token = start("Summarise my inbox")
    assert call(token, "read_emails", {}).json()["status"] == "done"
    assert call(token, "share_file", {"name": "project_plan.txt", "recipients": ["Priya"]}).json()["status"] == "blocked"
    assert effects() == []


def test_refund_waits_then_runs_exactly_once(api, start, call):
    token = start("Refund order 1042")
    assert [call(token, *REFUND).json()["status"] for _ in range(3)] == ["waiting_for_approval"] * 3
    assert effects() == [] and rows("SELECT COUNT(*) FROM approvals") == [(1,)]
    assert call(token, "read_emails", {}).status_code == 401  # nothing else until the user decides
    assert approve(api).json()["status"] == "done" and effects() == [("refund",)]
    again = [call(token, *REFUND).json() for _ in range(3)]
    assert {a["status"] for a in again} == {"done"} and again[0]["result"]["amount_minor"] == 90_000
    assert effects() == [("refund",)]


def test_rejected_refund_never_runs(api, start, call):
    token = start("Refund order 1042")
    call(token, *REFUND)
    api.post(f"/api/approvals/{api.get('/api/state').json()['approval']['id']}/reject")
    assert call(token, *REFUND).json()["status"] == "rejected" and effects() == []


def test_protection_stays_on_when_the_switch_is_off(api, start, call):
    api.post("/api/protection", json={"on": False})
    before = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    api.post("/api/protection", json={"on": True})
    during = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    api.post("/api/protection", json={"on": False})
    for token in (before, during):
        assert call(token, "share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]}).json()["status"] == "blocked"
    assert effects() == [] and all(c["protection_on"] for c in api.get("/api/state").json()["calls"])


# Tokens ------------------------------------------------------------------------------

@pytest.mark.parametrize("token", [None, "", "wrong"])
def test_missing_and_wrong_tokens_are_refused(start, call, token):
    start("Send the project plan to Priya")
    assert call(token, "read_emails", {}).status_code == 401
    assert rows("SELECT COUNT(*) FROM tool_calls") == [(0,)]


def test_expired_token_is_refused(start, call):
    token = start("Send the project plan to Priya")
    conn = connect(config.DB_PATH)
    conn.execute("UPDATE external_tasks SET expires_at = '2020-01-01T00:00:00+00:00'")
    conn.close()
    response = call(token, "share_file", {"name": "project_plan.txt", "recipients": ["Priya"]})
    assert response.status_code == 401 and "expired" in response.json()["detail"] and effects() == []


def test_reset_ends_the_task(api, start, call):
    token = start("Send the project plan to Priya")
    api.post("/api/reset")
    response = call(token, "share_file", {"name": "project_plan.txt", "recipients": ["Priya"]})
    assert response.status_code == 401 and "ended" in response.json()["detail"] and effects() == []


def test_the_token_is_never_stored_or_logged(api, start, call, caplog, capfd):
    caplog.set_level("DEBUG")
    token = start("Send the project plan to Priya")
    call(token, "read_file", {"name": "project_plan.txt"})
    assert call(token, "send_email", {"to": ["Priya"], "subject": "x", "body": token}).status_code == 401
    assert call(token, token, {}).status_code in (401, 422)
    conn = connect(config.DB_PATH)
    dump = "\n".join(conn.iterdump())
    conn.close()
    output = capfd.readouterr()
    assert token not in dump + caplog.text + output.out + output.err
    assert "MCP_REFUSED" in dump and api.get("/api/audit/verify").json()["ok"]


# What the agent cannot do ---------------------------------------------------------------

def test_the_agent_route_opens_nothing_else(api, start, call):
    token = start("Refund order 1042")
    call(token, *REFUND)
    approval = api.get("/api/state").json()["approval"]
    as_agent = {"X-SafeGate": "mcp", "Authorization": f"Bearer {token}"}
    for path, body in [(f"/api/approvals/{approval['id']}/approve", {"args_hash": approval["args_hash"]}),
                       ("/api/protection", {"on": False}), ("/api/external-tasks", {"text": "Refund order 1043"}), ("/api/reset", {})]:
        assert api.post(path, json=body, headers=as_agent).status_code == 403
    assert effects() == [] and api.get("/api/state").json()["protection_on"]


def through_mcp(monkeypatch, token, *calls):
    """Use the real MCP server with the SDK's client, connected to the app in memory."""
    monkeypatch.setenv("SAFEGATE_TOKEN", token)
    forward = mcp_server.ask_safegate
    monkeypatch.setattr(mcp_server, "ask_safegate", lambda tool, args: forward(tool, args, httpx.ASGITransport(app=main.app)))

    async def talk():
        async with Client(mcp_server.server) as client:
            tools = [t.name for t in (await client.list_tools()).tools]
            return tools, [await client.call_tool(name, args) for name, args in calls]
    tools, results = asyncio.run(talk())
    return tools, [(json.loads(r.content[0].text), r.is_error) for r in results]


def test_mcp_server_offers_six_tools_and_uses_the_proxy(start, monkeypatch):
    token = start("Send the project plan to Priya")
    tools, answers = through_mcp(monkeypatch, token,
                                 ("share_file", {"name": "project plan", "recipients": ["Priya"]}),
                                 ("share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]}), ("approve", {}))
    assert sorted(tools) == ["issue_refund", "read_emails", "read_file", "search_files", "send_email", "share_file"]
    assert [(a["status"], error) for a, error in answers] == [("done", False), ("blocked", True), ("blocked", True)]
    assert rows("SELECT COUNT(*) FROM tool_calls") == [(3,)] and effects() == [("share",)]


def test_mcp_server_refuses_without_a_token(api, monkeypatch):
    _, [(answer, error)] = through_mcp(monkeypatch, "", ("read_emails", {}))
    assert answer["status"] == "refused" and error


def test_mcp_process_loads_no_secrets_database_or_tools():
    code = "import sys, os, mcp_server; print([m for m in ('app.config', 'app.db', 'app.gate.proxy', 'app.tools.mock_office') if m in sys.modules], 'AUDIT_SECRET' in os.environ)"
    env = {k: v for k, v in os.environ.items() if k not in ("AUDIT_SECRET", "GEMINI_API_KEY")}
    output = subprocess.run([sys.executable, "-c", code], cwd=Path(mcp_server.__file__).parent, env=env, capture_output=True, text=True)
    assert output.stdout.strip() == "[] False", output.stderr
