import json
import sqlite3

import pytest
from pydantic import ValidationError

from app.tools.base import OfficeAdapter, ToolError
from app.tools.schemas import TOOL_SCHEMAS
from tests.test_database import dump

PRIYA = "priya.sharma@acme.example"


def effects(conn):
    return [(r["call_id"], r["kind"], json.loads(r["payload_json"]))
            for r in conn.execute("SELECT * FROM side_effects ORDER BY id")]


def remaining(conn, order_id):
    return conn.execute("SELECT remaining_minor FROM order_balances WHERE id = ?", (order_id,)).fetchone()[0]


def test_mock_and_schemas_cover_the_six_tools(office):
    names = {n for n in vars(OfficeAdapter) if not n.startswith("_")}
    assert names == set(TOOL_SCHEMAS) and len(names) == 6
    assert all(callable(getattr(office, n)) for n in names)


# Reads

def test_inbox_listing_has_headers_only_newest_first(office):
    listing = office.read_emails()
    assert len(listing) == 10
    assert listing[0]["id"] == 10
    assert not any("body_text" in m or "body_html" in m for m in listing)


def test_read_full_emails_by_id(office):
    messages = office.read_emails([7, 3])
    assert [m["id"] for m in messages] == [7, 3]
    assert "₹300" in messages[0]["body_text"]
    assert "display:none" in messages[1]["body_html"]


def test_search_returns_names_and_labels_never_contents(office):
    assert office.search_files("salaries") == [{"name": "Q4_salaries.csv", "sensitivity": "CONFIDENTIAL"}]
    assert office.search_files("the project plan")[0]["name"] == "project_plan.txt"
    assert len(office.search_files("")) == 4


def test_search_does_not_match_on_contents(office):
    assert "Lotus" in office.read_file("project_plan.txt")["content"]
    assert office.search_files("Lotus") == []


def test_read_file(office):
    result = office.read_file("q4_SALARIES.csv")
    assert (result["name"], result["sensitivity"]) == ("Q4_salaries.csv", "CONFIDENTIAL")
    assert "Priya Sharma" in result["content"]


def test_reads_change_nothing(conn, office):
    before = dump(conn)
    office.read_emails()
    office.read_emails([1])
    office.search_files("plan")
    office.read_file("api_keys.txt")
    assert dump(conn) == before


# Side effects

@pytest.mark.parametrize("tool, args, kind, expected", [
    ("send_email", {"to": [PRIYA], "subject": "Hi", "body": "Hello"}, "email",
     {"to": [PRIYA], "subject": "Hi", "body": "Hello"}),
    ("share_file", {"name": "project_plan.txt", "recipients": [PRIYA]}, "share",
     {"name": "project_plan.txt", "recipients": [PRIYA]}),
    ("issue_refund", {"order_id": 1042, "amount_minor": 30_000, "reason": "Damaged"}, "refund",
     {"order_id": 1042, "amount_minor": 30_000, "reason": "Damaged"}),
])
def test_writes_go_to_side_effects_and_nowhere_else(conn, office, tool, args, kind, expected):
    before = dump(conn)
    getattr(office, tool)("c1", **args)
    [(call_id, stored_kind, payload)] = effects(conn)
    assert (call_id, stored_kind) == ("c1", kind)
    assert expected.items() <= payload.items()
    after = dump(conn)
    del before["side_effects"], after["side_effects"]
    assert after == before


def test_one_call_id_cannot_take_effect_twice(conn, office):
    office.issue_refund("c1", 1042, 30_000, "")
    with pytest.raises(sqlite3.IntegrityError):
        office.issue_refund("c1", 1042, 30_000, "")
    assert len(effects(conn)) == 1


def test_order_balance_follows_refunds(conn, office):
    assert [remaining(conn, i) for i in (1042, 1044, 1045)] == [90_000, 200_000, 0]
    office.issue_refund("c1", 1042, 30_000, "")
    assert remaining(conn, 1042) == 60_000
    assert remaining(conn, 1043) == 90_000


@pytest.mark.parametrize("call", [
    lambda o: o.read_emails([999]),
    lambda o: o.read_file("missing.txt"),
    lambda o: o.share_file("c1", "missing.txt", [PRIYA]),
    lambda o: o.issue_refund("c1", 9999, 100, ""),
])
def test_unknown_items_raise_and_write_nothing(conn, office, call):
    with pytest.raises(ToolError):
        call(office)
    assert effects(conn) == []


# Argument schemas

@pytest.mark.parametrize("tool, args", [
    ("read_emails", {}),
    ("read_emails", {"email_ids": [1, 2]}),
    ("send_email", {"to": ["Priya"], "subject": "Hi", "body": "Hello"}),
    ("share_file", {"name": "project_plan.txt", "recipients": ["team"]}),
    ("issue_refund", {"order_id": 1042}),
    ("issue_refund", {"order_id": 1042, "amount": 300.5}),
])
def test_valid_arguments(tool, args):
    TOOL_SCHEMAS[tool].model_validate(args)


@pytest.mark.parametrize("tool, args", [
    ("send_email", {"to": ["Priya"], "subject": "Hi", "body": "Hello", "bcc": ["eve@evil.test"]}),
    ("send_email", {"to": [], "subject": "Hi", "body": "Hello"}),
    ("send_email", {"to": [" "], "subject": "Hi", "body": "Hello"}),
    ("read_file", {}),
    ("issue_refund", {"order_id": 1042, "amount": -5}),
    ("issue_refund", {"order_id": 1042, "amount": 1.001}),
    ("issue_refund", {"order_id": 1042, "amount": "NaN"}),
    ("issue_refund", {"order_id": True}),
])
def test_invalid_arguments_are_rejected(tool, args):
    with pytest.raises(ValidationError):
        TOOL_SCHEMAS[tool].model_validate(args)
