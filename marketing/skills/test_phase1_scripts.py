#!/usr/bin/env python3
"""End-to-end unit tests for Phase 1 marketing automation scripts."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CHECK_HEALTH = REPO_ROOT / "marketing/skills/account-health/scripts/check_health.py"
DRAFT_CATCH = REPO_ROOT / "marketing/skills/buyer-radar/scripts/draft_catch.py"
QUEUE_OPS = REPO_ROOT / "marketing/skills/outbound-pipeline/scripts/queue_ops.py"
BUILD_DIGEST = REPO_ROOT / "marketing/skills/analytics-digest/scripts/build_digest.py"


class Phase1ScriptsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="mkt_phase1_"))
        (self.tmp / "marketing/context").mkdir(parents=True)
        (self.tmp / "marketing/state/logs").mkdir(parents=True)
        (self.tmp / "marketing/state/metrics").mkdir(parents=True)
        for sub in ("pending/reddit", "pending/email", "approved", "published", "rejected"):
            (self.tmp / "marketing/queue" / sub).mkdir(parents=True)

        shutil.copy(
            REPO_ROOT / "marketing/context/channels.yaml",
            self.tmp / "marketing/context/channels.yaml",
        )
        shutil.copy(
            REPO_ROOT / "marketing/state/account-health.json",
            self.tmp / "marketing/state/account-health.json",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, script: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), "--root", str(self.tmp), *args],
            capture_output=True,
            text=True,
        )

    def test_account_health_warmup_trip_and_reset(self) -> None:
        # Healthy initial check
        res = self.run_cli(CHECK_HEALTH, "check", "--now", "2026-12-24T08:30:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)

        # Advance email warm-up week 1 -> 2 (0.3 -> 0.5 of 30 = 15)
        res = self.run_cli(CHECK_HEALTH, "advance-week", "--channel", "email")
        self.assertEqual(res.returncode, 0, res.stderr)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertEqual(health["channels"]["email"]["warm_up_week"], 2)
        self.assertEqual(health["channels"]["email"]["effective_daily_cap"], 15)

        # Record 10 sends + 1 bounce (10% > 5%) -> should trip circuit breaker (exit 2)
        for i in range(10):
            r = self.run_cli(
                CHECK_HEALTH,
                "record",
                "--channel",
                "email",
                "--event",
                "sent",
                "--lead-id",
                f"l-{i}",
                "--now",
                "2026-12-24T13:00:00Z",
            )
            self.assertEqual(r.returncode, 0, r.stderr)

        r_bounce = self.run_cli(
            CHECK_HEALTH,
            "record",
            "--channel",
            "email",
            "--event",
            "bounce",
            "--lead-id",
            "l-0",
            "--now",
            "2026-12-24T13:05:00Z",
        )
        self.assertEqual(r_bounce.returncode, 2)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertFalse(health["channels"]["email"]["enabled"])
        self.assertIn("bounce_rate", health["channels"]["email"]["disabled_reason"])

        # Human reset re-enables channel
        r_reset = self.run_cli(
            CHECK_HEALTH,
            "reset",
            "--channel",
            "email",
            "--reason",
            "Removed invalid emails",
            "--now",
            "2026-12-24T14:00:00Z",
        )
        self.assertEqual(r_reset.returncode, 0, r_reset.stderr)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertTrue(health["channels"]["email"]["enabled"])

    def test_buyer_radar_dedupe_disclosure_and_queue_lifecycle(self) -> None:
        url = "https://www.reddit.com/r/turo/comments/abc123/going_off_turo/"

        # Rejects missing affiliation disclosure when product is named
        r_bad = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "reddit",
            "--url",
            url,
            "--title",
            "Moving off Turo",
            "--segment",
            "turo_host",
            "--intent",
            "5",
            "--body",
            "Try carsharingwhitelabel.com right now!",
            "--now",
            "2026-12-24T09:00:00Z",
        )
        self.assertNotEqual(r_bad.returncode, 0)

        # Accepts valid value-first draft with disclosure
        r_ok = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "reddit",
            "--url",
            url,
            "--title",
            "Moving off Turo",
            "--segment",
            "turo_host",
            "--intent",
            "5",
            "--utm-slug",
            "reddit-turo",
            "--body",
            "Focus on commercial insurance and DL checks first. Full disclosure: I work on carsharingwhitelabel.com.",
            "--now",
            "2026-12-24T09:00:00Z",
        )
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

        # Duplicate URL is blocked
        r_dup = self.run_cli(DRAFT_CATCH, "check-seen", "--url", url + "?utm_source=test")
        self.assertEqual(r_dup.returncode, 1)

        # Validate pending queue passes
        self.assertEqual(self.run_cli(QUEUE_OPS, "validate", "--scope", "pending").returncode, 0)

        # Approve draft by moving to approved/
        pending_files = list((self.tmp / "marketing/queue/pending/reddit").glob("*.md"))
        self.assertEqual(len(pending_files), 1)
        approved_path = self.tmp / "marketing/queue/approved" / pending_files[0].name
        shutil.move(str(pending_files[0]), str(approved_path))

        # List ready returns the approved item (reddit week 1 cap = 1)
        r_ready = self.run_cli(QUEUE_OPS, "list-ready", "--json")
        self.assertEqual(r_ready.returncode, 0, r_ready.stderr)
        payload = json.loads(r_ready.stdout)
        self.assertEqual(len(payload["ready"]), 1)

        # Mark published moves file and writes outreach log
        r_pub = self.run_cli(
            QUEUE_OPS,
            "mark-published",
            "--file",
            str(approved_path),
            "--live-url",
            url + "comment1",
            "--now",
            "2026-12-24T13:05:00Z",
        )
        self.assertEqual(r_pub.returncode, 0, r_pub.stderr)
        self.assertFalse(approved_path.exists())
        self.assertTrue((self.tmp / "marketing/queue/published" / approved_path.name).exists())

        # Build digest runs cleanly and includes 1 send
        r_dig = self.run_cli(BUILD_DIGEST, "--now", "2026-12-24T16:00:00Z")
        self.assertEqual(r_dig.returncode, 0, r_dig.stderr)
        digest_file = self.tmp / "marketing/state/metrics/2026-12-24-digest.md"
        self.assertTrue(digest_file.exists())
        digest_text = digest_file.read_text()
        self.assertIn("1 sends/posts", digest_text)

    def test_expire_stale_and_email_validation(self) -> None:
        # Create an expired pending reddit draft
        r_ok = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "reddit",
            "--url",
            "https://www.reddit.com/r/turo/comments/old1/",
            "--title",
            "Old thread",
            "--segment",
            "turo_host",
            "--intent",
            "4",
            "--ttl-hours",
            "24",
            "--body",
            "Helpful tip on commercial policies.",
            "--now",
            "2026-12-22T09:00:00Z",
        )
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

        # Expire at +30h
        r_exp = self.run_cli(QUEUE_OPS, "expire-stale", "--now", "2026-12-23T15:00:00Z")
        self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
        self.assertEqual(len(list((self.tmp / "marketing/queue/pending/reddit").glob("*.md"))), 0)
        self.assertEqual(len(list((self.tmp / "marketing/queue/rejected").glob("*.md"))), 1)

        # Invalid email draft (missing unsubscribe + unresolved placeholder) fails validate
        bad_email = self.tmp / "marketing/queue/pending/email/bad.md"
        bad_email.write_text(
            "---\nid: e1\nchannel: email\ntype: cold_email\ncreated_at: 2026-12-24T09:00:00Z\nstatus: pending\n---\n\nHi {Name}, check this out.\n",
            encoding="utf-8",
        )
        r_val = self.run_cli(QUEUE_OPS, "validate", "--scope", "pending")
        self.assertEqual(r_val.returncode, 1)
        self.assertIn("unsubscribe", r_val.stdout)
        self.assertIn("unresolved placeholders", r_val.stdout)


if __name__ == "__main__":
    unittest.main()
