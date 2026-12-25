# AGENTS.md

Marketing strategy, automation prompts, task definitions, and reusable channel copy for **carsharingwhitelabel.com**.

## Official Channels

- **Website:** `https://carsharingwhitelabel.com`
- **Instagram:** `https://www.instagram.com/carsharingwhitelabel/` (`@carsharingwhitelabel`)
- **Demo CTA (Calendly):** `https://calendly.com/jidosoju/30min`

## Marketing Asset Rules

- This repo is the source of truth for **carsharingwhitelabel.com** marketing assets and automation prompts. Do not duplicate campaign assets into product repos unless a specific implementation needs a copy.
- `emails/` contains cold outreach templates and lead lists. `emails/p2p_car_rental_companies.csv` is the initial 506-row seed list; the email column is mostly empty, so enrichment is the first automation task.
- `marketing/planning/saas-marketing-gtm.md` is the bilingual SaaS marketing and monetization strategy for positioning `autopilotee-cars` + `autopiloteeFlutter` as the **carsharingwhitelabel.com** white-label rental SaaS.
- `marketing/planning/phase-2-3-roadmap.md` tracks the bare plan for Phase 2 (CRO, SEO/GEO audits, blog writer, context refresh) and Phase 3 (CMO planner, media factory).
- `marketing/context/` holds shared machine-readable context (`product-brief.md`, `icp-and-voice.md`, `competitors.md`, `channels.yaml`, `sources.yaml`) read by all skills.
- `marketing/skills/` holds executable Phase 1 skills (`account-health`, `buyer-radar`, `outbound-pipeline`, `analytics-digest`) with stdlib Python scripts and unit tests (`test_phase1_scripts.py`). Keep shared skills in repo-owned `marketing/skills/` (never commit harness-specific directories or symlinks such as `.cursor/`, `.claude/`, `.codex/`, or `.gemini/`).
- `marketing/schedules/` defines daily, weekly, and monthly scheduled skill runs (`daily.yaml`, `weekly.yaml`, `monthly.yaml`).
- `marketing/queue/` is the file-based approval workflow (`pending/`, `approved/`, `published/`, `rejected/`). Agents only write to `pending/` and only execute from `approved/`.
- `marketing/state/` tracks operational state (`account-health.json`, `utm-links.csv`, `growth-plan.md`, `metrics/`, and gitignored raw `logs/*.jsonl`).
- `marketing/agent-brief/agent-operating-brief.md` is the machine-readable operating brief for Hermes (Gemma 12B) and OpenClaw.
- `marketing/agent-brief/tasks/*.yaml` defines legacy scheduled automation tasks for enrichment, scraping, classification, generation, distribution, and reply tracking, wrapped by `marketing/skills/outbound-pipeline/`.
- `marketing/agent-brief/templates/*.md` contains reusable channel copy for cold email, Reddit, Facebook groups, X/Twitter, LinkedIn, Instagram, DMs, and blog/SEO outlines.
- `marketing/campaigns/YYYY-MM-DD-<campaign-slug>/` stores individual campaign drafts and assets outside `templates/`, named with the year, month, day, and campaign slug.

## Marketing Automation Operating Rules

- **Hermes (Gemma 12B)** is the content/classification brain: classify leads, score fit, personalize copy, and draft replies.
- **OpenClaw** is the browser/computer automation layer: enrich contacts, scrape leads, post/comment/DM, and send approved cold email.
- Start from `emails/p2p_car_rental_companies.csv`; enrich missing emails and contacts before expanding to new lead sources.
- All automation must funnel qualified prospects to `carsharingwhitelabel.com` and the Calendly CTA `https://calendly.com/jidosoju/30min`.
- Keep the core messaging consistent: "Every feature Turo has, we have more — your own white-label car-sharing web + mobile app."
- Do not publish, DM, comment, or send cold emails without a human approval gate. Agent-generated content is a draft until approved.
- Cold email must include real sender identity, physical mailing address, and one-click unsubscribe. Honor opt-outs permanently.
- Respect each platform's ToS. Use rate limits, account warm-up, and value-first participation; never blast identical copy.
