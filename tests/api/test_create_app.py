"""Contract tests for the `create_app()` factory.

Slice 3 (issue #72) tears down the v1 surface: the factory mounts only the
health and runs routers. These tests pin that contract — the v2 run-lifecycle
endpoints exist, `GET /` is a tiny static health payload, and every retired v1
endpoint 404s.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app())


def test_create_app_returns_fastapi_instance():
    app = create_app()
    assert isinstance(app, FastAPI)


def test_create_app_registers_only_v2_routes():
    app = create_app()
    routes = {(r.path, m) for r in app.routes if hasattr(r, "methods") for m in r.methods}
    assert ("/", "GET") in routes
    assert ("/runs", "POST") in routes
    assert ("/runs", "GET") in routes
    assert ("/runs/{run_id}", "GET") in routes
    assert ("/runs/{run_id}/approve", "POST") in routes
    v1_paths = {"/analyze/youtube", "/analyze/appStore", "/get/homePage", "/data/send", "/insights/similar"}
    assert v1_paths.isdisjoint({path for path, _ in routes})
    # The feedback + report surface left in the scope-down (issue #89).
    scoped_out_paths = {"/runs/{run_id}/feedback", "/runs/{run_id}/report"}
    assert scoped_out_paths.isdisjoint({path for path, _ in routes})


def test_root_returns_health_payload(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {
        "service": "trend-insight-engine",
        "status": "ok",
        "read_only": False,
    }


def test_root_reports_read_only_when_the_deploy_gate_is_on(client, mocker):
    """The frontend reads its read-only state from here instead of holding a
    build-time copy of the flag, so this field is a contract, not a debug aid."""
    mocker.patch("app.config.settings.DEMO_READ_ONLY", True)

    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["read_only"] is True


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/analyze/youtube"),
        ("post", "/analyze/appStore"),
        ("get", "/get/homePage"),
        ("post", "/data/send"),
        ("get", "/insights/similar"),
    ],
)
def test_retired_v1_endpoints_return_404(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "/runs/11111111-1111-1111-1111-111111111111/feedback",
        "/runs/11111111-1111-1111-1111-111111111111/report",
    ],
)
def test_removed_feedback_and_report_endpoints_return_404(client, path):
    """The feedback + report surface was cut in the scope-down (issue #89)."""
    response = client.post(path, json={"reason": "spam", "direction": "continue"})
    assert response.status_code == 404


def _cors_origins(app):
    """Pull the configured allowlist back off the CORS middleware."""
    for middleware in app.user_middleware:
        if middleware.cls is CORSMiddleware:
            return middleware.kwargs["allow_origins"]
    raise AssertionError("CORSMiddleware is not installed")


def test_cors_defaults_to_the_vite_dev_server(monkeypatch):
    """No env set is the local-dev case; it must work without configuration."""
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)

    assert _cors_origins(create_app()) == ["http://localhost:5173"]


def test_cors_reads_a_comma_separated_allowlist(monkeypatch):
    """A deploy names its frontend origin (the Vercel domain) via env, not code."""
    monkeypatch.setenv(
        "ALLOWED_ORIGINS", "http://localhost:5173, https://trend.vercel.app "
    )

    assert _cors_origins(create_app()) == [
        "http://localhost:5173",
        "https://trend.vercel.app",
    ]


def test_cors_falls_back_when_the_env_var_is_blank(monkeypatch):
    """An empty allowlist would block every browser request with no visible
    cause, so a blank value is treated as unset rather than as a lockdown."""
    monkeypatch.setenv("ALLOWED_ORIGINS", " , ")

    assert _cors_origins(create_app()) == ["http://localhost:5173"]


def test_cors_still_exposes_the_rate_limit_headers(monkeypatch):
    """The New Run page reads these to render 429s (spec 9.3, issue #64)."""
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://trend.vercel.app")
    app = create_app()

    kwargs = next(
        m.kwargs for m in app.user_middleware if m.cls is CORSMiddleware
    )
    assert kwargs["expose_headers"] == ["Retry-After", "X-RateLimit-Reason"]
    assert kwargs["allow_credentials"] is True


def test_read_only_instance_boots_without_any_spending_keys(monkeypatch):
    """The security property behind the public demo.

    `DEMO_READ_ONLY` ships True, so the deployed box is expected to carry no
    OpenAI or YouTube credential at all — not a placeholder, nothing. If this
    ever regressed to a boot-time requirement, the deploy would either die or
    be forced to hold a real key it never uses.
    """
    monkeypatch.setattr("app.config.settings.DEMO_READ_ONLY", True)
    monkeypatch.delenv("OPENAI_KEY", raising=False)
    monkeypatch.delenv("YOUTUBE_API", raising=False)

    assert isinstance(create_app(), FastAPI)


@pytest.mark.parametrize("missing", ["OPENAI_KEY", "YOUTUBE_API"])
def test_pipeline_instance_refuses_to_boot_without_its_spending_keys(
    monkeypatch, missing
):
    """The other half: a normal instance must still fail loudly and early.

    Resolving these lazily would otherwise let a typo'd `.env` get all the way
    to the first LLM call, mid-pre-flight, after a run row already exists.
    """
    monkeypatch.setattr("app.config.settings.DEMO_READ_ONLY", False)
    monkeypatch.setenv("OPENAI_KEY", "test-openai-key")
    monkeypatch.setenv("YOUTUBE_API", "test-youtube-key")
    monkeypatch.delenv(missing, raising=False)

    with pytest.raises(RuntimeError, match=missing):
        create_app()


def test_create_app_returns_independent_instances():
    assert create_app() is not create_app()
