"""
GitHub API HTTP client with rate limiting and retry logic.

Stateless module — no dlt dependency. All functions are independently testable.
"""
import logging
import os
import time
from typing import Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

BASE_URL = "https://api.github.com"


def _get_headers(etag: Optional[str] = None) -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    if not token or token == "your_github_token":
        raise ValueError("GITHUB_TOKEN is not set in your .env file")
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if etag:
        headers["If-None-Match"] = etag
    return headers


def _handle_rate_limit(response: requests.Response) -> None:
    """Sleep until the rate limit window resets when remaining == 0."""
    remaining = int(response.headers.get("x-ratelimit-remaining", 1))
    if remaining == 0:
        reset_ts = int(response.headers.get("x-ratelimit-reset", 0))
        wait = max(reset_ts - int(time.time()), 0) + 5
        logger.warning("Rate limit exhausted — sleeping %ds until reset", wait)
        time.sleep(wait)


def resilient_get(
    url: str,
    headers: dict,
    params: Optional[dict] = None,
    max_retries: int = 3,
    timeout: int = 10,
) -> Optional[requests.Response]:
    """GET with exponential backoff on transient failures (429, 403, 503, timeouts)."""
    delay = 1
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)

            if resp.status_code in (200, 304):
                return resp

            if resp.status_code in (429, 403, 503):
                retry_after = int(resp.headers.get("Retry-After", delay))
                reset = resp.headers.get("x-ratelimit-reset")
                if reset:
                    retry_after = max(int(reset) - int(time.time()), 0) + 5
                logger.warning(
                    "HTTP %d on attempt %d — retrying in %ds",
                    resp.status_code, attempt + 1, retry_after,
                )
                time.sleep(retry_after)
                delay *= 2
                continue

            logger.error("HTTP %d for %s — giving up", resp.status_code, url)
            return None

        except requests.exceptions.Timeout:
            logger.warning("Timeout on attempt %d for %s", attempt + 1, url)
        except requests.exceptions.ConnectionError:
            logger.warning("Connection error on attempt %d for %s", attempt + 1, url)

        time.sleep(delay)
        delay *= 2

    logger.error("All %d retries exhausted for %s", max_retries, url)
    return None


def fetch_repo_events(
    owner: str,
    repo: str,
    etag: Optional[str] = None,
) -> tuple[list[dict], Optional[str]]:
    """
    Fetch all available events for a repository (up to 300 — the API ceiling).

    Passes If-None-Match header when an etag is supplied. A 304 response means
    no new events have been published since the last poll — costs zero rate-limit
    points and returns an empty list.

    Returns:
        (events, new_etag)
    """
    headers = _get_headers(etag=etag)
    all_events: list[dict] = []
    current_etag: Optional[str] = etag

    for page in range(1, 11):  # GitHub caps at 10 pages × 100 = 300 usable events
        url = f"{BASE_URL}/repos/{owner}/{repo}/events"
        resp = resilient_get(url, headers=headers, params={"per_page": 100, "page": page})

        if resp is None:
            logger.error("No response for %s/%s page %d — stopping pagination", owner, repo, page)
            break

        # Update etag from first page (subsequent pages share the same etag)
        if page == 1:
            current_etag = resp.headers.get("ETag", current_etag)

        if resp.status_code == 304:
            logger.info("%s/%s: 304 Not Modified (ETag match) — no new events", owner, repo)
            return [], current_etag

        events = resp.json()
        if not events:
            break

        all_events.extend(events)
        _handle_rate_limit(resp)

        if 'rel="next"' not in resp.headers.get("Link", ""):
            break

        time.sleep(0.5)  # stay well within secondary rate limits (900 pts/min)

    logger.info("%s/%s: fetched %d events", owner, repo, len(all_events))
    return all_events, current_etag
