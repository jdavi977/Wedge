import time

import requests


def itunes_search(query: str, limit: int = 10, timeout: int = 10) -> list[dict]:
    """Search the App Store for apps matching a query."""
    response = requests.get(
        "https://itunes.apple.com/search",
        params={
            "term": query,
            "entity": "software",
            "limit": limit,
            "country": "us",
        },
        timeout=timeout,
    )
    results = response.json().get("results", [])
    apps = [
        {
            "bundle_id": item.get("bundleId"),
            "name": item.get("trackName"),
            "genre": item.get("primaryGenreName"),
            # Truncated to keep the ranking prompt small.
            "description": (item.get("description") or "")[:300],
            "rating_count": item.get("userRatingCount"),
            "url": item.get("trackViewUrl"),
        }
        for item in results
    ]
    # iTunes Search is limited to roughly 20 requests per minute.
    time.sleep(0.5)
    return apps


def _fetch_reviews_page(app_id: str, sort_by: str, page: int, timeout: int = 10) -> dict:
    url = (
        f"https://itunes.apple.com/rss/customerreviews/id={app_id}/"
        f"sortBy={sort_by}/page={page}/json"
    )
    response = requests.get(url, timeout=timeout)
    if response.status_code != 200:
        print(f"Stopped at page: {page}, status: {response.status_code}")
        return response.json()
    return response.json()


def list_reviews(
    app_id: str, sort_by: str, page: int, timeout: int = 10
) -> list[dict]:
    """Return the reviews on one page of the iTunes RSS feed."""
    data = _fetch_reviews_page(app_id, sort_by, page, timeout=timeout)
    feed = data.get("feed") or {}
    if not feed:
        return []

    entry = feed.get("entry", [])
    if isinstance(entry, dict):
        entry = [entry]
    # Past the last page, iTunes returns a single metadata row.
    if len(entry) <= 1:
        return []

    rows: list[dict] = []
    for item in entry:
        rows.append(
            {
                "rating": (item.get("im:rating") or {}).get("label"),
                "title": (item.get("title") or {}).get("label"),
                "content": (item.get("content") or {}).get("label"),
                "vote_count": (item.get("im:voteCount") or {}).get("label"),
            }
        )
    return rows
