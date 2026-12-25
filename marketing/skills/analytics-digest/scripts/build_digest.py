#!/usr/bin/env python3
"""Generate daily plain-English marketing analytics digest in marketing/state/metrics/.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import (
    CHANNELS_YAML_REL,
    CONFIG_DISABLED_REASON,
    HEALTH_JSON_REL,
    METRICS_DIR_REL,
    OUTREACH_LOG_REL,
    QUEUE_DIR_REL,
    count_sent_today_by_channel,
    extract_frontmatter_field,
    iter_md_files,
    load_jsonl,
    parse_channels_yaml,
    parse_iso,
    utc_now,
)


def build_digest_markdown(
    root: Path,
    now: dt.datetime,
    external_metrics: dict[str, Any] | None = None,
) -> str:
    date_str = now.strftime("%Y-%m-%d")
    t_24h = now - dt.timedelta(hours=24)
    t_7d = now - dt.timedelta(days=7)
    t_30d = now - dt.timedelta(days=30)

    queue_dir = root / QUEUE_DIR_REL
    pending_files = iter_md_files(queue_dir / "pending")
    approved_files = iter_md_files(queue_dir / "approved")
    published_files = iter_md_files(queue_dir / "published")
    rejected_files = iter_md_files(queue_dir / "rejected")

    pending_by_channel: collections.Counter[str] = collections.Counter()
    for p in pending_files:
        ch = extract_frontmatter_field(p, "channel") or p.parent.name
        pending_by_channel[ch] += 1

    rejection_reasons: collections.Counter[str] = collections.Counter()
    for p in rejected_files:
        reason = extract_frontmatter_field(p, "rejection_reason")
        if reason:
            rejection_reasons[reason] += 1

    cfg = parse_channels_yaml(root / CHANNELS_YAML_REL)
    health_path = root / HEALTH_JSON_REL
    health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.exists() else {"channels": {}}
    channels_health = health.get("channels", {})

    events = load_jsonl(root / OUTREACH_LOG_REL)
    sent_today_map = count_sent_today_by_channel(events, now)
    counts_24h: collections.Counter[str] = collections.Counter()
    counts_30d: collections.Counter[str] = collections.Counter()
    ch_7d: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)

    for ev in events:
        if not ev.get("timestamp") or not ev.get("event"):
            continue
        try:
            ts = parse_iso(ev["timestamp"])
        except ValueError:
            continue
        if ts > now:
            continue
        kind = ev["event"]
        ch = ev.get("channel", "unknown")
        if ts >= t_30d:
            counts_30d[kind] += 1
        if ts >= t_7d:
            ch_7d[ch][kind] += 1
        if ts >= t_24h:
            counts_24h[kind] += 1

    disabled: list[str] = []
    all_channels = sorted(set(channels_health.keys()) | set(cfg["channels"].keys()) | set(ch_7d.keys()))
    channel_status: dict[str, tuple[bool, str | None]] = {}
    for ch in all_channels:
        st = channels_health.get(ch, {})
        cfg_enabled = bool(cfg["channels"].get(ch, {}).get("enabled", True))
        if not st.get("enabled", True):
            reason = st.get("disabled_reason") or "disabled"
            channel_status[ch] = (False, reason)
            disabled.append(f"{ch} ({reason})")
        elif not cfg_enabled:
            channel_status[ch] = (False, CONFIG_DISABLED_REASON)
            disabled.append(f"{ch} ({CONFIG_DISABLED_REASON})")
        else:
            channel_status[ch] = (True, None)

    ext = external_metrics or {}
    demos_7d = sum(c["demo_booked"] for c in ch_7d.values())
    if "calendly_demos_7d" in ext:
        demos_7d = max(demos_7d, int(ext["calendly_demos_7d"]))

    summary_parts = [
        f"In the last 24 hours: {counts_24h['sent']} sends/posts, {counts_24h['reply']} replies, "
        f"{counts_24h['bounce']} bounces, and {counts_24h['demo_booked']} demos logged.",
        f"Over the last 30 days: {counts_30d['sent']} total sends, {counts_30d['reply']} replies, "
        f"{counts_30d['opt_out']} opt-outs, and {counts_30d['demo_booked']} demos.",
        f"Queue status: {len(pending_files)} pending triage, {len(approved_files)} approved and ready.",
    ]
    if disabled:
        summary_parts.append("Attention: disabled channels detected: " + ", ".join(disabled) + ".")
    else:
        summary_parts.append("All active channels are within health thresholds.")

    lines = [
        f"# Daily Marketing Digest ({date_str})",
        "",
        f"Generated: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "",
        "## Summary",
        "",
        " ".join(summary_parts),
        "",
        "## Queue Snapshot",
        "",
        "| Bucket | Count | Details |",
        "|---|---:|---|",
        f"| Pending triage | {len(pending_files)} | "
        + (", ".join(f"{k}: {v}" for k, v in sorted(pending_by_channel.items())) or "none")
        + " |",
        f"| Approved (ready) | {len(approved_files)} | Ready for 13:00 distribution |",
        f"| Published (total) | {len(published_files)} | Archived executed items |",
        f"| Rejected / Expired | {len(rejected_files)} | "
        + (", ".join(f"{k} ({v})" for k, v in rejection_reasons.most_common(3)) or "none")
        + " |",
        "",
        "## Channel Health and 7-Day Activity",
        "",
        "| Channel | Status | Warm-up Week | Today / Cap | 7d Sent | 7d Replies | 7d Bounces | 7d Blocks |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]

    for ch in all_channels:
        st = channels_health.get(ch, {})
        c = ch_7d[ch]
        is_enabled, _ = channel_status[ch]
        status = "ENABLED" if is_enabled else "DISABLED"
        week = st.get("warm_up_week", "-")
        # Derive today's sends from outreach.jsonl for now.date() so pre-preflight digests are never stale.
        today_cap = f"{sent_today_map.get(ch, 0)} / {st.get('effective_daily_cap', '-')}"
        lines.append(
            f"| {ch} | {status} | {week} | {today_cap} | {c['sent']} | {c['reply']} | {c['bounce']} | {c['block']} |"
        )

    if ext:
        lines.extend(["", "## External Site and Funnel Snapshot", ""])
        for key, val in sorted(ext.items()):
            lines.append(f"- **{key}:** {val}")

    attention: list[str] = []
    if disabled:
        for item in disabled:
            attention.append(f"Investigate and fix disabled channel: {item}")
    if pending_files:
        attention.append(f"Review {len(pending_files)} pending draft(s) during the 11:00 triage window.")
    if approved_files:
        attention.append(f"{len(approved_files)} approved draft(s) waiting for 13:00 distribution.")
    if rejection_reasons:
        top_reasons = ", ".join(f"{reason} ({count})" for reason, count in rejection_reasons.most_common(3))
        attention.append(f"Review top rejection reasons to refine icp-and-voice.md: {top_reasons}.")
    if demos_7d == 0 and sum(c["sent"] for c in ch_7d.values()) >= 20:
        attention.append("20+ sends in 7d with 0 demos booked: inspect reply quality and landing page CTA.")
    if not attention:
        attention.append("No urgent blockers. Keep daily enrichment and Buyer Radar cadence steady.")

    lines.extend(["", "## Attention Needed", ""])
    for item in attention:
        lines.append(f"- {item}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build daily marketing analytics digest.")
    parser.add_argument("--root", default=".", help="Repository root path.")
    parser.add_argument("--now", help="Override current UTC ISO timestamp.")
    parser.add_argument("--external-metrics", help="Optional JSON file with GSC/GA4/Calendly counters.")
    parser.add_argument("--output", help="Optional explicit output path.")
    args = parser.parse_args()

    root = Path(args.root)
    now = utc_now(args.now)
    ext: dict[str, Any] | None = None
    if args.external_metrics:
        ext = json.loads(Path(args.external_metrics).read_text(encoding="utf-8"))

    content = build_digest_markdown(root, now, external_metrics=ext)
    out_path = (
        Path(args.output)
        if args.output
        else root / METRICS_DIR_REL / f"{now.strftime('%Y-%m-%d')}-digest.md"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"Wrote digest: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
