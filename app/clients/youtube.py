import logging

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.config.secrets import keyChecker

logger = logging.getLogger(__name__)

# These mean the video has no comments to read. Any other error is a real failure
# and is raised so the pipeline can retry it.
_BENIGN_COMMENT_ERROR_REASONS = {"commentsDisabled", "videoNotFound"}


def _service():
    """Key is read on use, so a read-only deploy needs no YouTube key."""
    return build("youtube", "v3", developerKey=keyChecker("YOUTUBE_API"))


def _http_error_reason(e: HttpError) -> str:
    """Return YouTube's error code (e.g. `commentsDisabled`), or its message if there is none."""
    details = e.error_details
    if isinstance(details, list) and details:
        first = details[0]
        if isinstance(first, dict):
            return first.get("reason", "") or e.reason
    return e.reason


def list_comment_threads(video_id, order, max_results):
    service = _service()
    try:
        request = service.commentThreads().list(
            part="snippet",
            videoId=video_id,
            maxResults=max_results,
            order=order,
            textFormat="plainText",
        )
        try:
            response = request.execute()
        except HttpError as e:
            reason = _http_error_reason(e)
            if e.status_code in (403, 404) and reason in _BENIGN_COMMENT_ERROR_REASONS:
                logger.info(
                    "list_comment_threads: no comments video_id=%s reason=%s",
                    video_id, reason,
                )
                return []
            logger.warning(
                "list_comment_threads: HttpError status=%s reason=%s video_id=%s",
                e.status_code, reason, video_id,
            )
            raise
        rows = []
        for item in response.get("items", []):
            snippet = item["snippet"]["topLevelComment"]["snippet"]
            rows.append({
                "Likes": snippet["likeCount"],
                "Text": snippet["textDisplay"],
            })
        return rows
    finally:
        service.close()


def search_videos(query: str, max_results: int = 10) -> list[dict]:
    """Search YouTube for videos matching a query. Costs about 100 quota units."""
    service = _service()
    try:
        response = service.search().list(
            part="snippet",
            q=query,
            type="video",
            maxResults=max_results,
        ).execute()
    finally:
        service.close()

    videos = []
    for item in response.get("items", []):
        snippet = item["snippet"]
        video_id = item["id"]["videoId"]
        videos.append({
            "video_id": video_id,
            "title": snippet.get("title"),
            "channel": snippet.get("channelTitle"),
            "description": (snippet.get("description") or "")[:200],
            "url": f"https://www.youtube.com/watch?v={video_id}",
        })
    return videos
