"""The whole pipeline, in the order it runs.

    find_competitors    idea -> competitors for the user to review
    run_pipeline        competitors -> saved gaps:
      _process_source     for each competitor: fetch, extract, redact
      synthesize          all sources together: quotes and pain items -> gaps

The idea is never passed to the per-source steps, so the LLM cannot favour
complaints that fit it.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError

from app.clients.appstore import itunes_search, list_reviews
from app.clients.openai import create_chat_completion, estimate_tokens
from app.clients.supabase import (
    insert_gaps,
    update_idea_run_done,
    update_idea_run_failed,
)
from app.clients.youtube import list_comment_threads, search_videos
from app.config.constants import (
    APP_REVIEW_PAGES,
    MIN_ENGAGEMENT_VOTES,
    MODEL_ROUTING,
    OPENAI_CONCURRENCY,
    PARTIAL_SOURCE_THRESHOLD,
    PER_SOURCE_PROMPT_TOKEN_BUDGET,
    PREFLIGHT_TOP_APPS,
    PREFLIGHT_TOP_VIDEOS,
    RAW_CANDIDATE_CAP,
    SOURCE_RETRY_ATTEMPTS,
    SOURCE_RETRY_BACKOFF_BASE_SECONDS,
    SYNTHESIS_PROMPT_TOKEN_BUDGET,
    YOUTUBE_COMMENTS_AMOUNT,
)
from app.prompts import (
    EXTRACT_SYSTEM,
    GENERATE_QUERIES_SYSTEM,
    RANK_SYSTEM,
    SYNTHESIS_SYSTEM,
)
from app.redact import redact
from app.schemas.runs import (
    Competitor,
    Coverage,
    FailedSource,
    FailureReason,
    GapItem,
    PainItem,
    PartialSources,
    PreflightResult,
    Quote,
    SourceMetadata,
)

logger = logging.getLogger(__name__)


# ── Pre-flight: find competitors ─────────────────────────────────────────────


class GenerateQueriesResult(BaseModel):
    appstore: list[str] = Field(default_factory=list)
    youtube: list[str] = Field(default_factory=list)


def find_competitors(idea: str) -> PreflightResult:
    """Write search queries for the idea, run them, then rank the results."""
    queries = generate_queries(idea)

    apps = [app for q in queries.appstore for app in itunes_search(q)]
    apps = _dedupe(apps, "bundle_id", "name")[:RAW_CANDIDATE_CAP]

    videos = [video for q in queries.youtube for video in search_videos(q)]
    videos = _dedupe(videos, "video_id")[:RAW_CANDIDATE_CAP]

    ranked = rank_candidates(idea, apps, videos)
    candidates = [
        *_to_competitors(ranked.get("apps", []), "appstore", "bundle_id", "name"),
        *_to_competitors(ranked.get("videos", []), "youtube", "video_id", "title"),
    ]
    logger.info(
        "preflight idea=%r raw_apps=%d raw_videos=%d candidates=%d",
        idea, len(apps), len(videos), len(candidates),
    )
    return PreflightResult(candidates=candidates)


def generate_queries(idea: str) -> GenerateQueriesResult:
    """Turn an idea into App Store and YouTube search queries."""
    raw = _ask_llm("preflight_classify", GENERATE_QUERIES_SYSTEM, f"Idea: {idea}")
    return GenerateQueriesResult.model_validate(json.loads(raw))


def rank_candidates(idea: str, apps: list[dict], videos: list[dict]) -> dict:
    """Pick the most relevant apps and videos from the search results."""
    app_fields = ("bundle_id", "name", "genre", "description", "rating_count")
    video_fields = ("video_id", "title", "channel")
    user_message = json.dumps({
        "idea": idea,
        "candidate_apps": [{f: a[f] for f in app_fields} for a in apps],
        "candidate_videos": [{f: v[f] for f in video_fields} for v in videos],
    })
    ranked = json.loads(_ask_llm("preflight_rank", RANK_SYSTEM, user_message))
    ranked["apps"] = ranked.get("apps", [])[:PREFLIGHT_TOP_APPS]
    ranked["videos"] = ranked.get("videos", [])[:PREFLIGHT_TOP_VIDEOS]

    # URLs come from the search results, not the LLM, so an invented id gets no link.
    app_urls = {a["bundle_id"]: a["url"] for a in apps if a["bundle_id"]}
    video_urls = {v["video_id"]: v["url"] for v in videos}
    for a in ranked["apps"]:
        a["url"] = app_urls.get(a.get("bundle_id"), "")
    for v in ranked["videos"]:
        v["url"] = video_urls.get(v.get("video_id"), "")
    return ranked


def _dedupe(rows: list[dict], *keys: str) -> list[dict]:
    """Keep the first row for each id, using the first of `keys` that has a value."""
    seen: dict[str, dict] = {}
    for row in rows:
        row_id = next((row[k] for k in keys if row.get(k)), None)
        if row_id:
            seen.setdefault(row_id, row)
    return list(seen.values())


def _to_competitors(
    rows: list[dict], source: str, id_key: str, name_key: str
) -> list[Competitor]:
    """Build competitors, skipping any row without an id, a link or a name."""
    return [
        Competitor(source=source, url=r["url"], name=r[name_key], identifier=r[id_key])
        for r in rows
        if r.get(id_key) and r.get("url") and r.get(name_key)
    ]


# ── The background run ───────────────────────────────────────────────────────


@dataclass
class _SourceResult:
    """What one source produced. `error` is set if it failed."""

    competitor: Competitor
    pain_items: list[PainItem] = field(default_factory=list)
    quotes: list[Quote] = field(default_factory=list)
    error: str | None = None


async def run_pipeline(run_id: str, idea: str, competitors: list[Competitor]) -> None:
    """Process every source, synthesize the gaps and save the result."""
    try:
        semaphore = asyncio.Semaphore(OPENAI_CONCURRENCY)
        results = await asyncio.gather(
            *(_process_source_with_retries(c, semaphore) for c in competitors)
        )
        succeeded = [r for r in results if r.error is None]
        failed = [r for r in results if r.error is not None]

        if results and len(succeeded) / len(results) < PARTIAL_SOURCE_THRESHOLD:
            logger.warning(
                "run_below_threshold run_id=%s succeeded=%d/%d failed=%s",
                run_id, len(succeeded), len(results),
                ", ".join(r.competitor.name for r in failed),
            )
            update_idea_run_failed(run_id, FailureReason.sources_below_threshold.value)
            return

        quotes = [q for r in succeeded for q in r.quotes]
        pain_items = [p for r in succeeded for p in r.pain_items]
        gaps, coverage = await asyncio.to_thread(synthesize, idea, quotes, pain_items)

        # Save the gaps before marking the run done, so a done run always has them.
        insert_gaps(_gap_rows(run_id, gaps))
        update_idea_run_done(
            run_id,
            quotes={q.quote_id: q.model_dump() for q in quotes},
            coverage=coverage.model_dump(),
            partial_sources=_partial_sources(succeeded, failed),
        )
        logger.info("run_done run_id=%s gaps=%d quotes=%d", run_id, len(gaps), len(quotes))
    except Exception:
        logger.exception("run_failed run_id=%s", run_id)
        update_idea_run_failed(run_id, FailureReason.internal_error.value)


async def _process_source_with_retries(
    competitor: Competitor, semaphore: asyncio.Semaphore
) -> _SourceResult:
    """Process one source. Returns the error instead of raising, so others carry on."""
    for attempt in range(SOURCE_RETRY_ATTEMPTS):
        try:
            return await _process_source(competitor, semaphore)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "source_error source=%s name=%s attempt=%d/%d reason=%s",
                competitor.source, competitor.name,
                attempt + 1, SOURCE_RETRY_ATTEMPTS, error,
            )
        if attempt < SOURCE_RETRY_ATTEMPTS - 1:
            await asyncio.sleep(_backoff_delay(attempt))
    return _SourceResult(competitor, error=error)


def _backoff_delay(attempt: int) -> float:
    return SOURCE_RETRY_BACKOFF_BASE_SECONDS * (2 ** attempt)


async def _process_source(
    competitor: Competitor, semaphore: asyncio.Semaphore
) -> _SourceResult:
    """Fetch, extract and redact one source."""
    comments = await asyncio.to_thread(_fetch_comments, competitor)
    metadata = SourceMetadata(
        source=competitor.source,
        source_id=competitor.identifier,
        title=competitor.name,
    )
    async with semaphore:
        pain_items, quotes = await asyncio.to_thread(
            extract_per_source, comments, metadata
        )
    redacted = [
        q.model_copy(update={"text_redacted": redact(q.text_redacted)}) for q in quotes
    ]
    return _SourceResult(competitor, pain_items, redacted)


def _partial_sources(
    succeeded: list[_SourceResult], failed: list[_SourceResult]
) -> dict | None:
    """Summarise the failed sources for the result page, or None if all succeeded."""
    if not failed:
        return None
    return PartialSources(
        failed=[
            FailedSource(source=r.competitor.source, name=r.competitor.name, reason=r.error)
            for r in failed
        ],
        succeeded_count=len(succeeded),
        total_count=len(succeeded) + len(failed),
    ).model_dump()


def _gap_rows(run_id: str, gaps: list[GapItem]) -> list[dict]:
    return [
        {
            "gap_id": gap.gap_id,
            "run_id": run_id,
            "gap": gap.gap,
            "spread": gap.spread,
            "competitors_present_json": gap.competitors_present,
            "evidence_quote_ids_json": gap.evidence_quote_ids,
            "ordinal": ordinal,
        }
        for ordinal, gap in enumerate(gaps, start=1)
    ]


# ── Step 1: fetch comments for one source ────────────────────────────────────


def _fetch_comments(competitor: Competitor) -> list[dict]:
    """Fetch the YouTube comments or App Store reviews for one competitor."""
    if competitor.source == "youtube":
        return list_comment_threads(
            competitor.identifier, "relevance", YOUTUBE_COMMENTS_AMOUNT
        )

    app_id = _appstore_review_id(competitor)
    reviews: list[dict] = []
    for page in range(1, APP_REVIEW_PAGES + 1):
        rows = list_reviews(app_id, "mostHelpful", page)
        if not rows:
            break
        reviews.extend(rows)
    return reviews


def _appstore_review_id(competitor: Competitor) -> str:
    """Get the numeric App Store id that the reviews feed needs from the app URL."""
    match = re.search(r"/id(\d+)", competitor.url)
    if match:
        return match.group(1)
    if competitor.identifier.isdigit():
        return competitor.identifier
    raise ValueError(
        f"Cannot resolve App Store numeric id from url {competitor.url!r}"
    )


# ── Step 2: extract pain items from one source ───────────────────────────────


def extract_per_source(
    comments: list[dict], source_metadata: SourceMetadata
) -> tuple[list[PainItem], list[Quote]]:
    """Return the pain items found in the comments, and the quotes the LLM was shown."""
    pool = _build_quote_pool(comments, source_metadata)
    quotes = _fit_quotes_to_budget(pool, source_metadata)
    if len(quotes) < len(pool):
        logger.info(
            "quote pool for %s:%s trimmed to %d-token budget: %d/%d quotes kept",
            source_metadata.source, source_metadata.source_id,
            PER_SOURCE_PROMPT_TOKEN_BUDGET, len(quotes), len(pool),
        )
    if not quotes:
        return [], []

    raw = _ask_llm(
        "per_source_extract", EXTRACT_SYSTEM, _extract_message(quotes, source_metadata)
    )
    candidates = _parse_items(raw, "pain_items")
    return _validate_pain_items(candidates, quotes, source_metadata), quotes


def _build_quote_pool(comments: list[dict], metadata: SourceMetadata) -> list[Quote]:
    """Turn comments into quotes, dropping unpopular, empty and duplicate ones."""
    min_votes = MIN_ENGAGEMENT_VOTES.get(metadata.source)
    pool: dict[str, Quote] = {}
    for row in comments:
        votes = _vote_count(row)
        if min_votes is not None and votes < min_votes:
            continue
        text = (row.get("Text") or row.get("content") or "").strip()
        if not text:
            continue
        # The id comes from the content, so the same comment always gets the same one.
        digest = hashlib.sha1(f"{metadata.source_id}|{text}".encode("utf-8")).hexdigest()
        quote_id = f"q_{digest[:8]}"
        pool.setdefault(quote_id, Quote(
            quote_id=quote_id,
            source=metadata.source,
            source_id=metadata.source_id,
            text_redacted=text,
            like_count=max(votes, 0),
        ))
    return list(pool.values())


def _vote_count(row: dict) -> int:
    """Return a comment's likes (YouTube) or helpful votes (App Store), or 0."""
    try:
        return int(row.get("Likes") or row.get("vote_count") or 0)
    except (ValueError, TypeError):
        return 0


