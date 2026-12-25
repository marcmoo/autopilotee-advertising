#!/usr/bin/env python3
"""Manage marketing/queue/ drafts: validate, expire stale, list ready, mark published/rejected.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import (
    CHANNELS_YAML_REL,
    CONFIG_DISABLED_REASON,
    HEALTH_JSON_REL,
    OUTREACH_LOG_REL,
    QUEUE_DIR_REL,
    append_jsonl,
    count_sent_today_by_channel,
    evaluate_health,
    fmt_iso,
    iter_md_files,
    load_jsonl,
    parse_channels_yaml,
    parse_frontmatter,
    parse_iso,
    serialize_frontmatter,
    utc_now,
)

REQUIRED_FIELDS = ("id", "channel", "type", "created_at", "status")
PLACEHOLDER_RE = re.compile(
    r"(\{[A-Za-z][A-Za-z0-9_ -]*\}|\[(?:Name|Company|Your Name|Your Title|Phone|Sender Name|Physical mailing address|one-click unsubscribe link)\])",
    re.IGNORECASE,
)
SUBJECT_LINE_RE = re.compile(r"^\s*subject:\s*(\S.+)$", re.IGNORECASE | re.MULTILINE)
SENDER_LINE_RE = re.compile(r"^\s*(?:from|sender):\s*(\S.+)$", re.IGNORECASE | re.MULTILINE)
ADDRESS_LINE_RE = re.compile(
    r"^\s*(?:physical\s+address|mailing\s+address|address):\s*(\S.+)$",
    re.IGNORECASE | re.MULTILINE,
)
PO_BOX_RE = re.compile(r"\bP\.?\s*O\.?\s*Box\s+\d+\b", re.IGNORECASE)
STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+[A-Za-z0-9.' -]+\b"
    r"(?:St|Street|Ave|Avenue|Blvd|Boulevard|Rd|Road|Dr|Drive|Ln|Lane|Way|Ct|Court|Pl|Place|"
    r"Pkwy|Parkway|Cir|Circle|Ter|Terrace|Hwy|Highway|Ste|Suite|Floor|Fl)\b\.?",
    re.IGNORECASE,
)
US_CITY_STATE_ZIP_RE = re.compile(r",\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?\b")


def _has_sender_identity(meta: dict[str, str], body: str) -> bool:
    for key in ("sender", "from", "sender_name"):
        if meta.get(key, "").strip():
            return True
    if SENDER_LINE_RE.search(body):
        return True

    # Support cold-email.md / outreach_template.md footer blocks where the sender name
    # sits directly above a standalone brand domain line.
    lines = [line.strip() for line in body.splitlines()]
    for idx, line in enumerate(lines):
        if line.lower() in ("carsharingwhitelabel.com", "www.carsharingwhitelabel.com"):
            for back in range(1, 4):
                prev_idx = idx - back
                if prev_idx < 0:
                    break
                candidate = lines[prev_idx]
                if not candidate:
                    break
                lower = candidate.lower()
                if (
                    2 <= len(candidate) <= 60
                    and "http://" not in lower
                    and "https://" not in lower
                    and not lower.startswith(("hi ", "hello ", "dear ", "subject:", "unsubscribe", "- "))
                    and not candidate.endswith((".", "?", "!"))
                    and re.search(r"[A-Za-z]{2,}", candidate)
                ):
                    return True
    return False


def _has_physical_address(meta: dict[str, str], body: str) -> bool:
    for key in ("physical_address", "mailing_address"):
        if meta.get(key, "").strip():
            return True
    if ADDRESS_LINE_RE.search(body):
        return True
    return bool(
        PO_BOX_RE.search(body)
        or STREET_ADDRESS_RE.search(body)
        or US_CITY_STATE_ZIP_RE.search(body)
    )


def validate_draft_file(path: Path) -> list[str]:
    errors: list[str] = []
    text = path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    if not meta:
        return ["missing YAML frontmatter"]

    for field in REQUIRED_FIELDS:
        if not meta.get(field):
            errors.append(f"missing required field '{field}'")

    if not body.strip():
        errors.append("empty draft body")

    placeholder_targets = [
        body,
        meta.get("subject", ""),
        meta.get("sender", ""),
        meta.get("from", ""),
        meta.get("sender_name", ""),
        meta.get("physical_address", ""),
        meta.get("mailing_address", ""),
    ]
    placeholders: list[str] = []
    for chunk in placeholder_targets:
        if chunk:
            placeholders.extend(PLACEHOLDER_RE.findall(chunk))
    if placeholders:
        errors.append(f"unresolved placeholders: {', '.join(sorted(set(placeholders)))}")

    if meta.get("channel") == "email":
        lower_body = body.lower()
        if "unsubscribe" not in lower_body:
            errors.append("email draft missing unsubscribe instruction/link")
        if not meta.get("subject", "").strip() and not SUBJECT_LINE_RE.search(body):
            errors.append("email draft missing Subject line or subject frontmatter")
        if not _has_sender_identity(meta, body):
            errors.append("email draft missing real sender identity")
        if not _has_physical_address(meta, body):
            errors.append("email draft missing physical mailing address")

    return errors


def _unique_dest(dest_dir: Path, filename: str) -> Path:
    dest = dest_dir / filename
    if not dest.exists():
        return dest
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    seq = 2
    while True:
        candidate = dest_dir / f"{stem}-{seq}{suffix}"
        if not candidate.exists():
            return candidate
        seq += 1


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.root)
    queue_dir = root / QUEUE_DIR_REL
    if args.scope == "all":
        targets = iter_md_files(queue_dir / "pending") + iter_md_files(queue_dir / "approved")
    else:
        targets = iter_md_files(queue_dir / args.scope)

    failures = 0
    for path in targets:
        errs = validate_draft_file(path)
        if errs:
            failures += 1
            print(f"INVALID {path}: {'; '.join(errs)}")
    if failures:
        print(f"Validation failed: {failures}/{len(targets)} invalid draft(s).")
        return 1
    print(f"Validation passed: {len(targets)} draft(s) checked.")
    return 0


def cmd_expire_stale(args: argparse.Namespace) -> int:
    root = Path(args.root)
    now = utc_now(args.now)
    queue_dir = root / QUEUE_DIR_REL
    rejected_dir = queue_dir / "rejected"
    rejected_dir.mkdir(parents=True, exist_ok=True)

    if args.scope == "all":
        targets = iter_md_files(queue_dir / "pending") + iter_md_files(queue_dir / "approved")
    else:
        targets = iter_md_files(queue_dir / args.scope)

    expired_count = 0
    for path in targets:
        meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
        exp_raw = meta.get("expires_at", "").strip()
        if not exp_raw:
            continue
        try:
            exp_dt = utc_now(exp_raw)
        except ValueError:
            continue
        if exp_dt <= now:
            meta["status"] = "expired"
            meta["rejection_reason"] = "expired_after_ttl"
            meta["expired_at"] = fmt_iso(now)
            dest = _unique_dest(rejected_dir, path.name)
            dest.write_text(serialize_frontmatter(meta, body), encoding="utf-8")
            path.unlink()
            expired_count += 1
            print(f"Expired: {path.name} -> {dest}")

    print(f"Expired {expired_count} stale draft(s).")
    return 0


def cmd_list_ready(args: argparse.Namespace) -> int:
    root = Path(args.root)
    now = utc_now(args.now)
    thirty_days_ago = now - dt.timedelta(days=30)

    approved_dir = root / QUEUE_DIR_REL / "approved"
    health_path = root / HEALTH_JSON_REL
    if not health_path.exists():
        print(f"Missing health state: {health_path}", file=sys.stderr)
        return 1

    cfg = parse_channels_yaml(root / CHANNELS_YAML_REL)
    freq_cfg = cfg["frequency_caps"]
    suppress_opt_outs = bool(freq_cfg.get("suppress_opt_outs", True))
    max_touches_30d = int(freq_cfg.get("max_touches_per_lead_per_30_days", 3))

    health = json.loads(health_path.read_text(encoding="utf-8"))
    channels = health.get("channels", {})
    health_updated_date: dt.date | None = None
    if health.get("updated_at"):
        try:
            health_updated_date = parse_iso(health["updated_at"]).date()
        except ValueError:
            health_updated_date = None

    events = load_jsonl(root / OUTREACH_LOG_REL)
    live_sent_today = count_sent_today_by_channel(events, now)

    opted_out_leads: set[str] = set()
    lead_touches_30d: collections.Counter[str] = collections.Counter()
    for ev in events:
        lead_id = (ev.get("lead_id") or "").strip()
        if not lead_id or not ev.get("timestamp"):
            continue
        try:
            ts = parse_iso(ev["timestamp"])
        except ValueError:
            continue
        if ts > now:
            continue
        kind = ev.get("event")
        if kind == "opt_out":
            opted_out_leads.add(lead_id)
        elif kind == "sent" and ts >= thirty_days_ago:
            lead_touches_30d[lead_id] += 1

    remaining: dict[str, int] = {}
    channel_disabled_reason: dict[str, str] = {}
    for ch, st in channels.items():
        cfg_enabled = bool(cfg["channels"].get(ch, {}).get("enabled", True))
        if not st.get("enabled", False):
            remaining[ch] = 0
            channel_disabled_reason[ch] = str(st.get("disabled_reason") or "disabled")
            continue
        if not cfg_enabled:
            remaining[ch] = 0
            channel_disabled_reason[ch] = CONFIG_DISABLED_REASON
            continue
        cached_today = int(st.get("sent_today", 0)) if health_updated_date == now.date() else 0
        sent_today = max(live_sent_today.get(ch, 0), cached_today)
        remaining[ch] = max(0, int(st.get("effective_daily_cap", 0)) - sent_today)

    ready: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for path in iter_md_files(approved_dir):
        errs = validate_draft_file(path)
        meta, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
        ch = meta.get("channel", "unknown")
        if errs:
            skipped.append({"file": str(path), "reason": "invalid: " + "; ".join(errs)})
            continue

        exp_raw = meta.get("expires_at", "").strip()
        if exp_raw:
            try:
                if utc_now(exp_raw) <= now:
                    skipped.append({"file": str(path), "reason": "draft expired after TTL"})
                    continue
            except ValueError:
                pass

        if ch not in channels:
            skipped.append({"file": str(path), "reason": f"unknown channel '{ch}'"})
            continue
        if ch in channel_disabled_reason:
            skipped.append(
                {
                    "file": str(path),
                    "reason": f"channel '{ch}' disabled ({channel_disabled_reason[ch]})",
                }
            )
            continue

        lead_id = meta.get("lead_id", "").strip()
        if lead_id:
            if suppress_opt_outs and lead_id in opted_out_leads:
                skipped.append({"file": str(path), "reason": f"lead '{lead_id}' opted out"})
                continue
            if lead_touches_30d[lead_id] >= max_touches_30d:
                skipped.append(
                    {
                        "file": str(path),
                        "reason": f"lead '{lead_id}' reached 30d frequency cap ({max_touches_30d})",
                    }
                )
                continue

        if remaining.get(ch, 0) <= 0:
            skipped.append({"file": str(path), "reason": f"channel '{ch}' daily cap reached"})
            continue

        remaining[ch] -= 1
        if lead_id:
            lead_touches_30d[lead_id] += 1
        ready.append(
            {
                "file": str(path),
                "id": meta.get("id", path.stem),
                "channel": ch,
                "type": meta.get("type", ""),
                "target_url": meta.get("target_url", ""),
                "lead_id": lead_id,
            }
        )

    if args.json:
        print(json.dumps({"ready": ready, "skipped": skipped}, indent=2))
    else:
        print(f"Ready to distribute: {len(ready)} item(s)")
        for item in ready:
            print(f"  - [{item['channel']}] {item['id']} -> {item['file']}")
        if skipped:
            print(f"Skipped: {len(skipped)} item(s)")
            for item in skipped:
                print(f"  - {item['file']} ({item['reason']})")
    return 0


def cmd_mark_published(args: argparse.Namespace) -> int:
    root = Path(args.root)
    src = Path(args.file)
    if not src.exists():
        print(f"File not found: {src}", file=sys.stderr)
        return 1

    approved_dir = (root / QUEUE_DIR_REL / "approved").resolve()
    if not src.resolve().is_relative_to(approved_dir):
        print(
            f"Refusing to publish unapproved draft outside {approved_dir}: {src}",
            file=sys.stderr,
        )
        return 1

    now = utc_now(args.now)
    meta, body = parse_frontmatter(src.read_text(encoding="utf-8"))
    meta["status"] = "published"
    meta["published_at"] = fmt_iso(now)
    if args.live_url:
        meta["live_url"] = args.live_url
    if args.lead_id:
        meta["lead_id"] = args.lead_id

    pub_dir = root / QUEUE_DIR_REL / "published"
    pub_dir.mkdir(parents=True, exist_ok=True)
    dest = _unique_dest(pub_dir, src.name)
    dest.write_text(serialize_frontmatter(meta, body), encoding="utf-8")
    src.unlink()

    append_jsonl(
        root / OUTREACH_LOG_REL,
        {
            "timestamp": fmt_iso(now),
            "channel": meta.get("channel", "unknown"),
            "event": "sent",
            "lead_id": meta.get("lead_id", ""),
            "draft_id": meta.get("id", src.stem),
            "live_url": args.live_url or "",
            "note": "published from approved queue",
        },
    )
    evaluate_health(root, now=now)

    print(f"Marked published: {dest}")
    return 0


def cmd_mark_rejected(args: argparse.Namespace) -> int:
    root = Path(args.root)
    src = Path(args.file)
    if not src.exists():
        print(f"File not found: {src}", file=sys.stderr)
        return 1

    now = utc_now(args.now)
    meta, body = parse_frontmatter(src.read_text(encoding="utf-8"))
    meta["status"] = "rejected"
    meta["rejected_at"] = fmt_iso(now)
    meta["rejection_reason"] = args.reason.strip()

    rej_dir = root / QUEUE_DIR_REL / "rejected"
    rej_dir.mkdir(parents=True, exist_ok=True)
    dest = _unique_dest(rej_dir, src.name)
    dest.write_text(serialize_frontmatter(meta, body), encoding="utf-8")
    src.unlink()

    print(f"Marked rejected: {dest} ({args.reason.strip()})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Marketing approval queue helper CLI.")
    parser.add_argument("--root", default=".", help="Repository root path.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate frontmatter and compliance rules on drafts.")
    p_val.add_argument("--scope", default="all", choices=["pending", "approved", "all"])
    p_val.set_defaults(func=cmd_validate)

    p_exp = sub.add_parser("expire-stale", help="Move expired pending or approved drafts to queue/rejected/.")
    p_exp.add_argument("--scope", default="all", choices=["pending", "approved", "all"])
    p_exp.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_exp.set_defaults(func=cmd_expire_stale)

    p_ready = sub.add_parser("list-ready", help="List approved items allowed by caps, TTL, and lead history.")
    p_ready.add_argument("--json", action="store_true")
    p_ready.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_ready.set_defaults(func=cmd_list_ready)

    p_pub = sub.add_parser("mark-published", help="Move approved draft to published/, log send, and refresh health.")
    p_pub.add_argument("--file", required=True)
    p_pub.add_argument("--live-url", default="")
    p_pub.add_argument("--lead-id", default="")
    p_pub.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_pub.set_defaults(func=cmd_mark_published)

    p_rej = sub.add_parser("mark-rejected", help="Move draft to rejected/ with feedback reason.")
    p_rej.add_argument("--file", required=True)
    p_rej.add_argument("--reason", required=True)
    p_rej.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_rej.set_defaults(func=cmd_mark_rejected)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
