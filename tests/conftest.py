"""Shared fixtures for the test suite.

External services (YouTube Data API, iTunes RSS, OpenAI, Supabase) are mocked
at their call sites. Pure modules (redact, schemas) run for real —
mocking deterministic functions tests nothing.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


@pytest.fixture(autouse=True)
def _reset_guard_state():
    """Isolate the set of live runs between tests.

    `_live_runs` is a module-level singleton backing the single-active-run guard;
    without a reset it leaks across tests and makes the `429 busy` assertions
    order-dependent.
    """
    from app import run_service

    run_service._live_runs.clear()
    yield
    run_service._live_runs.clear()


@pytest.fixture(autouse=True)
def _writes_enabled(monkeypatch):
    """Run the suite with the read-only demo gate off.

    `DEMO_READ_ONLY` ships as True so the public deploy is read-only by default
    (app/config/settings.py), but the suite's job is to exercise the write path
    — POST /runs, approve, the pipeline — so it runs as a normal instance would.
    Tests that want the gate patch it back to True themselves; autouse fixtures
    resolve first, so an opt-in patch wins.
    """
    monkeypatch.setattr("app.config.settings.DEMO_READ_ONLY", False)
