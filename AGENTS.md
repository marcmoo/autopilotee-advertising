# AGENTS.md

Advertising/media support repo for Autopilotee assets, prompts, and demo videos.

## Official Brand Channels

- **Website:** `https://carsharingwhitelabel.com`
- **Instagram:** `https://www.instagram.com/carsharingwhitelabel/` (`@carsharingwhitelabel`)

## Repository Guidance

- Keep source prompts, message logs, and intentionally shared media assets organized by purpose.
- Do not commit OS metadata such as `.DS_Store`.
- Do not commit harness-specific files or skill symlinks (for example `.cursor/`, `.claude/`, `.codex/`, `.gemini/`). Keep shared skills in repo-owned directories such as `emails/` or `marketing/`.
- Large video files should be compressed before commit and named descriptively, for example `calendar-blocking_compressed.mp4`.
- If adding generated exports, include the source or prompt that explains how to regenerate them when possible.

## Current Asset Areas

- `promptMessages/` — prompt/message logs and campaign copy drafts.
- `videos/` — compressed demo videos for product/marketing use.
- `emails/` — email assets, including cold outreach templates and lead lists.
- `staging-tests/` — manual / Playwright-driven QA test suite for the staging web app (`https://staging.autopilotee.com`): master plan, per-area cases, end-to-end workflows, and execution results. Never commit real account passwords here; reference `staging_credentials.local` instead.
- `marketing/` — carsharingwhitelabel.com marketing strategy, automation prompts, task definitions, and channel templates.
