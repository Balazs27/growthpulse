# GitHub Events API & Hacker News API — Data Pipeline Research

> **Purpose**: Reference document for building GrowthPulse capstone project data extraction pipelines.
> **Primary source**: GitHub Events API (user engagement/contributor activity)
> **Secondary source**: Hacker News API (external sentiment/discussion enrichment)
> **Target warehouse**: Snowflake → dbt transformation → AI query layer

---

## Table of Contents

1. [GitHub Events API](#1-github-events-api)
   - [Authentication Setup](#11-authentication-setup)
   - [Rate Limits](#12-rate-limits)
   - [Endpoints & The 300-Event Ceiling](#13-endpoints--the-300-event-ceiling)
   - [Event Types & Product Analytics Mapping](#14-event-types--product-analytics-mapping)
   - [Efficient Polling with ETags](#15-efficient-polling-with-etags)
   - [Historical Data via GH Archive](#16-historical-data-via-gh-archive)
   - [Recommended Repositories/Orgs](#17-recommended-repositoriesorgs)
   - [Complete Python Pipeline](#18-complete-python-pipeline)
2. [Hacker News API](#2-hacker-news-api)
   - [Firebase API (Real-Time)](#21-firebase-api-real-time)
   - [Algolia Search API (Query Layer)](#22-algolia-search-api-query-layer)
   - [Firebase vs Algolia Decision Framework](#23-firebase-vs-algolia-decision-framework)
   - [Complete Python Pipeline](#24-complete-python-pipeline)
3. [Shared Patterns](#3-shared-patterns)
   - [Error Handling & Retry Logic](#31-error-handling--retry-logic)
   - [Storage Strategy](#32-storage-strategy)
4. [Architecture Decisions for GrowthPulse](#4-architecture-decisions-for-growthpulse)

---

## 1. GitHub Events API

### 1.1 Authentication Setup

**Base URL**: `https://api.github.com`

**Two token types available:**

**Classic PAT (simpler, recommended for starting out):**
1. Go to GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)
2. Click "Generate new token"
3. Set expiration (90 days recommended for capstone timeline)
4. **Scopes needed for public data**: No scopes required — the token alone unlocks higher rate limits
5. For private repo events: select `repo` scope
6. For org data: add `read:org`

**Fine-grained PAT (newer, more secure):**
1. GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens
2. Set repository access to "Public Repositories (read-only)"
3. Set "Metadata" → Read permission
4. Set "Events" → Read permission (for private user event feeds)

**Using the token in Python:**

```python
import os
import requests

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
BASE_URL = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "X-GitHub-Api-Version": "2022-11-28"
}
```

**Environment variable setup:**
```bash
# Add to your .env file (NEVER commit this to git!)
GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# Or export in terminal
export GITHUB_TOKEN="ghp_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"
```

### 1.2 Rate Limits

| Authentication | Rate Limit |
|---|---|
| **Unauthenticated** | 60 requests/hour (per IP) |
| **PAT / OAuth token** | 5,000 requests/hour (per user) |
| **GitHub App installation** | 5,000–12,500 requests/hour (scales with repos) |
| **GITHUB_TOKEN in Actions** | 1,000 requests/hour (per repo) |

**Rate limit headers in every response:**
- `x-ratelimit-limit` — your total allowance
- `x-ratelimit-remaining` — requests left in current window
- `x-ratelimit-used` — requests consumed in current window
- `x-ratelimit-reset` — UTC epoch timestamp when the window resets

**Check rate limit status without consuming a request:**
```
GET /rate_limit
```

**Secondary rate limits (also enforced):**
- Max 100 concurrent requests
- 900 points per minute (GET = 1 point, mutations = 5 points)
- 90 seconds of CPU time per 60-second window

**Rate limit handling in Python:**
```python
import time

def handle_rate_limit(response):
    """Sleep until rate limit resets if exhausted."""
    remaining = int(response.headers.get("x-ratelimit-remaining", 1))
    if remaining == 0:
        reset_ts = int(response.headers.get("x-ratelimit-reset", 0))
        wait = max(reset_ts - int(time.time()), 0) + 5
        print(f"Rate limit hit — sleeping {wait}s until reset")
        time.sleep(wait)
    return remaining
```

### 1.3 Endpoints & The 300-Event Ceiling

**Available endpoints:**

```
GET /events                              # Global public event firehose
GET /repos/{owner}/{repo}/events         # All events in a specific repo
GET /orgs/{org}/events                   # All public events across an org
GET /users/{username}/events             # Events performed by a user
GET /users/{username}/events/public      # Public-only user events
GET /orgs/{org}/events                   # Public org events
GET /networks/{owner}/{repo}/events      # Events on a repo's network (includes forks)
GET /users/{username}/received_events    # Events received by a user
```

**Pagination parameters:**
- `per_page`: max **100** events per page
- `page`: max **10** pages

**⚠️ CRITICAL LIMITATION: The 300-Event Ceiling**

Even with `per_page=100` and paginating through all 10 pages, **only 300 events are accessible per endpoint**. This covers at most the **last 30 days** of activity.

This means:
- The Events API is a **real-time monitoring tool**, NOT a historical data source
- You need to **poll regularly** (at least daily) and store events incrementally
- For historical data beyond 30 days, use **GH Archive** (see section 1.6)

**Pagination implementation:**
```python
def fetch_all_events(endpoint, max_pages=10, per_page=100):
    """Paginate through up to 300 events from any endpoint."""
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
            # Check if there are more pages
            if 'rel="next"' not in resp.headers.get("Link", ""):
                break
        elif resp.status_code in (403, 429):
            handle_rate_limit(resp)
            break
        else:
            print(f"Error {resp.status_code}: {resp.text[:200]}")
            break
        time.sleep(0.5)  # Be respectful
    return all_events
```

### 1.4 Event Types & Product Analytics Mapping

**The Events API recognizes 17 event types.** Here's how each maps to product analytics concepts:

| Event Type | What It Captures | Product Analytics Signal | Growth Accounting Mapping |
|---|---|---|---|
| **PushEvent** | Commits pushed to a branch | Core contribution activity | Active user signal |
| **PullRequestEvent** | PR opened, closed, merged, reopened | Collaboration depth | Engagement depth |
| **IssuesEvent** | Issue opened, closed, reopened | Engagement/feedback | New user onboarding signal |
| **IssueCommentEvent** | Comment on issue or PR | Ongoing participation | Retention signal |
| **PullRequestReviewEvent** | Code review submitted | Deep engagement | Power user signal |
| **PullRequestReviewCommentEvent** | Inline review comment | Collaboration intensity | Power user signal |
| **WatchEvent** | User **stars** a repo (⚠️ misleading name!) | Discovery/awareness | Acquisition signal |
| **ForkEvent** | Repo forked | Intent to contribute | Activation signal |
| **CreateEvent** | Branch, tag, or repo created | Active development | Active user signal |
| **DeleteEvent** | Branch or tag deleted | Cleanup/maintenance | Active user signal |
| **ReleaseEvent** | Release published | Project milestones | Feature release tracking |
| **CommitCommentEvent** | Comment on a commit | Code discussion | Engagement signal |
| **MemberEvent** | Collaborator added | Team growth | Org growth signal |
| **GollumEvent** | Wiki page created or edited | Documentation | Contribution diversity |
| **PublicEvent** | Private repo made public | — | — |
| **DiscussionEvent** | Discussion thread created | Community dialogue | Community engagement |
| **SponsorshipEvent** | Sponsorship activity | Financial support | Monetization signal |

**⚠️ Important quirk:** `WatchEvent` fires when someone **stars** a repo, NOT when they subscribe to notifications. This is a historical naming bug in GitHub's API.

**Event object structure (common across all types):**
```json
{
  "id": "12345678901",
  "type": "PullRequestEvent",
  "actor": {
    "id": 583231,
    "login": "octocat",
    "display_login": "octocat",
    "avatar_url": "https://avatars.githubusercontent.com/u/583231?",
    "gravatar_id": ""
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

**The `payload` field varies by event type.** Key payload fields for analytics:

- **PullRequestEvent**: `payload.action` (opened/closed/merged), `payload.pull_request.title`, `payload.pull_request.merged`, `payload.pull_request.labels`
- **IssuesEvent**: `payload.action`, `payload.issue.title`, `payload.issue.labels`
- **PushEvent**: `payload.size` (number of commits), `payload.commits[].sha`, `payload.commits[].message`
- **IssueCommentEvent**: `payload.action`, `payload.comment.body`
- **WatchEvent**: `payload.action` (always "started")
- **ForkEvent**: `payload.forkee.full_name`

### 1.5 Efficient Polling with ETags

The Events API supports conditional requests via `ETag` headers. When nothing has changed, the API returns `304 Not Modified` which **does NOT count against your rate limit**.

```python
def poll_events_with_etag(url, etag=None):
    """
    Efficient polling using ETags.
    304 responses are FREE — they don't count against rate limit.
    """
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


def continuous_poll(endpoint, output_file, max_iterations=None):
    """
    Continuously poll an endpoint, accumulating new events.
    Uses ETags to avoid wasting rate limit on unchanged data.
    """
    import json
    
    etag = None
    seen_ids = set()
    all_events = []
    iteration = 0
    
    while max_iterations is None or iteration < max_iterations:
        url = f"{BASE_URL}{endpoint}?per_page=100"
        events, etag, poll_interval = poll_events_with_etag(url, etag)
        
        new_events = [e for e in events if e["id"] not in seen_ids]
        if new_events:
            for e in new_events:
                seen_ids.add(e["id"])
            all_events.extend(new_events)
            print(f"[{iteration}] Got {len(new_events)} new events (total: {len(all_events)})")
            
            # Save incrementally
            with open(output_file, "w") as f:
                json.dump(all_events, f, indent=2)
        else:
            print(f"[{iteration}] No new events")
        
        time.sleep(poll_interval)
        iteration += 1
    
    return all_events
```

### 1.6 Historical Data via GH Archive

**The Events API only gives you the last ~30 days.** For historical data, use **GH Archive** (`gharchive.org`).

GH Archive records the **entire public GitHub event timeline** continuously since **February 12, 2011**, stored as hourly gzip-compressed newline-delimited JSON files.

**Direct download (one hour at a time):**
```
https://data.gharchive.org/{YYYY-MM-DD}-{H}.json.gz
```
Where `H` is 0–23 (hour of day).

**Example: Download and filter events for a specific repo:**
```python
import gzip
import json
import requests

def download_gharchive_hour(date_str, hour, target_repos=None):
    """
    Download one hour of GitHub events from GH Archive.
    Optionally filter to specific repos.
    
    Args:
        date_str: "YYYY-MM-DD"
        hour: 0-23
        target_repos: set of "owner/repo" strings to filter, or None for all
    """
    url = f"https://data.gharchive.org/{date_str}-{hour}.json.gz"
    resp = requests.get(url, stream=True)
    if resp.status_code != 200:
        print(f"Failed to download {url}: {resp.status_code}")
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


def download_gharchive_day(date_str, target_repos=None):
    """Download all 24 hours for a given date."""
    all_events = []
    for hour in range(24):
        events = download_gharchive_hour(date_str, hour, target_repos)
        all_events.extend(events)
        print(f"  {date_str}-{hour}: {len(events)} events")
    return all_events


def download_gharchive_range(start_date, end_date, target_repos):
    """
    Download events for a date range.
    
    Args:
        start_date: datetime.date
        end_date: datetime.date
        target_repos: set of "owner/repo" strings
    """
    from datetime import timedelta
    
    all_events = []
    current = start_date
    while current <= end_date:
        date_str = current.strftime("%Y-%m-%d")
        print(f"Downloading {date_str}...")
        day_events = download_gharchive_day(date_str, target_repos)
        all_events.extend(day_events)
        print(f"  Total for {date_str}: {len(day_events)} events")
        current += timedelta(days=1)
    
    return all_events
```

**Google BigQuery alternative (SQL-based, 1TB free/month):**

GH Archive data is also available in BigQuery at `githubarchive.day.*`. This is extremely powerful for pulling years of filtered data without downloading massive files:

```sql
-- Example: All events for kubernetes/kubernetes in the last year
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

### 1.7 Recommended Repositories/Orgs

**For the richest product analytics modeling, these are the top recommendations:**

#### Tier 1: Best Overall (recommended)

**1. Kubernetes** (`kubernetes/kubernetes`)
- ~121K stars, ~74,000 contributors from 7,800+ companies
- **Why it's the best**: Formalized contributor ladder (member → reviewer → approver → subproject owner) maps directly to product user segments
- SIG (Special Interest Group) structure generates diverse event types
- CNCF DevStats already tracks new/episodic contributors — gives you validation benchmarks
- 80+ repos under the `kubernetes` org for cross-product engagement analysis
- **Rich bot ecosystem**: Automated labeling, PR approval workflows — adds interesting non-human event data

**2. VS Code** (`microsoft/vscode`)
- ~170K stars, ~19,800 contributors — highest of any GitHub repo
- **Why it works**: Enormous peripheral contributor community alongside small Microsoft core team mirrors SaaS user engagement curves perfectly
- Massive issue volume with rich triaging lifecycle data
- Best for statistical modeling due to sheer sample size

**3. Hugging Face Transformers** (`huggingface/transformers`)
- ~140K stars, rapidly growing due to AI boom
- **Why it works**: Constant new contributor acquisition — many submit a single model integration PR and leave — excellent churn modeling
- Ecosystem spans transformers, datasets, diffusers, accelerate — cross-product analysis
- **Most relevant to AI Engineering bootcamp theme**

#### Tier 2: Strong Alternatives

**4. LangChain** (`langchain-ai/langchain`)
- ~100K+ stars, ~3 years old
- Zero to 100K+ stars in ~1 year — ideal for studying hyper-growth acquisition dynamics
- Extreme contributor spectrum: core team to thousands of one-time integration contributors
- **Limitation**: Shorter history than Kubernetes

**5. Flutter** (`flutter/flutter`)
- ~170K stars, ~12,400 contributors
- Google employees + mobile developer community = contributor diversity
- Strong issue labeling with platform-specific tags

**6. Next.js** (`vercel/next.js`)
- ~130K+ stars, active community
- Good mix of Vercel employees and external contributors
- Web framework context is relatable for product analytics framing

#### My Recommendation for GrowthPulse

**Use Kubernetes as your primary org** (`kubernetes/kubernetes` plus a few sibling repos like `kubernetes/website`, `kubernetes/test-infra`). Reasons:
1. Largest contributor diversity = best growth accounting data
2. Existing CNCF DevStats benchmarks for validation
3. Enough history for meaningful cohort and retention analysis
4. Multiple repos under one org enables cross-product engagement modeling
5. Bot activity creates interesting data cleaning challenges (shows data engineering skill)

**Complement with Hugging Face Transformers** for a second data source that:
- Shows different growth dynamics (hyper-growth vs. mature)
- Is directly relevant to the AI Engineering bootcamp theme
- Has different contribution patterns (model integrations vs. infrastructure)

### 1.8 Complete Python Pipeline

```python
"""
GitHub Events API Pipeline for GrowthPulse
==========================================
Fetches events from target repos, parses them into flat records,
and saves as both JSON (raw) and CSV (tabular).

Usage:
    export GITHUB_TOKEN="ghp_your_token_here"
    python github_events_pipeline.py
"""

import requests
import json
import csv
import time
import os
from datetime import datetime
from collections import Counter


# --- Configuration ---
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
BASE_URL = "https://api.github.com"
HEADERS = {
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "X-GitHub-Api-Version": "2022-11-28"
}

# Target repositories for data collection
TARGET_REPOS = [
    ("kubernetes", "kubernetes"),
    ("kubernetes", "website"),
    ("huggingface", "transformers"),
]

# Output directory
OUTPUT_DIR = "data/raw/github"


# --- Rate Limit Handling ---
def handle_rate_limit(response):
    """Check rate limit headers and sleep if exhausted."""
    remaining = int(response.headers.get("x-ratelimit-remaining", 1))
    limit = int(response.headers.get("x-ratelimit-limit", 5000))
    
    if remaining == 0:
        reset_ts = int(response.headers.get("x-ratelimit-reset", 0))
        wait = max(reset_ts - int(time.time()), 0) + 5
        print(f"  ⚠️  Rate limit exhausted — sleeping {wait}s until reset")
        time.sleep(wait)
    elif remaining < 100:
        print(f"  ⚠️  Rate limit low: {remaining}/{limit} remaining")
    
    return remaining


# --- Event Fetching ---
def fetch_repo_events(owner, repo, max_pages=10, per_page=100):
    """
    Fetch up to 300 events from a repository.
    Returns list of raw event dicts.
    """
    all_events = []
    for page in range(1, max_pages + 1):
        resp = requests.get(
            f"{BASE_URL}/repos/{owner}/{repo}/events",
            headers=HEADERS,
            params={"per_page": per_page, "page": page}
        )
        
        if resp.status_code == 200:
            events = resp.json()
            if not events:
                break
            all_events.extend(events)
            handle_rate_limit(resp)
            
            # Check if there are more pages
            if 'rel="next"' not in resp.headers.get("Link", ""):
                break
        elif resp.status_code in (403, 429):
            handle_rate_limit(resp)
            break
        else:
            print(f"  Error {resp.status_code}: {resp.text[:200]}")
            break
        
        time.sleep(0.5)  # Respect secondary rate limits
    
    return all_events


def fetch_org_events(org, max_pages=10, per_page=100):
    """Fetch up to 300 events across an entire organization."""
    all_events = []
    for page in range(1, max_pages + 1):
        resp = requests.get(
            f"{BASE_URL}/orgs/{org}/events",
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
            print(f"  Error {resp.status_code}: {resp.text[:200]}")
            break
        
        time.sleep(0.5)
    
    return all_events


# --- Event Parsing ---
def parse_event(event):
    """
    Extract a flat record from a raw GitHub event.
    Suitable for CSV/tabular storage and downstream dbt modeling.
    """
    record = {
        "event_id": event["id"],
        "type": event["type"],
        "actor_login": event["actor"]["login"],
        "actor_id": event["actor"]["id"],
        "repo_name": event["repo"]["name"],
        "created_at": event["created_at"],
        "org_login": event.get("org", {}).get("login", ""),
    }
    
    payload = event.get("payload", {})
    record["action"] = payload.get("action", "")
    
    # Type-specific fields
    if event["type"] == "PullRequestEvent":
        pr = payload.get("pull_request", {})
        record["pr_title"] = pr.get("title", "")
        record["pr_state"] = pr.get("state", "")
        record["pr_merged"] = pr.get("merged", False)
        record["pr_number"] = pr.get("number", "")
        record["pr_additions"] = pr.get("additions", 0)
        record["pr_deletions"] = pr.get("deletions", 0)
        record["pr_changed_files"] = pr.get("changed_files", 0)
    
    elif event["type"] == "IssuesEvent":
        issue = payload.get("issue", {})
        record["issue_title"] = issue.get("title", "")
        record["issue_number"] = issue.get("number", "")
        record["issue_state"] = issue.get("state", "")
        labels = issue.get("labels", [])
        record["issue_labels"] = ",".join(l.get("name", "") for l in labels)
    
    elif event["type"] == "PushEvent":
        record["push_size"] = payload.get("size", 0)
        record["push_distinct_size"] = payload.get("distinct_size", 0)
        record["push_ref"] = payload.get("ref", "")
    
    elif event["type"] == "IssueCommentEvent":
        comment = payload.get("comment", {})
        record["comment_id"] = comment.get("id", "")
        # Store first 200 chars of comment for sentiment analysis later
        record["comment_body_preview"] = (comment.get("body", "") or "")[:200]
    
    elif event["type"] == "PullRequestReviewEvent":
        review = payload.get("review", {})
        record["review_state"] = review.get("state", "")  # approved, changes_requested, commented
    
    elif event["type"] == "WatchEvent":
        record["action"] = "starred"  # Clarify the misleading name
    
    elif event["type"] == "ForkEvent":
        forkee = payload.get("forkee", {})
        record["fork_full_name"] = forkee.get("full_name", "")
    
    elif event["type"] == "CreateEvent":
        record["create_ref_type"] = payload.get("ref_type", "")  # branch, tag, repository
        record["create_ref"] = payload.get("ref", "")
    
    elif event["type"] == "ReleaseEvent":
        release = payload.get("release", {})
        record["release_tag"] = release.get("tag_name", "")
        record["release_name"] = release.get("name", "")
        record["release_prerelease"] = release.get("prerelease", False)
    
    return record


# --- Storage ---
def save_events_json(events, filepath):
    """Save raw events as JSON (preserves full payload for reprocessing)."""
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w") as f:
        json.dump(events, f, indent=2)
    print(f"  Saved {len(events)} raw events to {filepath}")


def save_records_csv(records, filepath):
    """Save parsed records as CSV (flat, ready for warehouse loading)."""
    if not records:
        return
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    
    # Collect all possible keys across all records
    all_keys = sorted(set().union(*(r.keys() for r in records)))
    
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    print(f"  Saved {len(records)} parsed records to {filepath}")


# --- Main Pipeline ---
def run_pipeline():
    """Main entry point: fetch, parse, and save GitHub events."""
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    
    print("=" * 60)
    print(f"GitHub Events Pipeline — {timestamp}")
    print("=" * 60)
    
    # Check authentication
    rate_resp = requests.get(f"{BASE_URL}/rate_limit", headers=HEADERS)
    if rate_resp.status_code == 200:
        rate_data = rate_resp.json()
        remaining = rate_data["resources"]["core"]["remaining"]
        limit = rate_data["resources"]["core"]["limit"]
        print(f"Authenticated: {remaining}/{limit} requests remaining\n")
    else:
        print("⚠️  Authentication may have failed. Check your GITHUB_TOKEN.\n")
    
    all_events = []
    all_records = []
    
    for owner, repo in TARGET_REPOS:
        print(f"Fetching events for {owner}/{repo}...")
        events = fetch_repo_events(owner, repo)
        records = [parse_event(e) for e in events]
        
        all_events.extend(events)
        all_records.extend(records)
        
        # Save per-repo files
        save_events_json(events, f"{OUTPUT_DIR}/{owner}_{repo}_events_{timestamp}.json")
        save_records_csv(records, f"{OUTPUT_DIR}/{owner}_{repo}_events_{timestamp}.csv")
        
        # Summary
        type_counts = Counter(r["type"] for r in records)
        unique_actors = len(set(r["actor_login"] for r in records))
        print(f"  → {len(events)} events, {unique_actors} unique actors")
        print(f"  → Event types: {dict(type_counts.most_common(5))}")
        print()
    
    # Save combined files
    save_events_json(all_events, f"{OUTPUT_DIR}/all_events_{timestamp}.json")
    save_records_csv(all_records, f"{OUTPUT_DIR}/all_events_{timestamp}.csv")
    
    print("=" * 60)
    print(f"Pipeline complete! Total: {len(all_events)} events from {len(TARGET_REPOS)} repos")
    print(f"Files saved to: {OUTPUT_DIR}/")
    print("=" * 60)


if __name__ == "__main__":
    run_pipeline()
```

---

## 2. Hacker News API

### 2.1 Firebase API (Real-Time)

**Base URL**: `https://hacker-news.firebaseio.com/v0/`

**No authentication required** — no API keys, tokens, or registration needed.

**No formal rate limit** — Firebase infrastructure handles throttling for abusive patterns. Community consensus: hundreds to thousands of requests per hour work fine with 50–100ms delays between rapid sequential calls.

#### Story List Endpoints

These return arrays of integer item IDs:

| Endpoint | Max IDs | Description |
|---|---|---|
| `/v0/topstories.json` | 500 | Current top stories (HN algorithm ranked) |
| `/v0/newstories.json` | 500 | Newest stories |
| `/v0/beststories.json` | 500 | Highest scoring stories over time |
| `/v0/askstories.json` | 200 | "Ask HN" posts |
| `/v0/showstories.json` | 200 | "Show HN" posts |
| `/v0/jobstories.json` | 200 | Job postings |

#### Individual Item Endpoint

```
GET /v0/item/{id}.json
```

Returns a single item. ALL content types (stories, comments, jobs, polls) share this endpoint.

**Item schema:**

| Field | Type | Present On | Description |
|---|---|---|---|
| `id` | integer | All | Unique item ID |
| `type` | string | All | `"story"`, `"comment"`, `"job"`, `"poll"`, `"pollopt"` |
| `by` | string | All (if not deleted) | Author username |
| `time` | integer | All | Unix epoch seconds |
| `title` | string | Stories, jobs, polls | Item title |
| `url` | string | Link stories | External URL |
| `text` | string | Ask HN, comments, jobs | HTML body text |
| `score` | integer | Stories, polls | Upvote count |
| `descendants` | integer | Stories, polls | Total comment count |
| `kids` | array[int] | Items with children | Child comment IDs (ranked order) |
| `parent` | integer | Comments | Parent item ID |
| `deleted` | boolean | Deleted items | `true` if removed |
| `dead` | boolean | Flagged items | `true` if killed by moderators |

#### User Profile Endpoint

```
GET /v0/user/{username}.json
```

Returns: `id` (username), `created` (Unix timestamp), `karma`, `about` (HTML bio), `submitted` (array of ALL item IDs ever posted).

#### Utility Endpoints

```
GET /v0/maxitem.json    → Current highest item ID (for detecting new content)
GET /v0/updates.json    → Recently changed item and profile IDs
```

#### Key Limitation

**No search or filtering capability.** To find stories about "data engineering," you must either:
1. Scan items sequentially (impractical)
2. Use the **Algolia Search API** (recommended — see section 2.2)

**Comment trees require recursive fetching**: Get a story's `kids` array → fetch each child → get their `kids` → repeat. A popular discussion can require hundreds of requests.

### 2.2 Algolia Search API (Query Layer)

**Base URL**: `http://hn.algolia.com/api/v1`

**No authentication required.**

**Rate limit**: 10,000 requests per hour per IP (~2.7 requests/second sustained).

#### Search Endpoints

| Endpoint | Sorting | Use Case |
|---|---|---|
| `/v1/search` | Relevance (favors points + comments) | Finding popular content about a topic |
| `/v1/search_by_date` | Newest first | Time-series analysis, recent discussions |

Both endpoints accept the same parameters:

| Parameter | Description | Example |
|---|---|---|
| `query` | Full-text search string | `data engineering` |
| `tags` | Comma-separated filters (AND logic) | `story,author_pg` |
| `numericFilters` | Numeric constraints | `points>50,created_at_i>1700000000` |
| `page` | Zero-indexed page | `0` |
| `hitsPerPage` | Results per page (max 1,000, default 20) | `100` |

**Available tags:**
- Content types: `story`, `comment`, `poll`, `show_hn`, `ask_hn`, `front_page`
- Author filter: `author_{username}` (e.g., `author_pg`)
- Story filter: `story_{id}` (get all comments on a specific story)
- Use parentheses for OR: `(story,comment)` = stories OR comments

**Numeric filter operators:** `>`, `<`, `>=`, `<=`, `=`
- `created_at_i` — Unix timestamp
- `points` — Score/upvotes
- `num_comments` — Comment count

#### ⚠️ Critical: The 1,000-Hit Pagination Limit

Regardless of total matches, **only 1,000 hits are accessible per query** (Algolia's `paginationLimitedTo` ceiling). Even paginating with `page=0..9` at `hitsPerPage=100`, you get at most 1,000 results.

**Workaround: Time-window slicing** — Break the date range into small enough chunks that each returns under 1,000 hits, then deduplicate across windows.

#### Algolia Item Detail Endpoint

```
GET /v1/items/{id}
```

This is extremely powerful: it returns a story with its **entire nested comment tree in a single request**, eliminating the recursive Firebase fetching.

#### Search Result Schema

```json
{
  "objectID": "12345678",
  "title": "Show HN: My data engineering project",
  "url": "https://example.com",
  "author": "username",
  "points": 42,
  "num_comments": 15,
  "created_at": "2026-03-28T10:00:00Z",
  "created_at_i": 1774933200,
  "story_text": "HTML body for Ask HN / Show HN",
  "_tags": ["story", "author_username", "show_hn", "front_page"]
}
```

### 2.3 Firebase vs Algolia Decision Framework

| Need | Use Firebase | Use Algolia |
|---|---|---|
| Search by keyword | ❌ | ✅ |
| Filter by date/score | ❌ | ✅ |
| Real-time front page monitoring | ✅ | ❌ |
| Authoritative current scores | ✅ | ⚠️ (slightly delayed) |
| Detect brand-new items | ✅ (`/v0/maxitem.json`) | ❌ |
| Bulk topic collection | ❌ | ✅ |
| Full comment tree in one request | ❌ (recursive fetching) | ✅ (`/v1/items/{id}`) |
| User profile data | ✅ (`/v0/user/{id}`) | ❌ |

**Optimal pipeline strategy**: 
1. **Discover** content via Algolia (search for topics)
2. **Enrich** with Firebase for canonical metadata (current scores, dead/deleted status)
3. **Monitor** in real-time via Firebase polling

### 2.4 Complete Python Pipeline

```python
"""
Hacker News API Pipeline for GrowthPulse
=========================================
Fetches HN stories and comments about target topics using both
the Firebase API (real-time) and Algolia Search API (topic search).

No API keys required!

Usage:
    python hackernews_pipeline.py
"""

import requests
import json
import time
import os
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed


# --- Configuration ---
FIREBASE_BASE = "https://hacker-news.firebaseio.com/v0"
ALGOLIA_BASE = "http://hn.algolia.com/api/v1"
SESSION = requests.Session()  # Reuse TCP connections for speed

# Topics to track for GrowthPulse
SEARCH_TOPICS = [
    "data engineering",
    "dbt data build tool",
    "Snowflake data warehouse",
    "analytics engineering",
    "AI engineering",
    "LLM applications",
    "open source contributor",
    "kubernetes",
    "hugging face transformers",
    "MLOps machine learning operations",
]

OUTPUT_DIR = "data/raw/hackernews"


# --- Firebase API Functions ---
def hn_firebase_get(path, retries=3):
    """
    Fetch from HN Firebase API with retry logic.
    No auth needed!
    """
    for attempt in range(retries):
        try:
            resp = SESSION.get(f"{FIREBASE_BASE}/{path}", timeout=10)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (429, 503):
                time.sleep(2 ** attempt)
                continue
        except requests.exceptions.RequestException:
            time.sleep(2 ** attempt)
    return None


def fetch_top_stories(limit=100):
    """Fetch current top stories with full details (concurrent)."""
    ids = hn_firebase_get("topstories.json") or []
    ids = ids[:limit]
    
    stories = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(hn_firebase_get, f"item/{sid}.json"): sid for sid in ids}
        for future in as_completed(futures):
            item = future.result()
            if item and item.get("type") == "story":
                stories.append(item)
    
    # Restore original ranking order
    id_map = {s["id"]: s for s in stories}
    return [id_map[sid] for sid in ids if sid in id_map]


def fetch_new_stories(limit=100):
    """Fetch newest stories with full details."""
    ids = hn_firebase_get("newstories.json") or []
    ids = ids[:limit]
    
    stories = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(hn_firebase_get, f"item/{sid}.json"): sid for sid in ids}
        for future in as_completed(futures):
            item = future.result()
            if item and item.get("type") == "story":
                stories.append(item)
    
    return stories


def fetch_comment_tree(item_id, max_depth=2, depth=0):
    """
    Recursively fetch a comment tree with depth limiting.
    Be careful with depth — popular stories can have 500+ comments!
    """
    item = hn_firebase_get(f"item/{item_id}.json")
    if not item:
        return None
    
    item["children"] = []
    if depth < max_depth:
        kid_ids = item.get("kids", [])[:15]  # Limit children per level
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = {
                pool.submit(fetch_comment_tree, kid, max_depth, depth + 1): kid
                for kid in kid_ids
            }
            for future in as_completed(futures):
                child = future.result()
                if child:
                    item["children"].append(child)
    
    return item


def fetch_user_profile(username):
    """Fetch a HN user profile."""
    return hn_firebase_get(f"user/{username}.json")


# --- Algolia Search Functions ---
def search_hn_algolia(query, tags=None, numeric_filters=None, 
                       page=0, hits_per_page=100, by_date=False):
    """
    Execute a single Algolia HN search.
    Returns the full API response with hits, nbHits, nbPages, etc.
    """
    url = f"{ALGOLIA_BASE}/search_by_date" if by_date else f"{ALGOLIA_BASE}/search"
    params = {
        "query": query,
        "page": page,
        "hitsPerPage": min(hits_per_page, 1000)
    }
    if tags:
        params["tags"] = tags
    if numeric_filters:
        params["numericFilters"] = numeric_filters
    
    resp = requests.get(url, params=params, timeout=30)
    
    if resp.status_code == 429:
        print("  Algolia rate limit hit — waiting 60s")
        time.sleep(60)
        return search_hn_algolia(query, tags, numeric_filters, page, hits_per_page, by_date)
    
    resp.raise_for_status()
    return resp.json()


def search_stories_by_topic(topic, days_back=180, min_points=5, max_results=500):
    """
    Search for stories about a topic within a time window.
    Paginates up to the 1,000-hit Algolia limit.
    """
    cutoff = int((datetime.utcnow() - timedelta(days=days_back)).timestamp())
    numeric_filters = f"created_at_i>{cutoff},points>{min_points}"
    
    all_hits = []
    page = 0
    
    while len(all_hits) < max_results:
        data = search_hn_algolia(
            topic, 
            tags="story", 
            numeric_filters=numeric_filters,
            page=page, 
            hits_per_page=100, 
            by_date=True
        )
        
        hits = data.get("hits", [])
        if not hits:
            break
        
        all_hits.extend(hits)
        page += 1
        
        if page >= data.get("nbPages", 0):
            break
        
        time.sleep(0.4)  # Respect rate limits
    
    return all_hits[:max_results]


def search_comments_by_topic(topic, days_back=180, max_results=500):
    """Search for comments about a topic."""
    cutoff = int((datetime.utcnow() - timedelta(days=days_back)).timestamp())
    numeric_filters = f"created_at_i>{cutoff}"
    
    all_hits = []
    page = 0
    
    while len(all_hits) < max_results:
        data = search_hn_algolia(
            topic,
            tags="comment",
            numeric_filters=numeric_filters,
            page=page,
            hits_per_page=100,
            by_date=True
        )
        
        hits = data.get("hits", [])
        if not hits:
            break
        
        all_hits.extend(hits)
        page += 1
        
        if page >= data.get("nbPages", 0):
            break
        
        time.sleep(0.4)
    
    return all_hits[:max_results]


def collect_beyond_1000(query, tags="story", days=365, window_days=14, 
                         extra_filters=None):
    """
    Time-window slicing to bypass Algolia's 1,000-hit pagination limit.
    Breaks the date range into chunks small enough that each returns <1,000 hits.
    """
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    seen_ids = set()
    results = []
    current = start
    
    while current < end:
        window_end = min(current + timedelta(days=window_days), end)
        nf = f"created_at_i>{int(current.timestamp())},created_at_i<{int(window_end.timestamp())}"
        if extra_filters:
            nf += f",{extra_filters}"
        
        page = 0
        window_hits = 0
        while True:
            data = search_hn_algolia(
                query, tags=tags, numeric_filters=nf,
                page=page, hits_per_page=100, by_date=True
            )
            hits = data.get("hits", [])
            if not hits:
                break
            
            for h in hits:
                if h["objectID"] not in seen_ids:
                    seen_ids.add(h["objectID"])
                    results.append(h)
                    window_hits += 1
            
            page += 1
            if page >= data.get("nbPages", 0):
                break
            time.sleep(0.4)
        
        window_str = f"{current.strftime('%Y-%m-%d')} → {window_end.strftime('%Y-%m-%d')}"
        print(f"  Window {window_str}: {window_hits} new hits")
        
        # If we hit near 1,000, the window is too large — could shrink it
        if window_hits >= 950:
            print(f"  ⚠️  Window near limit — consider smaller window_days")
        
        current = window_end
    
    return results


# --- Record Parsing ---
def parse_algolia_story(hit):
    """Parse an Algolia search result into a flat record."""
    return {
        "hn_id": hit.get("objectID", ""),
        "title": hit.get("title", ""),
        "url": hit.get("url", ""),
        "author": hit.get("author", ""),
        "points": hit.get("points", 0),
        "num_comments": hit.get("num_comments", 0),
        "created_at": hit.get("created_at", ""),
        "created_at_unix": hit.get("created_at_i", 0),
        "story_text": (hit.get("story_text", "") or "")[:500],  # Preview
        "tags": ",".join(hit.get("_tags", [])),
        "source": "algolia_search",
    }


def parse_algolia_comment(hit):
    """Parse an Algolia comment result into a flat record."""
    return {
        "hn_id": hit.get("objectID", ""),
        "parent_id": hit.get("parent_id", ""),
        "story_id": hit.get("story_id", ""),
        "story_title": hit.get("story_title", ""),
        "author": hit.get("author", ""),
        "comment_text": (hit.get("comment_text", "") or "")[:500],
        "created_at": hit.get("created_at", ""),
        "created_at_unix": hit.get("created_at_i", 0),
        "points": hit.get("points"),  # Usually null for comments
        "source": "algolia_search",
    }


def parse_firebase_story(item):
    """Parse a Firebase API story into a flat record."""
    return {
        "hn_id": str(item.get("id", "")),
        "title": item.get("title", ""),
        "url": item.get("url", ""),
        "author": item.get("by", ""),
        "points": item.get("score", 0),
        "num_comments": item.get("descendants", 0),
        "created_at_unix": item.get("time", 0),
        "created_at": datetime.utcfromtimestamp(item.get("time", 0)).isoformat() + "Z",
        "type": item.get("type", ""),
        "dead": item.get("dead", False),
        "deleted": item.get("deleted", False),
        "num_children": len(item.get("kids", [])),
        "source": "firebase",
    }


# --- Storage ---
def save_json(data, filepath):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)
    print(f"  Saved {len(data)} items to {filepath}")


def save_csv(records, filepath):
    if not records:
        return
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    all_keys = sorted(set().union(*(r.keys() for r in records)))
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=all_keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)
    print(f"  Saved {len(records)} records to {filepath}")


# --- Main Pipeline ---
def run_pipeline():
    """Main entry point for HN data collection."""
    import csv
    
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    
    print("=" * 60)
    print(f"Hacker News Pipeline — {timestamp}")
    print("=" * 60)
    
    # --- Part 1: Firebase — Current front page snapshot ---
    print("\n📰 Fetching current top stories (Firebase)...")
    top_stories = fetch_top_stories(limit=50)
    top_records = [parse_firebase_story(s) for s in top_stories]
    save_json(top_stories, f"{OUTPUT_DIR}/firebase_top_stories_{timestamp}.json")
    save_csv(top_records, f"{OUTPUT_DIR}/firebase_top_stories_{timestamp}.csv")
    print(f"  → {len(top_stories)} top stories fetched")
    
    # --- Part 2: Algolia — Topic-based search ---
    print("\n🔍 Searching for topic-based stories (Algolia)...")
    all_story_hits = []
    all_comment_hits = []
    
    for topic in SEARCH_TOPICS:
        print(f"\n  Searching: '{topic}'...")
        
        # Stories
        story_hits = search_stories_by_topic(topic, days_back=180, min_points=3, max_results=200)
        all_story_hits.extend(story_hits)
        print(f"    Stories found: {len(story_hits)}")
        
        # Comments
        comment_hits = search_comments_by_topic(topic, days_back=90, max_results=100)
        all_comment_hits.extend(comment_hits)
        print(f"    Comments found: {len(comment_hits)}")
        
        time.sleep(1)  # Pause between topics
    
    # Deduplicate
    seen_story_ids = set()
    unique_stories = []
    for h in all_story_hits:
        if h["objectID"] not in seen_story_ids:
            seen_story_ids.add(h["objectID"])
            unique_stories.append(h)
    
    seen_comment_ids = set()
    unique_comments = []
    for h in all_comment_hits:
        if h["objectID"] not in seen_comment_ids:
            seen_comment_ids.add(h["objectID"])
            unique_comments.append(h)
    
    story_records = [parse_algolia_story(h) for h in unique_stories]
    comment_records = [parse_algolia_comment(h) for h in unique_comments]
    
    save_json(unique_stories, f"{OUTPUT_DIR}/algolia_stories_{timestamp}.json")
    save_csv(story_records, f"{OUTPUT_DIR}/algolia_stories_{timestamp}.csv")
    save_json(unique_comments, f"{OUTPUT_DIR}/algolia_comments_{timestamp}.json")
    save_csv(comment_records, f"{OUTPUT_DIR}/algolia_comments_{timestamp}.csv")
    
    # --- Summary ---
    print("\n" + "=" * 60)
    print(f"Pipeline complete!")
    print(f"  Firebase top stories: {len(top_stories)}")
    print(f"  Algolia stories (deduplicated): {len(unique_stories)}")
    print(f"  Algolia comments (deduplicated): {len(unique_comments)}")
    unique_authors = set()
    for r in story_records:
        unique_authors.add(r["author"])
    for r in comment_records:
        unique_authors.add(r["author"])
    print(f"  Unique authors across all data: {len(unique_authors)}")
    print(f"  Files saved to: {OUTPUT_DIR}/")
    print("=" * 60)


if __name__ == "__main__":
    run_pipeline()
```

---

## 3. Shared Patterns

### 3.1 Error Handling & Retry Logic

Both APIs benefit from the same defensive coding pattern:

```python
import time
import requests


def resilient_get(url, headers=None, max_retries=3, timeout=10):
    """
    Universal retry wrapper with exponential backoff.
    Works for both GitHub API and HN Firebase/Algolia.
    """
    delay = 1
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            
            if resp.status_code == 200:
                return resp.json()
            
            if resp.status_code == 304:
                return None  # Not modified (GitHub ETag)
            
            if resp.status_code in (429, 403, 503):
                # Check for GitHub-specific rate limit reset
                retry_after = int(resp.headers.get("Retry-After", delay))
                reset = resp.headers.get("x-ratelimit-reset")
                if reset:
                    retry_after = max(int(reset) - int(time.time()), 0) + 5
                
                print(f"Rate limited — waiting {retry_after}s (attempt {attempt + 1})")
                time.sleep(retry_after)
                delay *= 2
                continue
            
            print(f"HTTP {resp.status_code} on {url}")
            
        except requests.exceptions.Timeout:
            print(f"Timeout on attempt {attempt + 1}")
        except requests.exceptions.ConnectionError:
            print(f"Connection error on attempt {attempt + 1}")
        
        time.sleep(delay)
        delay *= 2
    
    return None
```

**Best practices:**
- **GitHub**: Always check `x-ratelimit-remaining` after every response. Use `ETag`-based conditional requests in polling loops — `304` responses are free.
- **Hacker News**: Use `requests.Session()` to reuse TCP connections (significant speedup). Use `ThreadPoolExecutor` with 10–20 workers for batch item retrieval.
- **Both**: Always set explicit `timeout` on requests. Log failures but don't crash the pipeline.

### 3.2 Storage Strategy

| Format | Use Case | Pros | Cons |
|---|---|---|---|
| **JSON** | Raw archival, nested comment trees | Preserves full structure, easy to reprocess | Large files, not tabular |
| **CSV** | Flat event records → warehouse loading | Easy pandas/dbt/Snowflake import | Loses nested structure |
| **JSONL** (newline-delimited JSON) | Streaming/incremental storage | Append-friendly, one record per line | Still needs parsing for tabular use |
| **SQLite** | Local analysis | SQL queries without a server | Single-user, not production |
| **Direct Snowflake COPY** | Production pipeline | Skip intermediate files | Requires Snowflake connection |

**Recommended approach for GrowthPulse:**
1. Save raw JSON for archival and reprocessing
2. Parse to CSV for initial exploration and loading
3. In production: load directly to Snowflake raw tables via `COPY INTO` or Snowflake connector

---

## 4. Architecture Decisions for GrowthPulse

### Data Source Combination Strategy

```
┌─────────────────────────────┐    ┌──────────────────────────────┐
│   GitHub Events API         │    │   Hacker News Algolia API    │
│   (Primary Source)          │    │   (Secondary Source)         │
│                             │    │                              │
│   • Contributor events      │    │   • Topic discussions        │
│   • PRs, issues, stars      │    │   • Community sentiment      │
│   • Fork activity           │    │   • Technology trends        │
│   • Code review patterns    │    │   • Cross-source correlation │
│                             │    │                              │
│   Repos: kubernetes,        │    │   Topics: data engineering,  │
│   huggingface/transformers  │    │   kubernetes, AI, MLOps      │
└──────────┬──────────────────┘    └──────────────┬───────────────┘
           │                                       │
           └───────────────┬───────────────────────┘
                           │
                   ┌───────▼──────────┐
                   │  Snowflake RAW   │
                   │  (Landing Zone)  │
                   └───────┬──────────┘
                           │
                   ┌───────▼──────────┐
                   │  dbt Transform   │
                   │  staging → marts │
                   └───────┬──────────┘
                           │
                   ┌───────▼──────────┐
                   │  Analytics Layer │
                   │  Growth Acctg,   │
                   │  Cohort Analysis │
                   └───────┬──────────┘
                           │
              ┌────────────┴────────────┐
              │                         │
      ┌───────▼────────┐       ┌───────▼────────┐
      │  Streamlit App │       │  MCP Server    │
      │  (Executives)  │       │  (Analysts)    │
      └────────────────┘       └────────────────┘
```

### Growth Accounting Mapping

For GitHub contributor data, the growth accounting framework maps as:

| Product Analytics Concept | GitHub Equivalent |
|---|---|
| **New user** | First-ever event by an actor on a repo |
| **Retained user** | Actor active in both current and previous period |
| **Resurrected user** | Actor active now but inactive in previous period |
| **Churned user** | Actor active in previous period but not current |
| **Power user** | Actor with PR reviews, merged PRs, issue management |
| **Casual user** | Actor with only stars or single comments |
| **Activation event** | First PR or issue (beyond just starring) |

### Cross-Source Analytics Opportunities

| Question | GitHub Data | HN Data |
|---|---|---|
| "When a project trends on HN, does GitHub activity spike?" | WatchEvent, ForkEvent counts | Story points, front_page tag |
| "Do HN discussions predict new contributor surges?" | New actor first events | Topic search volume over time |
| "What's the sentiment around a project's release?" | ReleaseEvent timestamps | Comments mentioning the project |
| "How does community discussion affect contributor retention?" | Cohort retention rates | Discussion frequency over time |

---

## Quick Start Checklist

### GitHub API Setup
- [ ] Create a GitHub account (if you don't have one)
- [ ] Go to Settings → Developer settings → Personal access tokens → Tokens (classic)
- [ ] Generate a new token (no scopes needed for public data)
- [ ] Set `GITHUB_TOKEN` environment variable
- [ ] Test with: `curl -H "Authorization: Bearer $GITHUB_TOKEN" https://api.github.com/rate_limit`

### Hacker News API Setup
- [ ] Nothing! No auth needed
- [ ] Test Firebase: `curl https://hacker-news.firebaseio.com/v0/topstories.json | head`
- [ ] Test Algolia: `curl "http://hn.algolia.com/api/v1/search?query=data+engineering&tags=story"`

### Python Environment
- [ ] `pip install requests` (likely already installed)
- [ ] Create `data/raw/github/` and `data/raw/hackernews/` directories
- [ ] Add `data/` and `.env` to `.gitignore`
- [ ] Run GitHub pipeline: `python github_events_pipeline.py`
- [ ] Run HN pipeline: `python hackernews_pipeline.py`
- [ ] Inspect output CSV/JSON files
- [ ] Decide: Is there enough data for growth accounting? Adjust repos/topics if needed