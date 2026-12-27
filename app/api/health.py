from fastapi import APIRouter

from app.config import settings

router = APIRouter()


@router.get("/")
async def health() -> dict:
    """Liveness check. The frontend reads `read_only` to disable the New Run form."""
    return {
        "service": "wedge",
        "status": "ok",
        "read_only": settings.DEMO_READ_ONLY,
    }
