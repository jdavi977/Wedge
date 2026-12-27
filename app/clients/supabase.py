from datetime import datetime
from typing import Optional

from supabase import create_client, Client

from app.config.secrets import SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY

if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
    raise RuntimeError("Missing SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY")

supabase_client: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)


def insert_idea_run(idea: str) -> dict:
    response = supabase_client.table("idea_runs").insert({
        "idea": idea,
        "status": "pending",
        "competitors_json": [],
        "quotes_json": {},
    }).execute()
    return response.data[0]


def update_idea_run_preflight(
    run_id: str,
    candidates: list[dict],
) -> dict:
    response = supabase_client.table("idea_runs").update({
        "status": "preflight_ready",
        "competitors_json": candidates,
    }).eq("id", run_id).execute()
    return response.data[0]


def get_idea_run(run_id: str) -> Optional[dict]:
    response = supabase_client.table("idea_runs").select("*").eq("id", run_id).execute()
    if response.data:
        return response.data[0]
    return None


def _one_updated_row(response, run_id: str) -> dict:
    """Return the updated row, or raise if no row matched."""
    rows = response.data or []
    if not rows:
        raise RuntimeError(f"idea_runs update matched no row for run_id={run_id}")
    return rows[0]


def update_idea_run_running(run_id: str, competitors: list[dict]) -> Optional[dict]:
    """Move a run from preflight_ready to running.

    Returns None if the run was not preflight_ready, so two approvals at once
    can only start the pipeline once.
    """
    response = supabase_client.table("idea_runs").update({
        "status": "running",
        "competitors_json": competitors,
    }).eq("id", run_id).eq("status", "preflight_ready").execute()
    rows = response.data or []
    return rows[0] if rows else None


def update_idea_run_done(
    run_id: str,
    quotes: dict,
    coverage: dict,
    partial_sources: Optional[dict] = None,
) -> dict:
    response = supabase_client.table("idea_runs").update({
        "status": "done",
        "quotes_json": quotes,
        "coverage_json": coverage,
        "partial_sources_json": partial_sources,
    }).eq("id", run_id).execute()
    return _one_updated_row(response, run_id)


def update_idea_run_failed(run_id: str, failure_reason: str) -> dict:
    response = supabase_client.table("idea_runs").update({
        "status": "failed",
        "failure_reason": failure_reason,
    }).eq("id", run_id).execute()
    return _one_updated_row(response, run_id)


def update_idea_run_failed_if_running(
    run_id: str, failure_reason: str
) -> Optional[dict]:
    """Mark a run failed only if it is still running; otherwise return None."""
    response = supabase_client.table("idea_runs").update({
        "status": "failed",
        "failure_reason": failure_reason,
    }).eq("id", run_id).eq("status", "running").execute()
    rows = response.data or []
    return rows[0] if rows else None


def insert_gaps(gap_rows: list[dict]) -> list[dict]:
    if not gap_rows:
        return []
    response = supabase_client.table("gaps").insert(gap_rows).execute()
    return response.data or []


def list_gaps_for_run(run_id: str) -> list[dict]:
    """Return a run's gaps in ranked order."""
    response = (
        supabase_client.table("gaps")
        .select("*")
        .eq("run_id", run_id)
        .order("ordinal")
        .execute()
    )
    return response.data or []


def list_done_idea_runs(limit: int, before: Optional[datetime]) -> list[dict]:
    query = (
        supabase_client.table("idea_runs")
        .select("id, idea, updated_at")
        .eq("status", "done")
    )
    if before is not None:
        query = query.lt("updated_at", before.isoformat())
    response = query.order("updated_at", desc=True).limit(limit).execute()
    return response.data or []
