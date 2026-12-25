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
sys.path.insert(0, str(REPO_ROOT / "marketing/skills"))

from common import parse_frontmatter  # noqa: E402

CHECK_HEALTH = REPO_ROOT / "marketing/skills/account-health/scripts/check_health.py"
DRAFT_CATCH = REPO_ROOT / "marketing/skills/buyer-radar/scripts/draft_catch.py"
QUEUE_OPS = REPO_ROOT / "marketing/skills/outbound-pipeline/scripts/queue_ops.py"
BUILD_DIGEST = REPO_ROOT / "marketing/skills/analytics-digest/scripts/build_digest.py"


def compliant_email_draft(
    draft_id: str,
    *,
    lead_id: str = "",
    subject: str = "A new revenue stream for Acme Rentals",
    status: str = "approved",
) -> str:
    return (
        "---\n"
        f"id: {draft_id}\n"
        "channel: email\n"
        "type: cold_email\n"
        "created_at: 2026-12-24T09:00:00Z\n"
        f'lead_id: "{lead_id}"\n'
        f'subject: "{subject}"\n'
        f"status: {status}\n"
        "---\n\n"
        "Hi Alex,\n\n"
        "Have you considered adding P2P car sharing alongside your local fleet?\n\n"
        "Worth a 30-minute walkthrough: https://calendly.com/jidosoju/30min\n\n"
        "Chao Zhang\n"
        "carsharingwhitelabel.com\n"
        "123 Market St, Suite 400, San Francisco, CA 94105\n"
        "Unsubscribe: https://carsharingwhitelabel.com/unsubscribe?id=lead-1\n"
    )


