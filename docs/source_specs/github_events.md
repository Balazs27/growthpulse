# GitHub Events API — Source Specification

> **Role in GrowthPulse:** Primary data source. GitHub contributor events are the foundation for growth accounting, cohort retention, and user lifecycle analysis.
>
> **Target repositories:** `kubernetes/kubernetes` (primary), plus sibling repos like `kubernetes/website` and `kubernetes/test-infra`. Optionally `huggingface/transformers` as a second org for cross-project comparison.

---

## Authentication

**Base URL:** `https://api.github.com`

**Token types:**
- **Classic PAT (recommended to start):** GitHub -> Settings -> Developer settings -> Personal access tokens -> Tokens (classic). No scopes needed for public data — the token itself unlocks higher rate limits. For private repo events, add `repo` scope. For org data, add `read:org`.
- **Fine-grained PAT:** Set repository access to "Public Repositories (read-only)", enable "Metadata" -> Read and "Events" -> Read permissions.

**Required headers:**
```python
HEADERS = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "X-GitHub-Api-Version": "2022-11-28"
}
```

**Environment variable:** `GITHUB_TOKEN` in `.env` (see `.env.example`).

---

## Rate Limits

| Authentication | Limit |
|---|---|
| Unauthenticated | 60 requests/hour (per IP) |
| PAT / OAuth token | 5,000 requests/hour (per user) |
| GitHub App installation | 5,000-12,500 requests/hour |
| GITHUB_TOKEN in Actions | 1,000 requests/hour (per repo) |

**Response headers to check:**
- `x-ratelimit-remaining` — requests left in current window
- `x-ratelimit-reset` — UTC epoch timestamp when the window resets

**Secondary rate limits (also enforced):**
- Max 100 concurrent requests
- 900 points per minute (GET = 1 point, mutations = 5 points)
- 90 seconds of CPU time per 60-second window

**Check without consuming a request:** `GET /rate_limit`

**Handling in Python:**
```python
def handle_rate_limit(response):
    remaining = int(response.headers.get("x-ratelimit-remaining", 1))
    if remaining == 0:
        reset_ts = int(response.headers.get("x-ratelimit-reset", 0))
        wait = max(reset_ts - int(time.time()), 0) + 5
        time.sleep(wait)
    return remaining
```

---

## Endpoints

```
GET /events                              # Global public event firehose
GET /repos/{owner}/{repo}/events         # All events in a specific repo
GET /orgs/{org}/events                   # All public events across an org
GET /users/{username}/events             # Events performed by a user
GET /users/{username}/events/public      # Public-only user events
GET /networks/{owner}/{repo}/events      # Events on a repo's network (includes forks)
GET /users/{username}/received_events    # Events received by a user
```

**Pagination:**
- `per_page`: max 100 events per page
- `page`: max 10 pages

### The 300-Event Ceiling (Critical)

Even with `per_page=100` and paginating through all 10 pages, **only 300 events are accessible per endpoint**. This covers at most the last ~30 days.

This means:
- The Events API is a **real-time monitoring tool**, NOT a historical data source
- You must **poll regularly** (at least daily) and store events incrementally
- For historical data beyond 30 days, use **GH Archive** (see below)

**Pagination implementation:**
```python
def fetch_all_events(endpoint, max_pages=10, per_page=100):
    all_events = []
    for page in range(1, max_pages + 1):
        resp = requests.get(
            f"{BASE_URL}{endpoint}",
            headers=HEADERS,
            params={"per_page": per_page, "page": page}
        )
        if resp.status_code == 200:
            events = resp.json()
            if not events:
                break
            all_events.extend(events)
            handle_rate_limit(resp)
            if 'rel="next"' not in resp.headers.get("Link", ""):
                break
        elif resp.status_code in (403, 429):
            handle_rate_limit(resp)
            break
        else:
            break
        time.sleep(0.5)
    return all_events
```

---

## Event Types and Product Analytics Mapping

The Events API recognizes 17 event types. Here's how each maps to product analytics:

