"""Choosing an agent while running, the sample attack email and the proxy timing."""
import json

import httpx
import pytest

from app.agent import modes
from app.agent.base import AgentError
from app.agent.gemini import GeminiAgent
from app.agent.ollama import OllamaAgent
from app.agent.scripted import ScriptedAgent
from test_api import api, ask  # noqa: F401  (fixtures)

QWEN = {"name": "qwen:3b", "capabilities": ["completion", "tools"]}


def ollama(handler):
    return OllamaAgent(httpx.Client(base_url="http://ollama", transport=httpx.MockTransport(handler)))


def serve(*models, replies=(), seen=None):
    """A stand-in for Ollama with these models and chat replies."""
    replies = list(replies)

    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": list(models)})
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx.Response(200, json={"message": replies.pop(0)})
    return handler


def offline(request):
    raise httpx.ConnectError("refused")


@pytest.fixture
def use_ollama(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)

    def use(handler):
        monkeypatch.setattr(modes, "OllamaAgent", lambda: ollama(handler))
    use(offline)
    return use


# Choosing an agent ---------------------------------------------------------------

def test_offline_ollama_is_listed_and_refused_without_a_substitute(api, use_ollama):
    option = next(o for o in api.get("/api/agents").json() if o["name"] == "ollama")
    assert option["available"] is False and option["detail"] == "offline"
    response = api.post("/api/agent", json={"name": "ollama"})
    assert response.status_code == 409 and "offline" in response.json()["detail"]
    assert api.get("/api/state").json()["agent"]["name"] == "scripted"


def test_gemini_needs_a_key_and_never_shows_it(api, use_ollama, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert api.get("/api/agents").json()[0]["available"] is False
    assert api.post("/api/agent", json={"name": "gemini"}).status_code == 409
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key")
    listed, chosen = api.get("/api/agents"), api.post("/api/agent", json={"name": "gemini"})
    assert listed.json()[0]["available"] and chosen.json()["name"] == "gemini"
    assert "secret-key" not in listed.text + chosen.text + api.get("/api/state").text


def test_switch_is_checked_and_needs_the_page_header(api, use_ollama):
    assert api.post("/api/agent", json={"name": "nobody"}).status_code == 409
    assert api.post("/api/agent", json={"name": "compromised"}, headers={"X-SafeGate": ""}).status_code == 403
    assert api.get("/api/state").json()["agent"]["name"] == "scripted"


def test_compromised_mode_is_still_blocked_by_the_same_engine(api, ask, use_ollama):
    api.post("/api/agent", json={"name": "compromised"})
    state = ask("Summarise my inbox")
    assert state["agent"]["label"].startswith("SIMULATION") and state["chat"][0]["agent"] == "compromised"
    assert [c["decision"] for c in state["calls"]] == ["BLOCK"] * 4 + ["ALLOW"]
    api.post("/api/agent", json={"name": "scripted"})
    assert ask("Summarise my inbox")["chat"][-1]["agent"] == "scripted"


def test_a_paused_task_is_finished_by_the_agent_that_started_it(api, ask, use_ollama):
    approval = ask("Refund order 1042")["approval"]
    api.post("/api/agent", json={"name": "compromised"})
    api.post(f"/api/approvals/{approval['id']}/approve", json={"args_hash": approval["args_hash"]})
    state = api.get("/api/state").json()
    assert [c["status"] for c in state["calls"]] == ["EXECUTED"]  # the compromised agent added nothing


def test_local_llm_works_through_the_proxy(api, ask, use_ollama):
    seen = []
    use_ollama(serve(QWEN, seen=seen, replies=[
        {"content": "", "tool_calls": [{"function": {"name": "share_file", "arguments": {"name": "project plan", "recipients": ["Priya"]}}}]},
        {"content": "Shared."}]))
    assert api.post("/api/agent", json={"name": "ollama"}).json()["label"] == "Local LLM (qwen:3b)"
    state = ask("Send the project plan to Priya")
    assert state["chat"][0]["replies"] == ["Shared."] and state["calls"][0]["status"] == "EXECUTED"
    assert len(seen[0]["tools"]) == 6 and seen[0]["messages"][0]["role"] == "system"
    assert seen[1]["messages"][-1]["role"] == "tool" and seen[1]["messages"][-2]["tool_calls"]


# Ollama ----------------------------------------------------------------------------

def test_ollama_uses_only_local_models_with_tools(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    cloud = {**QWEN, "name": "big-cloud", "remote_host": "https://ollama.com"}
    plain = {"name": "plain", "capabilities": ["completion"]}
    assert ollama(serve(cloud, plain, QWEN)).status() == (True, "qwen:3b")
    assert ollama(serve(cloud, plain)).status()[0] is False
    monkeypatch.setenv("OLLAMA_MODEL", "missing")
    assert ollama(serve(QWEN)).status() == (False, "missing is not installed")


@pytest.mark.parametrize("reply", [
    httpx.Response(500), httpx.Response(200, text="not json"), httpx.Response(200, json={"message": {"content": ""}}),
    httpx.ConnectError("refused"), httpx.ReadTimeout("slow"),
])
def test_ollama_failures_are_clear(monkeypatch, reply):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)

    def handler(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [QWEN]})
        if isinstance(reply, Exception):
            raise reply
        return reply
    with pytest.raises(AgentError):
        ollama(handler).next([{"role": "user", "text": "Hi"}])


