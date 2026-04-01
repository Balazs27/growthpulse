"""
Unit tests for the GH Archive backfill script.

No live network calls. No Snowflake connection required.
All external I/O is mocked.
"""
import gzip
import json
from datetime import date, timedelta
from unittest.mock import MagicMock, patch

from scripts.backfill_gharchive import (
    DEFAULT_END_DATE,
    DEFAULT_START_DATE,
    collect_day,
    date_range,
    download_hour,
    load_checkpoint,
    save_checkpoint,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _make_raw_event(event_id: str = "evt1", repo: str = "kubernetes/kubernetes") -> dict:
    return {
        "id": event_id,
        "type": "PushEvent",
        "actor": {"id": 1, "login": "octocat", "display_login": "octocat"},
        "repo": {"id": 1, "name": repo},
        "payload": {"size": 1, "commits": []},
        "created_at": "2026-02-01T12:00:00Z",
    }


def _gzip_lines(events: list[dict]) -> bytes:
    """Produce a gzip-compressed newline-delimited JSON blob."""
    raw = "\n".join(json.dumps(e) for e in events).encode("utf-8")
    return gzip.compress(raw)


def _mock_response(body: bytes, status: int = 200) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status
    resp.raise_for_status = MagicMock()
    # iter_content yields the full body in one chunk for simplicity
    resp.iter_content = MagicMock(return_value=[body])
    return resp


# ── date_range ────────────────────────────────────────────────────────────────


def test_date_range_includes_both_endpoints():
    days = list(date_range(date(2026, 2, 1), date(2026, 2, 3)))
    assert days == [date(2026, 2, 1), date(2026, 2, 2), date(2026, 2, 3)]


def test_date_range_single_day():
    days = list(date_range(date(2026, 2, 1), date(2026, 2, 1)))
    assert days == [date(2026, 2, 1)]


def test_default_window_is_30_days():
    days = list(date_range(DEFAULT_START_DATE, DEFAULT_END_DATE))
    assert len(days) == 30


def test_default_start_is_60_days_ago():
    assert DEFAULT_START_DATE == date.today() - timedelta(days=60)


def test_default_end_is_31_days_ago():
    assert DEFAULT_END_DATE == date.today() - timedelta(days=31)


# ── checkpoint helpers ────────────────────────────────────────────────────────


def test_load_checkpoint_returns_empty_set_when_file_missing(tmp_path):
    with patch("scripts.backfill_gharchive.CHECKPOINT_FILE", tmp_path / "nope.json"):
        result = load_checkpoint()
    assert result == set()


def test_save_and_load_checkpoint_round_trips(tmp_path):
    checkpoint = tmp_path / "checkpoint.json"
    with patch("scripts.backfill_gharchive.CHECKPOINT_FILE", checkpoint):
        save_checkpoint({"2026-02-01", "2026-02-02"})
        result = load_checkpoint()
    assert result == {"2026-02-01", "2026-02-02"}


def test_checkpoint_file_is_sorted(tmp_path):
    checkpoint = tmp_path / "checkpoint.json"
    with patch("scripts.backfill_gharchive.CHECKPOINT_FILE", checkpoint):
        save_checkpoint({"2026-02-03", "2026-02-01", "2026-02-02"})
        data = json.loads(checkpoint.read_text())
    assert data["completed_dates"] == ["2026-02-01", "2026-02-02", "2026-02-03"]


# ── download_hour ─────────────────────────────────────────────────────────────


@patch("scripts.backfill_gharchive.requests.get")
def test_download_hour_filters_to_target_repos(mock_get):
    target = _make_raw_event("1", "kubernetes/kubernetes")
    other = _make_raw_event("2", "some/other-repo")
    mock_get.return_value = _mock_response(_gzip_lines([target, other]))

    result = download_hour("2026-02-01", 0, {"kubernetes/kubernetes"})

    assert len(result) == 1
    assert result[0]["event_id"] == "1"
    assert result[0]["repo_name"] == "kubernetes/kubernetes"


@patch("scripts.backfill_gharchive.requests.get")
def test_download_hour_returns_empty_on_404(mock_get):
    mock_get.return_value = _mock_response(b"", status=404)
    result = download_hour("2026-02-01", 0, {"kubernetes/kubernetes"})
    assert result == []


@patch("scripts.backfill_gharchive.requests.get")
def test_download_hour_returns_empty_on_timeout(mock_get):
    import requests as req
    mock_get.side_effect = req.exceptions.Timeout()
    result = download_hour("2026-02-01", 0, {"kubernetes/kubernetes"})
    assert result == []


@patch("scripts.backfill_gharchive.requests.get")
def test_download_hour_skips_malformed_lines(mock_get):
    good = _make_raw_event("1", "kubernetes/kubernetes")
    # Mix valid JSON, a malformed line, and a blank line
    body = (
        json.dumps(good).encode() + b"\n"
        + b"not valid json\n"
        + b"\n"
    )
    mock_get.return_value = _mock_response(gzip.compress(body))

    result = download_hour("2026-02-01", 0, {"kubernetes/kubernetes"})
    assert len(result) == 1
    assert result[0]["event_id"] == "1"


@patch("scripts.backfill_gharchive.requests.get")
def test_download_hour_returns_empty_when_no_matching_repos(mock_get):
    event = _make_raw_event("1", "some/unrelated-repo")
    mock_get.return_value = _mock_response(_gzip_lines([event]))
    result = download_hour("2026-02-01", 0, {"kubernetes/kubernetes"})
    assert result == []


# ── collect_day ───────────────────────────────────────────────────────────────


@patch("scripts.backfill_gharchive.time.sleep")
@patch("scripts.backfill_gharchive.download_hour")
def test_collect_day_calls_24_hours(mock_download, mock_sleep):
    mock_download.return_value = []
    collect_day("2026-02-01", {"kubernetes/kubernetes"})
    assert mock_download.call_count == 24


@patch("scripts.backfill_gharchive.time.sleep")
@patch("scripts.backfill_gharchive.download_hour")
def test_collect_day_aggregates_events_from_all_hours(mock_download, mock_sleep):
    # Each hour returns 2 events with unique IDs
    call_count = [0]

    def side_effect(date_str, hour, repos):
        call_count[0] += 1
        return [
            {"event_id": f"evt_{hour}_a", "repo_name": "kubernetes/kubernetes"},
            {"event_id": f"evt_{hour}_b", "repo_name": "kubernetes/kubernetes"},
        ]

    mock_download.side_effect = side_effect
    result = collect_day("2026-02-01", {"kubernetes/kubernetes"})
    assert len(result) == 48  # 24 hours × 2 events


@patch("scripts.backfill_gharchive.time.sleep")
@patch("scripts.backfill_gharchive.download_hour")
def test_collect_day_sleeps_between_hours(mock_download, mock_sleep):
    mock_download.return_value = []
    collect_day("2026-02-01", {"kubernetes/kubernetes"})
    assert mock_sleep.call_count == 24
    mock_sleep.assert_called_with(0.3)
