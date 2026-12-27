from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from app import run_service
from app.api.dependencies import require_writes_enabled
from app.schemas.runs import (
    RunApprove,
    RunCreate,
    RunCreateResponse,
    RunFeedItem,
    RunStateResponse,
)

router = APIRouter(prefix="/runs")


@router.post(
    "",
    response_model=RunCreateResponse,
    dependencies=[Depends(require_writes_enabled)],
)
def create_run(request: RunCreate) -> RunCreateResponse:
    run_service.check_not_busy()
    return run_service.create_run(request)


@router.get("", response_model=list[RunFeedItem])
def list_runs(
    limit: int = Query(default=20, ge=1, le=100),
    before: Optional[datetime] = Query(default=None),
) -> list[RunFeedItem]:
    return run_service.list_done_runs(limit=limit, before=before)


@router.get("/{run_id}", response_model=RunStateResponse)
def get_run(run_id: str) -> RunStateResponse:
    run = run_service.get_run(run_id)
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
    return run_service.approve_run(run_id, request, background_tasks)
