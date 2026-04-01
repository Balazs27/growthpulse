# Code Review Guide

Use this file when reviewing changes, especially extraction code under `extract/`. This complements `docs/testing_and_done.md`: that file defines what must run before a task is complete, while this file defines what a reviewer should inspect for hidden bugs and regressions.

## Review Priorities

Prioritize correctness, data safety, and operational reliability over style. A passing lint run is not enough if the code can silently drop rows, duplicate data, leak secrets, or query the wrong Snowflake schema.

## Review Checklist for Any Change

- Confirm the code matches the task scope and does not introduce unrelated edits.
- Check for secret handling mistakes: no hard-coded tokens, passwords, or account identifiers.
- Verify new config is reflected in `.env.example` and documented where needed.
- Check that tests cover the changed behavior, not just the happy path.

## Review Checklist for Python Extraction Modules (`extract/`)

- Authentication uses environment variables only.
- Requests set explicit `timeout` values and handle non-200 responses.
- Rate limiting, retries, and backoff are implemented where the source requires them.
- Incremental loading is idempotent: re-running should not duplicate raw rows.
- Pagination and polling logic do not silently truncate data.
- Raw payloads are preserved when needed for reprocessing or schema evolution.
- Logging is useful enough to debug failures without exposing secrets.
- Snowflake writes target the intended raw schema only; business logic belongs in dbt, not the extractor.
- Unit tests mock external APIs instead of depending on live network calls.

## Review Checklist for dbt and Warehouse Changes

- Model grain is clear and consistent with the model name.
- Cross-model references use `ref()` or `source()`, never hard-coded relation names.
- Schema tests match the model contract: `not_null`, `unique`, `relationships`, and business-rule tests where relevant.
- Transformations do not mix raw ingestion concerns with mart-level business logic.

## Review Output Format

When an agent performs a review, findings should be listed first, ordered by severity, with file references and a short explanation of the risk. If no findings are discovered, state that clearly and call out any remaining testing gaps or assumptions.
