# Claude Code Project Initialization Guide

I reviewed the official Anthropic documentation and Claude Code GitHub repository available on March 29, 2026, and compared it to this repo. The key insight from Anthropic's guidance is: **Claude Code performs best when it has layered, scoped context** -- a concise always-on `CLAUDE.md`, on-demand skills for domain knowledge, deterministic hooks for things that must always happen, and task-local docs that keep each conversation focused. Unlike Codex (which centers everything on `AGENTS.md` and `.codex/config.toml`), Claude Code has a richer extension model: CLAUDE.md, `.claude/rules/`, skills, custom subagents, hooks, MCP servers, and plugins -- each serving a distinct purpose.

This repo already has a solid foundation: `README.md` explains the product and architecture, `AGENTS.md` gives repo guidance (for Codex and other agents), `CLAUDE.md` gives Claude Code-specific project context, and `docs/GitHub_HackerNews_API_Research.md` captures critical source API constraints. The missing part is the operational layer that turns Claude Code from a helpful assistant into a reliable autonomous builder.

## What This Repo Has Today

| File | Purpose | Status |
|------|---------|--------|
| `README.md` | Product vision, architecture, data model, tech stack | Good |
| `AGENTS.md` | Generic agent instructions (Codex-oriented) | Good, but Claude Code reads `CLAUDE.md` not `AGENTS.md` |
| `CLAUDE.md` | Claude Code project context, commands, conventions | Good starting point, needs evolution |
| `docs/GitHub_HackerNews_API_Research.md` | API research for pipeline sources | Essential, but too large for a single doc |
| `docs/codex_project_initialization_guide.md` | Codex setup plan | Reference only, not Claude Code-specific |
| `Makefile` | Dev commands | Good |
| `pyproject.toml` | Dependencies, linting config | Good |

## Recommended Setup Plan

### 1. Make `CLAUDE.md` import `AGENTS.md` instead of duplicating content

Claude Code reads `CLAUDE.md`, not `AGENTS.md`. Right now the two files overlap. The fix is to make `CLAUDE.md` import `AGENTS.md` and add only Claude Code-specific additions on top.

**Why:** Anthropic's docs explicitly recommend this pattern: "If your repository already uses `AGENTS.md` for other coding agents, create a `CLAUDE.md` that imports it so both tools read the same instructions without duplicating them." This keeps a single source of truth for shared conventions while allowing Claude-specific overrides. It prevents the drift that happens when two files describe the same things differently.

**What to do:** Restructure `CLAUDE.md` to start with `@AGENTS.md`, then add Claude Code-specific sections (plan mode guidance, subagent preferences, verification commands).

---

### 2. Add `.claude/rules/` for path-specific conventions

Rules files are markdown files in `.claude/rules/` that load conditionally based on file path globs. Unlike `CLAUDE.md` (which loads every session), rules with `paths` frontmatter only load when Claude works with matching files. This saves context tokens and keeps instructions targeted.

**Why:** This project has very different concerns by area: Python extraction code, SQL dbt models, Streamlit UI code, MCP server code, and Airflow DAGs. Putting all conventions in `CLAUDE.md` would bloat it past the recommended ~200 lines. Path-specific rules mean Claude only sees dbt conventions when editing dbt models, only sees extraction patterns when working on pipelines, etc.

**What to create:**

| File | Paths | Content |
|------|-------|---------|
| `.claude/rules/python-extraction.md` | `extract/**/*.py` | dlt patterns, incremental load conventions, error handling, rate limiting, `.env` usage for API keys |
| `.claude/rules/dbt-models.md` | `dbt_project/**/*.sql`, `dbt_project/**/*.yml` | Naming conventions (`stg_*`, `int_*`, `dim_*`, `fct_*`), materialization choices, schema test requirements, Snowflake SQL dialect notes |
| `.claude/rules/streamlit.md` | `streamlit/**/*.py` | Plotly usage, page structure, caching patterns, how to connect to Snowflake |
| `.claude/rules/mcp-server.md` | `mcp_server/**/*.py` | MCP tool conventions, response format, Snowflake query safety |
| `.claude/rules/airflow.md` | `airflow/**/*.py` | DAG conventions, Cosmos/dbt integration patterns, scheduling |

