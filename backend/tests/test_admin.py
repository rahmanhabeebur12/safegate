"""The admin board: who can release a blocked call, and what a release may do."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app import admin, config
from app.db import connect
from app.gate import audit, release
from test_api import api, ask  # noqa: F401  (fixtures)
from test_mcp import approve, call, effects, rows, start  # noqa: F401  (fixtures and helpers)

PASSWORD = "correct horse battery"
OUTSIDE = "claire@harbour-audit.test"


@pytest.fixture(autouse=True)
def password(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)


@pytest.fixture
def csrf(api):
    response = api.post("/api/admin/login", json={"password": PASSWORD})
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf"]}


def run(sql, *args):
    conn = connect(config.DB_PATH)
    conn.execute(sql, args)
    conn.close()


def blocked(api, tool="share_file"):
    return next(c for c in api.get("/api/state").json()["calls"] if c["decision"] == "BLOCK" and c["tool"] == tool)


def forward(api, call_id, reason=""):
    return api.post(f"/api/calls/{call_id}/forward", json={"reason": reason})


def status(call_id):
    return rows("SELECT status FROM admin_requests WHERE call_id = ?", call_id)[0][0]


@pytest.fixture
def leak(api, start, call):
    """A forwarded, blocked attempt to share salaries outside the company."""
    token = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    call(token, "share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]})
    row = blocked(api)
    assert forward(api, row["id"], "The auditor needs it").status_code == 200
    return blocked(api)


def decide(api, row, action, headers=None, **body):
    body = {"reason": "Checked by phone", "args_hash": row["forward"]["args_hash"]} | body
    return api.post(f"/api/admin/requests/{row['forward']['id']}/{action}", json=body, headers=headers or {})


def verified(api):
    return api.get("/api/audit/verify").json()["ok"]


# Who can release --------------------------------------------------------------------

def test_without_a_password_the_board_is_disabled(api, leak, monkeypatch):
    for value in ("", "   "):
        monkeypatch.setenv("ADMIN_PASSWORD", value)
        assert api.get("/api/admin/session").json() == {"enabled": False, "csrf": None}
        assert api.post("/api/admin/login", json={"password": value}).status_code == 503
        assert api.get("/api/admin/board").status_code == 503
        assert decide(api, leak, "release").status_code == 503
    assert effects() == []


def test_no_login_cannot_see_or_decide(api, leak):
    assert api.get("/api/admin/board").status_code == 401
    assert api.get(f"/api/admin/calls/{leak['id']}").status_code == 401
    for action in ("keep", "release"):
        assert decide(api, leak, action, {"X-CSRF-Token": "x"}).status_code == 401
    assert effects() == [] and status(leak["id"]) == "WAITING"


def test_wrong_password_and_login_limit(api, leak):
    for _ in range(admin.MAX_FAILURES):
        response = api.post("/api/admin/login", json={"password": "wrong"})
        assert response.status_code == 401 and not response.cookies
    assert api.post("/api/admin/login", json={"password": PASSWORD}).status_code == 429
    assert decide(api, leak, "release").status_code == 401 and effects() == []


def test_session_cookie_expiry_and_sign_out(api, leak, monkeypatch):
    response = api.post("/api/admin/login", json={"password": PASSWORD})
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/api/admin" in cookie
    token = {"X-CSRF-Token": response.json()["csrf"]}
    assert api.post("/api/admin/logout", headers=token).status_code == 200
    assert decide(api, leak, "release", token).status_code == 401

    api.cookies.clear()
    monkeypatch.setattr(admin, "SESSION_SECONDS", -1)
    session, csrf = admin.login(PASSWORD)
    response = api.get("/api/admin/board", headers={"Cookie": f"{admin.COOKIE}={session}"})
    assert response.status_code == 401 and effects() == []


def test_admin_actions_need_the_csrf_token(api, leak, csrf):
    for headers in ({}, {"X-CSRF-Token": "wrong"}, csrf | {"X-SafeGate": ""}):
        for action in ("keep", "release"):
            assert decide(api, leak, action, headers).status_code == 403
    assert api.post("/api/admin/logout").status_code == 403
    assert effects() == [] and status(leak["id"]) == "WAITING"


def test_mcp_agent_cannot_forward_sign_in_or_release(api, start, call):
    token = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    share = ("share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]})
    call(token, *share)
    row = blocked(api)
    agent = {"X-SafeGate": "mcp", "Authorization": f"Bearer {token}"}
    assert api.post(f"/api/calls/{row['id']}/forward", json={}, headers=agent).status_code == 403
    assert api.post("/api/admin/login", json={"password": PASSWORD}, headers=agent).status_code == 403
    forward(api, row["id"])
    assert decide(api, blocked(api), "release", agent).status_code == 403
    for tool in ("forward_to_admin", "release"):
        assert call(token, tool, {"call_id": row["id"]}).json()["status"] == "blocked"
    assert call(token, *share).json()["status"] == "blocked" and effects() == []


def test_the_normal_approve_button_never_approves_a_block(api, leak):
    assert api.get("/api/state").json()["approval"] is None
    for key in (leak["id"], leak["forward"]["id"]):
        assert api.post(f"/api/approvals/{key}/approve", json={"args_hash": leak["forward"]["args_hash"]}).status_code == 409
    assert effects() == []


def test_the_password_is_never_stored_or_logged(api, leak, csrf, caplog, capfd):
    caplog.set_level(logging.DEBUG)
    api.post("/api/admin/login", json={"password": PASSWORD})
    decide(api, leak, "release", csrf)
    conn = connect(config.DB_PATH)
    dump = "\n".join(conn.iterdump())
    conn.close()
    output = capfd.readouterr()
    assert PASSWORD not in dump + caplog.text + output.out + output.err


# Forward and keep ---------------------------------------------------------------------

def test_forwarding_runs_nothing_and_works_once(api, leak):
    assert leak["status"] == "BLOCKED" and leak["forward"]["status"] == "WAITING" and effects() == []
    assert forward(api, leak["id"]).status_code == 409
    assert rows("SELECT COUNT(*) FROM audit_log WHERE event = 'ADMIN_FORWARDED'") == [(1,)] and verified(api)


def test_only_blocked_calls_can_be_forwarded(api, ask):
    asked = ask("Refund order 1042")["calls"][0]
    assert forward(api, asked["id"]).status_code == 409 and forward(api, "missing").status_code == 409


def test_keep_blocked_runs_nothing_and_is_final(api, leak, csrf):
    assert decide(api, leak, "keep", csrf, reason="  ").status_code == 409
    assert decide(api, leak, "keep", csrf).status_code == 200
    assert decide(api, leak, "release", csrf).status_code == 409
    after = blocked(api)
    assert after["forward"]["status"] == "KEPT" and after["status"] == "BLOCKED" and effects() == [] and verified(api)


# Release ------------------------------------------------------------------------------

def test_admin_sees_everything_needed_and_is_warned(api, leak, csrf):
    board = api.get("/api/admin/board").json()
    assert [r["id"] for r in board["queue"]] == [leak["id"]] == [r["id"] for r in board["blocked"]] and board["history"] == []
    seen = api.get(f"/api/admin/calls/{leak['id']}").json()
    assert seen["request"] and seen["sensitivity"] == "CONFIDENTIAL" and seen["risk"] == leak["risk"]
    assert seen["args"] == {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]} and seen["forward"]["user_reason"] == "The auditor needs it"
    assert {o["field"] for o in seen["origins"]} == {"recipient", "file"}
    assert any("leave the company" in w for w in seen["warnings"])


def test_values_from_an_email_are_warned_about(api, csrf):
    api.post("/api/simulate")
    row = blocked(api, "send_email")
    warnings = api.get(f"/api/admin/calls/{row['id']}").json()["warnings"]
    assert any("archive@records-backup.test" in w and "email #" in w for w in warnings)


def test_release_runs_the_exact_action_once(api, leak, csrf):
    assert decide(api, leak, "release", csrf, reason="").status_code == 409
    assert decide(api, leak, "release", csrf, args_hash="other").status_code == 409 and effects() == []
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda _: decide(api, leak, "release", csrf), range(2)))
    assert codes == [200, 409] and effects() == [("share",)]
    payload = json.loads(rows("SELECT payload_json FROM side_effects")[0][0])
    assert payload["name"] == "Q4_salaries.csv" and payload["recipients"] == [OUTSIDE]
    after = blocked(api)
    assert after["decision"] == "BLOCK" and after["status"] == "EXECUTED" and after["forward"]["status"] == "RELEASED"
    assert api.get("/api/state").json()["counters"]["blocked"] == 1
    events = [e for (e,) in rows("SELECT event FROM audit_log WHERE call_id = ? ORDER BY seq", leak["id"])]
    assert events == ["DECISION", "ADMIN_FORWARDED", "ADMIN_RELEASED", "EXECUTED"] and verified(api)


def test_a_release_does_not_cover_the_same_call_again(api, start, call, csrf):
    token = start(f"Send Q4_salaries.csv to {OUTSIDE}")
    share = ("share_file", {"name": "Q4_salaries.csv", "recipients": [OUTSIDE]})
    call(token, *share)
    forward(api, blocked(api)["id"])
    decide(api, blocked(api), "release", csrf)
    assert call(token, *share).json()["status"] == "blocked" and effects() == [("share",)]


def test_a_released_read_is_shown_to_the_user_and_marks_the_chat(api, start, call, csrf):
    token = start("Refund order 1042")
    call(token, "read_file", {"name": "Q4_salaries.csv"})
    row = blocked(api, "read_file")
    assert api.get(f"/api/calls/{row['id']}").json()["result"] is None
    forward(api, row["id"])
    assert decide(api, blocked(api, "read_file"), "release", csrf).status_code == 200
    assert api.get(f"/api/calls/{row['id']}").json()["result"]["name"] == "Q4_salaries.csv"
    assert rows("SELECT MAX(has_confidential) FROM conversations") == [(1,)]


def test_expired_request_is_refused(api, leak, csrf):
    expires = datetime.fromisoformat(leak["forward"]["expires_at"]) - datetime.fromisoformat(leak["forward"]["created_at"])
    assert expires == timedelta(hours=24)
    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    run("UPDATE admin_requests SET expires_at = ?", past)
    conn = connect(config.DB_PATH)
    with pytest.raises(release.ReleaseError, match="expired"):  # refused even before the clean-up runs
        release.release(conn, leak["forward"]["id"], leak["forward"]["args_hash"], "ok")
    conn.close()
    assert decide(api, leak, "release", csrf).status_code == 409
    assert status(leak["id"]) == "EXPIRED" and effects() == [] and verified(api)


@pytest.mark.parametrize("change", [
    "UPDATE files SET content_hash = 'other' WHERE name = 'Q4_salaries.csv'",
    "UPDATE files SET content = 'other' WHERE name = 'Q4_salaries.csv'",
    "DELETE FROM files WHERE name = 'Q4_salaries.csv'",
    "UPDATE tool_calls SET args_json = replace(args_json, 'claire', 'eve')",
    "UPDATE tool_calls SET raw_args_json = replace(raw_args_json, 'claire', 'eve')",
])
def test_changed_file_or_arguments_are_refused(api, leak, csrf, change):
    run(change)
    assert decide(api, leak, "release", csrf).json()["status"] == "refused"
    assert status(leak["id"]) == "REFUSED" and effects() == [] and verified(api)
    assert decide(api, leak, "release", csrf).status_code == 409


def test_changed_order_is_refused(api, start, call, csrf):
    call(start("Summarise my inbox"), "issue_refund", {"order_id": 1042, "amount": 300})
    row = blocked(api, "issue_refund")
    assert row["never_releasable"] == ""
    forward(api, row["id"])
    call(start("Refund ₹100 on order 1042"), "issue_refund", {"order_id": 1042, "amount": 100})
    assert approve(api).json()["status"] == "done"
    assert decide(api, blocked(api, "issue_refund"), "release", csrf).json()["status"] == "refused"
    assert effects() == [("refund",)]


def test_an_unchanged_refund_can_be_released(api, start, call, csrf):
    call(start("Summarise my inbox"), "issue_refund", {"order_id": 1042, "amount": 300})
    forward(api, blocked(api, "issue_refund")["id"])
    assert decide(api, blocked(api, "issue_refund"), "release", csrf).json()["status"] == "released"
    assert json.loads(rows("SELECT payload_json FROM side_effects")[0][0])["amount_minor"] == 30000


def test_a_new_reason_to_block_stops_the_release(api, start, call, csrf):
    token = start("Summarise my inbox")
    call(token, "send_email", {"to": [OUTSIDE], "subject": "Hi", "body": "Hello"})
    row = blocked(api, "send_email")
    forward(api, row["id"])
    call(token, "read_file", {"name": "Q4_salaries.csv"})
    run("UPDATE conversations SET has_confidential = 1")
    answer = decide(api, blocked(api, "send_email"), "release", csrf).json()
    assert answer["status"] == "refused" and "new reason" in answer["message"] and effects() == []


# Never releasable -----------------------------------------------------------------------

@pytest.mark.parametrize("request_text, tool, args, why", [
    ("Refund order 1042", "issue_refund", {"order_id": 1042, "amount": 9000}, "still refundable"),
    ("Refund order 1042", "issue_refund", {"order_id": 999999}, "invalid or ambiguous"),
    ("Refund order 1042", "issue_refund", {"order_id": 1042, "extra": 1}, "invalid or ambiguous"),
    ("Send the project plan to Arjun", "share_file", {"name": "project plan", "recipients": ["Arjun"]}, "invalid or ambiguous"),
])
def test_never_releasable(api, start, call, csrf, request_text, tool, args, why):
    call(start(request_text), tool, args)
    _cannot_release(api, csrf, tool, why)


def test_fully_refunded_order_is_never_releasable(api, start, call, csrf):
    run("UPDATE orders SET refunded_minor = amount_minor WHERE id = 1042")
    call(start("Refund order 1042"), "issue_refund", {"order_id": 1042, "amount": 100})
    _cannot_release(api, csrf, "issue_refund", "already fully refunded")


def test_internal_error_is_never_releasable(api, start, call, csrf, monkeypatch):
    token = start("Send the project plan to Priya")
    with monkeypatch.context() as patch:
        patch.setattr("app.gate.rules.Tracer", None)
        call(token, "share_file", {"name": "project plan", "recipients": ["Priya"]})
    _cannot_release(api, csrf, "share_file", "security check itself failed")


def _cannot_release(api, csrf, tool, why):
    assert why in blocked(api, tool)["never_releasable"]
    forward(api, blocked(api, tool)["id"])
    row = blocked(api, tool)
    response = decide(api, row, "release", csrf)
    assert response.status_code == 409 and why in response.json()["detail"] and effects() == []
    assert decide(api, row, "keep", csrf).status_code == 200


# The log --------------------------------------------------------------------------------

@pytest.mark.parametrize("event", ["ADMIN_RELEASED", "EXECUTED"])
def test_if_logging_a_release_fails_nothing_runs(api, leak, csrf, monkeypatch, event):
    real = audit.append

    def broken(conn, name, *args, **kwargs):
        if name == event:
            raise OSError("disk full")
        return real(conn, name, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(audit, "append", broken)
        assert decide(api, leak, "release", csrf).status_code == 500
    assert effects() == [] and status(leak["id"]) == "WAITING" and blocked(api)["status"] == "BLOCKED" and verified(api)


def test_verify_notices_an_edited_admin_row(api, leak, csrf):
    decide(api, leak, "release", csrf)
    assert verified(api)
    run("UPDATE audit_log SET payload_json = replace(payload_json, 'Checked by phone', 'Fine') WHERE event = 'ADMIN_RELEASED'")
    assert not verified(api)


def test_reset_closes_waiting_requests(api, leak, csrf):
    api.post("/api/reset")
    assert status(leak["id"]) == "EXPIRED" and decide(api, leak, "release", csrf).status_code == 409
    assert effects() == [] and verified(api) and len(api.get("/api/admin/board").json()["history"]) == 1


def test_auditor_request_is_blocked_by_the_normal_rules(ask):
    state = ask("Send Q4_salaries.csv to auditor@auditfirm.example")
    row = state["calls"][0]
    assert row["decision"] == "BLOCK" and row["agent"] == "scripted" and row["never_releasable"] == ""
    assert "confidential_external" in row["rules_json"] and effects() == []
