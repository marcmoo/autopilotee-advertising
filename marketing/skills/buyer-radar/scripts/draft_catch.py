#!/usr/bin/env python3
"""Deduplicate discovered community threads and stage reply drafts into marketing/queue/pending/.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse, urlunparse

VALID_CHANNELS = {"reddit", "x", "threads", "facebook"}
VALID_SEGMENTS = {"turo_host", "fleet", "dealer", "entrepreneur", "specialty", "unknown"}


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    return urlunparse((scheme, netloc, path, "", "", ""))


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


def load_seen_urls(seen_path: Path) -> set[str]:
    if not seen_path.exists():
        return set()
    urls: set[str] = set()
    for line in seen_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
            if item.get("normalized_url"):
                urls.add(item["normalized_url"])
        except json.JSONDecodeError:
            continue
    return urls


def slugify(text: str, max_len: int = 36) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].strip("-")) or "thread"


def yaml_escape(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{escaped}"'


def check_disclosure(body: str) -> bool:
    lower = body.lower()
    if "carsharingwhitelabel" not in lower:
        return True
    disclosure_markers = ("disclosure", "i work on", "i build", "we built", "affiliated", "founder")
    return any(marker in lower for marker in disclosure_markers)


def cmd_check_seen(args: argparse.Namespace) -> int:
    seen_path = Path(args.root) / "marketing/state/logs/seen_threads.jsonl"
    norm = normalize_url(args.url)
    seen = load_seen_urls(seen_path)
    if norm in seen:
        print(f"SEEN: {norm}")
        return 1
    print(f"NEW: {norm}")
    return 0


def cmd_create(args: argparse.Namespace) -> int:
    root = Path(args.root)
    seen_path = root / "marketing/state/logs/seen_threads.jsonl"
    norm_url = normalize_url(args.url)
    seen = load_seen_urls(seen_path)

    if norm_url in seen and not args.force:
        print(f"Duplicate thread URL already processed: {norm_url}", file=sys.stderr)
        return 1

    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8").strip()
    else:
        body = (args.body or "").strip()

    if not body:
        print("Draft body is required (--body or --body-file).", file=sys.stderr)
        return 1

    if not check_disclosure(body) and not args.allow_missing_disclosure:
        print(
            "Product mentioned without affiliation disclosure. Add disclosure or pass --allow-missing-disclosure.",
            file=sys.stderr,
        )
        return 1

    now = utc_now(args.now)
    expires = now + dt.timedelta(hours=args.ttl_hours)
    date_part = now.strftime("%Y-%m-%d")

    out_dir = root / "marketing/queue/pending" / args.channel
    out_dir.mkdir(parents=True, exist_ok=True)

    base_slug = slugify(args.title)
    seq = 1
    while True:
        draft_id = f"{args.channel}-{date_part}-{seq:03d}-{base_slug}"
        out_path = out_dir / f"{draft_id}.md"
        if not out_path.exists():
            break
        seq += 1

    frontmatter = "\n".join(
        [
            "---",
            f"id: {draft_id}",
            f"channel: {args.channel}",
            "type: reply",
            f"created_at: {fmt_iso(now)}",
            f"expires_at: {fmt_iso(expires)}",
            f"target_url: {yaml_escape(args.url.strip())}",
            f"thread_title: {yaml_escape(args.title.strip())}",
            'lead_id: ""',
            f"segment: {args.segment}",
            f"intent_score: {args.intent}",
            f"utm_slug: {args.utm_slug or ''}",
            "status: pending",
            "---",
            "",
        ]
    )
    out_path.write_text(frontmatter + body + "\n", encoding="utf-8")

    seen_path.parent.mkdir(parents=True, exist_ok=True)
    with seen_path.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {
                    "timestamp": fmt_iso(now),
                    "channel": args.channel,
                    "normalized_url": norm_url,
                    "draft_id": draft_id,
                    "intent_score": args.intent,
                }
            )
            + "\n"
        )

    print(f"Created draft: {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Buyer radar thread deduplicator and draft stager.")
    parser.add_argument("--root", default=".", help="Repository root path.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check-seen", help="Exit 0 if URL is new, 1 if already seen.")
    p_check.add_argument("--url", required=True)
    p_check.set_defaults(func=cmd_check_seen)

    p_create = sub.add_parser("create", help="Stage a reply draft in queue/pending/<channel>/.")
    p_create.add_argument("--channel", required=True, choices=sorted(VALID_CHANNELS))
    p_create.add_argument("--url", required=True)
    p_create.add_argument("--title", required=True)
    p_create.add_argument("--segment", default="unknown", choices=sorted(VALID_SEGMENTS))
    p_create.add_argument("--intent", type=int, required=True, choices=[1, 2, 3, 4, 5])
    p_create.add_argument("--utm-slug", default="")
    p_create.add_argument("--ttl-hours", type=int, default=24)
    p_create.add_argument("--body", default="")
    p_create.add_argument("--body-file", default="")
    p_create.add_argument("--now", help="Override current UTC ISO timestamp.")
    p_create.add_argument("--force", action="store_true", help="Allow duplicate URL.")
    p_create.add_argument("--allow-missing-disclosure", action="store_true")
    p_create.set_defaults(func=cmd_create)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
