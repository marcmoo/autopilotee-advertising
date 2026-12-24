# Approval Queue

File-based human-in-the-loop state machine for all marketing outputs.

## Folder Flow

1. `pending/<channel>/`: Agent-generated drafts awaiting human review.
2. `approved/`: Human-approved drafts ready for execution by `outbound-pipeline` (distribute).
3. `published/`: Executed items moved here with `published_at` and result metadata.
4. `rejected/`: Declined drafts with a 1-line `rejection_reason` (reviewed to refine `marketing/context/icp-and-voice.md`).

## Draft Frontmatter Schema

Every draft markdown file must begin with YAML frontmatter:

```yaml
---
id: reddit-2026-12-24-001
channel: reddit
type: reply
created_at: 2026-12-24T09:05:00Z
expires_at: 2026-12-25T09:05:00Z
target_url: https://www.reddit.com/r/turo/comments/...
lead_id: ""
segment: turo_host
intent_score: 4
utm_slug: reddit-turo
status: pending
---
```

## Rules

- No agent may post, DM, or send email from `pending/`. Only `approved/` items are eligible.
- Community thread replies (`reddit`, `x`, `threads`, `facebook`) default to a 24-hour TTL (`expires_at`). Run `queue_ops.py expire-stale` before triage or distribution so stale replies are not posted late.
- Cold email drafts must include sender identity, physical mailing address, and one-click unsubscribe before approval.
