"""Tests for `_fetch_comments`. The YouTube and App Store clients are mocked."""
from __future__ import annotations

from app import pipeline
from app.config.constants import APP_REVIEW_PAGES
from app.schemas.runs import Competitor

APP = Competitor(source="appstore", url="https://apps.apple.com/app/id999", name="App", identifier="a.b")
VIDEO = Competitor(source="youtube", url="https://youtu.be/vid123", name="Vid", identifier="vid123")


def test_youtube_fetches_the_most_relevant_comments(mocker):
    rows = [{"Likes": 12, "Text": "great vid"}]
    client = mocker.patch.object(pipeline, "list_comment_threads", return_value=rows)

    assert pipeline._fetch_comments(VIDEO) == rows
    assert client.call_args.args[:2] == ("vid123", "relevance")


def test_appstore_combines_every_page_in_order(mocker):
    client = mocker.patch.object(
        pipeline, "list_reviews", side_effect=lambda app_id, sort, page: [{"content": page}]
    )

    result = pipeline._fetch_comments(APP)

    pages = range(1, APP_REVIEW_PAGES + 1)
    assert result == [{"content": page} for page in pages]
    assert [c.args for c in client.call_args_list] == [("999", "mostHelpful", p) for p in pages]


def test_appstore_stops_at_the_first_empty_page(mocker):
    client = mocker.patch.object(pipeline, "list_reviews", return_value=[])

    assert pipeline._fetch_comments(APP) == []
    assert client.call_count == 1
