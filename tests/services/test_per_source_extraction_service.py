"""Per-source extraction service tests (issue #47 / spec §8 + §13).

The LLM call is mocked at the module's `create_chat_completion`; we drive
candidate pain-item sets directly to exercise the per-source engagement floor
and the prompt token budget, the quote-id stability property, the grounding
contract, and the idea-blinding structural guarantee.
"""
from __future__ import annotations

import inspect
import json
import logging

import pytest

from app.config.constants import (
    PER_SOURCE_PROMPT_TOKEN_BUDGET,
    TOKEN_ESTIMATE_CHARS_PER_TOKEN,
)
from app.schemas.runs import SourceMetadata
from app.services import per_source_extraction_service as svc
from app.services.per_source_extraction_service import extract_per_source
from tests.conftest import load_fixture

LLM_TARGET = "app.services.per_source_extraction_service.create_chat_completion"


@pytest.fixture
def fixture():
    raw = load_fixture("per_source_comments_notion.json")
    return {
        "comments": raw["comments"],
        "metadata": SourceMetadata(**raw["source_metadata"]),
    }


def _mock_llm(mocker, pain_items_payload):
    return mocker.patch(LLM_TARGET, return_value=json.dumps({"pain_items": pain_items_payload}))


class TestSignatureIdeaBlinded:
    """The structural guarantee from spec §13: the function physically cannot
    see the `idea`. Verified by inspecting the signature so a future refactor
    that adds that parameter fails CI loudly."""

    def test_signature_has_no_idea_parameter(self):
        params = set(inspect.signature(extract_per_source).parameters)
        assert "idea" not in params

    def test_signature_accepts_only_comments_and_metadata(self):
        params = list(inspect.signature(extract_per_source).parameters)
        assert params == ["comments", "source_metadata"]


class TestEngagementFloor:
    """A source is filtered only if it opts into a floor via MIN_ENGAGEMENT_VOTES.

    youtube opts in at 1; appstore is deliberately unlisted and passes through
    unfiltered. Keyed by source, never by category — the per-category table this
    replaced keyed off an unconstrained LLM category guess, so a paraphrase
    ("SaaS" for "b2b-saas") silently fell back to a stricter row and cut real
    complaints. `source` is set by the pipeline, so no LLM output can move it.
    """

    def test_youtube_drops_zero_like_comments_before_llm(self, fixture, mocker):
        mock_llm = _mock_llm(mocker, [])

        _, quotes = extract_per_source(**{
            "comments": fixture["comments"], "source_metadata": fixture["metadata"],
        })

        # Fixture Likes: 142, 88, 60, 33, 71, 12, 5, 0 → only the 0 drops.
        assert len(quotes) == len(fixture["comments"]) - 1
        assert min(q.like_count for q in quotes) == 5
        assert mock_llm.call_count == 1

    def test_single_upvote_clears_the_floor(self, mocker):
        """The floor is >=, not >: one endorsement is enough. It removes
        unvouched noise, not low-popularity signal."""
        _mock_llm(mocker, [])
        metadata = SourceMetadata(source="youtube", source_id="vid_x")
        comments = [
            {"Likes": 1, "Text": "One person agreed that export is broken."},
            {"Likes": 0, "Text": "Nobody endorsed this one."},
        ]

        _, quotes = extract_per_source(comments, metadata)

        assert [q.like_count for q in quotes] == [1]

    def test_appstore_has_no_floor_so_zero_vote_reviews_survive(self, mocker):
        """App Store is unlisted in MIN_ENGAGEMENT_VOTES: few people vote on
        reviews at all, so 0 helpful votes is the norm even for substantive
        ones. A floor there would cut complaints for lack of voters, not merit.
        """
        _mock_llm(mocker, [])
        # vote_count arrives as a string from the iTunes RSS feed.
        comments = [
            {"vote_count": "9", "content": "Sync between devices is totally broken for me."},
            {"vote_count": "0", "content": "Nobody voted on this, but it is a real complaint."},
            {"content": "No vote_count field at all on this row."},
        ]
        metadata = SourceMetadata(source="appstore", source_id="app_bundle_x")

        _, quotes = extract_per_source(comments, metadata)

        assert [q.like_count for q in quotes] == [9, 0, 0]

    def test_same_row_filtered_on_youtube_and_kept_on_appstore(self, mocker):
        """The floor is per-source config, not a global rule — identical
        zero-engagement content diverges purely on which source opted in."""
        _mock_llm(mocker, [])
        text = "Sync drops mid-edit on every device."

        yt = extract_per_source(
            [{"Likes": 0, "Text": text}],
            SourceMetadata(source="youtube", source_id="vid"),
        )[1]
        app = extract_per_source(
            [{"vote_count": "0", "content": text}],
            SourceMetadata(source="appstore", source_id="app"),
        )[1]

        assert yt == []
        assert len(app) == 1

    def test_empty_pool_skips_llm_call(self, mocker):
        mock_llm = _mock_llm(mocker, [])
        metadata = SourceMetadata(source="youtube", source_id="vid_x")
        # All below the floor.
        comments = [{"Likes": 0, "Text": "unendorsed"}, {"Text": "no likes field"}]

        pain_items, quotes = extract_per_source(comments, metadata)

        assert pain_items == []
        assert quotes == []
        mock_llm.assert_not_called()

    def test_textless_comments_dropped_even_when_endorsed(self, mocker):
        """Clearing the floor is necessary, not sufficient — an empty body has
        nothing for the extractor to ground a pain item in. This is also the
        only gate an unlisted source still has."""
        mock_llm = _mock_llm(mocker, [])
        comments = [{"Likes": 500, "Text": "   "}]

        assert extract_per_source(
            comments, SourceMetadata(source="youtube", source_id="vid_x")
        ) == ([], [])
        assert extract_per_source(
            [{"vote_count": "500", "content": "  "}],
            SourceMetadata(source="appstore", source_id="app_x"),
        ) == ([], [])
        mock_llm.assert_not_called()


