"""Shared FastAPI dependencies for the HTTP surface.

Cross-cutting request gates live here rather than inside a router, so a rule
about the *deploy* is stated once and every endpoint it governs inherits it.
"""
from __future__ import annotations

from fastapi import HTTPException, status

from app.config import settings


def require_writes_enabled() -> None:
    """Refuse key-spending requests when the deploy is in read-only demo mode.

    Hung off the POST routes as a dependency rather than checked inside each
    handler for two reasons. FastAPI resolves dependencies before the handler
    body runs, so the request is rejected before it reaches `check_not_busy()`,
    Supabase, or the pre-flight LLM call — nothing is inserted and nothing is
    spent. And the two write endpoints cannot drift apart on the rule, because
    there is only one copy of it.

    The flag is read through the module (`settings.DEMO_READ_ONLY`) rather than
    imported by name, so it is looked up per request instead of frozen at import
    time — that is what keeps it patchable from tests.
    """
    if settings.DEMO_READ_ONLY:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This deployment is read-only — starting a run spends the "
                "author's API keys. Browse the completed runs instead."
            ),
        )