| Event Type | What It Captures | Growth Accounting Mapping |
|---|---|---|
| **PushEvent** | Commits pushed to a branch | Active user signal |
| **PullRequestEvent** | PR opened, closed, merged, reopened | Engagement depth |
| **IssuesEvent** | Issue opened, closed, reopened | New user onboarding signal |
| **IssueCommentEvent** | Comment on issue or PR | Retention signal |
| **PullRequestReviewEvent** | Code review submitted | Power user signal |
| **PullRequestReviewCommentEvent** | Inline review comment | Power user signal |
| **WatchEvent** | User **stars** a repo (misleading name!) | Acquisition signal |
| **ForkEvent** | Repo forked | Activation signal |
| **CreateEvent** | Branch, tag, or repo created | Active user signal |
| **DeleteEvent** | Branch or tag deleted | Active user signal |
| **ReleaseEvent** | Release published | Feature release tracking |
| **CommitCommentEvent** | Comment on a commit | Engagement signal |
| **MemberEvent** | Collaborator added | Org growth signal |
| **GollumEvent** | Wiki page created or edited | Contribution diversity |
| **PublicEvent** | Private repo made public | — |
| **DiscussionEvent** | Discussion thread created | Community engagement |
| **SponsorshipEvent** | Sponsorship activity | Monetization signal |

**Important quirk:** `WatchEvent` fires when someone **stars** a repo, NOT when they subscribe to notifications. Historical naming bug.

### Growth Accounting Mapping

| Product Analytics Concept | GitHub Equivalent |
|---|---|
| **New user** | First-ever event by an actor on a repo |
| **Retained user** | Actor active in both current and previous period |
| **Resurrected user** | Actor active now but inactive in previous period |
| **Churned user** | Actor active in previous period but not current |
| **Power user** | Actor with PR reviews, merged PRs, issue management |
| **Casual user** | Actor with only stars or single comments |
| **Activation event** | First PR or issue (beyond just starring) |

---

## Event Object Structure

Common across all event types:

```json
{
  "id": "12345678901",
  "type": "PullRequestEvent",
  "actor": {
    "id": 583231,
    "login": "octocat",
    "display_login": "octocat",
    "avatar_url": "https://avatars.githubusercontent.com/u/583231?"
  },
  "repo": {
    "id": 1296269,
    "name": "kubernetes/kubernetes",
    "url": "https://api.github.com/repos/kubernetes/kubernetes"
  },
  "payload": {
    "action": "opened",
    "pull_request": { ... }
  },
  "org": {
    "id": 13629408,
    "login": "kubernetes"
  },
  "created_at": "2026-03-28T14:22:00Z"
}
```

**Key payload fields by event type:**
- **PullRequestEvent:** `payload.action` (opened/closed/merged), `payload.pull_request.title`, `payload.pull_request.merged`, `payload.pull_request.labels`
- **IssuesEvent:** `payload.action`, `payload.issue.title`, `payload.issue.labels`
- **PushEvent:** `payload.size` (number of commits), `payload.commits[].sha`, `payload.commits[].message`
- **IssueCommentEvent:** `payload.action`, `payload.comment.body`
- **WatchEvent:** `payload.action` (always "started")
- **ForkEvent:** `payload.forkee.full_name`
- **CreateEvent:** `payload.ref_type` (branch, tag, repository), `payload.ref`
- **ReleaseEvent:** `payload.release.tag_name`, `payload.release.name`, `payload.release.prerelease`

---

## Efficient Polling with ETags

The Events API supports conditional requests via `ETag` headers. When nothing has changed, the API returns `304 Not Modified` which **does NOT count against your rate limit**.

```python
def poll_events_with_etag(url, etag=None):
    headers = HEADERS.copy()
    if etag:
        headers["If-None-Match"] = etag

    resp = requests.get(url, headers=headers)
    new_etag = resp.headers.get("ETag")
    poll_interval = int(resp.headers.get("X-Poll-Interval", 60))

    if resp.status_code == 304:
        return [], new_etag, poll_interval  # No new events, no rate cost!
    elif resp.status_code == 200:
        return resp.json(), new_etag, poll_interval
    else:
        return [], new_etag, poll_interval
```

---

## Historical Data via GH Archive

The Events API only gives the last ~30 days. For historical data, use **GH Archive** (`gharchive.org`).

GH Archive records the entire public GitHub event timeline continuously since February 12, 2011, stored as hourly gzip-compressed newline-delimited JSON files.

**Direct download (one hour at a time):**
```
https://data.gharchive.org/{YYYY-MM-DD}-{H}.json.gz
```
Where `H` is 0-23 (hour of day).

**Download and filter for specific repos:**
```python
import gzip, json, requests

def download_gharchive_hour(date_str, hour, target_repos=None):
    url = f"https://data.gharchive.org/{date_str}-{hour}.json.gz"
    resp = requests.get(url, stream=True)
    if resp.status_code != 200:
        return []

    content = gzip.decompress(resp.content)
    events = []
    for line in content.decode("utf-8").strip().split("\n"):
        if not line:
            continue
        event = json.loads(line)
        if target_repos is None or event.get("repo", {}).get("name") in target_repos:
            events.append(event)
    return events
```

