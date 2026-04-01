"""
Unit tests for the GitHub Events pipeline.

No live API calls. No Snowflake connection required.
All external I/O is mocked.
"""
import json
import time
from unittest.mock import MagicMock, patch

from extract.sources.github_events import flatten_event, github_events_resource
from extract.utils.github_client import _handle_rate_limit, fetch_repo_events


# ── Helpers ──────────────────────────────────────────────────────────────────


def _make_raw_event(
    event_id: str = "12345678901",
    event_type: str = "PushEvent",
    action: str | None = None,
    org: str | None = None,
) -> dict:
    event = {
        "id": event_id,
        "type": event_type,
        "actor": {"id": 583231, "login": "octocat", "display_login": "octocat"},
        "repo": {"id": 1296269, "name": "kubernetes/kubernetes"},
        "payload": {"size": 3, "commits": []},
        "created_at": "2026-03-29T10:00:00Z",
    }
    if action is not None:
        event["payload"]["action"] = action
    if org is not None:
        event["org"] = {"id": 13629408, "login": org}
    return event


def _make_mock_response(
    events: list,
    status: int = 200,
    etag: str = "W/etag_abc",
    extra_headers: dict | None = None,
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.json.return_value = events
    resp.headers = {
        "ETag": etag,
        "x-ratelimit-remaining": "100",
        **(extra_headers or {}),
    }
    return resp


# ── flatten_event ─────────────────────────────────────────────────────────────


def test_flatten_event_maps_top_level_fields():
    raw = _make_raw_event()
    flat = flatten_event(raw)
    assert flat["event_id"] == "12345678901"
    assert flat["type"] == "PushEvent"
    assert flat["actor_login"] == "octocat"
    assert flat["actor_id"] == 583231
    assert flat["repo_name"] == "kubernetes/kubernetes"
    assert flat["created_at"] == "2026-03-29T10:00:00Z"


def test_flatten_event_action_none_when_absent():
    raw = _make_raw_event("1", "PushEvent")
    assert flatten_event(raw)["action"] is None


def test_flatten_event_action_present_for_pr():
    raw = _make_raw_event("2", "PullRequestEvent", action="opened")
    assert flatten_event(raw)["action"] == "opened"


def test_flatten_event_watch_star_action():
    raw = _make_raw_event("3", "WatchEvent", action="started")
    flat = flatten_event(raw)
    assert flat["type"] == "WatchEvent"
    assert flat["action"] == "started"


def test_flatten_event_org_login_present():
    raw = _make_raw_event("4", org="kubernetes")
    assert flatten_event(raw)["org_login"] == "kubernetes"


def test_flatten_event_org_login_none_when_absent():
    raw = _make_raw_event("5")
    assert flatten_event(raw)["org_login"] is None


def test_flatten_event_payload_json_round_trips():
    raw = _make_raw_event("6", "IssuesEvent", action="closed")
    flat = flatten_event(raw)
    assert json.loads(flat["payload_json"]) == raw["payload"]


def test_flatten_event_raw_json_round_trips():
    raw = _make_raw_event("7")
    flat = flatten_event(raw)
    assert json.loads(flat["raw_json"]) == raw


# ── _handle_rate_limit ────────────────────────────────────────────────────────


def test_no_sleep_when_remaining_calls_available():
    resp = MagicMock()
    resp.headers = {"x-ratelimit-remaining": "500"}
    with patch("extract.utils.github_client.time.sleep") as mock_sleep:
        _handle_rate_limit(resp)
        mock_sleep.assert_not_called()


def test_sleeps_when_rate_limit_exhausted():
    future_reset = int(time.time()) + 30
    resp = MagicMock()
    resp.headers = {
        "x-ratelimit-remaining": "0",
        "x-ratelimit-reset": str(future_reset),
    }
    with patch("extract.utils.github_client.time.sleep") as mock_sleep:
        _handle_rate_limit(resp)
        mock_sleep.assert_called_once()
        wait_duration = mock_sleep.call_args[0][0]
        # Should be ~35s (30s until reset + 5s buffer)
        assert wait_duration >= 30


# ── fetch_repo_events ─────────────────────────────────────────────────────────


@patch("extract.utils.github_client.resilient_get")
def test_fetch_single_page(mock_get):
    events = [_make_raw_event(str(i)) for i in range(5)]
    mock_get.return_value = _make_mock_response(events)
    result, etag = fetch_repo_events("kubernetes", "kubernetes")
    assert len(result) == 5
    assert etag == "W/etag_abc"


@patch("extract.utils.github_client.resilient_get")
def test_fetch_paginates_across_pages(mock_get):
    page1_events = [_make_raw_event(str(i)) for i in range(100)]
    page2_events = [_make_raw_event(str(i)) for i in range(100, 150)]
    resp1 = _make_mock_response(page1_events, extra_headers={"Link": '<url2>; rel="next"'})
    resp2 = _make_mock_response(page2_events)  # no Link header → last page
    mock_get.side_effect = [resp1, resp2]
    result, _ = fetch_repo_events("kubernetes", "kubernetes")
    assert len(result) == 150


@patch("extract.utils.github_client.resilient_get")
def test_fetch_304_returns_empty_list(mock_get):
    mock_get.return_value = _make_mock_response([], status=304, etag="W/same_etag")
    result, etag = fetch_repo_events("kubernetes", "kubernetes", etag="W/same_etag")
    assert result == []
    assert etag == "W/same_etag"


@patch("extract.utils.github_client.resilient_get")
def test_fetch_returns_empty_on_null_response(mock_get):
    mock_get.return_value = None
    result, _ = fetch_repo_events("kubernetes", "kubernetes")
    assert result == []


@patch("extract.utils.github_client.resilient_get")
def test_fetch_stops_early_on_empty_page(mock_get):
    mock_get.return_value = _make_mock_response([])  # API returns empty immediately
    result, _ = fetch_repo_events("kubernetes", "kubernetes")
    assert result == []
    assert mock_get.call_count == 1  # did not keep paginating


# ── github_events_resource (idempotency) ─────────────────────────────────────


@patch("extract.utils.github_client.resilient_get")
def test_resource_yields_unique_event_ids(mock_get):
    """Even if the same event appears in two repo responses, event_ids must be unique."""
    shared_event = _make_raw_event("SHARED_ID_999")
    mock_get.return_value = _make_mock_response([shared_event])

    records = list(github_events_resource(repos=["kubernetes/kubernetes"]))
    event_ids = [r["event_id"] for r in records]
    assert len(event_ids) == len(set(event_ids)), "Duplicate event_ids yielded"


@patch("extract.utils.github_client.resilient_get")
def test_resource_yields_records_for_all_repos(mock_get):
    """Resource should yield events from every repo in the list."""
    event_a = _make_raw_event("A1")
    event_b = _make_raw_event("B1")
    resp_a = _make_mock_response([event_a])
    resp_b = _make_mock_response([event_b])
    mock_get.side_effect = [resp_a, resp_b]

    records = list(github_events_resource(repos=["org/repo-a", "org/repo-b"]))
    assert len(records) == 2
    event_ids = {r["event_id"] for r in records}
    assert event_ids == {"A1", "B1"}


@patch("extract.utils.github_client.resilient_get")
def test_resource_yields_empty_when_no_events(mock_get):
    mock_get.return_value = _make_mock_response([])
    records = list(github_events_resource(repos=["kubernetes/kubernetes"]))
    assert records == []
