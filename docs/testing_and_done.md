# Definition of Done

Before claiming any task is complete, run the checks below for the type of change you made. If multiple areas are affected, run all relevant checks.

---

## Any change

These checks apply to every change, regardless of area:

- [ ] `ruff check .` passes with no errors
- [ ] No secrets in the diff: `git diff --cached | grep -iE "key|secret|password|token|ghp_|sk-"` returns nothing
- [ ] Changed files are covered by at least one test (or explain why not)

---

## New or modified extraction module (`extract/`)

- [ ] `pytest tests/test_<source>.py -v` passes
- [ ] `ruff check extract/` passes
- [ ] Rate limiting is implemented (never hammer an external API)
- [ ] Incremental loading works (re-running does not duplicate data)
- [ ] `.env.example` updated if new environment variables were added
- [ ] If dev Snowflake is available: verify the raw table is populated correctly

---

## New or modified dbt model (`dbt_project/`)

- [ ] `dbt parse` succeeds
- [ ] `dbt run --select <model>+` succeeds
- [ ] `dbt test --select <model>+` passes (all schema and data tests)
- [ ] `sqlfluff lint dbt_project/models/<path>` passes
- [ ] Model uses `ref()` for all cross-model references (never hardcoded table names)
- [ ] Schema YAML file exists alongside the model with `not_null`, `unique`, and any relevant `accepted_values` or `relationships` tests
- [ ] Source-backed staging models use `source()` and have a `_sources.yml` definition where appropriate
- [ ] Model naming follows convention: `stg_*`, `int_*`, `dim_*`, or `fct_*`

---

## Streamlit change (`streamlit/`)

- [ ] `ruff check streamlit/` passes
- [ ] `make dashboard` starts without errors
- [ ] Visual check: open the app and verify the changed page looks correct
- [ ] If UI changed: take a screenshot for PR description

---

## MCP server change (`mcp_server/`)

- [ ] `pytest tests/test_mcp_*.py -v` passes
- [ ] `ruff check mcp_server/` passes
- [ ] Tool returns valid JSON matching expected schema
- [ ] SQL queries use parameterized inputs (no string interpolation with user input)

---

## New or modified script (`scripts/`)

- [ ] `pytest tests/test_<script_name>.py -v` passes
- [ ] `ruff check scripts/` passes
- [ ] Idempotent: re-running the script does not duplicate data or corrupt state
- [ ] If the script calls external APIs or writes to Snowflake: errors are caught and logged, not silently swallowed
- [ ] If the script is long-running: progress is checkpointed so it can be safely interrupted and resumed
- [ ] `scripts/__init__.py` exists (required for test imports)

---

## Airflow DAG change (`airflow/`)

- [ ] `ruff check airflow/` passes
- [ ] DAG parses without error: `python -c "from airflow.models import DagBag; db = DagBag('airflow/dags/'); assert not db.import_errors, db.import_errors"`
- [ ] Task dependencies are correct (no circular dependencies)
- [ ] Retry and timeout settings are configured
