#!/usr/bin/env python3
"""Check and update marketing channel health, warm-up caps, and circuit-breakers.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import (
    CHANNELS_YAML_REL,
    CONFIG_DISABLED_REASON,
    HEALTH_JSON_REL,
    OUTREACH_LOG_REL,
    append_jsonl,
    compute_effective_cap,
    evaluate_health,
    fmt_iso,
    load_health,
    parse_channels_yaml,
    parse_iso,
    save_health,
)

VALID_EVENTS = {
    "sent",
    "bounce",
    "complaint",
    "block",
    "reply",
    "opt_out",
    "demo_booked",
    "reset",
}


def cmd_check(args: argparse.Namespace) -> int:
    now = parse_iso(args.now) if args.now else None
    health, tripped = evaluate_health(
        Path(args.root),
        now=now,
        min_sends_for_bounce=args.min_sends,
        min_attempts_for_block=args.min_attempts,
    )
    if args.json:
        print(json.dumps({"health": health, "tripped": tripped}, indent=2))
    else:
        print(f"Account health checked at {health['updated_at']}")
        print(f"{'Channel':<10} {'Status':<9} {'Week':<5} {'Today/Cap':<10} {'7d Sent':<8} {'Issues'}")
        for ch, st in health["channels"].items():
            status = "ENABLED" if st["enabled"] else "DISABLED"
            today_cap = f"{st['sent_today']}/{st['effective_daily_cap']}"
            reason = st.get("disabled_reason") or "-"
            print(f"{ch:<10} {status:<9} {st['warm_up_week']:<5} {today_cap:<10} {st['sends_7d']:<8} {reason}")
    if tripped and not args.no_fail_on_trip:
        return 2
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    root = Path(args.root)
    now = parse_iso(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    entry = {
        "timestamp": fmt_iso(now),
        "channel": args.channel,
        "event": args.event,
        "lead_id": args.lead_id or "",
        "note": args.note or "",
    }
    append_jsonl(root / OUTREACH_LOG_REL, entry)
    _, tripped = evaluate_health(root, now=now)
    print(f"Recorded {args.event} for {args.channel}.")
    if tripped:
        print("Circuit-breaker alerts: " + " | ".join(tripped))
        return 2
    return 0


def cmd_advance_week(args: argparse.Namespace) -> int:
    root = Path(args.root)
    health_path = root / HEALTH_JSON_REL
    cfg = parse_channels_yaml(root / CHANNELS_YAML_REL)
    health = load_health(health_path)
    if args.channel not in health["channels"]:
        print(f"Unknown channel: {args.channel}", file=sys.stderr)
        return 1
    ch_cfg = cfg["channels"].get(args.channel, {})
    st = health["channels"][args.channel]
    if not ch_cfg.get("enabled", True):
        print(
            f"Cannot advance disabled channel {args.channel}: {CONFIG_DISABLED_REASON}",
            file=sys.stderr,
        )
        return 2
    if not st.get("enabled", True):
        print(
            f"Cannot advance disabled channel {args.channel}: {st.get('disabled_reason')}",
            file=sys.stderr,
        )
        return 2
    base_cap = int(ch_cfg.get("base_daily_cap", st.get("base_daily_cap", 5)))
    ramp_max = ch_cfg.get("ramp_cap_max")
    st["base_daily_cap"] = base_cap
    st["warm_up_week"] = int(st.get("warm_up_week", 1)) + 1
    st["effective_daily_cap"] = compute_effective_cap(
        base_cap,
        st["warm_up_week"],
        cfg["warm_up"],
        ramp_cap_max=ramp_max,
    )
    health["updated_at"] = fmt_iso()
    save_health(health_path, health)
    print(
        f"Advanced {args.channel} to week {st['warm_up_week']} (effective_daily_cap={st['effective_daily_cap']})."
    )
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    root = Path(args.root)
    now = parse_iso(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    health_path = root / HEALTH_JSON_REL
    health = load_health(health_path)
    if args.channel not in health["channels"]:
        print(f"Unknown channel: {args.channel}", file=sys.stderr)
        return 1
    st = health["channels"][args.channel]
    st["enabled"] = True
    st["disabled_reason"] = None
    health["updated_at"] = fmt_iso(now)
    save_health(health_path, health)
    append_jsonl(
        root / OUTREACH_LOG_REL,
        {
            "timestamp": fmt_iso(now),
            "channel": args.channel,
            "event": "reset",
            "lead_id": "",
            "note": args.reason,
        },
    )
    updated_health, _ = evaluate_health(root, now=now)
    if not updated_health["channels"][args.channel].get("enabled", True):
        print(
            f"Cleared incident for {args.channel}, but channel remains disabled: "
            f"{updated_health['channels'][args.channel].get('disabled_reason')}"
        )
    else:
        print(f"Re-enabled {args.channel}: {args.reason}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing account health and circuit-breaker CLI.")
    parser.add_argument("--root", default=".", help="Repository root path.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Evaluate rolling health and update account-health.json.")
    p_check.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_check.add_argument("--min-sends", type=int, default=10, help="Min 7d sends before bounce halt.")
    p_check.add_argument("--min-attempts", type=int, default=5, help="Min 7d attempts before block halt.")
    p_check.add_argument("--json", action="store_true", help="Print JSON output.")
    p_check.add_argument("--no-fail-on-trip", action="store_true", help="Exit 0 even if tripped.")
    p_check.set_defaults(func=cmd_check)

    p_rec = sub.add_parser("record", help="Append an outreach event and re-evaluate health.")
    p_rec.add_argument("--channel", required=True)
    p_rec.add_argument("--event", required=True, choices=sorted(VALID_EVENTS - {"reset"}))
    p_rec.add_argument("--lead-id", default="")
    p_rec.add_argument("--note", default="")
    p_rec.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_rec.set_defaults(func=cmd_record)

    p_adv = sub.add_parser("advance-week", help="Increment warm-up week for a healthy channel.")
    p_adv.add_argument("--channel", required=True)
    p_adv.set_defaults(func=cmd_advance_week)

    p_rst = sub.add_parser("reset", help="Re-enable a tripped channel after human review.")
    p_rst.add_argument("--channel", required=True)
    p_rst.add_argument("--reason", required=True)
    p_rst.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_rst.set_defaults(func=cmd_reset)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