class TestPromptTokenBudget:
    """The prompt is bounded in tokens, the unit the API rejects on.

    Regression for a 2026-09-08 run: 100 App Store reviews built a 31k-token
    request against a 30k TPM limit and every App Store source failed with
    `Request too large for gpt-4o`. A quote *count* cap could not prevent that
    because review length varies; this budget can.
    """

    def _reviews(self, n, chars=400, start_votes=1):
        """n distinct reviews of roughly *chars* each, descending by votes."""
        return [
            {"vote_count": str(start_votes + n - 1 - i),
             "content": f"Review {i}: " + "the sync keeps failing. " * (chars // 24)}
            for i in range(n)
        ]

    def _prompt_tokens(self, mock_llm):
        msgs = mock_llm.call_args.kwargs["messages"]
        chars = sum(len(m["content"]) for m in msgs)
        return chars / TOKEN_ESTIMATE_CHARS_PER_TOKEN

    def test_oversized_pool_is_trimmed_under_budget(self, mocker):
        mock_llm = _mock_llm(mocker, [])
        # ~200 long reviews: far past the budget, as the failing run was.
        comments = self._reviews(200)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        assert len(quotes) < len(comments)
        assert self._prompt_tokens(mock_llm) <= PER_SOURCE_PROMPT_TOKEN_BUDGET

    def test_budget_holds_for_a_pathologically_long_review(self, mocker):
        """One enormous review must not blow the budget on its own — the run
        that failed had a single request exceed the entire TPM limit."""
        mock_llm = _mock_llm(mocker, [])
        comments = [
            {"vote_count": "500", "content": "x " * 40000},
            {"vote_count": "5", "content": "Sync between devices keeps dropping."},
        ]
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        assert self._prompt_tokens(mock_llm) <= PER_SOURCE_PROMPT_TOKEN_BUDGET
        # The giant review is dropped; the affordable one still gets through.
        assert [q.like_count for q in quotes] == [5]

    def test_budget_applies_to_youtube_too(self, mocker):
        """Unlike the engagement floor, the budget is not per-source opt-in —
        it guards a hard API limit that no source is exempt from."""
        mock_llm = _mock_llm(mocker, [])
        comments = [
            {"Likes": 200 - i, "Text": f"Comment {i}: " + "the app crashes constantly. " * 20}
            for i in range(200)
        ]
        metadata = SourceMetadata(source="youtube", source_id="vid_x")

        _, quotes = extract_per_source(comments, metadata)

        assert len(quotes) < len(comments)
        assert self._prompt_tokens(mock_llm) <= PER_SOURCE_PROMPT_TOKEN_BUDGET

    def test_one_giant_quote_does_not_empty_the_pool(self, mocker):
        """A quote too large to fit is skipped, not treated as a stopping
        point. Stopping there let a single rambling top-voted review discard
        every remaining quote and lose the whole source."""
        _mock_llm(mocker, [])
        comments = [
            {"vote_count": "500", "content": "x " * 40000},
            {"vote_count": "5", "content": "Sync between devices keeps dropping."},
            {"vote_count": "4", "content": "Reminders fire hours after they are due."},
        ]
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        assert [q.like_count for q in quotes] == [5, 4]

    def test_trim_keeps_the_highest_vote_quotes(self, mocker):
        _mock_llm(mocker, [])
        comments = self._reviews(200)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        kept = [q.like_count for q in quotes]
        # Uniform length, so the survivors are exactly the top-voted prefix.
        assert kept == sorted(kept, reverse=True)
        assert max(kept) == 200
        assert min(kept) == 200 - len(kept) + 1

    def test_trim_preserves_original_order(self, mocker):
        """The budget chooses *which* quotes, never how they are presented."""
        _mock_llm(mocker, [])
        comments = self._reviews(200)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        assert quotes[0].text_redacted.startswith("Review 0:")

    def test_trim_is_deterministic_across_runs(self, mocker):
        """Ties break on original order, so quote_ids stay stable across
        re-runs of identical input."""
        _mock_llm(mocker, [])
        comments = [
            {"vote_count": "3", "content": f"Tied review {i}: " + "sync fails. " * 30}
            for i in range(200)
        ]
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        first = extract_per_source(comments, metadata)[1]
        second = extract_per_source(comments, metadata)[1]

        assert [q.quote_id for q in first] == [q.quote_id for q in second]
        assert 0 < len(first) < len(comments)

    def test_pool_under_budget_is_untouched(self, mocker):
        _mock_llm(mocker, [])
        comments = self._reviews(5, chars=100)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        assert len(quotes) == 5

    def test_quotes_are_dropped_never_truncated(self, mocker):
        """Grounding depends on quotes being verbatim, so a quote that does not
        fit is dropped whole rather than clipped."""
        _mock_llm(mocker, [])
        comments = self._reviews(200)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        originals = {c["content"].strip() for c in comments}
        assert all(q.text_redacted in originals for q in quotes)

    def test_budget_prices_the_line_the_prompt_carries(self, mocker):
        """The estimate must price the rendered line, not the raw text — the
        quote_id and likes prefix are real prompt cost."""
        mock_llm = _mock_llm(mocker, [])
        comments = self._reviews(200)
        metadata = SourceMetadata(source="appstore", source_id="app_x")

        _, quotes = extract_per_source(comments, metadata)

        user_msg = mock_llm.call_args.kwargs["messages"][1]["content"]
        for q in quotes:
            assert f'{q.quote_id} (likes={q.like_count}): "{q.text_redacted}"' in user_msg


class TestQuoteIdStability:
    def test_quote_ids_are_deterministic_per_input(self, fixture, mocker):
        _mock_llm(mocker, [])

        _, q1 = extract_per_source(fixture["comments"], fixture["metadata"])
        _, q2 = extract_per_source(fixture["comments"], fixture["metadata"])

        assert [q.quote_id for q in q1] == [q.quote_id for q in q2]

    def test_same_text_different_source_id_yields_different_ids(self, mocker):
        _mock_llm(mocker, [])
        comments = [{"Likes": 100, "Text": "Sync is broken on long flights."}]

        a = extract_per_source(
            comments, SourceMetadata(source="youtube", source_id="video_a")
        )[1]
        b = extract_per_source(
            comments, SourceMetadata(source="youtube", source_id="video_b")
        )[1]

        assert a[0].quote_id != b[0].quote_id

    def test_identical_comments_collapse_to_one_quote(self, mocker):
        """Stable IDs imply duplicate texts from one source dedupe naturally."""
        _mock_llm(mocker, [])
        comments = [
            {"Likes": 100, "Text": "Sync is broken on long flights."},
            {"Likes": 200, "Text": "Sync is broken on long flights."},
        ]
        metadata = SourceMetadata(source="youtube", source_id="vid")

        _, quotes = extract_per_source(comments, metadata)

        assert len(quotes) == 1


class TestGroundingContract:
    def test_pain_items_only_reference_returned_quote_ids(self, fixture, mocker):
        # Build the pool first to learn the IDs that the LLM will be allowed to cite.
        _mock_llm(mocker, [])
        _, pool = extract_per_source(fixture["comments"], fixture["metadata"])
        valid_ids = [q.quote_id for q in pool]
        assert len(valid_ids) >= 2

        # Now run with an LLM that emits ONE grounded pain item + ONE hallucinated.
        _mock_llm(mocker, [
            {"text": "offline edits lost on reconnect", "quote_ids": [valid_ids[0], valid_ids[1]]},
            {"text": "hallucinated complaint", "quote_ids": ["q_deadbeef", "q_cafebabe"]},
        ])

        pain_items, quotes = extract_per_source(fixture["comments"], fixture["metadata"])

        assert len(pain_items) == 1
        pool_ids = {q.quote_id for q in quotes}
        for item in pain_items:
            assert set(item.quote_ids).issubset(pool_ids)

    def test_partial_hallucinated_ids_filtered_but_item_kept(self, fixture, mocker):
        _mock_llm(mocker, [])
        _, pool = extract_per_source(fixture["comments"], fixture["metadata"])
        good = pool[0].quote_id

        _mock_llm(mocker, [
            {"text": "partial cite", "quote_ids": [good, "q_notreal"]},
        ])

        pain_items, _ = extract_per_source(fixture["comments"], fixture["metadata"])

        assert len(pain_items) == 1
        assert pain_items[0].quote_ids == [good]

    def test_pain_item_with_no_real_citations_dropped(self, fixture, mocker):
        _mock_llm(mocker, [
            {"text": "fully hallucinated", "quote_ids": ["q_zzz", "q_yyy"]},
        ])

        pain_items, _ = extract_per_source(fixture["comments"], fixture["metadata"])

        assert pain_items == []


class TestRoutingAndPromptShape:
    def test_llm_call_uses_per_source_extract_router_config(self, fixture, mocker):
        mock_call = _mock_llm(mocker, [])

        extract_per_source(fixture["comments"], fixture["metadata"])

        kwargs = mock_call.call_args.kwargs
        assert kwargs["model"] == "gpt-4o"
        assert kwargs["temperature"] == pytest.approx(0.3)
        assert kwargs["max_tokens"] == 4000
        assert kwargs["response_format"] == {"type": "json_object"}

    def test_user_message_contains_every_quote_id_and_source_metadata(self, fixture, mocker):
        mock_call = _mock_llm(mocker, [])

        _, quotes = extract_per_source(fixture["comments"], fixture["metadata"])

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        assert fixture["metadata"].source_id in user_msg
        assert fixture["metadata"].title in user_msg
        for q in quotes:
            assert q.quote_id in user_msg


class TestIdeaBlindingObservable:
    """Spec §11 criterion 4: the constructed prompt is logged so a reviewer
    can grep-verify it does not contain the idea string. Combined with the
    structural signature check above, this gives belt-and-braces evidence
    that idea-blinding holds.
    """

    def test_prompt_logged_and_does_not_contain_idea(self, fixture, mocker, caplog):
        idea = "note-taking app with better offline sync"
        _mock_llm(mocker, [])

        with caplog.at_level(logging.INFO, logger=svc.logger.name):
            extract_per_source(fixture["comments"], fixture["metadata"])

        prompt_logs = [r.getMessage() for r in caplog.records if "prompt" in r.getMessage()]
        assert prompt_logs, "expected the constructed prompt to be logged"
        full = "\n".join(prompt_logs)
        assert idea not in full


class TestDegenerateLLMOutput:
    def test_invalid_json_returns_empty_pain_items_with_full_pool(self, fixture, mocker):
        mocker.patch(LLM_TARGET, return_value="not valid json {{{")

        pain_items, quotes = extract_per_source(fixture["comments"], fixture["metadata"])

        assert pain_items == []
        assert len(quotes) >= 2  # pool survives regardless of LLM failure

    def test_missing_pain_items_key_returns_empty(self, fixture, mocker):
        mocker.patch(LLM_TARGET, return_value=json.dumps({"problems": []}))

        pain_items, _ = extract_per_source(fixture["comments"], fixture["metadata"])

        assert pain_items == []

    def test_bare_list_response_treated_as_pain_items(self, fixture, mocker):
        _mock_llm(mocker, [])
        _, pool = extract_per_source(fixture["comments"], fixture["metadata"])
        good_ids = [pool[0].quote_id, pool[1].quote_id]

        mocker.patch(
            LLM_TARGET,
            return_value=json.dumps([
                {"text": "wrapped list", "quote_ids": good_ids},
            ]),
        )

        pain_items, _ = extract_per_source(fixture["comments"], fixture["metadata"])

        assert len(pain_items) == 1
        assert pain_items[0].text == "wrapped list"

    def test_markdown_fenced_json_response_still_parses(self, fixture, mocker):
        """Regression: models sometimes wrap JSON in a ```json ... ``` fence
        even under response_format=json_object. Before the fence-stripping
        fallback, this silently degraded to pain_items=[] with no warning —
        seen in production logs (2026-07-11) across an entire run."""
        _mock_llm(mocker, [])
        _, pool = extract_per_source(fixture["comments"], fixture["metadata"])
        good_ids = [pool[0].quote_id, pool[1].quote_id]

        fenced = "```json\n" + json.dumps({
            "pain_items": [{"text": "fenced response", "quote_ids": good_ids}],
        }) + "\n```"
        mocker.patch(LLM_TARGET, return_value=fenced)

        pain_items, _ = extract_per_source(fixture["comments"], fixture["metadata"])

        assert len(pain_items) == 1
        assert pain_items[0].text == "fenced response"