**When:** Create these as you start implementing each area. Empty rules files have no value -- write them when you know the conventions.

---

### 3. Add `.claude/settings.json` with project-level hooks

Hooks are deterministic shell commands that run at specific lifecycle points. Unlike `CLAUDE.md` instructions (which Claude follows ~80% of the time), hooks execute 100% of the time. Anthropic's guidance is explicit: "if something must happen every time without exception, make it a hook."

**Why:** This project has strict requirements that must never be skipped: never commit secrets, always lint before claiming done, always run relevant tests. Advisory instructions in `CLAUDE.md` can be overlooked when context gets long. Hooks guarantee enforcement.

**What to configure:**

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "jq -r '.tool_input.file_path' | xargs ruff check --fix"
          }
        ]
      }
    ],
    "Notification": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "osascript -e 'display notification \"Claude Code needs your attention\" with title \"Claude Code\"'"
          }
        ]
      }
    ]
  }
}
```

Start minimal. Add hooks for:
- **Auto-format Python after edits** (ruff via `PostToolUse` on `Edit|Write`)
- **Notification when Claude needs input** (so you can multitask while Claude works)
- **Block writes to `.env`** (via `PreToolUse` on `Edit|Write` checking file path)

Add more hooks as real failure patterns emerge, not preemptively.

---

### 4. Split domain knowledge into task-local docs and skills

The combined GitHub/HN research doc is 55KB. That is far too large for Claude to consume in a single context window without degradation. Anthropic's guidance says skills are the right mechanism for domain knowledge that is only needed sometimes.

**Why:** Skills load on demand, not every session. When Claude is building the GitHub extraction pipeline, it needs the GitHub API spec but not the Hacker News spec. When it is building dbt models, it needs the data model contract but not the API specs at all. Splitting reduces context waste and improves instruction-following.

**What to create:**

**Task-local docs** (referenced from skills or `CLAUDE.md` via `@`):

| File | Content | Source |
|------|---------|--------|
| `docs/source_specs/github_events.md` | GitHub Events API: endpoints, auth, rate limits, event types, ETags, pagination, GH Archive | Split from `GitHub_HackerNews_API_Research.md` |
| `docs/source_specs/hackernews.md` | HN API: Firebase endpoints, Algolia search API, item types, polling strategy | Split from `GitHub_HackerNews_API_Research.md` |
| `docs/source_specs/dataexpert.md` | DataExpert.io: event schema, data format, access patterns | New, from README info + actual API exploration |
| `docs/data_model_contract.md` | Expected dbt model shapes: column names, types, grain, tests, SCD Type 2 rules for `dim_users` | New, derived from README's data model section |
| `docs/warehouse_setup.md` | Snowflake objects, roles, permissions, the setup SQL script's intent | New, from `scripts/setup_snowflake.sql` once written |
| `docs/mcp_server_contract.md` | MCP tool definitions, expected inputs/outputs, safety guardrails for text-to-SQL | New, from README's MCP section |
| `docs/dashboard_requirements.md` | Streamlit page specs, KPI definitions, chart types, user personas | New, from README's dashboard section |

**Skills** (`.claude/skills/`):

| Skill | Type | Why a skill instead of a doc |
|-------|------|------------------------------|
| `.claude/skills/build-extractor/SKILL.md` | Task workflow | Step-by-step instructions for building a new dlt extraction module, referencing source spec docs. Invoked with `/build-extractor github` |
| `.claude/skills/build-dbt-model/SKILL.md` | Task workflow | Instructions for adding a new dbt model at each layer, referencing the data model contract. Invoked with `/build-dbt-model fct_growth_accounting` |
| `.claude/skills/review-sql/SKILL.md` | Reference | SQL review checklist specific to Snowflake + dbt: idempotency, incremental logic, test coverage. Claude auto-loads when relevant |

**When:** Split the research doc now. Create skills and contract docs as you start each implementation phase.

---

### 5. Add `docs/testing_and_done.md` (the "definition of done")

**Why:** Anthropic's #1 best practice is "give Claude a way to verify its work." Without explicit verification criteria, Claude produces code that looks right but may not actually work. This project has multiple verification dimensions: Python tests, dbt tests, SQL linting, Python linting, and Snowflake connectivity. The agent needs to know exactly which checks to run for each type of change.

**What to include:**

| Change type | Required checks |
|-------------|----------------|
| New extraction module | `pytest tests/test_<source>.py -v`, `ruff check extract/`, verify Snowflake table populated (if dev env available) |
| New/modified dbt model | `dbt run --select <model>+`, `dbt test --select <model>+`, `sqlfluff lint dbt_project/models/<path>` |
| Streamlit change | `ruff check streamlit/`, manual visual check via `make dashboard`, screenshot if UI change |
| MCP server change | `pytest tests/test_mcp_*.py -v`, `ruff check mcp_server/` |
| Airflow DAG change | `python -c "import airflow; ..."` DAG parse check, `ruff check airflow/` |
| Any change | `ruff check .` must pass, no secrets in diff (`git diff --cached | grep -i "key\|secret\|password\|token"`) |

Reference this file from `CLAUDE.md` with `@docs/testing_and_done.md`.

---

### 6. Add custom subagents for specialized tasks

Custom subagents run in isolated context with their own tools and model. They prevent the main conversation from filling up with exploration output.

**Why:** This project has distinct specialist domains. A dbt model reviewer needs different expertise than a Python pipeline builder. Subagents let you define those specialists once and reuse them. Importantly, subagents with persistent memory accumulate project-specific learnings across sessions -- they get better over time.

**What to create:**

| Subagent | Tools | Model | Memory | Purpose |
|----------|-------|-------|--------|---------|
| `.claude/agents/sql-reviewer.md` | Read, Grep, Glob, Bash | sonnet | project | Review dbt models for correctness, test coverage, Snowflake best practices |
| `.claude/agents/pipeline-tester.md` | Read, Bash, Grep, Glob | inherit | project | Run extraction tests, verify data quality, check rate limiting |

**When:** Create these when you have enough code to review. Subagents for empty scaffolds have no value.

---

### 7. Add `.mcp.json` for shared MCP server configuration

**Why:** This project will eventually include an MCP server that other developers connect to via Claude Desktop. The `.mcp.json` file at the repo root makes MCP server configuration available to anyone working in the codebase automatically. Anthropic's docs say: "you can add servers to your `.mcp.json`, so that every engineer working on your repo can use these out of the box."

**What to configure:** Start with any MCP servers useful during development:
- Sentry (if using it for error tracking)
- A local Snowflake query tool (once the warehouse is set up)
- The project's own MCP server (for dogfooding)

**When:** After the MCP server is implemented and you have a dev Snowflake environment.

---

### 8. Add a `docs/roadmap.md` with sequencing guidance

**Why:** This repo is scaffold-first. Without sequencing guidance, Claude tends to invent missing pieces or implement in the wrong order. When you say "build the retention model," Claude needs to know that extraction must exist first, that staging models must exist before marts, and that certain tables are prerequisites for others. The Codex guide identified this same failure mode.

**What to include:**

```
Phase 1: Extraction layer (GitHub, HN, DataExpert pipelines)
Phase 2: dbt staging models (one per source)
Phase 3: dbt intermediate models (sessions, daily activity, lifecycle)
Phase 4: dbt mart models (dim_users, fct_events, fct_growth_accounting, fct_cohort_retention, fct_conversion_funnel)
Phase 5: Streamlit dashboard
Phase 6: MCP server
Phase 7: Airflow orchestration
Phase 8: CI/CD with GitHub Actions
```

For each phase: what is in scope, what is explicitly NOT in scope yet, and what the prerequisites are. Keep it short -- a few bullets per phase.

---

### 9. Add a "Lessons Learned" section to `CLAUDE.md`

**Why:** This is one of the highest-value patterns from both the OpenAI Codex cookbook and Anthropic's auto-memory system. Each time Claude makes a mistake that you correct, capture it as a permanent rule. Claude Code has auto-memory that does this automatically, but explicit rules in `CLAUDE.md` are more reliable (auto-memory is ~80% adherence, `CLAUDE.md` rules with emphasis are higher).

**How:** Add a section at the bottom of `CLAUDE.md`:

```markdown
## Lessons Learned
<!-- Add rules here when Claude repeats mistakes. Format: what to do, not what went wrong. -->
```

Populate it as real issues arise during development. Example entries might be:
- "IMPORTANT: Always use `dlt` for extraction, never raw `requests` + manual Snowflake inserts"
- "IMPORTANT: dbt models must use `ref()` for all cross-model references, never hardcoded table names"
- "Run `sqlfluff lint` on the specific file, not the entire models directory, for faster feedback"

---

## Priority Order

| Priority | Action | Status | Rationale |
|----------|--------|--------|-----------|
| 1 | Restructure `CLAUDE.md` to import `AGENTS.md` + add Lessons Learned section | ✅ Done | Single source of truth, immediate value for every session |
| 2 | Create `docs/roadmap.md` | ✅ Done | Prevents wrong-order implementation in a scaffold-first repo |
| 3 | Create `docs/testing_and_done.md` | ✅ Done | Verification is Anthropic's #1 best practice; without it Claude can't self-check |
| 4 | Split `GitHub_HackerNews_API_Research.md` into per-source specs | ✅ Done | Unblocks Phase 1 extraction work with focused context |
| 5 | Add `.claude/settings.json` with initial hooks | ✅ Done | Auto-formatting and notification hooks pay off from day one |
| 6 | Add `.claude/rules/` files as implementation begins | | Path-specific rules keep `CLAUDE.md` lean |
| 7 | Create skills for repeatable workflows (`/build-extractor`, `/build-dbt-model`) | | Standardizes how Claude builds each component |
| 8 | Create custom subagents for SQL review and pipeline testing | | Specialized reviewers with persistent memory |
| 9 | Add `.mcp.json` and dashboard/MCP contract docs | | Needed in later phases |

Items 1-5 are complete. The foundation is set: Claude Code now has a single source of truth (`CLAUDE.md` importing `AGENTS.md`), sequencing guidance (`roadmap.md`), verification criteria (`testing_and_done.md`), focused source specs (split from the 55KB monolith), and deterministic hooks (auto-lint, `.env` protection, notifications). Items 6-9 should be implemented as actual code starts being written -- they compound in value as code accumulates.

## Claude Code vs Codex: Key Differences

| Concern | Codex (OpenAI) | Claude Code (Anthropic) |
|---------|----------------|------------------------|
| Canonical agent file | `AGENTS.md` | `CLAUDE.md` (can import `AGENTS.md`) |
| Config file | `.codex/config.toml` | `.claude/settings.json` |
| Conditional instructions | Not supported | `.claude/rules/` with `paths` frontmatter |
| Reusable workflows | Not built-in | Skills (`.claude/skills/SKILL.md`) |
| Deterministic automation | Rules (sandboxed commands) | Hooks (shell commands on lifecycle events) |
| Isolated workers | Not built-in | Custom subagents (`.claude/agents/`) |
| External tool integration | Not built-in | MCP servers (`.mcp.json`) |
| Auto-learning | Not built-in | Auto-memory (`~/.claude/projects/*/memory/`) |
| Permission model | `approval_policy` in config | Permission modes + allowlists + sandbox |
| Context management | Manual | `/clear`, `/compact`, `/rewind`, checkpoints |

The biggest architectural difference: Claude Code has a richer extension model. Where Codex relies on a single `AGENTS.md` plus sandbox config, Claude Code layers always-on context (CLAUDE.md), conditional context (rules), on-demand context (skills), isolated execution (subagents), deterministic automation (hooks), and external services (MCP). Using the right mechanism for each concern is how you maximize Claude Code's effectiveness.

## Sources

- Best Practices for Claude Code: https://code.claude.com/docs/en/best-practices
- How Claude remembers your project (CLAUDE.md + auto memory): https://code.claude.com/docs/en/memory
- Extend Claude Code (features overview): https://code.claude.com/docs/en/features-overview
- Extend Claude with skills: https://code.claude.com/docs/en/skills
- Automate workflows with hooks: https://code.claude.com/docs/en/hooks-guide
- Create custom subagents: https://code.claude.com/docs/en/sub-agents
- Claude Code GitHub repository: https://github.com/anthropics/claude-code
- Claude Code advanced patterns webinar: https://www.anthropic.com/webinars/claude-code-advanced-patterns
- Enabling Claude Code to work more autonomously: https://www.anthropic.com/news/enabling-claude-code-to-work-more-autonomously
