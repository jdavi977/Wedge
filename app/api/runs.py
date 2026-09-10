"""Idea-run HTTP surface — spec §6 (v2 slice 1).

POST /runs, GET /runs/:id, GET /runs, and POST /runs/:id/approve. The approve
endpoint kicks off the background pipeline via FastAPI `BackgroundTasks`.

The two POSTs are the only endpoints that spend API keys, so both carry the
`require_writes_enabled` gate; the GETs serve seeded runs unconditionally.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app.api.dependencies import require_writes_enabled
from app.schemas.runs import (
    RunApprove,
    RunCreate,
    RunCreateResponse,
    RunFeedItem,
    RunStateResponse,
)
from app.services import idea_run_service, run_pipeline_service

router = APIRouter(prefix="/runs")


@router.post(
    "",
    response_model=RunCreateResponse,
    dependencies=[Depends(require_writes_enabled)],
)
def create_run(request: RunCreate) -> RunCreateResponse:
    # Single-active-run guard, before any work. The per-IP rate limit and daily
    # OpenAI budget guards were removed with the abuse surface — the read-only
    # deploy (`require_writes_enabled`, above) is what keeps the operator's keys
    # off the public surface — so `429 busy` is the only rejection left here.
    run_pipeline_service.check_not_busy()
    return idea_run_service.create_run(request)


@router.get("", response_model=list[RunFeedItem])
def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    before: Optional[datetime] = Query(default=None),
) -> list[RunFeedItem]:
    return idea_run_service.list_done_runs(limit=limit, before=before)


@router.get("/{run_id}", response_model=RunStateResponse)
def get_run(run_id: str) -> RunStateResponse:
    run = idea_run_service.get_run(run_id)
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run not found",
        )
    return run


@router.post(
    "/{run_id}/approve",
    dependencies=[Depends(require_writes_enabled)],
)
def approve_run(
    run_id: str,
    request: RunApprove,
    background_tasks: BackgroundTasks,
) -> dict:
    return run_pipeline_service.approve(run_id, request, background_tasks)