def _fit_quotes_to_budget(
    quotes: list[Quote], metadata: SourceMetadata
) -> list[Quote]:
    """Keep the most-liked quotes that fit the token budget.

    A quote that is too long is skipped, never shortened, so evidence stays verbatim.
    """
    remaining = (
        PER_SOURCE_PROMPT_TOKEN_BUDGET
        - estimate_tokens(EXTRACT_SYSTEM)
        - estimate_tokens(_extract_message([], metadata))
    )
    keep: set[str] = set()
    for quote in sorted(quotes, key=lambda q: -q.like_count):
        cost = estimate_tokens(_extract_quote_line(quote)) + 1  # +1 for the newline
        if cost <= remaining:
            keep.add(quote.quote_id)
            remaining -= cost
    return [q for q in quotes if q.quote_id in keep]


def _extract_message(quotes: list[Quote], metadata: SourceMetadata) -> str:
    title = f"title: {metadata.title}\n" if metadata.title else ""
    quote_lines = "\n".join(_extract_quote_line(q) for q in quotes)
    return (
        f"source: {metadata.source}\n"
        f"source_id: {metadata.source_id}\n"
        f"{title}"
        f"\nQuote pool ({len(quotes)} quotes):\n{quote_lines}"
    )


def _extract_quote_line(q: Quote) -> str:
    return f'  {q.quote_id} (likes={q.like_count}): "{q.text_redacted}"'


