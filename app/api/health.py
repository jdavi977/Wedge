"""Root health/version route (issue #72, OQ5).

`GET /` previously belonged to the v1 home page router. With the v1 surface
removed, the root serves a tiny static liveness payload for deploy checks —
no service calls, no Supabase round-trip.

It also carries `read_only`, the deploy's write-gate state. The frontend reads
it here rather than holding its own build-time copy of `DEMO_READ_ONLY`, so the
UI can never offer a run the API would refuse. Still static: a module attribute
read, not a service call.
"""
from fastapi import APIRouter

from app.config import settings

router = APIRouter()


@router.get("/")
async def health() -> dict:
    return {
        "service": "trend-insight-engine",
        "status": "ok",
        "read_only": settings.DEMO_READ_ONLY,
    }
