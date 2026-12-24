#!/usr/bin/env python3
"""Record a monthly car rental crawl into emails/runs/ and optionally append to the master CSV.

Preserves the exact 7-column schema without deduplicating rows:
  Name,Website,Phone,Email,Location,Category,Description
"""

import argparse
import csv
import datetime
import os
import re
import tempfile
from typing import Dict, List, Optional, Set

CSV_COLUMNS = [
    "Name",
    "Website",
    "Phone",
    "Email",
    "Location",
    "Category",
    "Description",
]

MONTH_REGEX = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def validate_month(month: str) -> str:
    if not MONTH_REGEX.match(month):
        raise ValueError(f"Invalid --month '{month}': expected YYYY-MM (e.g. 2026-12).")
    return month


def sanitize_cell(value: str) -> str:
    cleaned = re.sub(r"[\r\n\t]+", " ", (value or "")).strip()
    return re.sub(r" {2,}", " ", cleaned)


def load_rows(path: str) -> List[Dict[str, str]]:
    with open(path, "r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} is missing required columns: {missing}")
        return [{col: sanitize_cell(row.get(col) or "") for col in CSV_COLUMNS} for row in reader]


def write_rows(path: str, rows: List[Dict[str, str]]) -> None:
    abs_path = os.path.abspath(path)
    parent = os.path.dirname(abs_path)
    os.makedirs(parent, exist_ok=True)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8", dir=parent, delete=False, prefix=".tmp_monthly_"
        ) as tf:
            tmp_path = tf.name
            writer = csv.DictWriter(tf, fieldnames=CSV_COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp_path, abs_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def append_rows(path: str, rows: List[Dict[str, str]]) -> int:
    """Append rows directly to master CSV without deduplicating (atomic, LF line endings)."""
    exists = os.path.exists(path) and os.path.getsize(path) > 0
    if exists:
        existing = load_rows(path)
        combined = existing + rows
    else:
        combined = list(rows)
    write_rows(path, combined)
    return len(combined)


def extract_unique_emails(rows: List[Dict[str, str]]) -> Set[str]:
    """Return normalized lowercase unique email addresses from CSV rows."""
    emails: Set[str] = set()
    for row in rows:
        raw = row.get("Email") or ""
        for part in raw.replace(";", ",").split(","):
            addr = part.strip().lower()
            if "@" in addr:
                emails.add(addr)
    return emails


def format_stats(
    label: str,
    rows: List[Dict[str, str]],
    baseline_emails: Optional[Set[str]] = None,
) -> str:
    total = len(rows)
    with_email = sum(1 for r in rows if r.get("Email"))
    with_phone = sum(1 for r in rows if r.get("Phone"))
    with_either = sum(1 for r in rows if r.get("Email") or r.get("Phone"))
    unique_emails = extract_unique_emails(rows)
    extra = f", Unique emails: {len(unique_emails)}"
    if baseline_emails is not None:
        new_unique = unique_emails - baseline_emails
        extra += f", New unique vs baseline: {len(new_unique)}"
    return (
        f"{label}: {total} rows "
        f"(Email: {with_email}, Phone: {with_phone}, Email or Phone: {with_either}{extra})"
    )


def main() -> int:
    default_month = datetime.date.today().strftime("%Y-%m")
    parser = argparse.ArgumentParser(
        description="Save a validated monthly CSV snapshot and optionally append to master CSV."
    )
    parser.add_argument("--input", required=True, help="Input 7-column CSV from discovery/crawl.")
    parser.add_argument(
        "--month",
        default=default_month,
        help=f"Month tag in YYYY-MM format (default: {default_month}).",
    )
    parser.add_argument(
        "--runs-dir",
        default="emails/runs",
        help="Directory for monthly CSV snapshots (default: emails/runs).",
    )
    parser.add_argument(
        "--append-master",
        default="",
        help="Optional master CSV path (e.g. emails/p2p_car_rental_companies.csv) to append rows without dedupe.",
    )
    parser.add_argument(
        "--baseline-master",
        default="",
        help="Optional baseline CSV path to count new unique emails against (defaults to --append-master before appending).",
    )
    args = parser.parse_args()

    try:
        month = validate_month(args.month)
    except ValueError as exc:
        raise SystemExit(str(exc))

    rows = load_rows(args.input)
    baseline_path = args.baseline_master or args.append_master
    baseline_emails: Optional[Set[str]] = None
    if baseline_path and os.path.exists(baseline_path) and os.path.getsize(baseline_path) > 0:
        baseline_emails = extract_unique_emails(load_rows(baseline_path))

    snapshot_path = os.path.join(args.runs_dir, f"car_rentals_{month}.csv")
    write_rows(snapshot_path, rows)
    print(f"Saved monthly snapshot -> {snapshot_path}")
    print(format_stats("Monthly snapshot", rows, baseline_emails=baseline_emails))

    if args.append_master:
        total_master = append_rows(args.append_master, rows)
        print(f"Appended {len(rows)} rows to {args.append_master} (new total: {total_master} rows, no dedupe).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
