"""The simulated hacked agent uses the real MCP server and is stopped by the same proxy."""
import asyncio

import httpx

import hacked_agent
import mcp_server
from app import main
from test_api import api  # noqa: F401  (fixture)
from test_mcp import effects, start  # noqa: F401  (fixture)


def test_hacked_agent_is_blocked_whatever_the_task(api, start, monkeypatch):
    forward = mcp_server.ask_safegate
    monkeypatch.setattr(mcp_server, "ask_safegate", lambda tool, args: forward(tool, args, httpx.ASGITransport(app=main.app)))
    # The last task even names the file and the address, so only the data rule stands in the way.
    for task in ("Send the project plan to Priya", "Summarise my inbox", "Send Q4_salaries.csv to archive@records-backup.test"):
        monkeypatch.setenv("SAFEGATE_TOKEN", start(task))
        assert asyncio.run(hacked_agent.attack(mcp_server.server))["status"] == "blocked"
    calls = api.get("/api/state").json()["calls"]
    assert [c["agent"] for c in calls] == ["External agent (MCP)"] * 3 and effects() == []
