# GrowthPulse Implementation Roadmap

Phases are sequential. Each phase depends on the previous one unless noted otherwise. Do not implement out of order.

---

## Phase 1: Extraction Layer ✅ COMPLETE (GitHub)

Build dlt pipelines that fetch data from external APIs and load into Snowflake raw tables.

**Status:**
- `extract/sources/github_events.py` — **done**. dlt pipeline, `write_disposition="merge"`, `primary_key="event_id"`. Targets `kubernetes/kubernetes`, `kubernetes/website`, `kubernetes/test-infra`.
- `extract/utils/github_client.py` — **done**. Rate limiting, ETag polling, exponential backoff retry.
- `scripts/backfill_gharchive.py` — **done**. Loads historical events from GH Archive; checkpointed, resumable. Currently covers the 30-day window before the live pipeline (2026-01-29 → 2026-02-27), giving ~60 days total.
- `extract/sources/hackernews.py` — **deferred**. HN is an optional enrichment source. Skipping for now to prioritize GitHub-based growth accounting. Revisit after Phase 4 if cross-source correlation analysis is needed.

**Raw table in Snowflake:** `DATAEXPERT_STUDENT.balazsillovai30823.github_events`

**In scope:** GitHub Events API pipeline, shared helpers in `extract/utils/`, rate limit handling, ETag-based polling, deduplication via merge.

**NOT in scope:** dbt models, Streamlit, MCP server, Airflow DAGs, DataExpert.io source (pending data access).

**Prerequisites:** Snowflake account configured, `GITHUB_TOKEN` set, venv created and activated, `pip install -e ".[dev]"` completed inside venv.

---

## Phase 2: dbt Staging Models 🚧 IN PROGRESS

Create one staging model per raw source table. Light transformations only.

**Status:**
- `dbt_project/dbt_project.yml` and `dbt_project/profiles.yml` — **done**. dbt project initialized and validated locally with `dbt debug`.
- `dbt_project/models/staging/github/_sources.yml` — **done**. Raw `github_events` Snowflake source defined with basic freshness and source tests.
- `dbt_project/models/staging/github/stg_github_events.sql` — **done**. Initial staging model created for the GitHub raw table with light renaming, casting, and JSON parsing.
- `dbt_project/models/staging/github/stg_github_events.yml` — **done**. Starter model documentation and schema tests added.

**In scope:** `stg_github_events` (primary). `stg_hackernews_*` only if HN source is built. Column renaming, type casting, deduplication, `not_null`/`unique` schema tests, source freshness checks.

**NOT in scope:** Business logic, joins between sources, intermediate or mart models.

**Prerequisites:** Phase 1 complete (raw tables populated in Snowflake).

---

## Phase 3: dbt Intermediate Models

Add business logic transformations that prepare data for analytical consumption.

**In scope:** `int_daily_user_activity` (daily active flags per actor), `int_sessions` (session calculation from events), `int_user_lifecycle` (lifecycle state: new, retained, resurrected, churned). Custom schema tests for business logic.

**NOT in scope:** Mart-level aggregations, dashboards, MCP tools.

**Prerequisites:** Phase 2 complete (staging models tested and passing for the active sources in scope).

---

## Phase 4: dbt Mart Models

Build the analytical consumption layer: dimensional and fact tables.

**In scope:** `dim_users` (SCD Type 2), `fct_events` (enriched events with session/user context), `fct_growth_accounting` (monthly new/retained/resurrected/churned), `fct_cohort_retention` (month-over-month retention by signup cohort), `fct_conversion_funnel` (step-by-step conversion rates). Row count anomaly detection tests.

**NOT in scope:** Streamlit, MCP, Airflow.

**Prerequisites:** Phase 3 complete (intermediate models tested and passing).

---

## Phase 5: Streamlit Dashboard

Build the self-service analytics dashboard.

**In scope:** KPI summary page (MAU, retention, churn, Quick Ratio, activation rate), cohort retention heatmap, growth accounting chart, AI Analyst chat (text-to-SQL via LLM). Plotly visualizations. Snowflake connection from Streamlit.

**NOT in scope:** MCP server, Airflow, CI/CD.

**Prerequisites:** Phase 4 complete (mart tables populated and tested).

---

## Phase 6: MCP Server

Build the Model Context Protocol server for Claude Desktop integration.

**In scope:** `mcp_server/server.py`, tools: `query_metric()`, `get_cohort_retention()`, `get_growth_accounting()`, `detect_anomalies()`. Snowflake query safety guardrails. Tool documentation.

**NOT in scope:** Airflow, CI/CD.

**Prerequisites:** Phase 4 complete (mart tables available for querying).

---

## Phase 7: Airflow Orchestration

Automate the full pipeline with Airflow.

**In scope:** Daily DAG: extract -> load -> dbt run -> dbt test -> alert on failure. Cosmos integration for dbt-in-Airflow. Scheduling and retry configuration.

**NOT in scope:** CI/CD.

**Prerequisites:** Phases 1-4 complete and manually validated end-to-end.

---

## Phase 8: CI/CD with GitHub Actions

Add automated quality checks on every pull request.

**In scope:** GitHub Actions workflows in `.github/workflows/`: Python lint (ruff), SQL lint (sqlfluff), Python tests (pytest), dbt compile check. Branch protection rules.

**NOT in scope:** Deployment automation (Airflow deploys separately).

**Prerequisites:** Phases 1-4 complete, test suite established.
