---
name: outbound-pipeline
description: Run the carsharingwhitelabel.com B2B outbound pipeline across lead enrichment, lead classification, personalized draft generation, queue validation, approved distribution, and reply tracking. Use when enriching emails/p2p_car_rental_companies.csv, generating outreach drafts, validating or expiring queue items, or sending approved drafts.
---

# Outbound Pipeline

Unifies the existing `marketing/agent-brief/tasks/01..05.yaml` tasks with the file-based approval queue (`marketing/queue/`) and circuit-breaker state (`marketing/state/account-health.json`).

## Required Context

- Product truth and CTA: `marketing/context/product-brief.md`
- Segments and voice rules: `marketing/context/icp-and-voice.md`
- Channel caps and compliance: `marketing/context/channels.yaml`
- Live health state: `marketing/state/account-health.json`
- Legacy task definitions: `marketing/agent-brief/tasks/01-enrich-leads.yaml` through `05-track-and-reply.yaml`
- Channel templates: `marketing/agent-brief/templates/` and `emails/outreach_template.md`
- Seed lead CSV: `emails/p2p_car_rental_companies.csv`

## Daily Execution Stages

```text
Task Progress:
- [ ] Stage A (09:30): Enrich missing contacts (capped at 60/day) and draft personalized outreach to queue/pending/
- [ ] Stage B (11:00): Human reviews pending/ and moves approved drafts to queue/approved/
- [ ] Stage C (13:00): Validate queue, expire stale drafts, list ready approved items, execute within caps, mark published
- [ ] Stage D (16:00): Track inbox/DMs/threads, record bounces/opt-outs/replies, stage reply drafts in queue/pending/replies/
```

### Stage A: Enrich and Draft
- For missing emails in `emails/p2p_car_rental_companies.csv`, prefer `emails/crawl-car-rentals/scripts/crawl_contacts.py` before browser enrichment.
- Classify each lead (`turo_host`, `fleet`, `dealer`, `entrepreneur`, `specialty`, `unknown`) and score fit 1 to 5.
- Write every draft as a markdown file with required YAML frontmatter under `marketing/queue/pending/<channel>/`.
- Every cold email draft must include real sender identity, physical mailing address, one-click unsubscribe, and zero unresolved placeholders (`{Name}`, `[Company]`).

### Stage C: Validate, Expire, and Distribute Approved Items

1. Expire stale community drafts (past `expires_at`):
   ```bash
   python3 marketing/skills/outbound-pipeline/scripts/queue_ops.py expire-stale
   ```
2. Validate approved drafts before sending:
   ```bash
   python3 marketing/skills/outbound-pipeline/scripts/queue_ops.py validate --scope approved
   ```
3. List only approved items allowed by `account-health.json` caps, `channels.yaml` enablement, TTL (`expires_at`), permanent opt-out suppression, and 30-day per-lead frequency caps:
   ```bash
   python3 marketing/skills/outbound-pipeline/scripts/queue_ops.py list-ready
   ```
4. After sending or posting an approved item, move it from `approved/` to `published/`, log the send, and refresh `account-health.json`:
   ```bash
   python3 marketing/skills/outbound-pipeline/scripts/queue_ops.py mark-published \
     --file marketing/queue/approved/<draft>.md \
     --live-url "https://..." \
     --lead-id "lead-001"
   ```

To reject a draft during triage with feedback:
```bash
python3 marketing/skills/outbound-pipeline/scripts/queue_ops.py mark-rejected \
  --file marketing/queue/pending/email/<draft>.md \
  --reason "Too generic; add specific fleet detail"
```

### Stage D: Track Replies, Bounces, and Opt-Outs
- Record bounces, complaints, blocks, replies, opt-outs, and Calendly demos with:
  ```bash
  python3 marketing/skills/account-health/scripts/check_health.py record \
    --channel email \
    --event reply \
    --lead-id "lead-001" \
    --note "Asked for pricing tier breakdown"
  ```
- Suppress opt-outs permanently and immediately.
- Stage reply drafts in `marketing/queue/pending/replies/` for human approval.

## Guardrails

- Never send or post anything from `pending/`. Only `approved/` items may be distributed.
- Always run `account-health` before distribution. Stop any disabled channel immediately.
- Enforce `max_touches_per_lead_per_30_days: 3` from `marketing/context/channels.yaml`.
