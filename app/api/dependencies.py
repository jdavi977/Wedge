from __future__ import annotations

from fastapi import HTTPException, status

from app.config import settings


def require_writes_enabled() -> None:
    """Refuse requests that spend API keys when the deploy is in read-only demo mode."""
    if settings.DEMO_READ_ONLY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This deployment is read-only — starting a run spends the "
                "author's API keys. Browse the completed runs instead."
            ),
        )
