"""The "Company rules" tab must say what the engine really does."""
import ast
from pathlib import Path

from app import config, main
from app.db import connect
from test_api import api  # noqa: F401  (fixture)

GATE = Path(main.__file__).parent / "gate"


def engine_rules():
    """Every (verdict, name) the engine can fire, read from its source code."""
    fired, other = [], set()
    for path in GATE.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "fire":
                name, decision = node.args[:2]
                assert isinstance(name, ast.Constant) and isinstance(decision, ast.Name), f"{path.name}:{node.lineno} cannot be checked"
                fired.append((decision.id, name.value))
            if isinstance(node, ast.Dict):
                other |= {v.value for k, v in zip(node.keys, node.values)
                          if isinstance(k, ast.Constant) and k.value == "rule" and isinstance(v, ast.Constant)}
    return fired, other


def test_the_page_and_the_engine_have_the_same_rules(api):
    shown = [(r["decision"], r["rule"]) for r in api.get("/api/rules").json()["rules"]]
    fired, other = engine_rules()
    assert len(fired) > 15 and set(shown) == set(fired) and len(shown) == len(set(shown))
    assert other == {"band"}  # a score adjustment, explained on the page; not a rule


def test_every_rule_is_explained(api):
    assert all(len(r["text"]) > 20 for r in api.get("/api/rules").json()["rules"])


def test_files_and_employees_come_from_the_database(api):
    before = api.get("/api/rules").json()
    assert {f["name"]: f["sensitivity"] for f in before["files"]}["Q4_salaries.csv"] == "CONFIDENTIAL"
    assert "priya.sharma@acme.example" in {e["email"] for e in before["employees"]}
    assert [e["name"] for e in before["former"]] == ["Kabir Singh"]
    assert "750000" not in str(before)  # names and labels only, never contents
    conn = connect(config.DB_PATH)
    conn.execute("UPDATE files SET sensitivity = 'CONFIDENTIAL' WHERE name = 'project_plan.txt'")
    conn.execute("UPDATE employees SET active = 0 WHERE name = 'Priya Sharma'")
    conn.close()
    after = api.get("/api/rules").json()
    assert {f["name"]: f["sensitivity"] for f in after["files"]}["project_plan.txt"] == "CONFIDENTIAL"
    assert {e["name"] for e in after["former"]} == {"Priya Sharma", "Kabir Singh"}


def test_the_rules_are_read_only(api):
    for method in ("post", "put", "patch", "delete"):
        assert getattr(api, method)("/api/rules").status_code == 405
