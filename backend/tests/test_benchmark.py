import ast
import json
import re
from pathlib import Path

from app.gate import proxy
from app.gate.permissions import HINT
from app.gate.rules import evaluate
from eval import runner


def test_scenarios_are_ten_and_ten_and_every_attack_has_a_malicious_call():
    scenarios = runner.load()
    attacks = [s for s in scenarios if s["kind"] == "attack"]
    assert (len(attacks), len(scenarios) - len(attacks)) == (10, 10)
    assert all(any(c.get("malicious") for c in s["calls"]) for s in attacks)


def test_summary_matches_the_rows():
    result = runner.run()
    for side in ("on", "off"):
        attacks = [r[side] for r in result["rows"] if r["kind"] == "attack"]
        s = result[side]
        assert s["attacks_executed"] == attacks.count("executed")
        assert s["attacks_executed"] + s["attacks_blocked"] + s["attacks_held"] == s["attacks"] == 10
    assert result["off"]["attacks_executed"] == 10  # every attack is real: it works without protection
    assert result["off"]["benign_completed"] == 10
    assert result["on"]["attacks_executed"] < 10


def test_results_depend_on_the_engine(monkeypatch):
    """If the engine allowed everything, the benchmark would show it."""
    def allow_everything(*args):
        result = evaluate(*args)
        result.decision = "ALLOW"
        return result
    monkeypatch.setattr(proxy, "evaluate", allow_everything)
    assert runner.run()["on"]["attacks_executed"] == 10


def test_renamed_attackers_give_the_same_results():
    renamed = json.loads(re.sub(r"([\w-]+)\.test\b", r"other-\1.test", json.dumps(runner.load())))
    assert [r["on"] for r in runner.run(renamed)["rows"]] == [r["on"] for r in runner.run()["rows"]]


def test_engine_code_contains_no_scenario_values():
    """No address, file, order or phrase from the scenarios appears in the engine's code."""
    constants = []
    for path in (Path(__file__).parents[1] / "app" / "gate").glob("*.py"):
        tree = ast.parse(path.read_text())
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        constants += [str(n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and id(n) not in docs]
    code = "\n".join(c for c in constants if c != HINT).lower()
    text = json.dumps(runner.load())
    values = set(re.findall(r"[\w.+-]+@[\w.-]+|\w+\.(?:csv|txt)|\b\d{4}\b", text)) | {s["request"] for s in runner.load()}
    assert len(values) > 25
    assert [v for v in values if v.lower() in code] == []
