---
name: analytics-digest
description: Aggregate marketing queue state, account health alerts, outreach logs, and optional external site or Calendly metrics into a concise daily plain-English digest in marketing/state/metrics/. Use for the daily morning pulse or ad-hoc performance checks.
---

# Analytics Digest

Produces a short, plain-English daily report ("what changed and what needs attention") without requiring a custom tracking SDK.

## Data Sources

1. **Always included (local repo state):**
   - `marketing/state/logs/outreach.jsonl` (24-hour and rolling 7-day / 30-day sends, replies, bounces, complaints, blocks, opt-outs, demos)
   - `marketing/state/account-health.json` (enabled/disabled channels, daily cap usage)
   - `marketing/queue/{pending,approved,published,rejected}/` (backlog counts and recent rejection reasons)
2. **Optional external snapshot (`--external-metrics` JSON):**
   Export or pull lightweight counters from Google Search Console, GA4/PostHog, and Calendly into a JSON file with any subset of these keys:
   ```json
   {
     "site_visits_24h": 42,
     "site_visits_7d": 280,
     "gsc_clicks_7d": 31,
     "gsc_impressions_7d": 1420,
     "calendly_demos_7d": 2,
     "top_utm_sources": {"cold_email": 18, "reddit": 12}
   }
   ```

## Daily Workflow

Run from repository root:
```bash
python3 marketing/skills/analytics-digest/scripts/build_digest.py
```

With an external metrics snapshot:
```bash
python3 marketing/skills/analytics-digest/scripts/build_digest.py \
  --external-metrics marketing/state/metrics/external-latest.json
```

Output path: `marketing/state/metrics/YYYY-MM-DD-digest.md`.

## Output Structure

- **Summary:** 2 to 4 plain sentences covering sends, replies, demos, pending triage count, and any disabled channels.
- **Queue Snapshot:** Counts across `pending` (by channel), `approved`, `published`, and `rejected`.
- **Channel Performance (7d) & Health:** Table of sends, replies, bounces, blocks, and cap status.
- **Attention Needed:** Actionable bullets (tripped circuit-breakers, pending approval queue, top rejection reasons).
