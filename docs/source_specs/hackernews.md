# Hacker News API — Source Specification

> **Role in GrowthPulse:** Secondary/enrichment data source. HN discussions provide external sentiment and community buzz signals that can be correlated with GitHub activity spikes (e.g., "When a project trends on HN, does contributor activity spike?").
>
> **Status:** Optional source. May not be used depending on final project scope.

---

## Two APIs Available

Hacker News exposes data through two independent APIs. Neither requires authentication.

| API | Base URL | Auth | Rate Limit | Best For |
|---|---|---|---|---|
| **Firebase** | `https://hacker-news.firebaseio.com/v0/` | None | No formal limit (be respectful) | Real-time monitoring, canonical item data |
| **Algolia** | `http://hn.algolia.com/api/v1` | None | 10,000 requests/hour per IP | Search by keyword/date, bulk topic collection |

---

## Firebase API (Real-Time)

### Story List Endpoints

Return arrays of integer item IDs:

| Endpoint | Max IDs | Description |
|---|---|---|
| `/v0/topstories.json` | 500 | Current top stories (HN algorithm ranked) |
| `/v0/newstories.json` | 500 | Newest stories |
| `/v0/beststories.json` | 500 | Highest scoring stories over time |
| `/v0/askstories.json` | 200 | "Ask HN" posts |
| `/v0/showstories.json` | 200 | "Show HN" posts |
| `/v0/jobstories.json` | 200 | Job postings |

### Individual Item Endpoint

```
GET /v0/item/{id}.json
```

All content types (stories, comments, jobs, polls) share this endpoint.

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

### User Profile Endpoint

```
GET /v0/user/{username}.json
```

Returns: `id` (username), `created` (Unix timestamp), `karma`, `about` (HTML bio), `submitted` (array of ALL item IDs ever posted).

### Utility Endpoints

```
GET /v0/maxitem.json    # Current highest item ID (for detecting new content)
GET /v0/updates.json    # Recently changed item and profile IDs
```

### Key Limitation

**No search or filtering capability.** To find stories about a topic, you must either scan items sequentially (impractical) or use the Algolia Search API.

**Comment trees require recursive fetching:** Get a story's `kids` array -> fetch each child -> get their `kids` -> repeat. A popular discussion can require hundreds of requests.

---

## Algolia Search API (Query Layer)

### Search Endpoints

| Endpoint | Sorting | Use Case |
|---|---|---|
| `/v1/search` | Relevance (favors points + comments) | Finding popular content about a topic |
| `/v1/search_by_date` | Newest first | Time-series analysis, recent discussions |

**Common parameters:**

| Parameter | Description | Example |
|---|---|---|
| `query` | Full-text search string | `data engineering` |
| `tags` | Comma-separated filters (AND logic) | `story,author_pg` |
| `numericFilters` | Numeric constraints | `points>50,created_at_i>1700000000` |
| `page` | Zero-indexed page | `0` |
| `hitsPerPage` | Results per page (max 1,000, default 20) | `100` |

**Available tags:**
- Content types: `story`, `comment`, `poll`, `show_hn`, `ask_hn`, `front_page`
- Author filter: `author_{username}`
- Story filter: `story_{id}` (get all comments on a specific story)
- OR logic with parentheses: `(story,comment)`

**Numeric filter fields:** `created_at_i` (Unix timestamp), `points` (score), `num_comments`

### The 1,000-Hit Pagination Limit (Critical)

Regardless of total matches, **only 1,000 hits are accessible per query**. Even paginating `page=0..9` at `hitsPerPage=100`, you get at most 1,000 results.

**Workaround: Time-window slicing.** Break the date range into chunks small enough that each returns under 1,000 hits, then deduplicate across windows.

```python
def collect_beyond_1000(query, tags="story", days=365, window_days=14):
    end = datetime.utcnow()
    start = end - timedelta(days=days)
    seen_ids = set()
    results = []
    current = start

    while current < end:
        window_end = min(current + timedelta(days=window_days), end)
        nf = f"created_at_i>{int(current.timestamp())},created_at_i<{int(window_end.timestamp())}"
        page = 0
        while True:
            data = search_hn_algolia(query, tags=tags, numeric_filters=nf,
                                      page=page, hits_per_page=100, by_date=True)
            hits = data.get("hits", [])
            if not hits:
                break
            for h in hits:
                if h["objectID"] not in seen_ids:
                    seen_ids.add(h["objectID"])
                    results.append(h)
            page += 1
            if page >= data.get("nbPages", 0):
                break
            time.sleep(0.4)
        current = window_end

    return results
```

### Algolia Item Detail Endpoint

```
GET /v1/items/{id}
```

Returns a story with its **entire nested comment tree in a single request**, eliminating recursive Firebase fetching.

### Search Result Schema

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

---

## Firebase vs Algolia Decision Framework

| Need | Firebase | Algolia |
|---|---|---|
| Search by keyword | No | Yes |
| Filter by date/score | No | Yes |
| Real-time front page monitoring | Yes | No |
| Authoritative current scores | Yes | Slightly delayed |
| Detect brand-new items | Yes (`/v0/maxitem.json`) | No |
| Bulk topic collection | No | Yes |
| Full comment tree in one request | No (recursive) | Yes (`/v1/items/{id}`) |
| User profile data | Yes (`/v0/user/{id}`) | No |

**Optimal pipeline strategy:**
1. **Discover** content via Algolia (search for topics)
2. **Enrich** with Firebase for canonical metadata (current scores, dead/deleted status)
3. **Monitor** in real-time via Firebase polling

---

## Cross-Source Analytics with GitHub

| Question | GitHub Data | HN Data |
|---|---|---|
| "When a project trends on HN, does GitHub activity spike?" | WatchEvent, ForkEvent counts | Story points, front_page tag |
| "Do HN discussions predict new contributor surges?" | New actor first events | Topic search volume over time |
| "What's the sentiment around a project's release?" | ReleaseEvent timestamps | Comments mentioning the project |

---

## Search Topics for GrowthPulse

```python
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
```

---

## Quick Start Checklist

- [ ] No setup needed! No auth required for either API
- [ ] Test Firebase: `curl https://hacker-news.firebaseio.com/v0/topstories.json | head`
- [ ] Test Algolia: `curl "http://hn.algolia.com/api/v1/search?query=data+engineering&tags=story"`
