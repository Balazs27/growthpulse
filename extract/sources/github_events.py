"""
dlt pipeline: GitHub Events API → Snowflake raw table.

Fetches events from target Kubernetes repos and merges them into
DATAEXPERT_STUDENT.<schema>.github_events using event_id as the primary key.
Running the pipeline multiple times is fully idempotent — no duplicates.

Usage:
    source venv/bin/activate
    python -m extract.sources.github_events

Or via Makefile:
    make extract
"""
import json
import logging
import os
from typing import Optional
from urllib.parse import quote_plus

import dlt
from dotenv import load_dotenv

from extract.utils.github_client import fetch_repo_events

load_dotenv()

logger = logging.getLogger(__name__)

# Repositories to ingest. Extend this list to add more repos.
TARGET_REPOS: list[str] = [
    "kubernetes/kubernetes",
    "kubernetes/website",
    "kubernetes/test-infra",
]


def flatten_event(event: dict) -> dict:
    """
    Convert a raw GitHub API event object into a flat Snowflake-compatible record.

    Full payload is preserved as JSON strings so dbt staging models can extract
    type-specific fields using Snowflake's PARSE_JSON() / colon accessor syntax.
    """
    payload = event.get("payload", {})
    return {
        "event_id": event["id"],
        "type": event["type"],
        "actor_login": event["actor"]["login"],
        "actor_id": event["actor"]["id"],
        "repo_name": event["repo"]["name"],
        "org_login": event["org"]["login"] if event.get("org") else None,
        "created_at": event["created_at"],  # ISO 8601 → dlt maps to TIMESTAMP_TZ
        "action": payload.get("action"),
        "payload_json": json.dumps(payload),
        "raw_json": json.dumps(event),
    }


@dlt.resource(
    name="github_events",
    primary_key="event_id",
    write_disposition="merge",
)
def github_events_resource(repos: Optional[list[str]] = None):
    """
    Yield flattened GitHub events for all target repos.

    write_disposition="merge" + primary_key="event_id" means:
      - First run: inserts all ~300 events per repo
      - Subsequent runs: inserts new events, silently skips already-loaded ones
      - Re-runs after failures: fully safe, no duplicates

    Args:
        repos: list of "owner/repo" strings. Defaults to TARGET_REPOS.
    """
    if repos is None:
        repos = TARGET_REPOS
    for repo in repos:
        owner, name = repo.split("/", 1)
        events, _ = fetch_repo_events(owner, name)
        for event in events:
            yield flatten_event(event)


def _build_snowflake_conn_str() -> str:
    """Build a Snowflake SQLAlchemy connection string from .env variables.

    Schema is intentionally omitted from the URL — dlt uses dataset_name for that.
    password is URL-encoded to safely handle special characters (e.g. @, #).
    """
    user = os.environ["SNOWFLAKE_USER"]
    password = quote_plus(os.environ["SNOWFLAKE_PASSWORD"])
    account = os.environ["SNOWFLAKE_ACCOUNT"]
    database = os.environ["SNOWFLAKE_DATABASE"]
    warehouse = os.environ["SNOWFLAKE_WAREHOUSE"]
    role = os.environ["SNOWFLAKE_ROLE"]
    return (
        f"snowflake://{user}:{password}@{account}"
        f"/{database}"
        f"?warehouse={warehouse}&role={role}"
    )


def build_pipeline() -> dlt.Pipeline:
    schema = os.environ["SNOWFLAKE_SCHEMA"]
    return dlt.pipeline(
        pipeline_name="github_events_pipeline",
        destination=dlt.destinations.snowflake(credentials=_build_snowflake_conn_str()),
        dataset_name=schema,
    )


def run() -> None:
    pipeline = build_pipeline()
    load_info = pipeline.run(github_events_resource())
    logger.info(load_info)
    print(load_info)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
    )
    run()
