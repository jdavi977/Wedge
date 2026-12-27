"""Tests for the two pre-flight LLM calls."""
from __future__ import annotations

import json
from unittest.mock import MagicMock

from app import pipeline


def _stub_openai(mocker, content: dict):
    client = MagicMock()
    response = MagicMock()
    response.choices = [MagicMock(message=MagicMock(content=json.dumps(content)))]
    client.chat.completions.create.return_value = response
    mocker.patch("app.clients.openai.get_openai_client", return_value=client)
    return client


def test_generate_queries_routes_through_resolver(mocker):
    client = _stub_openai(mocker, {
        "appstore": ["notes app", "markdown notes"],
        "youtube":  ["best notes app review", "obsidian vs notion"],
    })

    result = pipeline.generate_queries("note-taking app with better offline sync")

    # generate_queries returns a validated GenerateQueriesResult, not a
    # raw dict — attribute access, and a malformed payload would have raised here.
    assert isinstance(result, pipeline.GenerateQueriesResult)
    assert result.appstore == ["notes app", "markdown notes"]

    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == "gpt-4o"
    assert kwargs["response_format"] == {"type": "json_object"}
    system_msg = kwargs["messages"][0]["content"]
    assert "appstore" in system_msg.lower()
    # The LLM signal-strength grade was removed: it was an unfalsifiable guess
    # made before any source was fetched, and the approve-time gate has keyed off
    # the observed candidate count. Nothing may ask for it again.
    assert "signal" not in system_msg.lower()
    # The category guess was removed for the same reason: an unconstrained,
    # free-form label the LLM invented from the idea string, displayed to the
    # user but never checked and never read by any downstream stage.
    assert "category" not in system_msg.lower()


def test_generate_queries_raises_on_malformed_payload(mocker):
    """A malformed payload raises ValidationError out of generate_queries
    — upstream maps it to a clean internal_error."""
    import pytest
    from pydantic import ValidationError

    _stub_openai(mocker, {
        "appstore": "notes app",  # a bare string, not a list of queries
        "youtube": ["best notes app review"],
    })

    with pytest.raises(ValidationError):
        pipeline.generate_queries("note-taking app")


def test_rank_candidates_resolves_urls_server_side(mocker):
    """URLs come from raw candidate dicts, not LLM echo —
    a hallucinated identifier surfaces as an empty URL, not a fake link."""
    _stub_openai(mocker, {
        "apps": [
            {"bundle_id": "real.app", "name": "Real"},
            {"bundle_id": "hallucinated.app", "name": "Fake"},
        ],
        "videos": [
            {"video_id": "abc123", "title": "Review"},
            {"video_id": "deadbeef", "title": "Trailer"},
        ],
    })

    apps = [{
        "bundle_id": "real.app", "name": "Real", "genre": "Productivity",
        "description": "d", "rating_count": 100, "url": "https://apps.apple.com/real",
    }]
    videos = [{
        "video_id": "abc123", "title": "Review", "channel": "Ch",
        "description": "d", "url": "https://www.youtube.com/watch?v=abc123",
    }]

    ranked = pipeline.rank_candidates("idea", apps, videos)

    assert ranked["apps"][0]["url"] == "https://apps.apple.com/real"
    assert ranked["apps"][1]["url"] == ""  # hallucinated id → no URL
    assert ranked["videos"][0]["url"] == "https://www.youtube.com/watch?v=abc123"
    assert ranked["videos"][1]["url"] == ""


def test_rank_candidates_uses_preflight_rank_stage(mocker):
    client = _stub_openai(mocker, {"apps": [], "videos": []})

    pipeline.rank_candidates("idea", [], [])

    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["model"] == "gpt-4o"
    # Tightened ranker prompt should still flag gameplay exclusions.
    system_msg = kwargs["messages"][0]["content"]
    assert "let's-plays" in system_msg.lower() or "lets-plays" in system_msg.lower()
    assert "trailer" in system_msg.lower()


def test_rank_candidates_caps_counts_to_constants(mocker):
    """The prompt asks for PREFLIGHT_TOP_APPS / PREFLIGHT_TOP_VIDEOS, and an
    over-long LLM answer is sliced to those counts rather than widening the run."""
    from app.config.constants import PREFLIGHT_TOP_APPS, PREFLIGHT_TOP_VIDEOS

    client = _stub_openai(mocker, {
        "apps": [
            {"bundle_id": f"app.{i}", "name": f"A{i}"}
            for i in range(PREFLIGHT_TOP_APPS + 3)
        ],
        "videos": [
            {"video_id": f"vid{i}", "title": f"V{i}"}
            for i in range(PREFLIGHT_TOP_VIDEOS + 3)
        ],
    })

    ranked = pipeline.rank_candidates("idea", [], [])

    assert len(ranked["apps"]) == PREFLIGHT_TOP_APPS
    assert len(ranked["videos"]) == PREFLIGHT_TOP_VIDEOS
    system_msg = client.chat.completions.create.call_args.kwargs["messages"][0]["content"]
    assert f"top {PREFLIGHT_TOP_APPS} apps" in system_msg
    assert f"top {PREFLIGHT_TOP_VIDEOS} videos" in system_msg


class TestGenerateQueriesResult:
    """Validation of the `generate_queries` payload shape.

    Here we only assert it accepts a well-formed payload and rejects malformed
    ones, so the later `ValidationError → internal_error` mapping has a contract.
    """

    def _payload(self, **overrides):
        base = {
            "appstore": ["notes app", "markdown notes"],
            "youtube": ["best notes app review"],
        }
        return {**base, **overrides}

    def test_accepts_well_formed_payload(self):
        result = pipeline.GenerateQueriesResult.model_validate(self._payload())
        assert result.appstore == ["notes app", "markdown notes"]
        assert result.youtube == ["best notes app review"]

    def test_query_lists_default_to_empty(self):
        result = pipeline.GenerateQueriesResult.model_validate({})
        assert result.appstore == []
        assert result.youtube == []

    def test_rejects_non_list_queries(self):
        import pytest
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            pipeline.GenerateQueriesResult.model_validate(
                self._payload(appstore="notes app")
            )

    def test_carries_no_category(self):
        """The category guess was dropped: the LLM invented a free-form label
        from the idea string, the UI showed it as fact, and nothing downstream
        ever read it (the pipeline keys off source, never category)."""
        result = pipeline.GenerateQueriesResult.model_validate(self._payload())
        assert "category" not in result.model_dump()
