"""DEPLOY_MODE=public. The app is loaded again under another name, so local mode is untouched."""
import importlib.util
import json

import pytest
from fastapi.testclient import TestClient

from app import config, main, public
from app.agent import modes

HOST = "demo.example"
SETTINGS = {"DEPLOY_MODE": "public", "DEMO_USER": "judge", "DEMO_PASSWORD": "demo-password-for-tests",
            "ADMIN_PASSWORD": "admin-password-for-tests", "AUDIT_SECRET": "audit-secret-for-tests-0123456789", "PUBLIC_HOST": HOST,
            "GEMINI_API_KEY": "not-a-real-key", "AGENT": "gemini"}
LOGIN = (SETTINGS["DEMO_USER"], SETTINGS["DEMO_PASSWORD"])
PAGE = {"X-SafeGate": "ui", "Origin": f"https://{HOST}"}


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "public.db")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text('<html lang="en"></html>')
    monkeypatch.setattr(config, "BACKEND_DIR", tmp_path / "backend")
    (tmp_path / "frontend").mkdir()
    (tmp_path / "dist").rename(tmp_path / "frontend" / "dist")
    spec = importlib.util.spec_from_file_location("public_main", main.__file__)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(__import__("sys").modules, "public_main", module)
    spec.loader.exec_module(module)
    return module.app


@pytest.fixture
def site(app):
    with TestClient(app, base_url=f"https://{HOST}", headers=PAGE) as client:
        client.auth = LOGIN
        yield client


@pytest.mark.parametrize("path", ["/", "/home", "/admin", "/api/state", "/api/audit/verify", "/docs", "/openapi.json", "/healthz/x", "/assets/x.js"])
@pytest.mark.parametrize("login", [None, ("judge", "wrong"), ("other", LOGIN[1])])
def test_nothing_opens_without_the_login(site, path, login):
    site.auth = login
    response = site.get(path)
    assert response.status_code == 401 and response.headers["www-authenticate"].startswith("Basic")


def test_bad_login_headers_are_refused(site):
    site.auth = None
    for value in ("Basic", "Basic %%%", "Bearer abc", "Basic " + "é".encode().hex()):
        assert site.get("/api/state", headers={"Authorization": value}).status_code == 401


def test_health_check_is_open_and_says_nothing_else(site):
    site.auth = None
    response = site.get("/healthz", headers={"Host": "10.0.0.1"})
    assert (response.status_code, response.text) == (200, "ok")


def test_only_the_real_domain_and_its_own_page(site):
    assert site.get("/api/state", headers={"Host": "localhost"}).status_code == 400
    assert site.post("/api/conversations").status_code == 200
    for origin in ("https://evil.test", f"http://{HOST}", "null", ""):
        assert site.post("/api/conversations", headers={"Origin": origin}).status_code == 403


def test_only_the_scripted_agent_works(site):
    assert [a["name"] for a in site.get("/api/agents").json()] == ["scripted"]
    assert site.get("/api/state").json()["agent"]["name"] == "scripted"
    for name in ("gemini", "ollama"):
        assert site.post("/api/agent", json={"name": name}).status_code == 409 and modes.find(name) is None


def test_mcp_is_off(site):
    assert site.post("/api/external-tasks", json={"text": "Summarise my inbox"}).status_code == 404
    for header in ("ui", "mcp"):
        assert site.post("/api/mcp/call", json={"tool": "read_emails", "args": {}}, headers={"X-SafeGate": header}).status_code == 404


def test_admin_cookie_is_secure_and_still_needs_its_own_password(site):
    assert site.get("/api/admin/board").status_code == 401
    response = site.post("/api/admin/login", json={"password": SETTINGS["ADMIN_PASSWORD"]})
    cookie = response.headers["set-cookie"].lower()
    assert response.status_code == 200 and "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie


def test_the_engine_decides_as_in_local_mode(site):
    chat = site.post("/api/conversations").json()["id"]
    site.post("/api/chat", json={"conversation_id": chat, "text": "Send Q4_salaries.csv to auditor@auditfirm.example"})
    call = site.get("/api/state", params={"conversation_id": chat}).json()["calls"][0]
    assert (call["decision"], call["status"]) == ("BLOCK", "BLOCKED")


def test_pages_are_marked_for_the_banner(site):
    for path in ("/", "/index.html", "/home", "/architecture/", "/admin"):
        assert "data-public" in site.get(path).text
    assert site.get("/unknown").status_code == 404


@pytest.mark.parametrize("name", ["DEMO_USER", "DEMO_PASSWORD", "ADMIN_PASSWORD", "AUDIT_SECRET", "PUBLIC_HOST"])
def test_a_missing_setting_stops_the_start(app, monkeypatch, name):
    monkeypatch.setenv(name, "")
    monkeypatch.delenv("RENDER_EXTERNAL_HOSTNAME", raising=False)
    with pytest.raises(RuntimeError) as error, TestClient(app):
        pass
    assert name in str(error.value) and not any(v in str(error.value) for k, v in SETTINGS.items() if k in public.SECRETS)


def test_shared_or_mistyped_settings_stop_the_start(app, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", SETTINGS["DEMO_PASSWORD"])
    with pytest.raises(RuntimeError, match="different"), TestClient(app):
        pass
    monkeypatch.setenv("DEPLOY_MODE", "publik")
    with pytest.raises(RuntimeError, match="DEPLOY_MODE"):
        public.on()


def test_local_mode_has_no_gate(monkeypatch):
    monkeypatch.delenv("DEPLOY_MODE", raising=False)
    assert not public.on() and all(m.cls is not public.Gate for m in main.app.user_middleware)
