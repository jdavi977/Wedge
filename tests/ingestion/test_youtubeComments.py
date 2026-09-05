"""Tests for app/ingestion/youtubeComments.py.

The clients/youtube.py wrappers are mocked — ingestion no longer touches
googleapiclient directly.
"""
from __future__ import annotations

from app.ingestion.youtubeComments import getYoutubeComments


class TestGetYoutubeComments:
    def test_returns_normalized_comment_records(self, mocker):
        rows = [
            {"Likes": 12, "Text": "great vid"},
            {"Likes": 0, "Text": "meh"},
        ]
        mocker.patch(
            "app.ingestion.youtubeComments.list_comment_threads",
            return_value=rows,
        )

        result = getYoutubeComments("vid123", "relevance", title="My Video")

        assert result == [
            {"Id": "vid123", "Title": "My Video", "Likes": 12, "Text": "great vid"},
            {"Id": "vid123", "Title": "My Video", "Likes": 0, "Text": "meh"},
        ]

    def test_passes_video_id_and_order_to_client(self, mocker):
        spy = mocker.patch(
            "app.ingestion.youtubeComments.list_comment_threads",
            return_value=[],
        )

        getYoutubeComments("xyz789", "time")

        spy.assert_called_once()
        args, kwargs = spy.call_args
        called_with = (*args, *kwargs.values())
        assert "xyz789" in called_with
        assert "time" in called_with
