# Keep these targets "virtual" so make doesn't confuse them with files/folders.
.PHONY: help extract transform test lint dashboard mcp setup-snowflake clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-18s\033[0m %s\n", $$1, $$2}'

# Local developer entrypoints for the main pipeline stages.
extract: ## Run data extraction → Snowflake raw tables
	python -m extract.sources.github_events
	python -m extract.sources.hackernews

transform: ## Run dbt models
	cd dbt_project && dbt run

test: ## Run all tests (Python + dbt)
	pytest tests/ -v
	cd dbt_project && dbt test

lint: ## Lint Python and SQL
	ruff check .
	sqlfluff lint dbt_project/models/

dashboard: ## Launch Streamlit app
	streamlit run streamlit/app.py

mcp: ## Start MCP server
	python -m mcp_server.server

# Bootstraps warehouse objects before the first pipeline run.
setup-snowflake: ## Run Snowflake setup SQL
	snowsql -f scripts/setup_snowflake.sql

clean: ## Remove caches and generated files
	find . -type d -name __pycache__ -exec rm -rf {} +
	rm -rf dbt_project/target/ dbt_project/logs/
