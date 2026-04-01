# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## Claude Code

### Project Status

**Phase 1 (Extraction) is complete for GitHub.** The live pipeline (`make extract`) and GH Archive backfill (`python scripts/backfill_gharchive.py`) are both working and tested. Raw data is in `DATAEXPERT_STUDENT.balazsillovai30823.github_events` (~60 days of Kubernetes org events).

**Currently on: Phase 2** — dbt staging models. See @docs/roadmap.md for full status and what is in/out of scope for each phase.

### Verification

Before claiming any task is done, follow the checks in @docs/testing_and_done.md for the type of change you made.

### Commands

```bash
python3 -m venv venv && source venv/bin/activate  # Create and activate virtualenv (do this first)
pip install -e ".[dev]"              # Install with dev dependencies (always inside venv)
make extract                         # Run dlt extraction -> Snowflake raw tables
make transform                       # dbt run inside dbt_project/
make test                            # pytest tests/ -v && dbt test
make lint                            # ruff check . && sqlfluff lint dbt_project/models/
make dashboard                       # streamlit run streamlit/app.py
make mcp                             # python -m mcp_server.server
make setup-snowflake                 # snowsql -f scripts/setup_snowflake.sql
make clean                           # Remove __pycache__ and dbt artifacts
```

Run a single Python test: `pytest tests/test_foo.py::test_name -v`

### Architecture

**Data flow:** Sources -> `extract/sources/` (dlt, one module per API) -> Snowflake raw -> `dbt_project/models/` (staging/intermediate/marts) -> Snowflake warehouse -> Streamlit dashboard + MCP server

**dbt layers:**
- `staging/` (`stg_*`) -- 1:1 with raw sources, light cleaning/casting
- `intermediate/` (`int_*`) -- session calculation, daily activity flags, lifecycle state
- `marts/` -- dimensional (`dim_*`) and fact (`fct_*`) tables: `dim_users` (SCD Type 2), `fct_events`, `fct_growth_accounting`, `fct_cohort_retention`, `fct_conversion_funnel`

**Dual interfaces:** Streamlit for executives/PMs (self-service dashboards), MCP server for analysts (multi-step AI workflows via Claude Desktop)

**Orchestration:** Airflow DAGs in `airflow/dags/` (daily: extract -> load -> dbt -> test -> alert)

### Source Specs

Detailed API documentation for each data source lives in `docs/source_specs/`:
- GitHub Events API: @docs/source_specs/github_events.md
- Hacker News API: @docs/source_specs/hackernews.md
- DataExpert.io: @docs/source_specs/dataexpert.md (placeholder, pending data access confirmation)

## Lessons Learned

- **Always use venv.** Run `python3 -m venv venv && source venv/bin/activate` before any `pip install`. Never install at the system level.

- **dlt Snowflake connection string: omit the schema from the URL.** The correct format is `snowflake://user:pass@account/DATABASE?warehouse=W&role=R`. Do NOT include `/schema` after the database — that breaks the session. Pass the schema via `dataset_name` in `dlt.pipeline()` instead.

- **dlt `@dlt.resource` parameters cannot have mutable defaults.** dlt processes resource function signatures as dataclasses (configspec). A `list[str]` default like `= ["a", "b"]` raises `ValueError: mutable default`. Use `Optional[list[str]] = None` and resolve to the default inside the function body.

- **`scripts/` needs `__init__.py` to be importable in tests.** Any directory under the project root that tests need to import from must be a Python package. Add an empty `__init__.py` and include it in `[tool.setuptools.packages.find]` in `pyproject.toml`.

- **`pyproject.toml` needs explicit package discovery for multi-directory projects.** A flat layout with multiple top-level directories (`extract/`, `airflow/`, `streamlit/`, etc.) causes setuptools to fail with "Multiple top-level packages discovered". Add `[tool.setuptools.packages.find]` with an explicit `include` list.
