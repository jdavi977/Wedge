import time

import requests


def itunes_search(query: str, limit: int = 10, timeout: int = 10) -> list[dict]:
    """iTunes Search API — return normalized App Store app candidates for a query.

    Each row: ``{bundle_id, name, genre, description, rating_count, url}``.
    Description is truncated to 300 chars so downstream LLM ranker prompts stay bounded.
    Sleeps 0.5s after the request — iTunes Search is rate-limited (~20 req/min, undocumented).
    """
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
            "description": (item.get("description") or "")[:300],
            "rating_count": item.get("userRatingCount"),
            "url": item.get("trackViewUrl"),
        }
        for item in results
    ]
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
    """Return App Store review rows from one iTunes RSS page.

    Each row is ``{"rating", "title", "content", "vote_count"}`` (string values).
    Returns ``[]`` when the feed is empty, missing, or has at most one entry
    (iTunes RSS uses the last page as a single metadata row).
    """
    data = _fetch_reviews_page(app_id, sort_by, page, timeout=timeout)
    feed = data.get("feed") or {}
    if not feed:
        return []

    entry = feed.get("entry", [])
    if isinstance(entry, dict):
        entry = [entry]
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
