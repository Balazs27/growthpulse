# Repository Guidelines

## Project Status & Planning
Phase 1 (GitHub extraction) is complete. The live pipeline and GH Archive backfill are working. Raw data is in Snowflake. Phase 2 (dbt staging models) is now in progress: the dbt project is initialized and the first GitHub staging model is in place. Follow `docs/roadmap.md` for full status, build order, and scope boundaries; do not implement out of sequence unless the roadmap changes.

## Project Structure & Module Organization
This repository now has working extraction code plus an initialized dbt project, but several later-phase directories are still placeholders. Use `extract/` for Python ingestion code, with one source module per API in `extract/sources/` and shared helpers in `extract/utils/`. Keep dbt models in `dbt_project/models/` using the staged layout: `staging/`, `intermediate/`, and `marts/`. Put Airflow DAGs in `airflow/dags/`, Streamlit UI code in `streamlit/`, MCP server code in `mcp_server/`, scripts in `scripts/`, docs and diagrams in `docs/`, and Python tests in `tests/`.

## Build, Test, and Development Commands
Use the `Makefile` as the main entrypoint:

- `make help` shows available commands.
- `make extract` runs the extraction modules into Snowflake raw tables.
- `make transform` runs `dbt run` inside `dbt_project/`.
- `make test` runs `pytest` and `dbt test`.
- `make lint` runs `ruff` and `sqlfluff`.
- `make dashboard` starts the Streamlit app.
- `make mcp` starts the MCP server.
- `make setup-snowflake` applies warehouse setup SQL.

Set up the environment with `python3 -m venv venv && source venv/bin/activate && pip install -e ".[dev]"`. Always install inside the venv — never at the system level.

## Coding Style & Naming Conventions
Target Python 3.11+ and use 4-space indentation. Prefer `snake_case` for Python modules, functions, and variables. Keep extractor modules source-specific, for example `extract/sources/github_events.py`. Follow analytics naming conventions in dbt: `stg_*` for staging, `int_*` for intermediate models, and `dim_*` / `fct_*` for marts. Run `ruff check .` and `sqlfluff lint dbt_project/models/` before opening a PR.

## Testing Guidelines
Write Python tests with `pytest` under `tests/` using `test_*.py` naming. Add dbt data tests in `dbt_project/tests/` and schema tests alongside models where appropriate. There is no stated coverage threshold yet, but new extraction logic, helpers, and warehouse-facing transformations should include tests.

## Verification & Review
Before claiming a task is done, run the relevant checks in `docs/testing_and_done.md`. For review expectations and bug-hunting guidance, use `docs/code_review.md`. Treat those two docs as complementary: one defines completion checks, the other defines what reviewers should try to break.

## Source Specs & Domain Docs
Consult task-local docs before making source-specific assumptions:

- `docs/source_specs/github_events.md`
- `docs/source_specs/hackernews.md`
- `docs/source_specs/dataexpert.md`

If a task depends on warehouse, model-grain, or interface behavior that is not documented yet, stop and add the missing doc rather than guessing.

## Commit & Pull Request Guidelines
The current history uses short, imperative, sentence-case subjects, for example `Initial project structure and README`. Follow that pattern. Keep PRs focused and include: a short summary, affected areas (`extract`, `dbt_project`, `streamlit`, etc.), any `.env` or Snowflake setup changes, and screenshots for dashboard UI changes.

## Security & Configuration Tips
Never commit secrets. Keep real values in `.env`, use `.env.example` for placeholders, and treat Snowflake credentials, LLM keys, and `GITHUB_TOKEN` as local-only configuration.

## Recent Learnings

- **dlt Snowflake credentials: no schema in the URL.** Use `snowflake://user:pass@account/DATABASE?warehouse=W&role=R`. The schema is set via `dataset_name` in `dlt.pipeline()`. Including it in the URL causes a "no current database" session error.
- **dlt resource parameters must not have mutable defaults.** Use `Optional[list[str]] = None` instead of `list[str] = [...]` for any list parameter on a `@dlt.resource` function. Resolve the default inside the function body.
- **`scripts/` requires `__init__.py` for test imports.** Any directory that test files import from must be a proper Python package with an `__init__.py`, and must be listed under `[tool.setuptools.packages.find] include` in `pyproject.toml`.
