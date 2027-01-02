APP_REVIEW_PAGES = 2
YOUTUBE_COMMENTS_AMOUNT = 100

# How many competitors pre-flight picks per source.
PREFLIGHT_TOP_APPS = 10
PREFLIGHT_TOP_VIDEOS = 5

# Most search results per source to pass to the ranker.
RAW_CANDIDATE_CAP = 30

# A run fails if fewer than this share of its sources succeed.
PARTIAL_SOURCE_THRESHOLD = 0.70

# With fewer candidates than this, the user must acknowledge the thin signal.
LOW_SIGNAL_CANDIDATE_THRESHOLD = 4

# Total attempts per source. The wait doubles after each one.
SOURCE_RETRY_ATTEMPTS = 2
SOURCE_RETRY_BACKOFF_BASE_SECONDS = 0.5

# Model settings for each LLM stage.
MODEL_ROUTING = {
    "preflight_classify": {"model": "gpt-4o", "temperature": 0.2, "max_tokens": 1500},
    "preflight_rank":     {"model": "gpt-4o", "temperature": 0.2, "max_tokens": 2000},
    "per_source_extract": {"model": "gpt-4o", "temperature": 0.3, "max_tokens": 4000},
    "synthesis":          {"model": "gpt-4o", "temperature": 0.3, "max_tokens": 6000},
}

# Retry-After value sent with a 429 busy response.
BUSY_RETRY_AFTER_SECONDS = 60

# Minimum likes a comment needs, per source. App Store is left out on purpose:
# most good reviews there have 0 votes.
MIN_ENGAGEMENT_VOTES: dict[str, int] = {
    "youtube": 1,
}

# App Store reviews above this are skipped: 5-star ones are mostly praise.
MAX_REVIEW_STARS = 4

# Input token caps that keep each request under OpenAI's 30k tokens-per-minute
# limit. max_tokens counts towards that limit too.
PER_SOURCE_PROMPT_TOKEN_BUDGET = 6000
SYNTHESIS_PROMPT_TOKEN_BUDGET = 18000

# Three ~10k-token calls is about the 30k limit.
OPENAI_CONCURRENCY = 3

# The SDK waits between retries, so this is enough to outlast a full one-minute limit.
OPENAI_MAX_RETRIES = 10

# English averages about 4. A lower number overestimates, which is the safe side.
TOKEN_ESTIMATE_CHARS_PER_TOKEN = 3.5
