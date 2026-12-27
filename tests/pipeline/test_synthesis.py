"""Synthesis stage tests — grounding contract + coverage maths.

The LLM call is mocked at app.pipeline.create_chat_completion; we drive
candidate sets directly to exercise the validator and coverage paths.
"""
from __future__ import annotations

import json

import pytest

from app.pipeline import synthesize
from app.schemas.runs import PainItem, Quote
from tests.conftest import load_fixture

MOCK_TARGET = "app.pipeline.create_chat_completion"


@pytest.fixture
def pool():
    raw = load_fixture("synthesis_quote_pool.json")
    quotes = [Quote(**q) for q in raw["quotes"]]
    pain_items = [PainItem(**p) for p in raw["pain_items"]]
    return {
        "idea": raw["idea"],
        "quotes": quotes,
        "pain_items": pain_items,
    }


def _mock_llm(mocker, gaps_payload):
    mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": gaps_payload}))


class TestHappyPath:
    def test_three_grounded_gaps_all_survive(self, pool, mocker):
        _mock_llm(mocker, [
            {
                "gap": "Offline edits lost or overwritten on reconnect",
                "evidence_quote_ids": ["q01", "q05", "q09", "q13", "q17", "q20"],
            },
            {
                "gap": "Mobile editor lags on long notes",
                "evidence_quote_ids": ["q02", "q07", "q12", "q18"],
            },
            {
                "gap": "Pricing perceived as excessive",
                "evidence_quote_ids": ["q03", "q14"],
            },
        ])

        gaps, coverage = synthesize(**pool)

        assert len(gaps) == 3
        assert gaps[0].gap_id == "gap_001"
        assert gaps[1].gap_id == "gap_002"
        assert gaps[2].gap_id == "gap_003"
        assert all(len(g.evidence_quote_ids) >= 2 for g in gaps)
        assert coverage.quotes_retrieved == 21
        # 6 + 4 + 2 = 12 distinct cited IDs
        assert coverage.quotes_cited == 12
        assert coverage.citation_ratio == pytest.approx(12 / 21)

    def test_spread_and_competitors_present_computed_from_quote_sources(self, pool, mocker):
        _mock_llm(mocker, [
            {
                "gap": "Offline edits lost on reconnect",
                "evidence_quote_ids": ["q01", "q09", "q13", "q17"],
            },
        ])

        gaps, _ = synthesize(**pool)

        gap = gaps[0]
        assert len(gap.evidence_quote_ids) == 4
        assert gap.spread == 4
        assert set(gap.competitors_present) == {
            "youtube:notion_review",
            "youtube:obsidian_review",
            "appstore:bear_app",
            "appstore:evernote",
        }

    def test_single_competitor_gap_has_spread_one(self, pool, mocker):
        _mock_llm(mocker, [
            {
                "gap": "Bear iCloud sync drops edits",
                "evidence_quote_ids": ["q11", "q13"],
            },
        ])

        gaps, _ = synthesize(**pool)

        assert gaps[0].spread == 1
        assert gaps[0].competitors_present == ["appstore:bear_app"]


class TestGroundingValidator:
    def test_gap_with_one_citation_rejected(self, pool, mocker):
        _mock_llm(mocker, [
            {"gap": "Solo gripe", "evidence_quote_ids": ["q01"]},
            {
                "gap": "Real recurring gap",
                "evidence_quote_ids": ["q01", "q05", "q17"],
            },
        ])

        gaps, coverage = synthesize(**pool)

        assert len(gaps) == 1
        assert gaps[0].gap == "Real recurring gap"
        assert gaps[0].gap_id == "gap_001"
        assert coverage.quotes_cited == 3

    def test_gap_with_hallucinated_quote_id_rejected(self, pool, mocker):
        _mock_llm(mocker, [
            {
                "gap": "Hallucinated cite",
                "evidence_quote_ids": ["q01", "q999"],
            },
            {
                "gap": "Grounded cite",
                "evidence_quote_ids": ["q02", "q07"],
            },
        ])

        gaps, coverage = synthesize(**pool)

        assert len(gaps) == 1
        assert gaps[0].gap == "Grounded cite"
        assert coverage.quotes_cited == 2

    def test_duplicate_quote_ids_collapsed_then_count_checked(self, pool, mocker):
        """A gap citing the same ID twice has only one real citation — reject."""
        _mock_llm(mocker, [
            {
                "gap": "Looks-like-two-but-is-one",
                "evidence_quote_ids": ["q01", "q01"],
            },
        ])

        gaps, coverage = synthesize(**pool)

        assert gaps == []
        assert coverage.quotes_cited == 0
        assert coverage.citation_ratio == 0.0

    def test_schema_invalid_candidate_drops_only_that_gap(self, pool, mocker):
        # Empty `gap` text trips GapItem's min_length=1 — the ValidationError
        # must be contained to that candidate, not abort the whole batch.
        _mock_llm(mocker, [
            {"gap": "", "evidence_quote_ids": ["q01", "q05"]},
            {"gap": "Good gap", "evidence_quote_ids": ["q11", "q13"]},
        ])

        gaps, _ = synthesize(**pool)

        assert len(gaps) == 1
        assert gaps[0].gap == "Good gap"


