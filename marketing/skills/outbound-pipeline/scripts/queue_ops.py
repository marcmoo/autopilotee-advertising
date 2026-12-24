#!/usr/bin/env python3
"""Manage marketing/queue/ drafts: validate, expire stale, list ready, mark published/rejected.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = ("id", "channel", "type", "created_at", "status")
PLACEHOLDER_RE = re.compile(r"(\{[A-Za-z][A-Za-z0-9_ ]*\}|\[(?:Name|Company|Your Name|Your Title|Phone)\])")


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


def fmt_iso(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
        val = raw_val.strip()
        if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
            val = val[1:-1]
        meta[key.strip()] = val

    body = "\n".join(lines[end_idx + 1 :]).lstrip("\n")
    return meta, body


def serialize_frontmatter(meta: dict[str, str], body: str) -> str:
    lines = ["---"]
    for key, val in meta.items():
        if any(ch in val for ch in (":", "#", '"', "\n")):
            escaped = val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
            lines.append(f'{key}: "{escaped}"')
        elif val == "":
            lines.append(f'{key}: ""')
        else:
            lines.append(f"{key}: {val}")
    lines.append("---")
    return "\n".join(lines) + "\n\n" + body.rstrip() + "\n"


def iter_draft_files(base_dir: Path) -> list[Path]:
    if not base_dir.exists():
        return []
    return sorted(
        p for p in base_dir.rglob("*.md") if p.is_file() and p.name.lower() != "readme.md"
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

    placeholders = PLACEHOLDER_RE.findall(body)
    if placeholders:
        errors.append(f"unresolved placeholders: {', '.join(sorted(set(placeholders)))}")

    if meta.get("channel") == "email":
        lower_body = body.lower()
        if "unsubscribe" not in lower_body:
            errors.append("email draft missing unsubscribe instruction/link")
        if "subject:" not in lower_body and not meta.get("subject"):
            errors.append("email draft missing Subject line or subject frontmatter")

    return errors


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.root)
    queue_dir = root / "marketing/queue"
    if args.scope == "all":
        targets = iter_draft_files(queue_dir / "pending") + iter_draft_files(queue_dir / "approved")
    else:
        targets = iter_draft_files(queue_dir / args.scope)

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
    pending_dir = root / "marketing/queue/pending"
    rejected_dir = root / "marketing/queue/rejected"
    rejected_dir.mkdir(parents=True, exist_ok=True)

    expired_count = 0
    for path in iter_draft_files(pending_dir):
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
            dest = rejected_dir / path.name
            dest.write_text(serialize_frontmatter(meta, body), encoding="utf-8")
            path.unlink()
            expired_count += 1
            print(f"Expired: {path.name} -> {dest}")

    print(f"Expired {expired_count} stale draft(s).")
    return 0


def cmd_list_ready(args: argparse.Namespace) -> int:
    root = Path(args.root)
    approved_dir = root / "marketing/queue/approved"
    health_path = root / "marketing/state/account-health.json"
    if not health_path.exists():
        print(f"Missing health state: {health_path}", file=sys.stderr)
        return 1

    health = json.loads(health_path.read_text(encoding="utf-8"))
    channels = health.get("channels", {})
    remaining: dict[str, int] = {}
    for ch, st in channels.items():
        if st.get("enabled", False):
            headroom = max(0, int(st.get("effective_daily_cap", 0)) - int(st.get("sent_today", 0)))
            remaining[ch] = headroom
        else:
            remaining[ch] = 0

    ready: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []

    for path in iter_draft_files(approved_dir):
        errs = validate_draft_file(path)
        meta, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
        ch = meta.get("channel", "unknown")
        if errs:
            skipped.append({"file": str(path), "reason": "invalid: " + "; ".join(errs)})
            continue
        if ch not in channels:
            skipped.append({"file": str(path), "reason": f"unknown channel '{ch}'"})
            continue
        if not channels[ch].get("enabled", False):
            skipped.append(
                {
                    "file": str(path),
                    "reason": f"channel '{ch}' disabled ({channels[ch].get('disabled_reason')})",
                }
            )
            continue
        if remaining.get(ch, 0) <= 0:
            skipped.append({"file": str(path), "reason": f"channel '{ch}' daily cap reached"})
            continue

        remaining[ch] -= 1
        ready.append(
            {
                "file": str(path),
                "id": meta.get("id", path.stem),
                "channel": ch,
                "type": meta.get("type", ""),
                "target_url": meta.get("target_url", ""),
                "lead_id": meta.get("lead_id", ""),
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

    now = utc_now(args.now)
    meta, body = parse_frontmatter(src.read_text(encoding="utf-8"))
    meta["status"] = "published"
    meta["published_at"] = fmt_iso(now)
    if args.live_url:
        meta["live_url"] = args.live_url
    if args.lead_id:
        meta["lead_id"] = args.lead_id

    pub_dir = root / "marketing/queue/published"
    pub_dir.mkdir(parents=True, exist_ok=True)
    dest = pub_dir / src.name
    dest.write_text(serialize_frontmatter(meta, body), encoding="utf-8")
    src.unlink()

    log_path = root / "marketing/state/logs/outreach.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "timestamp": fmt_iso(now),
                    "channel": meta.get("channel", "unknown"),
                    "event": "sent",
                    "lead_id": meta.get("lead_id", ""),
                    "draft_id": meta.get("id", src.stem),
                    "live_url": args.live_url or "",
                    "note": "published from approved queue",
                }
            )
            + "\n"
        )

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

    rej_dir = root / "marketing/queue/rejected"
    rej_dir.mkdir(parents=True, exist_ok=True)
    dest = rej_dir / src.name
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

    p_exp = sub.add_parser("expire-stale", help="Move expired pending drafts to queue/rejected/.")
    p_exp.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_exp.set_defaults(func=cmd_expire_stale)

    p_ready = sub.add_parser("list-ready", help="List approved items allowed by account-health caps.")
    p_ready.add_argument("--json", action="store_true")
    p_ready.set_defaults(func=cmd_list_ready)

    p_pub = sub.add_parser("mark-published", help="Move approved draft to published/ and log send.")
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
