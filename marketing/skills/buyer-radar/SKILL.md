---
name: buyer-radar
description: Scan Reddit, X, Threads, and Facebook groups daily for high-intent car rental and Turo host conversations, deduplicate seen URLs, and write value-first reply drafts to marketing/queue/pending/. Use for daily community listening, buyer-intent discovery, and drafting approve-first social replies.
---

# Buyer Radar

Surfaces live community conversations where target buyers discuss problems solved by `carsharingwhitelabel.com`, then stages value-first drafts for human approval.

## Required Context

Read before running:
- `marketing/context/product-brief.md`
- `marketing/context/icp-and-voice.md`
- `marketing/context/competitors.md`
- `marketing/context/sources.yaml`
- `marketing/state/account-health.json`

## Daily Workflow

```text
Task Progress:
- [ ] Step 1: Check enabled channels and remaining headroom in account-health.json
- [ ] Step 2: Search target communities using queries in sources.yaml
- [ ] Step 3: Score each thread for buyer intent (1 to 5) and skip score < 3
- [ ] Step 4: Draft value-first replies and stage them in queue/pending/<channel>/
```

### Step 1: Check channel headroom
Skip any channel marked `enabled: false` in `marketing/state/account-health.json`.

### Step 2: Discover threads
Use `search_web` or OpenClaw browser search across the queries and subreddits in `marketing/context/sources.yaml`:
- Prefer threads posted within the last 24 to 48 hours.
- Before drafting, check whether a URL was already processed:
  ```bash
  python3 marketing/skills/buyer-radar/scripts/draft_catch.py check-seen \
    --url "https://www.reddit.com/r/turo/comments/example"
  ```

### Step 3: Score intent (1 to 5)
- **5:** Explicitly asking for a Turo alternative, white-label car-sharing app, or rental booking software.
- **4:** Discussing going off-platform, building a private rental site, or escaping marketplace fees.
- **3:** Asking about starting a rental fleet, DL verification, protection plans, or dynamic pricing.
- **1 to 2:** General complaints or unrelated topics. Skip.

### Step 4: Draft and stage in `queue/pending/`
Rules for every draft:
- Answer the poster's actual question first. Mention specific operational details (insurance, DL verification, payouts, calendar blocking).
- Only include a link when subreddit/group rules allow it. Otherwise keep it pure value with disclosure.
- If mentioning `carsharingwhitelabel.com`, include clear affiliation disclosure (for example: "Full disclosure: I work on carsharingwhitelabel.com").
- Never use em dashes or identical copy across threads.
- Default TTL is 24 hours so stale replies expire automatically.

Stage each draft with `draft_catch.py`:
```bash
python3 marketing/skills/buyer-radar/scripts/draft_catch.py create \
  --channel reddit \
  --url "https://www.reddit.com/r/turo/comments/example" \
  --title "Best way to move repeat Turo guests to direct bookings?" \
  --segment turo_host \
  --intent 5 \
  --utm-slug reddit-turo \
  --body "Three pieces matter most when moving repeat guests off-platform: commercial rental insurance, driver's license verification, and automated deposits/payouts. Full disclosure: I work on carsharingwhitelabel.com, happy to share what we have seen work even if you piece tools together."
```

## Guardrails

- Drafts only. Never post directly from this skill.
- Respect every community's self-promotion rules.
- Target 3 to 8 high-intent drafts per day across active channels, never mass-generated spam.
