"""Credentials read from the environment.

Two kinds of secret live here, and they resolve at different times on purpose.

*Infrastructure* credentials (Supabase) are required by every request the API
serves, including the read-only demo's GETs, so they are resolved at import and
a missing one stops the process at boot.

*Spending* credentials (OpenAI, YouTube) are only touched when the pipeline
actually runs. They are deliberately NOT resolved here — each client resolves
its own key at first use, so an instance that never calls the paid APIs is not
required to carry their keys at all. That is what lets the public read-only
deploy hold no model or ingestion credential whatsoever: the gate in
`app/api/dependencies.py` refuses the request, and there is nothing on the box
to spend even if that gate were wrong. `create_app()` re-imposes fail-fast for
instances that *do* run the pipeline.
"""
import os
from dotenv import load_dotenv

load_dotenv()

def keyChecker(name: str) -> str:
    val = os.getenv(name)
    if not val:
        raise RuntimeError(
            f"Missing required environment variable: {name}. Check your .env file or deployable environment."
        )
    return val

# Credentials the pipeline spends. Named here for the startup check and the
# clients to share, but intentionally not resolved at import.
SPENDING_KEY_NAMES = ("OPENAI_KEY", "YOUTUBE_API")

SUPABASE_URL = keyChecker("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = keyChecker("SUPABASE_SERVICE_ROLE_KEY")