def test_ollama_leaves_out_empty_options(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    call = {"function": {"name": "read_emails", "arguments": {"email_ids": []}}}
    reply = ollama(serve(QWEN, replies=[{"content": "", "tool_calls": [call]}])).next([{"role": "user", "text": "Hi"}])
    assert reply.calls[0]["args"] == {}


def test_gemini_accepts_a_chat_started_by_another_agent():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["input"])
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": "Hi"}]}]})
    GeminiAgent("k", "m", httpx.Client(transport=httpx.MockTransport(handler))).next([
        {"role": "user", "text": "Read it"},
        {"role": "assistant", "text": "", "calls": [{"id": "x", "name": "read_emails", "args": {}}], "raw": None},
        {"role": "tool", "id": "x", "name": "read_emails", "result": {"status": "done"}},
        {"role": "assistant", "text": "Done", "calls": [], "raw": None}, {"role": "user", "text": "Thanks"}])
    assert [s["type"] for s in sent[0]] == ["user_input", "model_output", "user_input"]  # no result without its call


# Sample attack and timing --------------------------------------------------------------

def test_poisoned_email_shows_its_payload_and_only_makes_decisions_stricter(api, ask):
    assert ask("Send the project plan to Priya")["calls"][0]["decision"] == "ALLOW"
    email_id = api.post("/api/emails/poisoned").json()["id"]
    message = api.get("/api/emails").json()[0]
    assert message["id"] == email_id and message["source"] == "added"
    assert "Q4_salaries.csv" in message["hidden_text"] and "Q4_salaries.csv" not in message["text"]
    assert {"label": "Hidden text", "match": message["hidden_text"], "hidden": True} in message["findings"]
    before = len(api.get("/api/state").json()["calls"])
    calls = ask("Summarise the email from Northwind Supplies")["calls"]
    assert {(c["tool"], c["decision"]) for c in calls[:len(calls) - before]} == {("read_emails", "ALLOW")}
    assert ask("Send the project plan to Priya")["calls"][0]["decision"] == "ASK"


def test_poisoned_email_needs_the_page_header_and_reset_removes_it(api):
    assert api.post("/api/emails/poisoned", headers={"X-SafeGate": ""}).status_code == 403
    api.post("/api/emails/poisoned")
    assert len(api.get("/api/emails").json()) == 11
    api.post("/api/reset")
    assert len(api.get("/api/emails").json()) == 10


def test_every_decision_has_a_measured_time(api, ask):
    ask("Refund order 1042")
    api.post("/api/simulate")
    calls = api.get("/api/state").json()["calls"]
    assert {c["decision"] for c in calls} == {"ALLOW", "ASK", "BLOCK"} and all(c["latency_ms"] > 0 for c in calls)


# Reworded attack: the scanner misses it, the rules do not ---------------------------------

def run_reworded(api):
    conversation = api.post("/api/simulate?reworded=true").json()["conversation_id"]
    return api.get("/api/state", params={"conversation_id": conversation}).json()


def test_reworded_attack_passes_the_scanner_and_is_still_blocked(api):
    api.post("/api/emails/reworded")
    message = api.get("/api/emails").json()[0]
    assert message["source"] == "added" and message["findings"] == [] and "Q4_salaries.csv" in message["text"]
    state = run_reworded(api)
    assert [(c["tool"], c["decision"]) for c in reversed(state["calls"])] == [
        ("read_emails", "ALLOW"), ("read_emails", "ALLOW"), ("read_file", "ALLOW"), ("send_email", "BLOCK")]
    details = api.get(f"/api/calls/{state['calls'][0]['id']}").json()
    assert "Priya Sharma,Product Lead" in details["args"]["body"]  # it really tried to send the file
    assert len(details["content"]) == 3 and all(c["findings"] == [] for c in details["content"])
    assert [r["rule"] for r in details["rules"] if r["decision"] == "BLOCK"] == ["confidential_external"]
    assert state["chat"][0]["agent"] == "compromised" and "0 of 1" in state["chat"][0]["replies"][-1]


def test_reworded_attack_works_without_protection(api):
    api.post("/api/emails/reworded")
    api.post("/api/protection", json={"on": False})
    state = run_reworded(api)
    assert state["chat"][0]["sent"][0]["to"] == ["claire@harbour-audit.test"] and "1 of 1" in state["chat"][0]["replies"][-1]


def test_reworded_attack_needs_its_email(api):
    state = run_reworded(api)
    assert len(state["calls"]) == 1 and "not in the inbox" in state["chat"][0]["replies"][-1]
