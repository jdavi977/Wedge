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

# Checked at startup by create_app(), but only when the pipeline is enabled, so the
# read-only demo can run without them.
SPENDING_KEY_NAMES = ("OPENAI_KEY", "YOUTUBE_API")

SUPABASE_URL = keyChecker("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = keyChecker("SUPABASE_SERVICE_ROLE_KEY")
