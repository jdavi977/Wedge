"""Tests for app/run_service.py.

Covers pre-flight failures in `create_run` and marking interrupted runs as failed.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest
from fastapi import BackgroundTasks, HTTPException
from pydantic import ValidationError

from app.schemas.runs import Competitor, RunApprove, RunCreate
from app import run_service


def _running_row(run_id: str = "r1") -> dict:
    now = datetime(2026, 6, 5, tzinfo=timezone.utc)
    return {
        "id": run_id,
        "idea": "an idea",
        "status": "running",
        "created_at": now,
        "updated_at": now,
    }


def _done_row(run_id: str = "r1") -> dict:
    return {**_running_row(run_id), "status": "done"}


# --- create_run pre-flight robustness -------------


def test_create_run_marks_failed_when_preflight_raises(mocker):
    """A pre-flight exception transitions the row off `pending` → failed +
    internal_error and surfaces a clean 500 (no row stranded at `pending`)."""
    mocker.patch.object(
        run_service, "insert_idea_run", return_value={"id": "r1"}
    )
    mocker.patch.object(
        run_service, "find_competitors", side_effect=RuntimeError("openai down")
    )
    failed = mocker.patch.object(run_service, "update_idea_run_failed")
    preflight_update = mocker.patch.object(
        run_service, "update_idea_run_preflight"
    )

    with pytest.raises(HTTPException) as exc:
        run_service.create_run(RunCreate(idea="an idea"))

    assert exc.value.status_code == 500
    assert exc.value.detail == "internal_error"
    failed.assert_called_once_with("r1", "internal_error")
    preflight_update.assert_not_called()


def test_create_run_marks_failed_on_malformed_preflight_payload(mocker):
    """A malformed generate_queries grade surfaces as a ValidationError out of
    find_competitors; create_run maps it to the same internal_error."""
    mocker.patch.object(
        run_service, "insert_idea_run", return_value={"id": "r2"}
    )
    validation_error = ValidationError.from_exception_data("GenerateQueriesResult", [])
    mocker.patch.object(
        run_service, "find_competitors", side_effect=validation_error
    )
    failed = mocker.patch.object(run_service, "update_idea_run_failed")

    with pytest.raises(HTTPException) as exc:
        run_service.create_run(RunCreate(idea="an idea"))

    assert exc.value.status_code == 500
    assert exc.value.detail == "internal_error"
    failed.assert_called_once_with("r2", "internal_error")


# --- restart reconciliation ------------------------------


def test_get_run_reconciles_orphaned_running_to_failed(mocker):
    """A `running` row with no live `_live_runs` entry → failed + server_restart."""
    mocker.patch.object(run_service, "get_idea_run", return_value=_running_row())
    mocker.patch.object(run_service, "_live_runs", set())
    failed_row = {**_running_row(), "status": "failed", "failure_reason": "server_restart"}
    reconcile = mocker.patch.object(
        run_service, "update_idea_run_failed_if_running", return_value=failed_row
    )

    state = run_service.get_run("r1")

    reconcile.assert_called_once_with("r1", "server_restart")
    assert state.status == "failed"
    assert state.failure_reason == "server_restart"


def test_get_run_does_not_reconcile_live_running_run(mocker):
    """A `running` row WITH a live pipeline entry is never reconciled/clobbered."""
    mocker.patch.object(run_service, "get_idea_run", return_value=_running_row())
    mocker.patch.object(run_service, "_live_runs", {"r1"})
    reconcile = mocker.patch.object(
        run_service, "update_idea_run_failed_if_running"
    )

    state = run_service.get_run("r1")

    reconcile.assert_not_called()
    assert state.status == "running"


def test_get_run_keeps_row_when_conditional_write_loses_race(mocker):
    """If the guard finds no `running` row (lost a race), keep what we read."""
    mocker.patch.object(run_service, "get_idea_run", return_value=_running_row())
    mocker.patch.object(run_service, "_live_runs", set())
    # Conditional write returns None: another path already moved the row.
    mocker.patch.object(
        run_service, "update_idea_run_failed_if_running", return_value=None
    )

    state = run_service.get_run("r1")

    assert state.status == "running"


def test_get_run_does_not_reconcile_non_running_status(mocker):
    """Only `running` rows are reconciled — a `done` row is returned untouched."""
    mocker.patch.object(run_service, "get_idea_run", return_value=_done_row())
    mocker.patch.object(run_service, "list_gaps_for_run", return_value=[])
    reconcile = mocker.patch.object(
        run_service, "update_idea_run_failed_if_running"
    )

    state = run_service.get_run("r1")

    reconcile.assert_not_called()
    assert state.status == "done"


def test_get_run_integration_orphaned_running_via_real_live_runs(mocker):
    """End-to-end through the real `_live_runs` registry: an orphaned `running` row
    (no entry in `_live_runs`, as after a restart) reconciles to failed on next read."""
    run_service._live_runs.clear()  # simulate a fresh process after restart
    mocker.patch.object(run_service, "get_idea_run", return_value=_running_row())
    reconcile = mocker.patch.object(
        run_service,
        "update_idea_run_failed_if_running",
        return_value={**_running_row(), "status": "failed", "failure_reason": "server_restart"},
    )

    state = run_service.get_run("r1")

    reconcile.assert_called_once_with("r1", "server_restart")
    assert state.status == "failed"
    assert state.failure_reason == "server_restart"


def test_get_run_integration_live_job_in_registry_not_reconciled(mocker):
    """A present, running `_live_runs` entry blocks reconciliation (no clobber)."""
    run_service._live_runs.clear()
    run_service._live_runs.add("r1")
    try:
        mocker.patch.object(
            run_service, "get_idea_run", return_value=_running_row()
        )
        reconcile = mocker.patch.object(
            run_service, "update_idea_run_failed_if_running"
        )

        state = run_service.get_run("r1")

        reconcile.assert_not_called()
        assert state.status == "running"
    finally:
        run_service._live_runs.clear()


RUN_ID = "11111111-1111-1111-1111-111111111111"


def _competitor(identifier="vid_1"):
    return Competitor(source="youtube", url="https://youtu.be/vid_1", name="Vid", identifier=identifier)


def _preflight_row(
    status_="preflight_ready",
    candidate_count=5,
):
    """Build an `idea_runs` row. `candidate_count` is the pre-flight candidate
    pool size persisted to `competitors_json` — the low-signal gate
    keys off its length, so it defaults to >= LOW_SIGNAL_CANDIDATE_THRESHOLD."""
    return {
        "id": RUN_ID,
        "idea": "note-taking app with better offline sync",
        "status": status_,
        "competitors_json": [
            _competitor(identifier=f"vid_{i}").model_dump()
            for i in range(candidate_count)
        ],
    }


# --- approve() --------------------------------------------------------------


class TestApprove:
    def test_happy_path_transitions_and_enqueues(self, mocker):
        mocker.patch.object(run_service, "get_idea_run", return_value=_preflight_row())
        update_running = mocker.patch.object(run_service, "update_idea_run_running")
        run_pipeline = mocker.patch.object(run_service, "run_pipeline")
        bg = BackgroundTasks()

        result = run_service.approve_run(RUN_ID, RunApprove(competitors=[_competitor()]), bg)

        assert result == {"run_id": RUN_ID, "status": "running"}
        update_running.assert_called_once()
        assert update_running.call_args.args[0] == RUN_ID
        assert RUN_ID in run_service._live_runs
        assert len(bg.tasks) == 1  # pipeline enqueued, not yet run
        run_pipeline.assert_not_called()  # BackgroundTasks runs it later

    def test_missing_run_404(self, mocker):
        mocker.patch.object(run_service, "get_idea_run", return_value=None)

        with pytest.raises(HTTPException) as exc:
            run_service.approve_run(RUN_ID, RunApprove(competitors=[_competitor()]), BackgroundTasks())

        assert exc.value.status_code == 404

    def test_wrong_status_409(self, mocker):
        mocker.patch.object(run_service, "get_idea_run", return_value=_preflight_row(status_="running"))

        with pytest.raises(HTTPException) as exc:
            run_service.approve_run(RUN_ID, RunApprove(competitors=[_competitor()]), BackgroundTasks())

        assert exc.value.status_code == 409

    def test_below_threshold_without_ack_400(self, mocker):
        # Below LOW_SIGNAL_CANDIDATE_THRESHOLD (4) candidates → ack required.
        mocker.patch.object(run_service, "get_idea_run", return_value=_preflight_row(candidate_count=3))
        update_running = mocker.patch.object(run_service, "update_idea_run_running")

        with pytest.raises(HTTPException) as exc:
            run_service.approve_run(RUN_ID, RunApprove(competitors=[_competitor()]), BackgroundTasks())

        assert exc.value.status_code == 400
        update_running.assert_not_called()

    def test_below_threshold_with_ack_proceeds(self, mocker):
        mocker.patch.object(run_service, "get_idea_run", return_value=_preflight_row(candidate_count=3))
        mocker.patch.object(run_service, "update_idea_run_running")
        mocker.patch.object(run_service, "run_pipeline")

        result = run_service.approve_run(
            RUN_ID,
            RunApprove(competitors=[_competitor()], acknowledged_low_signal=True),
            BackgroundTasks(),
        )

        assert result["status"] == "running"

    def test_at_threshold_proceeds_without_ack(self, mocker):
        # >= threshold candidates approve freely.
        mocker.patch.object(
            run_service,
            "get_idea_run",
            return_value=_preflight_row(candidate_count=4),
        )
        mocker.patch.object(run_service, "update_idea_run_running")
        run_pipeline = mocker.patch.object(run_service, "run_pipeline")

        result = run_service.approve_run(
            RUN_ID, RunApprove(competitors=[_competitor()]), BackgroundTasks()
        )

        assert result["status"] == "running"
        run_pipeline.assert_not_called()  # enqueued via BackgroundTasks, not called

    def test_zero_candidates_without_ack_400(self, mocker):
        # No-sources band (0 candidates) is below threshold → still gated.
        mocker.patch.object(run_service, "get_idea_run", return_value=_preflight_row(candidate_count=0))
        update_running = mocker.patch.object(run_service, "update_idea_run_running")

        with pytest.raises(HTTPException) as exc:
            run_service.approve_run(RUN_ID, RunApprove(competitors=[_competitor()]), BackgroundTasks())

        assert exc.value.status_code == 400
        update_running.assert_not_called()


class TestBusyGuard:
    def test_raises_busy_429_while_a_run_is_live(self):
        run_service._live_runs.add("other-run")

        with pytest.raises(HTTPException) as exc:
            run_service.check_not_busy()

        assert exc.value.status_code == 429
        assert exc.value.headers["X-RateLimit-Reason"] == "busy"
        assert int(exc.value.headers["Retry-After"]) > 0

    def test_passes_when_nothing_is_running(self):
        run_service.check_not_busy()  # no raise

    @pytest.mark.parametrize("error", [None, RuntimeError("supabase down")])
    def test_run_stops_being_live_when_the_pipeline_ends(self, mocker, error):
        mocker.patch.object(run_service, "run_pipeline", side_effect=error)
        run_service._live_runs.add(RUN_ID)

        try:
            asyncio.run(run_service._run_in_background(RUN_ID, "idea", [_competitor()]))
        except RuntimeError:
            pass

        run_service.check_not_busy()  # no raise
