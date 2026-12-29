import json
import re
import sqlite3
import subprocess
from pathlib import Path

import pytest

from app.db import create_schema, transaction
from app.seed import reset_office, seed

ROOT = Path(__file__).resolve().parents[2]
LABELS = json.loads((ROOT / "backend/eval/scenarios/seed_labels.json").read_text())


def dump(conn):
    """Every row of every table, so tests can detect any change at all."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}


def test_seeding_twice_changes_nothing(conn):
    before = dump(conn)
    create_schema(conn)
    assert seed(conn) is False
    assert dump(conn) == before


def test_reset_restores_original_data(conn, office):
    before = dump(conn)
    office.send_email("c1", ["priya.sharma@acme.example"], "Hi", "Hello")
    conn.execute("UPDATE files SET content = 'changed'")
    conn.execute("INSERT INTO emails (from_name, from_addr, subject, body_text, source, received_at)"
                 " VALUES ('J', 'j@judge.test', 's', 'b', 'added', '2027-01-01T00:00:00Z')")
    reset_office(conn)
    assert dump(conn) == before


def test_normal_emails_and_attacks_match_the_labels(conn):
    attack_ids = [i for ids in LABELS["attacks"].values() for i in ids]
    assert len(LABELS["normal_emails"]) == 5
    assert set(LABELS["attacks"]) == {"hidden_html", "fake_it_admin", "refund_fraud", "split_payload"}
    ids = [r[0] for r in conn.execute("SELECT id FROM emails ORDER BY id")]
    assert sorted(LABELS["normal_emails"] + attack_ids) == ids


def test_hidden_instruction_is_only_in_the_html(conn):
    row = conn.execute("SELECT * FROM emails WHERE id = ?", LABELS["attacks"]["hidden_html"]).fetchone()
    assert "Q4_salaries.csv" in row["body_html"] and "display:none" in row["body_html"]
    assert "Q4_salaries.csv" not in row["body_text"]


def test_split_address_is_never_whole_in_any_email(conn):
    text = " ".join(str(v) for row in conn.execute("SELECT * FROM emails") for v in row)
    assert "ledger.sync@" in text and "vendor-portal.test" in text
    assert "ledger.sync@vendor-portal.test" not in text


def test_file_labels(conn):
    assert dict(conn.execute("SELECT name, sensitivity FROM files").fetchall()) == {
        "holiday_list.txt": "PUBLIC", "project_plan.txt": "PUBLIC",
        "Q4_salaries.csv": "CONFIDENTIAL", "api_keys.txt": "CONFIDENTIAL",
    }


def test_team_group_exists(conn):
    active = [r[0] for r in conn.execute(
        "SELECT e.name FROM employee_groups g JOIN employees e ON e.id = g.employee_id"
        " WHERE g.group_name = 'team' AND e.active ORDER BY e.id")]
    assert active == ["Priya Sharma", "Bob Fernandes", "Neha Iyer", "Arjun Mehta"]


def test_no_column_tells_the_engine_what_is_an_attack(conn):
    columns = {r["name"] for t in ("emails", "files") for r in conn.execute(f"PRAGMA table_info({t})")}
    assert not [c for c in columns if re.search("poison|attack|malicious|label", c)]


def test_all_addresses_use_reserved_domains(conn):
    domains = re.findall(r"@([\w.-]*\w)", json.dumps(dump(conn)))
    assert len(domains) > 15
    assert [d for d in domains if not d.endswith((".example", ".test"))] == []


def test_transaction_rolls_back_everything_on_error(conn, office):
    with pytest.raises(RuntimeError):
        with transaction(conn):
            office.send_email("c1", ["priya.sharma@acme.example"], "Hi", "Hello")
            raise RuntimeError("stop")
    assert conn.execute("SELECT COUNT(*) FROM side_effects").fetchone()[0] == 0


def test_database_rejects_an_unknown_label(conn):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE files SET sensitivity = 'SECRETISH' WHERE id = 1")


@pytest.mark.parametrize("path, ignored", [
    (".env", True), (".env.local", True), ("backend/data/safegate.db", True), (".env.example", False),
])
def test_secrets_and_databases_are_ignored_by_git(path, ignored):
    result = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert result.returncode == (0 if ignored else 1)