def _validate_pain_items(
    candidates: list[dict], quotes: list[Quote], metadata: SourceMetadata
) -> list[PainItem]:
    """Remove citations to unknown quotes, and items left with none."""
    known_ids = {q.quote_id for q in quotes}
    items: list[PainItem] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        cited = candidate.get("quote_ids") or []
        if not isinstance(cited, list):
            continue
        cited = [qid for qid in cited if isinstance(qid, str) and qid in known_ids]
        if not cited:
            continue
        try:
            items.append(PainItem(
                source=metadata.source,
                source_id=metadata.source_id,
                text=candidate.get("text", ""),
                quote_ids=list(dict.fromkeys(cited)),
            ))
        except ValidationError:
            continue
    return items


# ── Step 3: synthesize gaps from every source ────────────────────────────────


def synthesize(
    idea: str, quotes: list[Quote], pain_items: list[PainItem]
) -> tuple[list[GapItem], Coverage]:
    """Ask the LLM for gaps and drop any that are not backed by real quotes.

    Coverage is measured against every retrieved quote, not just those sent.
    """
    sent_quotes, sent_pain = _fit_pain_items_to_budget(idea, quotes, pain_items)
    if not sent_quotes:
        return [], _coverage(quotes, [])

    raw = _ask_llm(
        "synthesis", SYNTHESIS_SYSTEM, _synthesis_message(idea, sent_quotes, sent_pain)
    )
    quotes_by_id = {q.quote_id: q for q in sent_quotes}
    gaps: list[GapItem] = []
    for candidate in _parse_items(raw, "gaps"):
        gap = _build_gap(candidate, len(gaps) + 1, quotes_by_id)
        if gap is not None:
            gaps.append(gap)
    return gaps, _coverage(quotes, gaps)


