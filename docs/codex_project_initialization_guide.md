# Codex Project Initialization Guide

I reviewed the current OpenAI guidance available on March 29, 2026, and compared it to this repo. The most important takeaway is this: Codex performs best with a strong repo harness, not with a huge one-off prompt. OpenAI's Codex guidance emphasizes concise durable instructions in `AGENTS.md`, repo-specific defaults in `.codex/config.toml`, tight approval/sandbox settings by default, and task-specific docs that `AGENTS.md` points to instead of trying to hold every detail itself. The `openai/openai-cookbook` repo's own `AGENTS.md` follows that pattern well: short repo guidance, commands, review expectations, and a "Recent Learnings" section that captures repeated mistakes.

This repo already has a strong starting base: `README.md` explains the product and target architecture, `AGENTS.md` gives generic repo guidance, `CLAUDE.md` gives agent-facing project context, and `docs/GitHub_HackerNews_API_Research.md` captures important source constraints. The missing part is the operational layer that tells a coding agent exactly how to work safely and consistently in this repo once implementation starts.

## Recommended Setup Plan

### 1. Make `AGENTS.md` the canonical agent contract.

Keep it short and practical. It should answer: what this repo is, which commands matter, what "done" means, what must never be changed casually, and which deeper docs to read first for each area. Keep `CLAUDE.md` as a thin mirror or pointer to the same source of truth.

Why: separate full instruction files drift over time; a single canonical contract reduces contradictions.

### 2. Add `.codex/config.toml` at repo level.

Start with repo-specific defaults like:

```toml
model = "<your preferred coding model>"
model_reasoning_effort = "medium"
approval_policy = "on-request"
sandbox_mode = "workspace-write"
web_search = "cached"
```

Why: OpenAI recommends repo-scoped config for durable behavior. Without it, agent quality varies by session, machine, and user defaults.

### 3. Do not aggressively whitelist commands yet.

If you later add Codex rules, only allow low-risk repetitive commands. Do not auto-allow `snowsql`, `dbt run`, extraction jobs, or anything that can mutate Snowflake or incur cost until you have a clearly isolated dev environment.

Why: this project touches a warehouse, credentials, and external APIs. Safety mistakes here are expensive.

### 4. Split domain knowledge into smaller task-local docs.

Add:

- `docs/warehouse_setup.md`
- `docs/data_model_contract.md`
- `docs/source_specs/github_events.md`
- `docs/source_specs/hackernews.md`
- `docs/source_specs/dataexpert.md`
- `docs/mcp_server_contract.md`
- `docs/dashboard_requirements.md`

Why: agents make fewer bad assumptions when the relevant spec is short and local. The combined GitHub/HN research doc is a good seed, but it will become easier for agents to use if split by source.

### 5. Add `docs/testing_and_done.md`.

Define required checks by area: extraction changes, dbt model changes, Streamlit changes, and MCP server changes. Spell out what the agent must run before claiming completion.

Why: OpenAI's Codex guidance is explicit that reliability comes from the full loop: implement, test, lint, verify, review.

### 6. Add `docs/code_review.md`.

Describe the review bar: what counts as a bug, what regressions to look for, how to review dbt SQL, how to review pipeline idempotency, and what to flag in analytics logic. Reference this file from `AGENTS.md`.

Why: Codex can follow repo-specific review instructions, and this sharply improves PR review quality.

### 7. Add `docs/roadmap.md` and `docs/plans/`.

Because this repo is scaffold-first, agents need sequencing guidance: what gets built first, what depends on what, and what is intentionally out of scope for the current phase.

Why: without a roadmap, agents tend to invent missing pieces or implement in the wrong order.

### 8. Add directory-local `AGENTS.md` files later.

Once code exists, add smaller local instruction files inside `extract/`, `dbt_project/`, `streamlit/`, and `mcp_server/`.

Why: OpenAI's guidance says more specific `AGENTS.md` closer to the work should override broader repo rules. This keeps the root file small and accurate.

### 9. Add a "Recent Learnings" section to the root `AGENTS.md`.

Each time an agent repeats a mistake, capture the fix as a short rule.

Why: this is one of the best patterns in `openai/openai-cookbook`'s `AGENTS.md`; it turns real mistakes into permanent repo memory.

## What To Prioritize First

1. `.codex/config.toml`
2. `docs/testing_and_done.md`
3. `docs/warehouse_setup.md`
4. Split the GitHub/Hacker News research into per-source specs
5. Tighten `AGENTS.md` so it routes agents to the right doc for each task

That order matters because the first failure mode in a scaffold-first repo is not "bad coding", it is "bad assumptions".

## Sources

- OpenAI Codex Best Practices: https://developers.openai.com/codex/learn/best-practices
- OpenAI Codex Config Basics: https://developers.openai.com/codex/config-basic
- OpenAI Codex Rules: https://developers.openai.com/codex/rules
- OpenAI Cookbook, GPT-5-Codex Prompting Guide: https://cookbook.openai.com/examples/gpt-5-codex_prompting_guide
- `openai/openai-cookbook` `AGENTS.md`: https://raw.githubusercontent.com/openai/openai-cookbook/main/AGENTS.md

I could not use the OpenAI docs MCP server in the current environment because it is not configured here, so the guidance above is based on the public OpenAI docs and cookbook pages directly.
