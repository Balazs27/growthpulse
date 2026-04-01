"""
GH Archive backfill: extends the dataset from ~30 days to ~60 days.

The live pipeline (make extract) already holds the last ~30 days of GitHub
events fetched from the Events API. This script downloads the 30 days
BEFORE that window from GH Archive (gharchive.org), giving ~60 days total
for growth accounting and cohort analysis.

GH Archive stores the complete public GitHub event timeline as hourly
gzip-compressed newline-delimited JSON files. Events are filtered for
TARGET_REPOS, flattened with the same logic as the live pipeline, and merged
into the same github_events table — deduplication is automatic via event_id.

Default window (relative to today):
    start = today - 60 days  (2026-01-29)
    end   = today - 31 days  (2026-02-27)
    total = 30 days, ~90–120 min at ~3–4 min/day

Usage:
    source venv/bin/activate

    # Default 30-day backfill (recommended)
    python scripts/backfill_gharchive.py

    # Override dates if needed
    python scripts/backfill_gharchive.py --start-date 2026-01-01 --end-date 2026-01-31

    # Resume after interruption — skips completed days automatically
    python scripts/backfill_gharchive.py

Progress is checkpointed in .backfill_checkpoint.json (project root, gitignored).
Delete that file to force a full re-run from scratch.
"""
import argparse
import gzip
import json
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote_plus

import dlt
import requests
from dotenv import load_dotenv

from extract.sources.github_events import TARGET_REPOS, flatten_event

load_dotenv()

logger = logging.getLogger(__name__)

GHARCHIVE_URL = "https://data.gharchive.org/{date}-{hour}.json.gz"
CHECKPOINT_FILE = Path(__file__).parent.parent / ".backfill_checkpoint.json"

# 30 days before the live pipeline window (today-60 → today-31)
_TODAY = date.today()
DEFAULT_START_DATE = _TODAY - timedelta(days=60)  # 2026-01-29
DEFAULT_END_DATE = _TODAY - timedelta(days=31)    # 2026-02-27


# ── Checkpoint helpers ────────────────────────────────────────────────────────


def load_checkpoint() -> set[str]:
    """Return the set of date strings (YYYY-MM-DD) already processed."""
    if CHECKPOINT_FILE.exists():
        data = json.loads(CHECKPOINT_FILE.read_text())
        return set(data.get("completed_dates", []))
    return set()


def save_checkpoint(completed_dates: set[str]) -> None:
    CHECKPOINT_FILE.write_text(
        json.dumps({"completed_dates": sorted(completed_dates)}, indent=2)
    )


# ── GH Archive download ───────────────────────────────────────────────────────


def download_hour(date_str: str, hour: int, target_repos: set[str]) -> list[dict]:
    """
    Download one hourly GH Archive file and return flattened events for target repos.

    Returns an empty list on 404 (missing hour) or any download/parse failure.
    Each file is typically 30–100 MB compressed and is streamed in chunks.
    """
    url = GHARCHIVE_URL.format(date=date_str, hour=hour)
    try:
        resp = requests.get(url, stream=True, timeout=120)
        if resp.status_code == 404:
            logger.debug("404 (missing): %s", url)
            return []
        resp.raise_for_status()

        compressed = b"".join(resp.iter_content(chunk_size=65_536))
        raw_text = gzip.decompress(compressed).decode("utf-8")

        events = []
        for line in raw_text.splitlines():
            if not line:
                continue
            try:
                event = json.loads(line)
                if event.get("repo", {}).get("name") in target_repos:
                    events.append(flatten_event(event))
            except (json.JSONDecodeError, KeyError):
                continue  # malformed line — skip silently

        return events

    except requests.exceptions.Timeout:
        logger.warning("Timeout downloading %s — skipping hour", url)
        return []
    except Exception as exc:
        logger.warning("Failed to download %s: %s", url, exc)
        return []


