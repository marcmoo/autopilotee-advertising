# Phase 2 and Phase 3 Roadmap (Bare Plan)

Status: Planned (Phase 1 is implemented and active).
Entry gate: Run Phase 1 for 2 to 4 weeks to collect real reply, bounce, and Calendly demo baselines in `marketing/state/metrics/`.

---

## Phase 2: Conversion, Search, and Content (Target: Weeks 3 to 4)

### 1. `marketing/skills/site-cro-audit/`
- **Goal:** Audit `https://www.carsharingwhitelabel.com` (and future App Store / Google Play listings) as a first-time visitor against `marketing/context/competitors.md`.
- **Outputs:**
  - `marketing/audits/cro/YYYY-MM-DD-audit.md` (ranked conversion blockers, copy gaps, CTA friction)
  - `marketing/audits/cro/YYYY-MM-DD-fix-prompt.md` (single copy-paste prompt for coding agent in `autopilotee-cars`)
- **Cadence:** Monthly (2nd Monday, 07:00) plus event-driven after major landing page deploys.

### 2. `marketing/skills/seo-geo-audit/`
- **Goal:** Run technical SEO checks (meta tags, canonicals, sitemap, `robots.txt`, broken links, schema JSON-LD) and Generative Engine Optimization checks (`llms.txt`, quotable FAQ blocks, brand citations across tracked buyer prompts).
- **Outputs:**
  - `marketing/audits/seo-geo/YYYY-MM-DD-weekly.md` (light weekly regression + 10 to 15 citation prompts)
  - `marketing/audits/seo-geo/YYYY-MM-DD-deep.md` (monthly 60+ check crawl)
- **Cadence:** Weekly light check (Fri 07:00) + Monthly deep crawl (2nd Monday, 07:00).

### 3. `marketing/skills/blog-writer/`
- **Goal:** Turn recurring buyer questions from `buyer-radar` and Search Console gaps into SEO/GEO-structured articles (direct-answer intro, FAQ schema, real product proof, Calendly CTA).
- **Outputs:**
  - `marketing/content/blog/YYYY-MM-DD-<slug>.md`
  - Approval copy staged in `marketing/queue/pending/blog/`
- **Cadence:** Twice weekly (Tue & Thu 07:00). Human approval required before publishing.

### 4. `marketing/skills/context-refresh/`
- **Goal:** Re-crawl `carsharingwhitelabel.com` and top 5 competitors monthly, diffing pricing, positioning, and feature changes.
- **Outputs:** Proposed edits to `marketing/context/{product-brief,competitors}.md` (human approval required).
- **Cadence:** Monthly (1st Monday, 07:00).

---

## Phase 3: Strategy Loop and Visual Content (Target: Weeks 5 to 6)

### 5. `marketing/skills/cmo-planner/`
- **Goal:** Read the last 7 daily digests (`marketing/state/metrics/`), outreach conversion logs, `queue/rejected/` reasons, and open audits; prioritize the top 3 growth experiments for the coming week.
- **Outputs:** Updates `marketing/state/growth-plan.md` and proposes voice refinements to `marketing/context/icp-and-voice.md`.
- **Cadence:** Weekly (Mon 06:30). Requires 3 to 4 weeks of Phase 1 metrics before enabling.

### 6. `marketing/skills/media-factory/`
- **Goal:** Repurpose real product demos (`videos/calendar-blocking_compressed.mp4`, `videos/calendar-pricing_compressed.mp4`), Playwright UI captures, and top buyer objections into 3 to 5 short clips and slide carousels per week.
- **Outputs:**
  - Scripts, slide specs, and rendered assets in `marketing/content/shorts/`
  - Approval drafts with captions and UTM short links in `marketing/queue/pending/shorts/`
- **Cadence:** Weekly batch (Wed 10:00). Human approval required before posting.
