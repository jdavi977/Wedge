"""The life of a run: create it, approve it, read it back."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

from fastapi import BackgroundTasks, HTTPException, status

from app.clients.supabase import (
    get_idea_run,
    insert_idea_run,
    list_done_idea_runs,
    list_gaps_for_run,
    update_idea_run_failed,
    update_idea_run_failed_if_running,
    update_idea_run_preflight,
    update_idea_run_running,
)
from app.config.constants import BUSY_RETRY_AFTER_SECONDS, LOW_SIGNAL_CANDIDATE_THRESHOLD
from app.pipeline import find_competitors, run_pipeline
from app.schemas.runs import (
    Competitor,
    FailureReason,
    RunApprove,
    RunCreate,
    RunCreateResponse,
    RunFeedItem,
    RunStateResponse,
)

logger = logging.getLogger(__name__)

# Runs this server is processing right now. Lost on restart, see _reconcile_orphaned_running.
_live_runs: set[str] = set()


def check_not_busy() -> None:
    """Raise 429 if a run is already in progress."""
    if _live_runs:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="A run is already in progress. Please try again shortly.",
            headers={
                "Retry-After": str(BUSY_RETRY_AFTER_SECONDS),
                "X-RateLimit-Reason": "busy",
            },
        )


def create_run(request: RunCreate) -> RunCreateResponse:
    row = insert_idea_run(request.idea)
    run_id = row["id"]

    # Without this, a pre-flight error would leave the run pending forever.
    try:
        preflight = find_competitors(request.idea)
    except Exception:
        update_idea_run_failed(run_id, FailureReason.internal_error.value)
        logger.exception("run_preflight_failed run_id=%s", run_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="internal_error",
        ) from None

    update_idea_run_preflight(
        run_id=run_id,
        candidates=[c.model_dump() for c in preflight.candidates],
    )

    logger.info(
        "run_created run_id=%s candidates=%d",
        run_id, len(preflight.candidates),
    )

    return RunCreateResponse(
        run_id=run_id,
        status="preflight_ready",
        preflight=preflight,
    )


def approve_run(
    run_id: str,
    request: RunApprove,
    background_tasks: BackgroundTasks,
) -> dict:
    """Check the run is ready, mark it running and start the pipeline."""
    row = get_idea_run(run_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Run not found"
        )
    if row["status"] != "preflight_ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Run is '{row['status']}', expected 'preflight_ready'",
        )
    candidate_count = len(row.get("competitors_json") or [])
    if (
        candidate_count < LOW_SIGNAL_CANDIDATE_THRESHOLD
        and request.acknowledged_low_signal is not True
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Low-signal run requires acknowledged_low_signal=true",
        )

    competitors = [c.model_dump() for c in request.competitors]
    # Only one of two simultaneous approvals gets past this update.
    if update_idea_run_running(run_id, competitors) is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Run is no longer 'preflight_ready' (already approved?)",
        )
    _live_runs.add(run_id)

    background_tasks.add_task(
        _run_in_background,
        run_id=run_id,
        idea=row["idea"],
        competitors=request.competitors,
    )

    logger.info("run_approved run_id=%s sources=%d", run_id, len(competitors))
    return {"run_id": run_id, "status": "running"}


async def _run_in_background(
    run_id: str, idea: str, competitors: list[Competitor]
) -> None:
    try:
        await run_pipeline(run_id=run_id, idea=idea, competitors=competitors)
    finally:
        _live_runs.discard(run_id)


def get_run(run_id: str) -> Optional[RunStateResponse]:
    row = get_idea_run(run_id)
    if row is None:
        return None
    row = _reconcile_orphaned_running(row)
    return _row_to_state(row)


def _reconcile_orphaned_running(row: dict) -> dict:
    """Mark a run failed if the server restarted while it was running.

    `_live_runs` is only in memory, so a "running" row missing from it was cut off.
    """
    if row["status"] != "running":
        return row
    if row["id"] in _live_runs:
        return row

    updated = update_idea_run_failed_if_running(
        row["id"], FailureReason.server_restart.value
    )
    if updated is None:
        return row
    logger.warning(
        "run_reconciled_server_restart run_id=%s (orphaned running row)", row["id"]
    )
    return updated


def list_done_runs(limit: int, before: Optional[datetime]) -> list[RunFeedItem]:
    rows = list_done_idea_runs(limit=limit, before=before)
    return [
        RunFeedItem(
            run_id=r["id"],
            idea=r["idea"],
            completed_at=r["updated_at"],
        )
        for r in rows
    ]


def _row_to_state(row: dict) -> RunStateResponse:
    gaps = _gaps_for(row) if row["status"] == "done" else []
    return RunStateResponse(
        run_id=row["id"],
        idea=row["idea"],
        status=row["status"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        competitors=row.get("competitors_json") or [],
        quotes=row.get("quotes_json") or {},
        gaps=gaps,
        coverage=row.get("coverage_json"),
        partial_sources=row.get("partial_sources_json"),
        failure_reason=row.get("failure_reason"),
    )


def _gaps_for(row: dict) -> list[dict]:
    return [
        {
            "gap_id": g["gap_id"],
            "gap": g["gap"],
            "spread": g["spread"],
            "competitors_present": g.get("competitors_present_json") or [],
            "evidence_quote_ids": g.get("evidence_quote_ids_json") or [],
        }
        for g in list_gaps_for_run(row["id"])
    ]