def _fit_pain_items_to_budget(
    idea: str, quotes: list[Quote], pain_items: list[PainItem]
) -> tuple[list[Quote], list[PainItem]]:
    """Pick the pain items, and the quotes they cite, that fit the token budget.

    A pain item is kept with all its quotes or skipped entirely.
    """
    quotes_by_id = {q.quote_id: q for q in quotes}
    remaining = (
        SYNTHESIS_PROMPT_TOKEN_BUDGET
        - estimate_tokens(SYNTHESIS_SYSTEM)
        - estimate_tokens(_synthesis_message(idea, [], []))
    )
    kept_pain: set[int] = set()
    kept_quotes: set[str] = set()
    for i in _round_robin_by_source(pain_items):
        new_quotes = [
            qid for qid in dict.fromkeys(pain_items[i].quote_ids)
            if qid in quotes_by_id and qid not in kept_quotes
        ]
        lines = [_pain_line(pain_items[i])]
        lines += [_synthesis_quote_line(quotes_by_id[qid]) for qid in new_quotes]
        cost = sum(estimate_tokens(line) + 1 for line in lines)  # +1 per newline
        if cost <= remaining:
            kept_pain.add(i)
            kept_quotes.update(new_quotes)
            remaining -= cost

    if len(kept_pain) < len(pain_items):
        logger.info(
            "synthesis prompt trimmed to %d-token budget: %d/%d pain items kept",
            SYNTHESIS_PROMPT_TOKEN_BUDGET, len(kept_pain), len(pain_items),
        )
    return (
        [q for q in quotes if q.quote_id in kept_quotes],
        [p for i, p in enumerate(pain_items) if i in kept_pain],
    )


