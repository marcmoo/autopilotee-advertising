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
from typing import Any

DEFAULT_WARM_UP = {
    "week_1_multiplier": 0.3,
    "weekly_increment": 0.2,
    "max_multiplier": 1.0,
}

DEFAULT_STOP_CONDITIONS = {
    "bounce_rate_pct": 5.0,
    "complaint_rate_pct": 0.3,
    "block_rate_pct": 30.0,
}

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


def utc_now_iso(now: dt.datetime | None = None) -> str:
    current = now or dt.datetime.now(dt.timezone.utc)
    return current.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> dt.datetime:
    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_simple_channels_yaml(path: Path) -> dict[str, Any]:
    """Parse numeric rules from marketing/context/channels.yaml without third-party libs."""
    config: dict[str, Any] = {
        "warm_up": dict(DEFAULT_WARM_UP),
        "stop_conditions": dict(DEFAULT_STOP_CONDITIONS),
        "channels": {},
    }
    if not path.exists():
        return config

    section: str | None = None
    current_channel: str | None = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()

        if indent == 0 and stripped.endswith(":"):
            section = stripped[:-1]
            current_channel = None
            continue

        if section in ("warm_up", "stop_conditions") and indent == 2 and ":" in stripped:
            key, val = [part.strip() for part in stripped.split(":", 1)]
            try:
                config[section][key] = float(val)
            except ValueError:
                pass
            continue

        if section == "channels":
            if indent == 2 and stripped.endswith(":"):
                current_channel = stripped[:-1]
                config["channels"][current_channel] = {}
            elif indent == 4 and current_channel and ":" in stripped:
                key, val = [part.strip() for part in stripped.split(":", 1)]
                if val in ("true", "false"):
                    config["channels"][current_channel][key] = val == "true"
                else:
                    try:
                        config["channels"][current_channel][key] = int(val)
                    except ValueError:
                        config["channels"][current_channel][key] = val

    return config


def compute_effective_cap(base_cap: int, warm_up_week: int, warm_up_cfg: dict[str, float]) -> int:
    week = max(1, int(warm_up_week))
    mult = min(
        float(warm_up_cfg["max_multiplier"]),
        float(warm_up_cfg["week_1_multiplier"])
        + float(warm_up_cfg["weekly_increment"]) * (week - 1),
    )
    return max(1, round(int(base_cap) * mult))