class TestRoutingAndPromptShape:
    def test_synthesis_call_uses_router_resolved_config(self, pool, mocker):
        mock_call = mocker.patch(
            MOCK_TARGET,
            return_value=json.dumps({"gaps": [
                {"gap": "g", "evidence_quote_ids": ["q01", "q05"]}
            ]}),
        )

        synthesize(**pool)

        kwargs = mock_call.call_args.kwargs
        assert kwargs["model"] == "gpt-4o"
        assert kwargs["temperature"] == pytest.approx(0.3)
        assert kwargs["max_tokens"] == 6000
        assert kwargs["response_format"] == {"type": "json_object"}

    def test_user_message_includes_idea_and_every_cited_quote_id(self, pool, mocker):
        """Synthesis runs on `idea` alone — the removed
        `target_gap` no longer reaches the prompt."""
        mock_call = mocker.patch(
            MOCK_TARGET,
            return_value=json.dumps({"gaps": []}),
        )

        synthesize(**pool)

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        assert "idea:" in user_msg
        assert pool["idea"] in user_msg
        assert "target_gap" not in user_msg
        for p in pool["pain_items"]:
            for qid in p.quote_ids:
                assert qid in user_msg


class TestPromptPoolIsPainCitedQuotes:
    """Only quotes a pain item cites reach the synthesis prompt.

    Sending the whole cross-source pool made the prompt grow with every source
    until one request outgrew the org's 30k TPM limit on its own
    (`Request too large`, 2026-09-10). The per-source stage has already chosen
    the evidence behind each pain item, so the uncited remainder is noise.
    """

    # Fixture quotes no pain item cites.
    UNCITED = ["q04", "q08", "q15", "q16", "q21"]

    def test_uncited_quotes_are_not_sent(self, pool, mocker):
        mock_call = mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": []}))

        synthesize(**pool)

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        for qid in self.UNCITED:
            assert qid not in user_msg
        assert "Quote pool (16 quotes)" in user_msg

    def test_gap_citing_an_unsent_quote_is_rejected(self, pool, mocker):
        """q04 is a real quote, but the model never saw it — citing it is a
        hallucination that happens to collide, so the gap must be dropped."""
        _mock_llm(mocker, [
            {"gap": "Cites an unsent quote", "evidence_quote_ids": ["q01", "q04"]},
            {"gap": "Cites sent quotes", "evidence_quote_ids": ["q01", "q05"]},
        ])

        gaps, _ = synthesize(**pool)

        assert [g.gap for g in gaps] == ["Cites sent quotes"]

    def test_coverage_still_counts_the_full_retrieved_pool(self, pool, mocker):
        _mock_llm(mocker, [
            {"gap": "g", "evidence_quote_ids": ["q01", "q05"]},
        ])

        _, coverage = synthesize(**pool)

        assert coverage.quotes_retrieved == 21
        assert coverage.citation_ratio == pytest.approx(2 / 21)

    def test_no_pain_items_skips_the_llm_call(self, pool, mocker):
        mock_call = mocker.patch(MOCK_TARGET)

        gaps, coverage = synthesize(pool["idea"], pool["quotes"], [])

        mock_call.assert_not_called()
        assert gaps == []
        assert coverage.quotes_retrieved == 21
        assert coverage.quotes_cited == 0


