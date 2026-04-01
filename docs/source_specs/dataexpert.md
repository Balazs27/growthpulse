# DataExpert.io — Source Specification

> **Role in GrowthPulse:** Potentially the primary data source. DataExpert.io is a real platform with real user engagement data — daily platform events from actual users. If access is granted, this becomes the most authentic data source for product analytics modeling.
>
> **Status: PENDING.** Access depends on approval from Zach Wilson (DataExpert.io founder). This file is a placeholder until data access is confirmed.

---

## What We Know (from README)

- **Data type:** Daily platform events (user interactions with the DataExpert.io learning platform)
- **Extraction frequency:** Daily
- **Target:** Snowflake raw tables via dlt pipeline

---

## What Needs to Be Determined (Once Access Is Granted)

- [ ] Event schema: what fields are available? (user_id, event_type, timestamp, etc.)
- [ ] Data format: API endpoint, CSV export, database dump, or other?
- [ ] Authentication method: API key, OAuth, or direct database access?
- [ ] Historical data availability: how far back does the data go?
- [ ] Volume: roughly how many events per day?
- [ ] PII considerations: is user data anonymized?
- [ ] Rate limits or access restrictions
- [ ] Refresh frequency: real-time, hourly, daily?

---

## Impact on Project Scope

**If access is granted:** DataExpert.io becomes the main (possibly only) data source. The project focuses on real SaaS product analytics with authentic user behavior data. GitHub and HN sources become optional enrichment.

**If access is not granted:** The project focuses on GitHub Events API as the primary source, with Hacker News as optional enrichment. Growth accounting models use GitHub contributor activity as a proxy for product user behavior.

---

## Next Steps

1. Await response from Zach Wilson
2. If approved: fill out this spec with actual schema, endpoints, and access details
3. If not approved: archive this file and proceed with GitHub + HackerNews sources
