#!/usr/bin/env python3
"""Deduplicate discovered community threads and stage reply drafts into marketing/queue/pending/.

Python 3 standard library only. Run from repository root or pass --root.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from common import (
    QUEUE_DIR_REL,
    SEEN_THREADS_LOG_REL,
    append_jsonl,
    fmt_iso,
    iter_md_files,
    load_jsonl,
    serialize_frontmatter,
    utc_now,
)

VALID_CHANNELS = {"reddit", "x", "threads", "facebook"}
VALID_SEGMENTS = {"turo_host", "fleet", "dealer", "entrepreneur", "specialty", "unknown"}
MIN_STAGE_INTENT = 3

# Only strip known tracking/referral query parameters so identity-bearing params
# such as Facebook's story_fbid and id are preserved during deduplication.
TRACKING_QUERY_PARAMS = {
    "app",
    "dclid",
    "fbclid",
    "feature",
    "gclid",
    "igsh",
    "igshid",
    "mc_cid",
    "mc_eid",
    "mibextid",
    "msclkid",
    "rdid",
    "ref",
    "ref_src",
    "ref_url",
    "s",
    "share_id",
    "si",
    "source",
    "yclid",
}


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    kept_params = sorted(
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_QUERY_PARAMS
    )
    query = urlencode(kept_params, doseq=True)
    return urlunparse((scheme, netloc, path, "", query, ""))


def load_seen_urls(seen_path: Path) -> set[str]:
    return {
        item["normalized_url"]
        for item in load_jsonl(seen_path)
        if item.get("normalized_url")
    }


def slugify(text: str, max_len: int = 36) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].strip("-")) or "thread"


def check_disclosure(body: str) -> bool:
    lower = body.lower()
    if "carsharingwhitelabel" not in lower:
        return True
    disclosure_markers = ("disclosure", "i work on", "i build", "we built", "affiliated", "founder")
    return any(marker in lower for marker in disclosure_markers)


def allocate_draft_id(queue_root: Path, channel: str, date_part: str, title: str) -> str:
    """Allocate a sequence ID unused across all queue states (pending, approved, published, rejected)."""
    existing_names = {p.name for p in iter_md_files(queue_root)}
    base_slug = slugify(title)
    seq = 1
    while True:
        draft_id = f"{channel}-{date_part}-{seq:03d}-{base_slug}"
        if f"{draft_id}.md" not in existing_names:
            return draft_id
        seq += 1


def cmd_check_seen(args: argparse.Namespace) -> int:
    seen_path = Path(args.root) / SEEN_THREADS_LOG_REL
    norm = normalize_url(args.url)
    seen = load_seen_urls(seen_path)
    if norm in seen:
        print(f"SEEN: {norm}")
        return 1
    print(f"NEW: {norm}")
    return 0


def cmd_create(args: argparse.Namespace) -> int:
    root = Path(args.root)
    seen_path = root / SEEN_THREADS_LOG_REL
    norm_url = normalize_url(args.url)
    seen = load_seen_urls(seen_path)

    if args.intent < MIN_STAGE_INTENT:
        print(
            f"Intent score {args.intent} is below minimum {MIN_STAGE_INTENT}; skipping draft.",
            file=sys.stderr,
        )
        return 1

    if norm_url in seen:
        print(f"Duplicate thread URL already processed: {norm_url}", file=sys.stderr)
        return 1

    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8").strip()
    else:
        body = (args.body or "").strip()

    if not body:
        print("Draft body is required (--body or --body-file).", file=sys.stderr)
        return 1

    if not check_disclosure(body):
        print(
            "Product mentioned without affiliation disclosure. Add explicit affiliation disclosure.",
            file=sys.stderr,
        )
        return 1

    now = utc_now(args.now)
    expires = now + dt.timedelta(hours=args.ttl_hours)
    date_part = now.strftime("%Y-%m-%d")

    queue_root = root / QUEUE_DIR_REL
    out_dir = queue_root / "pending" / args.channel
    out_dir.mkdir(parents=True, exist_ok=True)

    draft_id = allocate_draft_id(queue_root, args.channel, date_part, args.title)
    out_path = out_dir / f"{draft_id}.md"

    meta = {
        "id": draft_id,
        "channel": args.channel,
        "type": "reply",
        "created_at": fmt_iso(now),
        "expires_at": fmt_iso(expires),
        "target_url": args.url.strip(),
        "thread_title": args.title.strip(),
        "lead_id": "",
        "segment": args.segment,
        "intent_score": str(args.intent),
        "utm_slug": args.utm_slug or "",
        "status": "pending",
    }
    out_path.write_text(serialize_frontmatter(meta, body), encoding="utf-8")

    append_jsonl(
        seen_path,
        {
            "timestamp": fmt_iso(now),
            "channel": args.channel,
            "normalized_url": norm_url,
            "draft_id": draft_id,
            "intent_score": args.intent,
        },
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
    p_create.set_defaults(func=cmd_create)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
