"""Deploy-shape settings — non-secret switches for the running instance.

Separate from `secrets.py`, which holds credentials and hard-raises when one is
missing. Nothing here is a secret, so it lives in the repo rather than the
environment.
"""

# Read-only demo switch.
#
# True  → POST /runs and POST /runs/:id/approve refuse with 403, so no request
#         can spend the operator's OpenAI or YouTube quota. Every GET still
#         serves, so completed runs stay browsable at their permalinks.
# False → the full pipeline runs. This is what you want locally.

DEMO_READ_ONLY = True
