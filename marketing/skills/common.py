#!/usr/bin/env python3
"""Shared stdlib utilities for Phase 1 marketing skills.

Centralizes repo-relative paths, UTC ISO timestamps, JSONL event I/O,
channels.yaml parsing, YAML frontmatter parsing/serialization, and
channel health evaluation so all four skills share one contract.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
from typing import Any

CHANNELS_YAML_REL = Path("marketing/context/channels.yaml")
HEALTH_JSON_REL = Path("marketing/state/account-health.json")
OUTREACH_LOG_REL = Path("marketing/state/logs/outreach.jsonl")
SEEN_THREADS_LOG_REL = Path("marketing/state/logs/seen_threads.jsonl")
QUEUE_DIR_REL = Path("marketing/queue")
METRICS_DIR_REL = Path("marketing/state/metrics")

CONFIG_DISABLED_REASON = "disabled in channels.yaml"

DEFAULT_WARM_UP: dict[str, float] = {
    "week_1_multiplier": 0.3,
    "weekly_increment": 0.2,
    "max_multiplier": 1.0,
}

DEFAULT_FREQUENCY_CAPS: dict[str, Any] = {
    "max_touches_per_lead_per_30_days": 3,
    "suppress_opt_outs": True,
}

DEFAULT_STOP_CONDITIONS: dict[str, float] = {
    "bounce_rate_pct": 5.0,
    "complaint_rate_pct": 0.3,
    "block_rate_pct": 30.0,
}


def utc_now(override: str | None = None) -> dt.datetime:
    if not override:
        return dt.datetime.now(dt.timezone.utc)
    cleaned = override.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_iso(value: str) -> dt.datetime:
    return utc_now(value)


def fmt_iso(ts: dt.datetime | None = None) -> str:
    current = ts or dt.datetime.now(dt.timezone.utc)
    return current.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    items: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return items


def append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def iter_md_files(base_dir: Path) -> list[Path]:
    if not base_dir.exists():
        return []
    return sorted(
        p for p in base_dir.rglob("*.md") if p.is_file() and p.name.lower() != "readme.md"
    )


def yaml_quote_scalar(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _unescape_double_quoted(val: str) -> str:
    out: list[str] = []
    idx = 0
    length = len(val)
    while idx < length:
        ch = val[idx]
        if ch == "\\" and idx + 1 < length:
            nxt = val[idx + 1]
            if nxt == '"':
                out.append('"')
            elif nxt == "\\":
                out.append("\\")
            elif nxt == "n":
                out.append("\n")
            elif nxt == "r":
                out.append("\r")
            elif nxt == "t":
                out.append("\t")
            else:
                out.append("\\" + nxt)
            idx += 2
        else:
            out.append(ch)
            idx += 1
    return "".join(out)


def yaml_unquote_scalar(raw: str) -> str:
    val = raw.strip()
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        return _unescape_double_quoted(val[1:-1])
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")
    return val


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        key, raw_val = line.split(":", 1)
        meta[key.strip()] = yaml_unquote_scalar(raw_val)

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def serialize_frontmatter(meta: dict[str, str], body: str) -> str:
    lines = ["---"]
    for key, val in meta.items():
        text_val = str(val)
        needs_quote = (
            text_val == ""
            or text_val != text_val.strip()
            or any(ch in text_val for ch in (":", "#", '"', "'", "\\", "\n", "\r", "\t"))
        )
        if needs_quote:
            lines.append(f"{key}: {yaml_quote_scalar(text_val)}")
        else:
            lines.append(f"{key}: {text_val}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.rstrip() + "\n"


def extract_frontmatter_field(path: Path, field: str) -> str:
    meta, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
    return meta.get(field, "")


def _parse_scalar(val: str) -> Any:
    lower = val.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        return yaml_unquote_scalar(val)


def parse_channels_yaml(path: Path) -> dict[str, Any]:
    """Parse warm-up, frequency caps, stop conditions, and channels from channels.yaml."""
    config: dict[str, Any] = {
        "warm_up": dict(DEFAULT_WARM_UP),
        "frequency_caps": dict(DEFAULT_FREQUENCY_CAPS),
        "stop_conditions": dict(DEFAULT_STOP_CONDITIONS),
        "channels": {},
    }
    if not path.exists():
        return config

    section: str | None = None
    current_channel: str | None = None
    current_list_key: str | None = None

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()

        if indent == 0 and stripped.endswith(":"):
            section = stripped[:-1]
            current_channel = None
            current_list_key = None
            continue

        if section in ("warm_up", "stop_conditions") and indent == 2 and ":" in stripped:
            key, val = [part.strip() for part in stripped.split(":", 1)]
            try:
                config[section][key] = float(val)
            except ValueError:
                pass
            continue

        if section == "frequency_caps" and indent == 2 and ":" in stripped:
            key, val = [part.strip() for part in stripped.split(":", 1)]
            config["frequency_caps"][key] = _parse_scalar(val)
            continue

        if section == "channels":
            if indent == 2 and stripped.endswith(":"):
                current_channel = stripped[:-1]
                current_list_key = None
                config["channels"][current_channel] = {}
            elif indent == 4 and current_channel and ":" in stripped:
                key, val = [part.strip() for part in stripped.split(":", 1)]
                if val == "":
                    config["channels"][current_channel][key] = []
                    current_list_key = key
                else:
                    config["channels"][current_channel][key] = _parse_scalar(val)
                    current_list_key = None
            elif indent >= 6 and current_channel and current_list_key and stripped.startswith("- "):
                item = yaml_unquote_scalar(stripped[2:])
                config["channels"][current_channel][current_list_key].append(item)

    return config


def compute_effective_cap(
    base_cap: int,
    warm_up_week: int,
    warm_up_cfg: dict[str, float],
    ramp_cap_max: int | None = None,
    post_warmup_step: int = 10,
) -> int:
    week = max(1, int(warm_up_week))
    w1 = float(warm_up_cfg["week_1_multiplier"])
    inc = float(warm_up_cfg["weekly_increment"])
    max_mult = float(warm_up_cfg["max_multiplier"])

    full_week = 1
    if inc > 0 and max_mult > w1:
        full_week = math.ceil(round((max_mult - w1) / inc, 9)) + 1

    if week <= full_week:
        mult = min(max_mult, w1 + inc * (week - 1))
        return max(1, round(int(base_cap) * mult))

    full_cap = max(1, round(int(base_cap) * max_mult))
    if ramp_cap_max is not None and int(ramp_cap_max) > full_cap:
        return min(int(ramp_cap_max), full_cap + post_warmup_step * (week - full_week))
    return full_cap


def load_health(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"updated_at": fmt_iso(), "channels": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def save_health(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def count_sent_today_by_channel(
    events: list[dict[str, Any]],
    now: dt.datetime,
) -> dict[str, int]:
    """Count sent events on now.date() independently of any incident reset cutoff."""
    today_date = now.date()
    counts: dict[str, int] = {}
    for ev in events:
        if ev.get("event") != "sent" or not ev.get("channel") or not ev.get("timestamp"):
            continue
        try:
            ts = parse_iso(ev["timestamp"])
        except ValueError:
            continue
        if ts <= now and ts.date() == today_date:
            ch = ev["channel"]
            counts[ch] = counts.get(ch, 0) + 1
    return counts


def evaluate_health(
    root: Path,
    now: dt.datetime | None = None,
    min_sends_for_bounce: int = 10,
    min_attempts_for_block: int = 5,
) -> tuple[dict[str, Any], list[str]]:
    current = now or dt.datetime.now(dt.timezone.utc)
    today_date = current.date()
    seven_days_ago = current - dt.timedelta(days=7)

    cfg = parse_channels_yaml(root / CHANNELS_YAML_REL)
    health_path = root / HEALTH_JSON_REL
    log_path = root / OUTREACH_LOG_REL

    health = load_health(health_path)
    events = load_jsonl(log_path)

    for ch_name, ch_cfg in cfg["channels"].items():
        if ch_name not in health["channels"]:
            base_cap = int(ch_cfg.get("base_daily_cap", 5))
            ramp_max = ch_cfg.get("ramp_cap_max")
            cfg_enabled = bool(ch_cfg.get("enabled", True))
            health["channels"][ch_name] = {
                "enabled": cfg_enabled,
                "warm_up_week": 1,
                "base_daily_cap": base_cap,
                "effective_daily_cap": compute_effective_cap(
                    base_cap, 1, cfg["warm_up"], ramp_cap_max=ramp_max
                ),
                "sent_today": 0,
                "sends_7d": 0,
                "bounces_7d": 0,
                "complaints_7d": 0,
                "blocks_7d": 0,
                "attempts_7d": 0,
                "disabled_reason": None if cfg_enabled else CONFIG_DISABLED_REASON,
            }

    last_reset: dict[str, dt.datetime] = {}
    for ev in events:
        if ev.get("event") == "reset" and ev.get("channel") and ev.get("timestamp"):
            try:
                ts = parse_iso(ev["timestamp"])
            except ValueError:
                continue
            if ts > current:
                continue
            ch = ev["channel"]
            if ch not in last_reset or ts > last_reset[ch]:
                last_reset[ch] = ts

    tripped: list[str] = []
    stops = cfg["stop_conditions"]

    for ch_name, ch_state in health["channels"].items():
        ch_cfg = cfg["channels"].get(ch_name, {})
        base_cap = int(ch_cfg.get("base_daily_cap", ch_state.get("base_daily_cap", 5)))
        ramp_max = ch_cfg.get("ramp_cap_max")
        cfg_enabled = bool(ch_cfg.get("enabled", True))

        ch_state["base_daily_cap"] = base_cap
        ch_state["effective_daily_cap"] = compute_effective_cap(
            base_cap,
            int(ch_state.get("warm_up_week", 1)),
            cfg["warm_up"],
            ramp_cap_max=ramp_max,
        )

        # Incident reset only clears rolling circuit-breaker windows; today's sends still count toward daily cap.
        window_start = max(seven_days_ago, last_reset.get(ch_name, seven_days_ago))
        sent_today = 0
        sends_7d = 0
        bounces_7d = 0
        complaints_7d = 0
        blocks_7d = 0

        for ev in events:
            if ev.get("channel") != ch_name or not ev.get("timestamp"):
                continue
            try:
                ts = parse_iso(ev["timestamp"])
            except ValueError:
                continue
            if ts > current:
                continue
            kind = ev.get("event")
            if kind == "sent" and ts.date() == today_date:
                sent_today += 1
            if ts < window_start:
                continue
            if kind == "sent":
                sends_7d += 1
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

        prev_reason = ch_state.get("disabled_reason")
        prev_was_breaker = bool(
            not ch_state.get("enabled", True)
            and prev_reason
            and prev_reason != CONFIG_DISABLED_REASON
        )

        if reasons:
            ch_state["enabled"] = False
            ch_state["disabled_reason"] = "; ".join(reasons)
            tripped.append(f"{ch_name}: {ch_state['disabled_reason']}")
        elif prev_was_breaker:
            ch_state["enabled"] = False
            tripped.append(f"{ch_name}: {prev_reason}")
        elif not cfg_enabled:
            ch_state["enabled"] = False
            ch_state["disabled_reason"] = CONFIG_DISABLED_REASON
        elif prev_reason == CONFIG_DISABLED_REASON:
            ch_state["enabled"] = True
            ch_state["disabled_reason"] = None

    health["updated_at"] = fmt_iso(current)
    save_health(health_path, health)
    return health, tripped