def collect_day(date_str: str, target_repos: set[str]) -> list[dict]:
    """Download all 24 hourly files for a single day and return combined events."""
    day_events: list[dict] = []
    for hour in range(24):
        hourly = download_hour(date_str, hour, target_repos)
        day_events.extend(hourly)
        time.sleep(0.3)  # be respectful to GH Archive servers
    logger.info("%s: collected %d events across all repos", date_str, len(day_events))
    return day_events


# ── dlt pipeline ──────────────────────────────────────────────────────────────


def build_pipeline() -> dlt.Pipeline:
    """Same Snowflake destination as the live pipeline — writes to the same table."""
    user = os.environ["SNOWFLAKE_USER"]
    password = quote_plus(os.environ["SNOWFLAKE_PASSWORD"])
    account = os.environ["SNOWFLAKE_ACCOUNT"]
    database = os.environ["SNOWFLAKE_DATABASE"]
    schema = os.environ["SNOWFLAKE_SCHEMA"]
    warehouse = os.environ["SNOWFLAKE_WAREHOUSE"]
    role = os.environ["SNOWFLAKE_ROLE"]
    conn_str = (
        f"snowflake://{user}:{password}@{account}"
        f"/{database}"
        f"?warehouse={warehouse}&role={role}"
    )
    return dlt.pipeline(
        pipeline_name="github_events_backfill",
        destination=dlt.destinations.snowflake(credentials=conn_str),
        dataset_name=schema,
    )


@dlt.resource(
    name="github_events",       # same table as the live pipeline
    primary_key="event_id",
    write_disposition="merge",  # deduplicates by event_id — safe to overlap with live data
)
def backfill_resource(events: list[dict]):
    yield from events


def load_day(pipeline: dlt.Pipeline, events: list[dict], date_str: str) -> None:
    if not events:
        logger.info("%s: no events found — skipping Snowflake load", date_str)
        return
    load_info = pipeline.run(backfill_resource(events))
    if load_info.has_failed_jobs:
        raise RuntimeError(f"dlt load failed for {date_str}: {load_info}")
    logger.info("%s: loaded %d events to Snowflake", date_str, len(events))


# ── Date range ────────────────────────────────────────────────────────────────


def date_range(start: date, end: date):
    """Yield each date from start (inclusive) to end (inclusive)."""
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


# ── CLI ───────────────────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill 30 days of GitHub events from GH Archive into Snowflake, "
            "extending the live pipeline window from ~30 to ~60 days."
        )
    )
    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        default=DEFAULT_START_DATE,
        help=f"First date to backfill (YYYY-MM-DD). Default: {DEFAULT_START_DATE}",
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=DEFAULT_END_DATE,
        help=f"Last date to backfill (YYYY-MM-DD). Default: {DEFAULT_END_DATE}",
    )
    parser.add_argument(
        "--repos",
        nargs="+",
        default=TARGET_REPOS,
        help="owner/repo strings to filter for. Default: TARGET_REPOS",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    target_repos = set(args.repos)

    all_dates = list(date_range(args.start_date, args.end_date))
    completed = load_checkpoint()
    remaining = [d for d in all_dates if d.isoformat() not in completed]

    total = len(all_dates)
    done = total - len(remaining)

    logger.info(
        "Backfill window: %s → %s (%d days total, %d already done, %d remaining)",
        args.start_date, args.end_date, total, done, len(remaining),
    )
    logger.info("Target repos: %s", sorted(target_repos))

    if not remaining:
        logger.info("All dates already completed. Delete %s to re-run.", CHECKPOINT_FILE)
        return

    pipeline = build_pipeline()

    for i, day in enumerate(remaining, start=1):
        date_str = day.isoformat()
        logger.info("[%d/%d] Processing %s ...", i, len(remaining), date_str)

        try:
            events = collect_day(date_str, target_repos)
            load_day(pipeline, events, date_str)
        except Exception as exc:
            logger.error("Error on %s: %s — will retry on next run", date_str, exc)
            continue

        completed.add(date_str)
        save_checkpoint(completed)

    logger.info("Backfill complete. %d/%d days processed.", len(completed), total)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    )
    main()