class TestPromptTokenBudget:
    """The synthesis prompt is held to SYNTHESIS_PROMPT_TOKEN_BUDGET.

    A 15-source run requested 32,431 tokens in one call and was rejected as
    `Request too large` (2026-09-11) — waiting can't fix an individually
    oversize request, so the prompt itself is capped.
    """

    BUDGET_TARGET = "app.pipeline.SYNTHESIS_PROMPT_TOKEN_BUDGET"

    def _long_pool(self):
        """Two sources, three pain items each, every item citing one ~200-token
        quote. Source `a` is listed entirely first, so an in-order fill would
        spend the budget on `a` alone."""
        quotes, pain = [], []
        for source_id in ("a", "b"):
            for n in range(3):
                qid = f"q_{source_id}{n}"
                quotes.append(Quote(quote_id=qid, source="youtube", source_id=source_id,
                                    text_redacted="x" * 700, like_count=1))
                pain.append(PainItem(source="youtube", source_id=source_id,
                                     text=f"pain {source_id}{n}", quote_ids=[qid]))
        return quotes, pain

    def test_over_budget_prompt_is_trimmed_under_the_cap(self, mocker):
        from app.clients.openai import estimate_tokens
        from app.prompts import SYNTHESIS_SYSTEM

        mocker.patch(self.BUDGET_TARGET, 1000)
        mock_call = mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": []}))
        quotes, pain = self._long_pool()

        synthesize("idea", quotes, pain)

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        assert estimate_tokens(SYNTHESIS_SYSTEM) + estimate_tokens(user_msg) <= 1000
        sent_qids = [q.quote_id for q in quotes if q.quote_id in user_msg]
        assert 0 < len(sent_qids) < len(quotes)

    def test_trim_keeps_every_source_represented(self, mocker):
        mocker.patch(self.BUDGET_TARGET, 1000)
        mock_call = mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": []}))
        quotes, pain = self._long_pool()

        synthesize("idea", quotes, pain)

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        assert "[youtube/a]" in user_msg
        assert "[youtube/b]" in user_msg

    def test_dropped_pain_item_takes_its_quotes_with_it(self, mocker):
        """A pain item is sent whole or not at all — no pain item reaches the
        prompt without its evidence, and no quote arrives orphaned."""
        mocker.patch(self.BUDGET_TARGET, 1000)
        mock_call = mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": []}))
        quotes, pain = self._long_pool()

        synthesize("idea", quotes, pain)

        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        for p in pain:
            pain_sent = f"] {p.text} (cites:" in user_msg
            quote_sent = f'{p.quote_ids[0]} [' in user_msg
            assert pain_sent == quote_sent

    def test_gap_citing_a_trimmed_quote_is_rejected(self, mocker):
        mocker.patch(self.BUDGET_TARGET, 1000)
        mock_call = mocker.patch(MOCK_TARGET)
        quotes, pain = self._long_pool()
        # First call only captures what was sent; the second returns gaps.
        mock_call.return_value = json.dumps({"gaps": []})
        synthesize("idea", quotes, pain)
        user_msg = mock_call.call_args.kwargs["messages"][1]["content"]
        sent = [q.quote_id for q in quotes if f"{q.quote_id} [" in user_msg]
        trimmed = [q.quote_id for q in quotes if q.quote_id not in sent]

        mock_call.return_value = json.dumps({"gaps": [
            {"gap": "cites a trimmed quote", "evidence_quote_ids": [sent[0], trimmed[0]]},
            {"gap": "cites sent quotes", "evidence_quote_ids": sent[:2]},
        ]})
        gaps, _ = synthesize("idea", quotes, pain)

        assert [g.gap for g in gaps] == ["cites sent quotes"]


class TestDegenerateLLMOutput:
    def test_invalid_json_returns_empty_gaps_with_zero_coverage(self, pool, mocker):
        mocker.patch(MOCK_TARGET, return_value="not valid json {{{")

        gaps, coverage = synthesize(**pool)

        assert gaps == []
        assert coverage.quotes_retrieved == 21
        assert coverage.quotes_cited == 0
        assert coverage.citation_ratio == 0.0

    def test_missing_gaps_key_returns_empty(self, pool, mocker):
        mocker.patch(MOCK_TARGET, return_value=json.dumps({"problems": []}))

        gaps, coverage = synthesize(**pool)

        assert gaps == []
        assert coverage.quotes_cited == 0

    def test_bare_list_response_treated_as_gaps(self, pool, mocker):
        mocker.patch(
            MOCK_TARGET,
            return_value=json.dumps([
                {"gap": "wrapped", "evidence_quote_ids": ["q01", "q05"]},
            ]),
        )

        gaps, _ = synthesize(**pool)

        assert len(gaps) == 1
        assert gaps[0].gap == "wrapped"

    def test_markdown_fenced_json_response_still_parses(self, pool, mocker):
        """Regression: models sometimes wrap JSON in a ```json ... ``` fence
        even under response_format=json_object. Before the fence-stripping
        fallback, this silently degraded to gaps=[] with no warning — seen in
        production logs (2026-07-11) across an entire run."""
        fenced = "```json\n" + json.dumps({"gaps": [
            {"gap": "fenced gap", "evidence_quote_ids": ["q01", "q05"]},
        ]}) + "\n```"
        mocker.patch(MOCK_TARGET, return_value=fenced)

        gaps, _ = synthesize(**pool)

        assert len(gaps) == 1
        assert gaps[0].gap == "fenced gap"

    def test_empty_pool_yields_zero_ratio_no_divide_by_zero(self, mocker):
        mocker.patch(MOCK_TARGET, return_value=json.dumps({"gaps": []}))

        gaps, coverage = synthesize(idea="x", quotes=[], pain_items=[])

        assert gaps == []
        assert coverage.quotes_retrieved == 0
        assert coverage.citation_ratio == 0.0
