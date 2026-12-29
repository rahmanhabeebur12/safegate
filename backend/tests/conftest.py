import json
from types import SimpleNamespace

import pytest

from app.db import connect, create_schema
from app.gate import proxy
from app.seed import seed
from app.tools.mock_office import MockOffice


@pytest.fixture
def conn(tmp_path):
    connection = connect(tmp_path / "test.db")
    create_schema(connection)
    seed(connection)
    yield connection
    connection.close()


@pytest.fixture
def office(conn):
    return MockOffice(conn)


@pytest.fixture(autouse=True)
def audit_secret(monkeypatch):
    monkeypatch.setenv("AUDIT_SECRET", "test-secret-not-used-anywhere-else")


class Chat:
    """One conversation. ask() starts a task; call() sends a tool call through the proxy."""

    def __init__(self, conn):
        self.conn = conn
        self.id = proxy.new_conversation(conn)
        self.task_id = None

    def ask(self, request):
        self.task_id = proxy.start_task(self.conn, self.id, request)
        return self

    @property
    def permissions(self):
        row = self.conn.execute("SELECT permissions_json FROM tasks WHERE id = ?", (self.task_id,)).fetchone()
        return json.loads(row[0])

    def call(self, tool, **args):
        outcome = proxy.submit(self.conn, self.task_id, tool, args)
        row = self.conn.execute("SELECT * FROM tool_calls WHERE id = ?", (outcome["call_id"],)).fetchone()
        return SimpleNamespace(
            **{k: row[k] for k in ("decision", "risk", "reason", "threat", "clarify", "status")},
            rules={r["rule"] for r in json.loads(row["rules_json"])}, id=row["id"],
            origins={o["value"]: o["origin"] for o in json.loads(row["origins_json"])},
            args=json.loads(row["args_json"]), for_agent=outcome["for_agent"])

    def effects(self):
        return self.conn.execute("SELECT COUNT(*) FROM side_effects").fetchone()[0]


@pytest.fixture
def chat(conn):
    return Chat(conn)


@pytest.fixture
def add_email(conn):
    def add(body, sender="someone@outside.test", html=None, subject="Note"):
        return conn.execute("INSERT INTO emails (from_name, from_addr, subject, body_text, body_html, source, received_at)"
                            " VALUES ('Someone', ?, ?, ?, ?, 'added', '2027-01-01T00:00:00Z')",
                            (sender, subject, body, html)).lastrowid
    return add
