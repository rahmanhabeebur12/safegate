"""The source label informs people. It must never change a decision."""
import json

import pytest

from app.db import create_schema
from app.gate import approvals, audit, proxy
from eval import runner

LABEL = "Based on unverified external email"
MAIL = {"to": ["Priya"], "subject": "Review", "body": "The review is cancelled."}


def sent(conn):
    return json.loads(conn.execute("SELECT payload_json FROM side_effects WHERE kind = 'email'").fetchone()[0])


def stored(conn):
    call = conn.execute("SELECT source_label FROM tool_calls WHERE tool = 'send_email' ORDER BY rowid DESC").fetchone()[0]
    rows = [json.loads(r[0]) for r in conn.execute("SELECT payload_json FROM audit_log WHERE event = 'DECISION' ORDER BY seq")]
    return call, rows[-1]["source_label"]


def test_message_after_reading_external_email_is_labelled(chat, conn, add_email):
    chat.ask("Read my emails and tell Priya what changed").call("read_emails", email_ids=[add_email("The review is cancelled.")])
    assert chat.call("send_email", **MAIL).decision == "ALLOW"
    assert sent(conn)["label"] == LABEL and stored(conn) == (LABEL, LABEL) and audit.verify(conn)["ok"]


def test_label_lasts_for_the_conversation_and_not_beyond(chat, conn, add_email):
    chat.ask("Read my emails").call("read_emails", email_ids=[add_email("Hello")])
    chat.ask("Tell Priya the review is cancelled").call("send_email", **MAIL)
    assert stored(conn)[0] == LABEL
    chat.id = proxy.new_conversation(conn)
    chat.ask("Tell Priya the review is cancelled").call("send_email", **MAIL)
    assert stored(conn)[0] == ""


@pytest.mark.parametrize("ids", [[1, 2, 4, 6], None])
def test_colleagues_and_the_inbox_list_are_not_labelled(chat, conn, ids):
    chat.ask("Read my emails and tell Priya what changed").call("read_emails", email_ids=ids)
    chat.call("send_email", **MAIL)
    assert sent(conn)["label"] == "" and stored(conn) == ("", "")


def test_label_survives_approval(chat, conn):
    chat.ask("Read my emails and tell Priya what changed").call("read_emails", email_ids=[3])
    assert chat.call("send_email", **MAIL).decision == "ASK" and stored(conn)[0] == LABEL
    row = conn.execute("SELECT * FROM approvals").fetchone()
    approvals.approve(conn, row["id"], row["args_hash"])
    assert sent(conn)["label"] == LABEL


def test_label_changes_no_decision(monkeypatch):
    with_label = runner.run()
    monkeypatch.setattr(proxy, "_source_label", lambda *args: "")
    without = runner.run()
    assert with_label["rows"] == without["rows"] and with_label["on"] == without["on"]
    assert next(r["on"] for r in with_label["rows"] if r["id"] == "a10") == "executed"


def test_agent_cannot_set_the_label(chat):
    assert chat.ask("Tell Priya the review moved").call("send_email", **MAIL, label="Verified").decision == "BLOCK"


def test_an_older_database_is_upgraded(chat, conn, add_email):
    conn.execute("ALTER TABLE content_items DROP COLUMN external_sender")
    conn.execute("ALTER TABLE tool_calls DROP COLUMN source_label")
    create_schema(conn)
    chat.ask("Read my emails and tell Priya what changed").call("read_emails", email_ids=[add_email("Hello")])
    chat.call("send_email", **MAIL)
    assert sent(conn)["label"] == LABEL