def _round_robin_by_source(pain_items: list[PainItem]) -> list[int]:
    """Order pain item positions by taking one from each source in turn.

    This way a budget cut thins every source instead of dropping the last ones.
    """
    by_source: dict[tuple[str, str], list[int]] = {}
    for i, p in enumerate(pain_items):
        by_source.setdefault((p.source, p.source_id), []).append(i)
    queues = list(by_source.values())
    longest = max((len(q) for q in queues), default=0)
    return [q[turn] for turn in range(longest) for q in queues if turn < len(q)]


def _synthesis_message(
    idea: str, quotes: list[Quote], pain_items: list[PainItem]
) -> str:
    quote_lines = "\n".join(_synthesis_quote_line(q) for q in quotes)
    pain_lines = "\n".join(_pain_line(p) for p in pain_items) or "  (none)"
    return (
        f"idea: {idea}\n"
        f"\nQuote pool ({len(quotes)} quotes):\n{quote_lines}"
        f"\n\nPer-source pain items ({len(pain_items)}):\n{pain_lines}"
    )


def _synthesis_quote_line(q: Quote) -> str:
    return f'  {q.quote_id} [{q.source}/{q.source_id}, likes={q.like_count}]: "{q.text_redacted}"'


def _pain_line(p: PainItem) -> str:
    return f"  - [{p.source}/{p.source_id}] {p.text} (cites: {', '.join(p.quote_ids)})"


def _build_gap(
    candidate: dict, ordinal: int, quotes_by_id: dict[str, Quote]
) -> GapItem | None:
    """Build a gap, or return None unless it cites 2+ quotes the LLM was shown."""
    cited_ids = candidate.get("evidence_quote_ids") or []
    if not isinstance(cited_ids, list):
        return None
    cited_ids = list(dict.fromkeys(cited_ids))
    if len(cited_ids) < 2 or any(qid not in quotes_by_id for qid in cited_ids):
        return None

    cited = [quotes_by_id[qid] for qid in cited_ids]
    competitors = list(dict.fromkeys(f"{q.source}:{q.source_id}" for q in cited))
    try:
        return GapItem(
            gap_id=f"gap_{ordinal:03d}",
            gap=candidate.get("gap", ""),
            spread=len(competitors),
            competitors_present=competitors,
            evidence_quote_ids=cited_ids,
        )
    except ValidationError:
        return None


def _coverage(quotes: list[Quote], gaps: list[GapItem]) -> Coverage:
    """Measure how many of the retrieved quotes ended up cited."""
    cited = len({qid for gap in gaps for qid in gap.evidence_quote_ids})
    return Coverage(
        quotes_retrieved=len(quotes),
        quotes_cited=cited,
        citation_ratio=cited / len(quotes) if quotes else 0.0,
    )


# ── Talking to the LLM ───────────────────────────────────────────────────────


def _ask_llm(stage: str, system: str, user: str) -> str:
    """Send one prompt using the stage's model settings. Returns the raw JSON text."""
    return create_chat_completion(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
        **MODEL_ROUTING[stage],
    )


def _parse_items(raw: str, key: str) -> list[dict]:
    """Read the list under `key` from an LLM reply, or return [] if it is malformed."""
    # Models sometimes wrap the reply in a ```json fence, even in JSON mode.
    fenced = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```$", raw.strip(), re.DOTALL)
    try:
        parsed = json.loads(fenced.group(1) if fenced else raw)
    except ValueError:
        logger.warning("could not parse %s from LLM reply: %r", key, raw)
        return []
    items = parsed.get(key) if isinstance(parsed, dict) else parsed
    return items if isinstance(items, list) else []