def load_health(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"updated_at": utc_now_iso(), "channels": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_health(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load_events(log_path: Path) -> list[dict[str, Any]]:
    if not log_path.exists():
        return []
    events: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def append_event(log_path: Path, entry: dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def evaluate_health(
    root: Path,
    now: dt.datetime | None = None,
    min_sends_for_bounce: int = 10,
    min_attempts_for_block: int = 5,
) -> tuple[dict[str, Any], list[str]]:
    current = now or dt.datetime.now(dt.timezone.utc)
    today_date = current.date()
    seven_days_ago = current - dt.timedelta(days=7)

    cfg = parse_simple_channels_yaml(root / "marketing/context/channels.yaml")
    health_path = root / "marketing/state/account-health.json"
    log_path = root / "marketing/state/logs/outreach.jsonl"

    health = load_health(health_path)
    events = load_events(log_path)

    # Ensure every configured channel exists in health state.
    for ch_name, ch_cfg in cfg["channels"].items():
        if ch_name not in health["channels"]:
            base_cap = int(ch_cfg.get("base_daily_cap", 5))
            health["channels"][ch_name] = {
                "enabled": bool(ch_cfg.get("enabled", True)),
                "warm_up_week": 1,
                "base_daily_cap": base_cap,
                "effective_daily_cap": compute_effective_cap(base_cap, 1, cfg["warm_up"]),
                "sent_today": 0,
                "sends_7d": 0,
                "bounces_7d": 0,
                "complaints_7d": 0,
                "blocks_7d": 0,
                "attempts_7d": 0,
                "disabled_reason": None,
            }

    # Find latest reset timestamp per channel so old incidents before human reset do not re-trip.
    last_reset: dict[str, dt.datetime] = {}
    for ev in events:
        if ev.get("event") == "reset" and ev.get("channel") and ev.get("timestamp"):
            ts = parse_iso(ev["timestamp"])
            ch = ev["channel"]
            if ch not in last_reset or ts > last_reset[ch]:
                last_reset[ch] = ts

    tripped: list[str] = []
    stops = cfg["stop_conditions"]

    for ch_name, ch_state in health["channels"].items():
        base_cap = int(cfg["channels"].get(ch_name, {}).get("base_daily_cap", ch_state.get("base_daily_cap", 5)))
        ch_state["base_daily_cap"] = base_cap
        ch_state["effective_daily_cap"] = compute_effective_cap(
            base_cap, int(ch_state.get("warm_up_week", 1)), cfg["warm_up"]
        )

        window_start = max(seven_days_ago, last_reset.get(ch_name, seven_days_ago))
        sent_today = 0
        sends_7d = 0
        bounces_7d = 0
        complaints_7d = 0
        blocks_7d = 0

        for ev in events:
            if ev.get("channel") != ch_name or not ev.get("timestamp"):
                continue
            ts = parse_iso(ev["timestamp"])
            if ts < window_start or ts > current:
                continue
            kind = ev.get("event")
            if kind == "sent":
                sends_7d += 1
                if ts.date() == today_date:
                    sent_today += 1
            elif kind == "bounce":
                bounces_7d += 1
            elif kind == "complaint":
                complaints_7d += 1
            elif kind == "block":
                blocks_7d += 1

        attempts_7d = sends_7d + blocks_7d
        ch_state["sent_today"] = sent_today
        ch_state["sends_7d"] = sends_7d
        ch_state["bounces_7d"] = bounces_7d
        ch_state["complaints_7d"] = complaints_7d
        ch_state["blocks_7d"] = blocks_7d
        ch_state["attempts_7d"] = attempts_7d

        reasons: list[str] = []
        if sends_7d >= min_sends_for_bounce:
            bounce_pct = (bounces_7d / sends_7d) * 100.0
            if bounce_pct > float(stops["bounce_rate_pct"]):
                reasons.append(f"bounce_rate {bounce_pct:.1f}% > {stops['bounce_rate_pct']}%")

        if sends_7d > 0:
            complaint_pct = (complaints_7d / sends_7d) * 100.0
            if complaint_pct > float(stops["complaint_rate_pct"]):
                reasons.append(
                    f"complaint_rate {complaint_pct:.2f}% > {stops['complaint_rate_pct']}%"
                )
        elif complaints_7d > 0:
            reasons.append(f"complaints_7d={complaints_7d}")

        if attempts_7d >= min_attempts_for_block:
            block_pct = (blocks_7d / attempts_7d) * 100.0
            if block_pct > float(stops["block_rate_pct"]):
                reasons.append(f"block_rate {block_pct:.1f}% > {stops['block_rate_pct']}%")

        if reasons:
            ch_state["enabled"] = False
            ch_state["disabled_reason"] = "; ".join(reasons)
            tripped.append(f"{ch_name}: {ch_state['disabled_reason']}")
        elif not ch_state.get("enabled", True) and ch_state.get("disabled_reason"):
            tripped.append(f"{ch_name}: {ch_state['disabled_reason']}")

    health["updated_at"] = utc_now_iso(current)
    save_health(health_path, health)
    return health, tripped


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
        "timestamp": utc_now_iso(now),
        "channel": args.channel,
        "event": args.event,
        "lead_id": args.lead_id or "",
        "note": args.note or "",
    }
    append_event(root / "marketing/state/logs/outreach.jsonl", entry)
    _, tripped = evaluate_health(root, now=now)
    print(f"Recorded {args.event} for {args.channel}.")
    if tripped:
        print("Circuit-breaker alerts: " + " | ".join(tripped))
        return 2
    return 0


def cmd_advance_week(args: argparse.Namespace) -> int:
    root = Path(args.root)
    health_path = root / "marketing/state/account-health.json"
    cfg = parse_simple_channels_yaml(root / "marketing/context/channels.yaml")
    health = load_health(health_path)
    if args.channel not in health["channels"]:
        print(f"Unknown channel: {args.channel}", file=sys.stderr)
        return 1
    st = health["channels"][args.channel]
    if not st.get("enabled", True):
        print(f"Cannot advance disabled channel {args.channel}: {st.get('disabled_reason')}", file=sys.stderr)
        return 2
    st["warm_up_week"] = int(st.get("warm_up_week", 1)) + 1
    st["effective_daily_cap"] = compute_effective_cap(
        int(st.get("base_daily_cap", 5)), st["warm_up_week"], cfg["warm_up"]
    )
    health["updated_at"] = utc_now_iso()
    save_health(health_path, health)
    print(
        f"Advanced {args.channel} to week {st['warm_up_week']} (effective_daily_cap={st['effective_daily_cap']})."
    )
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    root = Path(args.root)
    now = parse_iso(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    health_path = root / "marketing/state/account-health.json"
    health = load_health(health_path)
    if args.channel not in health["channels"]:
        print(f"Unknown channel: {args.channel}", file=sys.stderr)
        return 1
    st = health["channels"][args.channel]
    st["enabled"] = True
    st["disabled_reason"] = None
    health["updated_at"] = utc_now_iso(now)
    save_health(health_path, health)
    append_event(
        root / "marketing/state/logs/outreach.jsonl",
        {
            "timestamp": utc_now_iso(now),
            "channel": args.channel,
            "event": "reset",
            "lead_id": "",
            "note": args.reason,
        },
    )
    evaluate_health(root, now=now)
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