class Phase1ScriptsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="mkt_phase1_"))
        (self.tmp / "marketing/context").mkdir(parents=True)
        (self.tmp / "marketing/state/logs").mkdir(parents=True)
        (self.tmp / "marketing/state/metrics").mkdir(parents=True)
        for sub in (
            "pending/reddit",
            "pending/facebook",
            "pending/email",
            "pending/x",
            "approved",
            "published",
            "rejected",
        ):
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

    def test_account_health_warmup_trip_reset_and_ramp_max(self) -> None:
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

        # Human reset re-enables channel, but preserves today's sent_today count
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
        self.assertEqual(health["channels"]["email"]["sent_today"], 10)
        self.assertEqual(health["channels"]["email"]["sends_7d"], 0)

        # Post-warmup ramp reaches ramp_cap_max (100) for email: week 5=30, week 6=40, week 12=100, week 13=100
        for _ in range(3):  # 2 -> 5
            self.assertEqual(self.run_cli(CHECK_HEALTH, "advance-week", "--channel", "email").returncode, 0)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertEqual(health["channels"]["email"]["effective_daily_cap"], 30)

        self.assertEqual(self.run_cli(CHECK_HEALTH, "advance-week", "--channel", "email").returncode, 0)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertEqual(health["channels"]["email"]["effective_daily_cap"], 40)

        for _ in range(7):  # 6 -> 13
            self.assertEqual(self.run_cli(CHECK_HEALTH, "advance-week", "--channel", "email").returncode, 0)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertEqual(health["channels"]["email"]["effective_daily_cap"], 100)

    def test_config_disablement_veto_and_breaker_preservation(self) -> None:
        channels_path = self.tmp / "marketing/context/channels.yaml"
        original = channels_path.read_text(encoding="utf-8")
        # Disable x in channels.yaml
        updated = original.replace(
            "  x:\n    enabled: true",
            "  x:\n    enabled: false",
            1,
        )
        self.assertNotEqual(original, updated)
        channels_path.write_text(updated, encoding="utf-8")

        # Health check honors config disablement without tripping exit 2
        res = self.run_cli(CHECK_HEALTH, "check", "--now", "2026-12-24T08:30:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertFalse(health["channels"]["x"]["enabled"])
        self.assertEqual(health["channels"]["x"]["disabled_reason"], "disabled in channels.yaml")

        # Approved draft for disabled channel is skipped by list-ready
        x_draft = self.tmp / "marketing/queue/approved/x-2026-12-24-001.md"
        x_draft.write_text(
            "---\nid: x1\nchannel: x\ntype: reply\ncreated_at: 2026-12-24T08:00:00Z\nstatus: approved\n---\n\nHelpful reply.\n",
            encoding="utf-8",
        )
        r_ready = self.run_cli(QUEUE_OPS, "list-ready", "--json", "--now", "2026-12-24T13:00:00Z")
        payload = json.loads(r_ready.stdout)
        self.assertEqual(len(payload["ready"]), 0)
        self.assertEqual(len(payload["skipped"]), 1)
        self.assertIn("disabled", payload["skipped"][0]["reason"])

        # Trip reddit circuit breaker, then also set reddit enabled: false -> breaker reason must remain
        for _ in range(5):
            self.run_cli(
                CHECK_HEALTH,
                "record",
                "--channel",
                "reddit",
                "--event",
                "block",
                "--now",
                "2026-12-24T09:00:00Z",
            )
        channels_path.write_text(
            updated.replace("  reddit:\n    enabled: true", "  reddit:\n    enabled: false", 1),
            encoding="utf-8",
        )
        res2 = self.run_cli(CHECK_HEALTH, "check", "--now", "2026-12-24T09:30:00Z")
        self.assertEqual(res2.returncode, 2)
        health2 = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertIn("block_rate", health2["channels"]["reddit"]["disabled_reason"])

    def test_buyer_radar_dedupe_disclosure_and_queue_lifecycle(self) -> None:
        url = "https://www.reddit.com/r/turo/comments/abc123/going_off_turo/"

        # Rejects intent score < 3
        r_low = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "reddit",
            "--url",
            url,
            "--title",
            "Low intent",
            "--segment",
            "turo_host",
            "--intent",
            "2",
            "--body",
            "Helpful answer.",
            "--now",
            "2026-12-24T09:00:00Z",
        )
        self.assertNotEqual(r_low.returncode, 0)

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

        # Duplicate URL with tracking params is blocked
        r_dup = self.run_cli(DRAFT_CATCH, "check-seen", "--url", url + "?utm_source=test&share_id=xyz")
        self.assertEqual(r_dup.returncode, 1)

        # Validate pending queue passes
        self.assertEqual(self.run_cli(QUEUE_OPS, "validate", "--scope", "pending").returncode, 0)

        # Refuses to mark-published a draft still in pending/
        pending_files = list((self.tmp / "marketing/queue/pending/reddit").glob("*.md"))
        self.assertEqual(len(pending_files), 1)
        r_unapproved = self.run_cli(
            QUEUE_OPS,
            "mark-published",
            "--file",
            str(pending_files[0]),
            "--now",
            "2026-12-24T13:05:00Z",
        )
        self.assertNotEqual(r_unapproved.returncode, 0)
        self.assertTrue(pending_files[0].exists())

        # Approve draft by moving to approved/
        approved_path = self.tmp / "marketing/queue/approved" / pending_files[0].name
        shutil.move(str(pending_files[0]), str(approved_path))

        # Also approve a second reddit draft; week 1 cap is 1
        second_approved = self.tmp / "marketing/queue/approved/reddit-2026-12-24-002-other.md"
        second_approved.write_text(
            "---\nid: r2\nchannel: reddit\ntype: reply\ncreated_at: 2026-12-24T09:30:00Z\n"
            "expires_at: 2026-12-25T09:30:00Z\nstatus: approved\n---\n\nSecond helpful reply.\n",
            encoding="utf-8",
        )

        r_ready = self.run_cli(QUEUE_OPS, "list-ready", "--json", "--now", "2026-12-24T13:00:00Z")
        self.assertEqual(r_ready.returncode, 0, r_ready.stderr)
        payload = json.loads(r_ready.stdout)
        self.assertEqual(len(payload["ready"]), 1)

        # Mark first published -> refreshes account-health.json so second is now blocked by cap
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

        health = json.loads((self.tmp / "marketing/state/account-health.json").read_text())
        self.assertEqual(health["channels"]["reddit"]["sent_today"], 1)

        r_ready_after = self.run_cli(QUEUE_OPS, "list-ready", "--json", "--now", "2026-12-24T13:10:00Z")
        payload_after = json.loads(r_ready_after.stdout)
        self.assertEqual(len(payload_after["ready"]), 0)
        self.assertIn("daily cap reached", payload_after["skipped"][0]["reason"])

        # Build digest runs cleanly and includes 1 send
        r_dig = self.run_cli(BUILD_DIGEST, "--now", "2026-12-24T16:00:00Z")
        self.assertEqual(r_dig.returncode, 0, r_dig.stderr)
        digest_file = self.tmp / "marketing/state/metrics/2026-12-24-digest.md"
        self.assertTrue(digest_file.exists())
        digest_text = digest_file.read_text()
        self.assertIn("1 sends/posts", digest_text)

    def test_facebook_query_params_and_cross_state_draft_ids(self) -> None:
        fb1 = "https://www.facebook.com/permalink.php?story_fbid=123&id=456&mibextid=aaa"
        fb2 = "https://www.facebook.com/permalink.php?story_fbid=789&id=456&fbclid=bbb"
        fb1_dup = "https://www.facebook.com/permalink.php?id=456&story_fbid=123&utm_source=fb"

        r1 = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "facebook",
            "--url",
            fb1,
            "--title",
            "Same Group Title",
            "--segment",
            "fleet",
            "--intent",
            "4",
            "--body",
            "Helpful group tip #1.",
            "--now",
            "2026-12-24T09:00:00Z",
        )
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(self.run_cli(DRAFT_CATCH, "check-seen", "--url", fb1_dup).returncode, 1)
        self.assertEqual(self.run_cli(DRAFT_CATCH, "check-seen", "--url", fb2).returncode, 0)

        # Move first draft out of pending/ to published/
        first_file = next((self.tmp / "marketing/queue/pending/facebook").glob("*.md"))
        shutil.move(str(first_file), str(self.tmp / "marketing/queue/published" / first_file.name))

        # Second distinct FB thread with identical title must allocate -002-, not reuse -001-
        r2 = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "facebook",
            "--url",
            fb2,
            "--title",
            "Same Group Title",
            "--segment",
            "fleet",
            "--intent",
            "4",
            "--body",
            "Helpful group tip #2.",
            "--now",
            "2026-12-24T09:10:00Z",
        )
        self.assertEqual(r2.returncode, 0, r2.stderr)
        second_file = next((self.tmp / "marketing/queue/pending/facebook").glob("*.md"))
        self.assertNotEqual(first_file.name, second_file.name)
        self.assertIn("-002-", second_file.name)

    def test_frontmatter_quote_roundtrip(self) -> None:
        title = 'He said "move off Turo" via C:\\fleet'
        r = self.run_cli(
            DRAFT_CATCH,
            "create",
            "--channel",
            "reddit",
            "--url",
            "https://www.reddit.com/r/turo/comments/q1/",
            "--title",
            title,
            "--segment",
            "turo_host",
            "--intent",
            "4",
            "--body",
            "Helpful advice.",
            "--now",
            "2026-12-24T09:00:00Z",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        draft = next((self.tmp / "marketing/queue/pending/reddit").glob("*.md"))

        # Rewrite via mark-rejected and confirm zero backslash corruption
        r_rej = self.run_cli(
            QUEUE_OPS,
            "mark-rejected",
            "--file",
            str(draft),
            "--reason",
            'Keep "direct" tone',
            "--now",
            "2026-12-24T11:00:00Z",
        )
        self.assertEqual(r_rej.returncode, 0, r_rej.stderr)
        rejected = self.tmp / "marketing/queue/rejected" / draft.name
        meta, _ = parse_frontmatter(rejected.read_text(encoding="utf-8"))
        self.assertEqual(meta["thread_title"], title)
        self.assertEqual(meta["rejection_reason"], 'Keep "direct" tone')

        # Single-quoted YAML escaped apostrophes decode properly
        sq_meta, _ = parse_frontmatter("---\ntitle: 'It''s live'\n---\n\nBody\n")
        self.assertEqual(sq_meta["title"], "It's live")

    def test_lead_suppression_frequency_caps_and_approved_ttl(self) -> None:
        # Record opt-out for lead-optout and 2 recent sends for lead-capped
        self.assertEqual(
            self.run_cli(
                CHECK_HEALTH,
                "record",
                "--channel",
                "email",
                "--event",
                "opt_out",
                "--lead-id",
                "lead-optout",
                "--now",
                "2026-12-20T10:00:00Z",
            ).returncode,
            0,
        )
        for day in ("2026-12-10T10:00:00Z", "2026-12-18T10:00:00Z"):
            self.assertEqual(
                self.run_cli(
                    CHECK_HEALTH,
                    "record",
                    "--channel",
                    "email",
                    "--event",
                    "sent",
                    "--lead-id",
                    "lead-capped",
                    "--now",
                    day,
                ).returncode,
                0,
            )

        approved = self.tmp / "marketing/queue/approved"
        (approved / "01-optout.md").write_text(
            compliant_email_draft("e-optout", lead_id="lead-optout"), encoding="utf-8"
        )
        (approved / "02-cap-a.md").write_text(
            compliant_email_draft("e-cap-a", lead_id="lead-capped"), encoding="utf-8"
        )
        (approved / "03-cap-b.md").write_text(
            compliant_email_draft("e-cap-b", lead_id="lead-capped"), encoding="utf-8"
        )
        (approved / "04-expired-reddit.md").write_text(
            "---\nid: r-exp\nchannel: reddit\ntype: reply\ncreated_at: 2026-12-22T09:00:00Z\n"
            "expires_at: 2026-12-23T09:00:00Z\nstatus: approved\n---\n\nStale approved reply.\n",
            encoding="utf-8",
        )

        r_ready = self.run_cli(QUEUE_OPS, "list-ready", "--json", "--now", "2026-12-24T13:00:00Z")
        self.assertEqual(r_ready.returncode, 0, r_ready.stderr)
        payload = json.loads(r_ready.stdout)

        # Only the first draft for lead-capped (touch #3 of 3) is admitted
        self.assertEqual([item["id"] for item in payload["ready"]], ["e-cap-a"])
        reasons = {Path(item["file"]).name: item["reason"] for item in payload["skipped"]}
        self.assertIn("opted out", reasons["01-optout.md"])
        self.assertIn("frequency cap", reasons["03-cap-b.md"])
        self.assertIn("expired", reasons["04-expired-reddit.md"])

        # expire-stale also sweeps expired approved drafts
        r_exp = self.run_cli(QUEUE_OPS, "expire-stale", "--now", "2026-12-24T13:00:00Z")
        self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
        self.assertFalse((approved / "04-expired-reddit.md").exists())
        self.assertTrue((self.tmp / "marketing/queue/rejected/04-expired-reddit.md").exists())

    def test_expire_stale_and_email_validation(self) -> None:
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

        r_exp = self.run_cli(QUEUE_OPS, "expire-stale", "--now", "2026-12-23T15:00:00Z")
        self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
        self.assertEqual(len(list((self.tmp / "marketing/queue/pending/reddit").glob("*.md"))), 0)
        self.assertEqual(len(list((self.tmp / "marketing/queue/rejected").glob("*.md"))), 1)

        # Catches hyphenated placeholder, unresolved frontmatter subject, missing sender/address
        bad_email = self.tmp / "marketing/queue/pending/email/bad.md"
        bad_email.write_text(
            "---\nid: e1\nchannel: email\ntype: cold_email\ncreated_at: 2026-12-24T09:00:00Z\n"
            'subject: "A new revenue stream for {Company}"\nstatus: pending\n---\n\n'
            "Hi Alex, check this out.\nUnsubscribe: {one-click unsubscribe link}\n",
            encoding="utf-8",
        )
        r_val = self.run_cli(QUEUE_OPS, "validate", "--scope", "pending")
        self.assertEqual(r_val.returncode, 1)
        self.assertIn("{one-click unsubscribe link}", r_val.stdout)
        self.assertIn("{Company}", r_val.stdout)
        self.assertIn("real sender identity", r_val.stdout)
        self.assertIn("physical mailing address", r_val.stdout)

        # Fully compliant cold email passes validation
        bad_email.unlink()
        good_email = self.tmp / "marketing/queue/pending/email/good.md"
        good_email.write_text(compliant_email_draft("e-good", status="pending"), encoding="utf-8")
        r_good = self.run_cli(QUEUE_OPS, "validate", "--scope", "pending")
        self.assertEqual(r_good.returncode, 0, r_good.stdout)

    def test_digest_uses_live_sent_today_and_lists_rejection_reasons(self) -> None:
        # Simulate yesterday's cached sent_today=7 in account-health.json before 08:30 preflight
        health_path = self.tmp / "marketing/state/account-health.json"
        health = json.loads(health_path.read_text(encoding="utf-8"))
        health["updated_at"] = "2026-12-24T13:30:00Z"
        health["channels"]["email"]["sent_today"] = 7
        health_path.write_text(json.dumps(health, indent=2) + "\n", encoding="utf-8")

        # Add a rejected draft with a feedback reason
        rej = self.tmp / "marketing/queue/rejected/r-rej.md"
        rej.write_text(
            "---\nid: r-rej\nchannel: reddit\ntype: reply\ncreated_at: 2026-12-24T09:00:00Z\n"
            'rejection_reason: "Too generic"\nstatus: rejected\n---\n\nDraft.\n',
            encoding="utf-8",
        )

        # Run digest at 08:00 the next day -> must show 0 / 9 (not stale 7 / 9) and surface rejection reason
        r_dig = self.run_cli(BUILD_DIGEST, "--now", "2026-12-25T08:00:00Z")
        self.assertEqual(r_dig.returncode, 0, r_dig.stderr)
        digest_text = (self.tmp / "marketing/state/metrics/2026-12-25-digest.md").read_text()
        self.assertIn("| email | ENABLED | 1 | 0 / 9 |", digest_text)
        attention_section = digest_text.split("## Attention Needed", 1)[1]
        self.assertIn("Too generic (1)", attention_section)


if __name__ == "__main__":
    unittest.main()