**Google BigQuery alternative (SQL-based, 1TB free/month):**

GH Archive data is available in BigQuery at `githubarchive.day.*`:

```sql
SELECT
  type,
  actor.login,
  repo.name,
  created_at,
  JSON_EXTRACT_SCALAR(payload, '$.action') as action
FROM `githubarchive.day.20250*`
WHERE repo.name = 'kubernetes/kubernetes'
  AND type IN ('PullRequestEvent', 'IssuesEvent', 'IssueCommentEvent',
               'PushEvent', 'WatchEvent', 'ForkEvent')
LIMIT 100000
```

---

## Recommended Repositories

### Tier 1 (Recommended)

**Kubernetes** (`kubernetes/kubernetes`) — Primary choice.
- ~121K stars, ~74,000 contributors from 7,800+ companies
- Formalized contributor ladder (member -> reviewer -> approver -> subproject owner) maps directly to product user segments
- SIG structure generates diverse event types
- CNCF DevStats benchmarks available for validation
- 80+ repos under the `kubernetes` org for cross-product engagement analysis
- Rich bot ecosystem adds interesting data cleaning challenges

**VS Code** (`microsoft/vscode`) — Strong alternative.
- ~170K stars, ~19,800 contributors
- Enormous peripheral contributor community alongside small core team mirrors SaaS engagement curves
- Best for statistical modeling due to sheer sample size

**Hugging Face Transformers** (`huggingface/transformers`) — AI-themed complementary source.
- ~140K stars, rapidly growing
- Many single-contribution PRs create excellent churn modeling data
- Most relevant to AI Engineering bootcamp theme

### Recommendation

Use `kubernetes/kubernetes` plus sibling repos (`kubernetes/website`, `kubernetes/test-infra`) as primary. Optionally complement with `huggingface/transformers` for different growth dynamics.

---

## Complete Pipeline Reference

A full working Python pipeline for fetching, parsing, and storing GitHub events is available in `extract/sources/github_events.py` (once implemented). The pipeline should:

1. Authenticate with `GITHUB_TOKEN` from `.env`
2. Fetch up to 300 events per repo endpoint (paginated)
3. Parse events into flat records suitable for Snowflake loading
4. Deduplicate by `event_id`
5. Save raw JSON for archival + load flat records to Snowflake via dlt
6. Handle rate limits gracefully (sleep until reset)
7. Use ETags for efficient polling in scheduled runs

**Flat record schema for parsed events:**

| Field | Type | Source |
|---|---|---|
| `event_id` | string | `event.id` |
| `type` | string | `event.type` |
| `actor_login` | string | `event.actor.login` |
| `actor_id` | integer | `event.actor.id` |
| `repo_name` | string | `event.repo.name` |
| `org_login` | string | `event.org.login` (nullable) |
| `created_at` | timestamp | `event.created_at` |
| `action` | string | `event.payload.action` (nullable) |
| Type-specific fields | varies | Extracted from `event.payload` per type |

---

## Error Handling

```python
def resilient_get(url, headers=None, max_retries=3, timeout=10):
    delay = 1
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 304:
                return None  # Not modified (ETag)
            if resp.status_code in (429, 403, 503):
                retry_after = int(resp.headers.get("Retry-After", delay))
                reset = resp.headers.get("x-ratelimit-reset")
                if reset:
                    retry_after = max(int(reset) - int(time.time()), 0) + 5
                time.sleep(retry_after)
                delay *= 2
                continue
        except requests.exceptions.Timeout:
            pass
        except requests.exceptions.ConnectionError:
            pass
        time.sleep(delay)
        delay *= 2
    return None
```

**Best practices:**
- Always check `x-ratelimit-remaining` after every response
- Use ETag-based conditional requests in polling loops (304 responses are free)
- Always set explicit `timeout` on requests
- Log failures but don't crash the pipeline

---

## Quick Start Checklist

- [ ] Create a GitHub PAT (no scopes needed for public data)
- [ ] Set `GITHUB_TOKEN` in `.env`
- [ ] Test: `curl -H "Authorization: Bearer $GITHUB_TOKEN" https://api.github.com/rate_limit`
- [ ] Verify 5,000 requests/hour rate limit in the response
