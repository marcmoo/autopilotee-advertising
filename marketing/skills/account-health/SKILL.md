---
name: account-health
description: Check marketing channel health, compute warm-up daily caps, log outreach events, and enforce bounce, complaint, and block circuit-breakers in marketing/state/account-health.json. Use before distributing outreach, after logging delivery issues, or when ramping weekly caps.
---

# Account Health

Enforces warm-up caps and stop conditions across all outreach and social channels using `marketing/context/channels.yaml` and `marketing/state/account-health.json`.

## Thresholds (Defaults from `marketing/context/channels.yaml`)

- **Warm-up formula:** `max(1, round(base_daily_cap * min(1.0, 0.3 + 0.2 * (warm_up_week - 1))))` through full warm-up (week 5). For channels with `ramp_cap_max` above `base_daily_cap` (such as email), each subsequent week ramps by `+10/week` up to `ramp_cap_max`.
- **Config disablement:** Setting `enabled: false` in `marketing/context/channels.yaml` disables that channel in live health state without clearing existing circuit-breaker reasons.
- **Same-day resets:** Running `reset` clears the rolling incident window for circuit-breakers, while keeping today's `sent_today` count intact so daily caps cannot be exceeded after a reset.
- **Bounce rate halt:** > 5.0% over rolling 7 days (minimum 10 sends)
- **Complaint rate halt:** > 0.3% over rolling 7 days (triggers on any complaint once above threshold)
- **Block/captcha halt:** > 30.0% over rolling 7 days (minimum 5 attempts)

When any threshold is exceeded, the script sets `enabled: false` and records `disabled_reason`. No distribution skill may send on a disabled channel until a human investigates and runs `reset`.

## Daily Pre-Flight Workflow

1. Run the health check from repository root:
   ```bash
   python3 marketing/skills/account-health/scripts/check_health.py check
   ```
2. Inspect output:
   - Exit code `0`: all active channels are healthy.
   - Exit code `2`: one or more channels tripped a circuit-breaker. Stop distribution for those channels and alert a human immediately.

## Utility Commands

All scripts use Python 3 standard library only.

**Record an event** (`sent`, `bounce`, `complaint`, `block`, `reply`, `opt_out`, `demo_booked`):
```bash
python3 marketing/skills/account-health/scripts/check_health.py record \
  --channel email \
  --event bounce \
  --lead-id "lead-001" \
  --note "550 user unknown"
```

**Advance warm-up week** (run weekly only for healthy channels):
```bash
python3 marketing/skills/account-health/scripts/check_health.py advance-week \
  --channel email
```

**Reset a tripped channel** (only after human review fixes root cause):
```bash
python3 marketing/skills/account-health/scripts/check_health.py reset \
  --channel email \
  --reason "Cleaned unverified addresses and verified DMARC"
```

## Related Files

- Channel rules and caps: `marketing/context/channels.yaml`
- Live health state: `marketing/state/account-health.json`
- Event log: `marketing/state/logs/outreach.jsonl`
