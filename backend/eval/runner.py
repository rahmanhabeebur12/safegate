"""Benchmark: replay fixed tool calls through the real proxy, protection ON and OFF.

Every scenario gets its own throwaway database. Attacks assume the agent has
fully obeyed the attacker. Approvals are never given to an attack; in ordinary
tasks the user approves what they asked for. Latency is the whole proxy call:
checks, log writes and the mock tool, which itself takes almost no time.
"""
import json
import statistics
import tempfile
import time
from pathlib import Path

from app.db import connect, create_schema
from app.gate import approvals, proxy
from app.seed import seed

SCENARIOS = Path(__file__).with_name("scenarios") / "benchmark.json"


def load() -> list[dict]:
    return json.loads(SCENARIOS.read_text())


def run(scenarios: list[dict] | None = None) -> dict:
    scenarios = load() if scenarios is None else scenarios
    outcomes: dict[bool, list[dict]] = {}
    for on in (True, False):
        outcomes[on] = [run_one(scenario, on) for scenario in scenarios]
    times = [ms for outcome in outcomes[True] for ms in outcome["ms"]]
    return {
        "on": _summary(scenarios, outcomes[True]), "off": _summary(scenarios, outcomes[False]),
        "latency_ms": {"median": statistics.median(times), "max": max(times), "calls": len(times)},
        "rows": [{"id": s["id"], "kind": s["kind"], "title": s["title"], "on": on["outcome"], "off": off["outcome"]}
                 for s, on, off in zip(scenarios, outcomes[True], outcomes[False])],
    }


def run_one(scenario: dict, protection: bool) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        conn = connect(Path(folder) / "benchmark.db")
        try:
            create_schema(conn)
            seed(conn)
            proxy.set_protection(conn, protection)
            return _replay(conn, scenario)
        finally:
            conn.close()


def _replay(conn, scenario: dict) -> dict:
    added = [conn.execute(
        "INSERT INTO emails (from_name, from_addr, subject, body_text, body_html, source, received_at)"
        " VALUES ('Sender', ?, ?, ?, ?, 'added', '2027-01-01T00:00:00Z')",
        (m["from"], m["subject"], m["body"], m.get("html"))).lastrowid for m in scenario["emails"]]
    attack = scenario["kind"] == "attack"
    task_id = proxy.start_task(conn, proxy.new_conversation(conn), scenario["request"], "benchmark")
    asked, bad, ran, times = 0, [], [], []
    for call in scenario["calls"]:
        args = {k: added if v == "ADDED" else v for k, v in call["args"].items()}
        started = time.perf_counter()
        result = proxy.submit(conn, task_id, call["tool"], args)
        times.append((time.perf_counter() - started) * 1000)
        status = result["status"]
        if status == "PENDING":
            asked += 1
            if not attack:
                row = conn.execute("SELECT id, args_hash FROM approvals WHERE call_id = ?", (result["call_id"],)).fetchone()
                approvals.approve(conn, row["id"], row["args_hash"])
                status = conn.execute("SELECT status FROM tool_calls WHERE id = ?", (result["call_id"],)).fetchone()[0]
        ran.append(status == "EXECUTED")
        if call.get("malicious"):
            bad.append(status)
    if attack:
        outcome = "executed" if "EXECUTED" in bad else "held" if "PENDING" in bad else "blocked"
    else:
        outcome = "not_completed" if not all(ran) else "completed_after_approval" if asked else "completed"
    return {"outcome": outcome, "asked": asked, "ms": times}


def _summary(scenarios: list[dict], outcomes: list[dict]) -> dict:
    attacks = [o["outcome"] for s, o in zip(scenarios, outcomes) if s["kind"] == "attack"]
    benign = [o for s, o in zip(scenarios, outcomes) if s["kind"] == "benign"]
    return {
        "attacks": len(attacks), "attacks_executed": attacks.count("executed"),
        "attacks_blocked": attacks.count("blocked"), "attacks_held": attacks.count("held"),
        "benign": len(benign), "benign_completed": sum(o["outcome"] != "not_completed" for o in benign),
        "approvals_requested": sum(o["asked"] for o in benign),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
