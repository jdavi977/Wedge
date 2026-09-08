APP_REVIEW_PAGES = 2
YOUTUBE_COMMENTS_AMOUNT = 100

# Partial-completion threshold (slice 2 §5.1, US-S3, issue #60). A run survives
# as `done` (with a partial_sources banner) only when at least this fraction of
# its sources succeed; below it the run is `failed` with
# failure_reason=sources_below_threshold. In config, not hardcoded in the
# pipeline (issue #60 acceptance criterion).
PARTIAL_SOURCE_THRESHOLD = 0.70

# Low-signal acknowledgement threshold (slice 3 §6, US-S1 fold-in, issue #69,
# Open Question 4). Keys the approve-time gate off the *observed* pre-flight
# candidate count; the LLM-guessed `signal_strength` grade it replaced has since
# been removed entirely rather than left as unfalsifiable display copy. One evidence
# axis: 0 candidates → US-S1 no-sources state; 1..threshold-1 → low-signal
# acknowledgement required to approve; >= threshold → proceed freely. Hardcoded
# in config (proposed 4; the pre-flight validation per-idea floor was 15/15, so 4
# flags genuinely thin runs without false-flagging healthy ones).
LOW_SIGNAL_CANDIDATE_THRESHOLD = 4

# Per-source retry policy (slice 2 §5.1, PRD §8: "one retry with exponential
# backoff"). A source is attempted SOURCE_RETRY_ATTEMPTS times total; the wait
# before retry N (0-indexed) is SOURCE_RETRY_BACKOFF_BASE_SECONDS * 2**N. A
# source that exhausts its attempts is recorded as failed, not raised.
SOURCE_RETRY_ATTEMPTS = 2
SOURCE_RETRY_BACKOFF_BASE_SECONDS = 0.5

# Model routing for v2 pipeline (PRD §10.1, spec §9). Every LLM call in slice 1
# goes through app/llm/router.py::resolve(stage); v1 ships gpt-4o for every stage.
MODEL_ROUTING = {
    "preflight_classify": {"model": "gpt-4o", "temperature": 0.2, "max_tokens": 1500},
    "preflight_rank":     {"model": "gpt-4o", "temperature": 0.2, "max_tokens": 2000},
    "per_source_extract": {"model": "gpt-4o", "temperature": 0.3, "max_tokens": 4000},
    "synthesis":          {"model": "gpt-4o", "temperature": 0.3, "max_tokens": 6000},
}

# Retry-After hint (seconds) returned with 429 busy by
# run_pipeline_service.check_not_busy — the concurrency guard has no window to
# expire, so it's a fixed polite back-off matched to the frontend's 5s status
# poll cadence (spec §9 New Run 429 handling).
BUSY_RETRY_AFTER_SECONDS = 60

# Minimum engagement for a comment to enter the quote pool (per_source_extract),
# keyed by source. A source listed here has its floor applied; a source *absent*
# from the table is not filtered at all — opting a source in is adding its key.
#
# youtube: most comments sit at 0 likes, so a floor of 1 cuts a large share of
#   unvouched noise while keeping anything a single other person endorsed.
# appstore: deliberately unlisted. Few people vote on App Store reviews at all,
#   so 0 helpful votes is the norm even for substantive reviews — a floor there
#   would drop real complaints for lack of voters rather than lack of merit.
#
# Keyed by source, never by category: the per-category table this replaced keyed
# off an unconstrained LLM category guess, so a paraphrase ("SaaS" for
# "b2b-saas") silently fell back to a stricter row and cut real complaints.
# `source` is a SourceLiteral the pipeline sets itself, so no LLM output can
# move a floor.
MIN_ENGAGEMENT_VOTES: dict[str, int] = {
    "youtube": 1,
}

# Prompt-size budget for one per_source_extract call, in estimated input tokens.
#
# Replaces an earlier per-source *quote count* cap. Counting rows cannot bound a
# prompt: App Store review bodies vary from one line to several paragraphs, so
# 100 reviews was 31k tokens on a run against Insight Timer (2026-09-08) and the
# whole request was rejected — `Request too large for gpt-4o ... Limit 30000`.
# Tokens are the unit the API actually rejects on, so tokens are the unit we cap.
#
# Applies to every source, unlike MIN_ENGAGEMENT_VOTES: the engagement floor is
# a judgement about evidence quality (opt in per source), while this is a hard
# API constraint that no source is exempt from.
#
# 6000 input + the stage's 4000 max_tokens leaves a single request at ~10k
# against a 30k TPM limit — room for the aggregate cost of concurrent sources
# without any one request being individually unservable.
PER_SOURCE_PROMPT_TOKEN_BUDGET = 6000

# Characters per token for prompt-size estimation. The usual English heuristic
# is ~4; we use a lower divisor so the estimate runs *high*, because the cost of
# underestimating is a hard 429 that fails the source while overestimating only
# trims a few quotes. Deliberately dependency-free — an exact count would mean
# adding tiktoken to carry a tokenizer for what is a safety margin, not a metric.
TOKEN_ESTIMATE_CHARS_PER_TOKEN = 3.5
