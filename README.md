# GrowthPulse 📈

**AI-powered product analytics platform — growth accounting, cohort retention, and natural language querying over a dbt-modeled Snowflake warehouse.**

[![Airflow](https://img.shields.io/badge/Airflow-2.x-017CEE?logo=apacheairflow&logoColor=white)](https://airflow.apache.org/)
[![dbt](https://img.shields.io/badge/dbt-Core-FF694B?logo=dbt&logoColor=white)](https://www.getdbt.com/)
[![Snowflake](https://img.shields.io/badge/Snowflake-Warehouse-29B5E8?logo=snowflake&logoColor=white)](https://www.snowflake.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Frontend-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP-Server-B87EFC)](https://modelcontextprotocol.io/)

---

## The Problem

Every SaaS company needs to answer the same questions: **Are we growing? Are users coming back? Where are we losing people?**

Today, getting those answers follows a painful cycle. A product manager asks "What's our retention for the January cohort?" — that question goes into a ticket, a data analyst picks it up days later, writes SQL, makes a chart, and sends it back. The round trip from question to answer is often a **full week**.

GrowthPulse compresses that to **seconds**.

It combines a production-grade analytics warehouse (built with dbt on Snowflake) with an AI-powered natural language interface so anyone on the team can ask questions about user behavior in plain English — and get data-backed answers with auto-generated charts immediately.

---

## What It Does

### For executives and product managers
Open the Streamlit dashboard to see this week's key metrics at a glance — retention, churn, conversion, active users — or type a question into the AI Analyst chat:

> *"What's our retention rate for users who signed up in March?"*
>
> *"Compare churn between free-tier and paid users over the last 3 months"*
>
> *"Which features have the highest correlation with 30-day retention?"*

The LLM translates the question into SQL, executes it against the warehouse, and returns both a written answer and a visualization.

### For data analysts and engineers
Connect the **MCP server** to Claude Desktop and query the warehouse within full AI workflows:

> *"Pull this month's growth accounting numbers, compare them to industry benchmarks, and draft a summary for the #product Slack channel"*

The MCP server exposes warehouse metrics as composable tools — they chain with other MCP servers (Slack, GitHub, Google Docs) for multi-step workflows that a standalone chatbot can't do.

---

## Architecture

![Architecture Diagram](docs/architecture_diagram.png)

<!-- TODO: Replace with actual diagram once built -->

```
┌─────────────────────────────────────────────────────────────┐
│                       DATA SOURCES                          │
│   DataExpert.io Platform Events  ·  GitHub API  ·  HN API  │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│                 INGESTION  (Python / dlt)                    │
│           API extraction  →  Raw tables in Snowflake        │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              TRANSFORMATION  (dbt + Cosmos)                  │
│                                                              │
│   staging  →  intermediate  →  marts                         │
│                                                              │
│   Growth accounting · Cohort retention · SCD Type 2          │
│   dbt tests · dbt docs · Snowflake Cortex enrichment         │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              SNOWFLAKE  (Analytics Warehouse)                │
│                                                              │
│   dim_users (SCD2)         fct_growth_accounting             │
│   fct_events               fct_cohort_retention              │
│   fct_conversion_funnel                                      │
└──────────┬──────────────────────────────┬───────────────────┘
           │                              │
           ▼                              ▼
┌──────────────────────┐    ┌─────────────────────────────────┐
│   STREAMLIT APP      │    │         MCP SERVER               │
│                      │    │                                   │
│   KPI Dashboard      │    │   query_metric()                  │
│   Cohort Heatmaps    │    │   get_cohort_retention()          │
│   Growth Accounting  │    │   get_growth_accounting()         │
│   AI Chat (→ SQL)    │    │   detect_anomalies()              │
└──────────────────────┘    └─────────────────────────────────┘
        ▲                              ▲
        │                              │
  Executives & PMs             Data analysts via
    (browser)                  Claude Desktop
                       │
┌──────────────────────┴──────────────────────────────────────┐
│            ORCHESTRATION  (Airflow on Astronomer)            │
│   Daily DAG: extract → load → dbt run → dbt test → alert    │
└─────────────────────────────────────────────────────────────┘
```

---

## Data Model

The dbt project follows a **staging → intermediate → marts** layered architecture.

**Staging** — one-to-one with raw source tables. Light cleaning: rename columns, cast types, deduplicate.

**Intermediate** — business logic lives here. Session calculations, daily user activity flags, user lifecycle state determination.

**Marts** — final analytical tables consumed by the dashboard and AI agent:

| Model | What it contains |
|-------|-----------------|
| `dim_users` | User dimension with **SCD Type 2** — tracks plan changes and status transitions over time |
| `fct_events` | Enriched event fact table with session and user context |
| `fct_growth_accounting` | Monthly breakdown: new, retained, resurrected, and churned users |
| `fct_cohort_retention` | Month-over-month retention rates by signup cohort |
| `fct_conversion_funnel` | Step-by-step conversion rates through the user journey |

See [`docs/`](docs/) for the full entity-relationship diagram and data dictionary.

---

## Key Metrics

| Metric | What it answers |
|--------|----------------|
| **Monthly Active Users** | How big is our engaged user base? |
| **Retention Rate** | Are users coming back month over month? |
| **Churn Rate** | What percentage of users are we losing? |
| **Quick Ratio** | (New + Resurrected) / Churned — is the user base growing or shrinking? |
| **Activation Rate** | What % of signups complete a key action within 7 days? |
| **Feature Adoption** | Which features are actually being used? |

---

## Data Sources

| Source | Type | What it provides | Frequency |
|--------|------|-----------------|-----------|
| **DataExpert.io** | Platform export | User signups, logins, course completions, subscription changes | Daily |
| **GitHub API** | REST API | Repository events (stars, forks, issues, PRs) — for community health tracking | Every 6 hours |
| **Hacker News API** | Firebase API | Posts and comments — for community sentiment enrichment | Daily |

The pipeline is **source-agnostic** — dbt models expect a standardized event schema, so swapping or adding data sources only requires changes in the extraction layer.

---

## Tech Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| **Extraction** | Python, dlt | Lightweight, handles incremental loads and schema evolution |
| **Orchestration** | Airflow on Astronomer | Production-grade scheduling with monitoring and alerting |
| **Transformation** | dbt Core + Cosmos | Industry-standard modeling, testing, and documentation; Cosmos integrates dbt natively into Airflow |
| **Storage** | Snowflake | Scalable warehouse with built-in Cortex AI functions |
| **AI Agent** | Claude / GPT API | Text-to-SQL translation and natural language analytics |
| **MCP Server** | Python (mcp SDK) | Exposes warehouse as composable tools for any MCP client |
| **Frontend** | Streamlit, Plotly | Fast to build, easy to deploy, interactive charts |
| **CI/CD** | GitHub Actions | Automated linting, testing, and deployment on every PR |
| **Quality** | dbt tests, custom validators | Data validation at every stage of the pipeline |

---

## Quality Controls

**Data quality:**
- dbt schema tests on every model (`not_null`, `unique`, `accepted_values`, referential integrity)
- Custom dbt tests for business logic (e.g. a user cannot be both "new" and "churned" in the same period)
- Source freshness checks — pipeline alerts if source data is stale
- Row count anomaly detection — alerts if daily event volume deviates from expected range

**Code quality:**
- Python linting with `ruff`, SQL linting with `sqlfluff`
- Type checking with `mypy`
- GitHub Actions CI runs all checks on every pull request
- Pre-commit hooks for auto-formatting

---

## Project Structure

```
growthpulse/
├── extract/                    # Data extraction (APIs → Snowflake)
│   ├── sources/                # One module per data source
│   └── utils/                  # Snowflake loader, config helpers
├── dbt_project/                # dbt transformation layer
│   ├── models/
│   │   ├── staging/
│   │   ├── intermediate/
│   │   └── marts/
│   ├── snapshots/              # SCD Type 2
│   ├── macros/
│   ├── seeds/
│   └── tests/
├── airflow/                    # Orchestration
│   └── dags/
├── streamlit/                  # Frontend app
│   └── pages/
├── mcp_server/                 # MCP server for Claude Desktop
├── tests/                      # Python tests
├── docs/                       # Architecture diagrams, data dictionary
├── scripts/                    # Setup scripts (Snowflake init, etc.)
├── .github/workflows/          # CI/CD
├── .env.example
├── .gitignore
├── Makefile
├── pyproject.toml
├── LICENSE
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- Docker and Docker Compose (for local Airflow)
- A Snowflake account ([free 30-day trial](https://signup.snowflake.com/))
- An Anthropic or OpenAI API key

### Setup

```bash
# 1. Clone
git clone https://github.com/Balazs27/growthpulse.git
cd growthpulse

# 2. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate

# 3. Configure environment
cp .env.example .env
# Fill in your Snowflake credentials and API keys in .env

# 4. Install project dependencies
pip install -e ".[dev]"

# 5. Set up Snowflake
make setup-snowflake

# 6. Run the pipeline
make extract        # Pull data from sources → Snowflake
make transform      # Run dbt models
make dashboard      # Launch Streamlit app at localhost:8501
```

### dbt Setup Notes

The dbt project lives in [`dbt_project/`](dbt_project/). If you run dbt commands directly instead of `make transform` / `make test`, activate the venv and point dbt at the repo-local config:

```bash
cd dbt_project
source ../venv/bin/activate

export DBT_PROFILES_DIR='.'
export DBT_PROJECT_DIR='.'
export DBT_PARTIAL_PARSE='False'

# Also make sure Snowflake env vars are available, for example:
export STUDENT_SCHEMA='<your_schema>'
export SNOWFLAKE_USER='<your_user>'
export SNOWFLAKE_PASSWORD='<your_password>'

dbt debug
dbt run --select stg_github_events
dbt test --select stg_github_events
```

The first implemented dbt model is [`stg_github_events`](dbt_project/models/staging/github/stg_github_events.sql), backed by a raw Snowflake source definition in [`_sources.yml`](dbt_project/models/staging/github/_sources.yml).

### Optional: MCP Server

```bash
make mcp            # Start MCP server
# In Claude Desktop: Settings → MCP Servers → Add → localhost:8080
```

---

## Demo

<!-- TODO: Add screenshots and demo video as the project progresses -->

### KPI Dashboard
*Screenshot coming soon*

### AI Analyst Chat
*Screenshot coming soon*

### Cohort Retention Heatmap
*Screenshot coming soon*

**Demo video:** [Coming soon — will be linked here]

---

## Lessons Learned & Design Decisions

<!-- This section is where hiring managers learn HOW you think. Fill in as you build. -->

**Why dbt over raw SQL scripts?**
*Coming soon*

**Why SCD Type 2 for user dimensions?**
*Coming soon*

**Why both a Streamlit chatbot and a separate MCP server?**
*Coming soon*

**Text-to-SQL guardrails — preventing hallucinated queries:**
*Coming soon*

---

## Acknowledgments

Built as a capstone project for the [DataExpert.io AI Engineering Bootcamp](https://www.dataexpert.io/) (2026).

Special thanks to [Zach Wilson](https://www.linkedin.com/in/eczachly/) for the curriculum, mentorship, and for providing access to platform data that made this project possible.

---

## Contact

**Balazs** — [GitHub](https://github.com/Balazs27) · [LinkedIn](https://www.linkedin.com/in/balazs-illovai-448631247/)

If this project was useful or interesting to you, a ⭐ on the repo is always appreciated!
