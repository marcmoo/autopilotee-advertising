#!/usr/bin/env python3
"""Offline unit tests for crawl-car-rentals scripts."""

import csv
import os
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import crawl_contacts
import discover_companies
import record_monthly


class TestDiscoverCompanies(unittest.TestCase):
    def test_country_presets(self):
        self.assertEqual(discover_companies.resolve_countries("turo"), ["US", "CA", "AU", "GB", "FR"])
        west_eu = discover_companies.resolve_countries("west-eu")
        self.assertIn("IE", west_eu)
        self.assertIn("NL", west_eu)
        self.assertIn("DE", west_eu)
        all_c = discover_companies.resolve_countries("all")
        self.assertEqual(len(all_c), 5 + len(west_eu))

    def test_chain_exclusion_and_false_positives(self):
        # Major chains across EU ccTLDs and untruncated titles
        self.assertTrue(discover_companies.is_excluded_company("Hertz Rent A Car", "https://www.hertz.com"))
        self.assertTrue(discover_companies.is_excluded_company("Car Hire Dublin - Enterprise", "https://www.enterprise.ie/en/home.html"))
        self.assertTrue(discover_companies.is_excluded_company("Alquiler Madrid | Hertz", "https://www.hertz.es"))
        self.assertTrue(discover_companies.is_excluded_company("Autonoleggio Roma", "https://www.avis.it"))
        self.assertTrue(discover_companies.is_excluded_company("Sixt", "https://sixt.co.uk"))
        self.assertTrue(discover_companies.is_excluded_company("Local Listing", "https://www.yelp.com/biz/foo"))
        self.assertTrue(discover_companies.is_excluded_company("MILES", "https://miles-mobility.com"))
        self.assertTrue(discover_companies.is_excluded_company("Booking", "https://www.booking.com/cars"))

        # Independent companies whose names contain substrings of chain names
        self.assertFalse(discover_companies.is_excluded_company("Davis Car Rental", "https://daviscarrental.com"))
        self.assertFalse(discover_companies.is_excluded_company("Lavish Exotic Rentals", "https://lavishexotic.com"))
        self.assertFalse(discover_companies.is_excluded_company("Route Sixty-Six Rentals", "https://routesixtysix.com"))
        self.assertFalse(discover_companies.is_excluded_company("Virtuoso Luxury Rentals", "https://virtuosorentals.com"))
        self.assertFalse(discover_companies.is_excluded_company("Pacific Coast Rentals", "https://pacificcoastrentals.ca"))

        # Budget licensee flag
        self.assertTrue(
            discover_companies.is_excluded_company("Budget Car Rental of Atlanta", "https://budgetatl.com", include_budget_licensees=False)
        )
        self.assertFalse(
            discover_companies.is_excluded_company("Budget Car Rental of Atlanta", "https://budgetatl.com", include_budget_licensees=True)
        )

    def test_parse_overpass_elements(self):
        elements = [
            {"tags": {"name": "Hertz Airport", "website": "https://hertz.com"}},
            {"tags": {"name": "Location Gare SNCF", "brand": "Europcar", "website": "https://local.fr"}},
            {"tags": {"name": "Unreachable Pin Only"}},
            {
                "tags": {
                    "name": "Maple Leaf Car Rental",
                    "website": "https://www.mapleleafcars.ca/;https://backup.ca",
                    "contact:sms": "+1 604-555-0199;+1 604-555-0100",
                    "email": "bookings@mapleleafcars.ca;info@mapleleafcars.ca",
                    "addr:city": "Vancouver",
                    "addr:province": "BC",
                }
            },
        ]
        rows = discover_companies.parse_overpass_elements(elements, default_country="CA")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["Name"], "Maple Leaf Car Rental")
        self.assertEqual(rows[0]["Website"], "mapleleafcars.ca")
        self.assertEqual(rows[0]["Phone"], "+1 604-555-0199")
        self.assertEqual(rows[0]["Email"], "bookings@mapleleafcars.ca")
        self.assertEqual(rows[0]["Location"], "Vancouver, BC, CA")

    def test_overpass_and_brave_queries(self):
        nl_query = discover_companies.build_overpass_query("NL")
        self.assertNotIn("admin_level=2", nl_query)
        self.assertIn('area["ISO3166-1"="NL"]["boundary"="administrative"]', nl_query)

        munich_query = discover_companies.build_overpass_query("DE", region="Munich")
        self.assertIn('area["name:en"="Munich"](area.country);', munich_query)
        self.assertIn('area["name"="Munich"](area.country);', munich_query)

        ie_params = discover_companies.build_brave_params("car hire dublin", "IE")
        self.assertEqual(ie_params["country"], "ALL")
        fr_params = discover_companies.build_brave_params("location voiture paris", "FR")
        self.assertEqual(fr_params["country"], "FR")


class TestCrawlContacts(unittest.TestCase):
    def test_extract_contacts_and_filter_junk(self):
        sample_html = """
        <html><body>
          <a href="/contact-us">Contact</a>
          <a href="mailto:reservations@localhire.co.uk">Email Us</a>
          <a href="sms:+447700900123">Text Us</a>
          <a href="tel:+442079460958">Call Us</a>
          <p>Ignore noreply@localhire.co.uk and error@sentry.io and logo@2x.png</p>
          <p>Or email info [at] localhire [dot] co.uk</p>
        </body></html>
        """
        emails, sms_nums, tel_hrefs, tel_texts, links = crawl_contacts.extract_contacts_from_html(
            sample_html, "https://localhire.co.uk/"
        )
        self.assertIn("reservations@localhire.co.uk", emails)
        self.assertIn("info@localhire.co.uk", emails)
        self.assertNotIn("noreply@localhire.co.uk", emails)
        self.assertNotIn("error@sentry.io", emails)
        self.assertIn("+447700900123", sms_nums)
        self.assertIn("+442079460958", tel_hrefs)
        self.assertEqual(links, ["https://localhire.co.uk/contact-us"])

    def test_prose_and_malformed_mailto_guards(self):
        sample_html = """
        <html><body>
          <p>Pick up your car at Heathrow. Book online today.</p>
          <p>Meet us at arrival. Please bring ID. Open daily at 8am. Call us.</p>
          <a href="mailto:mailto:info@westcoastrentals.com">Double mailto</a>
          <a href="mailto:Bookings <bookings@westcoastrentals.com>">Display name</a>
          <a href="mailto://sales@westcoastrentals.com.">Slashes and dot</a>
          <a href="/contact">Contact</a>
        </body></html>
        """
        emails, _, _, _, links = crawl_contacts.extract_contacts_from_html(
            sample_html, "https://westcoastrentals.com/"
        )
        self.assertNotIn("car@Heathrow.Book", emails)
        self.assertNotIn("us@arrival.Please", emails)
        self.assertIn("info@westcoastrentals.com", emails)
        self.assertIn("bookings@westcoastrentals.com", emails)
        self.assertIn("sales@westcoastrentals.com", emails)
        self.assertEqual(links, ["https://westcoastrentals.com/contact"])
        # Ensure w-prefixed domain is not corrupted by lstrip("www.")
        self.assertEqual(crawl_contacts.normalize_host("westcoastrentals.com:443"), "westcoastrentals.com")
        self.assertEqual(
            crawl_contacts.score_email("info@westcoastrentals.com", "westcoastrentals.com")[0], 0
        )

    def test_international_phones_and_block_boundaries(self):
        sample_html = """
        <html><body>
          <p>France local: 01 42 68 55 00</p>
          <p>France intl: +33 1 42 68 55 00</p>
          <p>France trunk: +33 (0)6 12 34 56 78</p>
          <p>UK mobile: 07700 900123</p>
          <p>UK intl: +44 7700 900123</p>
          <p>UK trunk: +44 (0) 20 7946 0958</p>
          <p>DE intl: +49 30 12345678</p>
          <p>AU intl: +61 2 9876 5432</p>
          <p>DK local: 12 34 56 78</p>
          <p>US toll-free: 1-800-555-0199</p>
          <p>Text us at (310) 555-0142</p><p>24 hour pickup</p>
          <a href="https://WA.ME/61412345678">WhatsApp</a>
        </body></html>
        """
        _, sms_nums, _, tel_texts, _ = crawl_contacts.extract_contacts_from_html(
            sample_html, "https://eurocars.example.org/"
        )
        self.assertIn("+61412345678", sms_nums)
        self.assertIn("(310) 555-0142", sms_nums)
        for expected in (
            "01 42 68 55 00",
            "+33 1 42 68 55 00",
            "+33 (0)6 12 34 56 78",
            "07700 900123",
            "+44 7700 900123",
            "+44 (0) 20 7946 0958",
            "+49 30 12345678",
            "+61 2 9876 5432",
            "12 34 56 78",
            "1-800-555-0199",
            "(310) 555-0142",
        ):
            self.assertIn(expected, tel_texts)
        # Adjacent <p>24 hour pickup</p> must not concatenate onto the phone number
        self.assertNotIn("(310) 555-0142 24", sms_nums)
        self.assertNotIn("(310) 555-0142 24", tel_texts)

    def test_jsonld_cfemail_and_candidate_urls(self):
        # Encode info@demo.io with XOR key 0x2a
        key = 0x2A
        encoded = f"{key:02x}" + "".join(f"{ord(c) ^ key:02x}" for c in "info@demo.io")
        sample_html = f"""
        <html><head>
          <script type="application/ld+json">
            {{"@type": "AutoRental", "email": "reservations@demo.io", "telephone": "+1-310-555-0188"}}
          </script>
        </head><body>
          <a href="/privacy-policy">Privacy</a>
          <a href="/contact">Contact</a>
          <span class="__cf_email__" data-cfemail="{encoded}">[email protected]</span>
        </body></html>
        """
        emails, _, tel_hrefs, _, links = crawl_contacts.extract_contacts_from_html(
            sample_html, "https://demo.io/"
        )
        self.assertIn("reservations@demo.io", emails)
        self.assertIn("info@demo.io", emails)
        self.assertIn("+1-310-555-0188", tel_hrefs)
        # Primary contact link should be prioritized before legal/privacy link
        self.assertEqual(links, ["https://demo.io/contact", "https://demo.io/privacy-policy"])

        # Candidate start URLs should try bare domain fallback when www. is passed
        urls = crawl_contacts.build_candidate_start_urls("https://www.demo.io")
        self.assertIn("https://demo.io", urls)
        self.assertEqual(urls[0], "https://www.demo.io")

    def test_adjacent_links_and_compliance_email_filters(self):
        sample_html = """
        <html><body>
          <a href="tel:532-2030">532-2030</a><a href="mailto:hello@localrides.com">hello@localrides.com</a>
          <p>Contact 40678-222kontakt@demo.de or privacyofficer@localrides.com or dpo@localrides.com</p>
        </body></html>
        """
        emails, _, _, _, _ = crawl_contacts.extract_contacts_from_html(
            sample_html, "https://localrides.com/"
        )
        self.assertIn("hello@localrides.com", emails)
        self.assertNotIn("532-2030hello@localrides.com", emails)
        self.assertNotIn("40678-222kontakt@demo.de", emails)
        self.assertNotIn("privacyofficer@localrides.com", emails)
        self.assertNotIn("dpo@localrides.com", emails)


class TestRecordMonthly(unittest.TestCase):
    def test_monthly_snapshot_bom_lf_and_month_validation(self):
        with self.assertRaises(ValueError):
            record_monthly.validate_month("2026/12")
        with self.assertRaises(ValueError):
            record_monthly.validate_month("2026-13")
        self.assertEqual(record_monthly.validate_month("2026-12"), "2026-12")

        with tempfile.TemporaryDirectory() as tmp:
            master = os.path.join(tmp, "master.csv")
            bom_in = os.path.join(tmp, "bom_in.csv")

            # Write UTF-8 BOM input CSV
            with open(bom_in, "w", encoding="utf-8-sig", newline="") as fh:
                writer = csv.DictWriter(fh, fieldnames=record_monthly.CSV_COLUMNS, lineterminator="\n")
                writer.writeheader()
                writer.writerow(
                    {
                        "Name": "Island Drive",
                        "Website": "islanddrive.com.au",
                        "Phone": "+61 412 345 678",
                        "Email": "info@islanddrive.com.au",
                        "Location": "Hobart, TAS, AU",
                        "Category": "Independent Local",
                        "Description": "Line 1\nLine 2",
                    }
                )

            loaded = record_monthly.load_rows(bom_in)
            self.assertEqual(loaded[0]["Name"], "Island Drive")
            self.assertEqual(loaded[0]["Description"], "Line 1 Line 2")

            # Append twice without deduplication and confirm LF-only line endings
            record_monthly.write_rows(master, loaded)
            total = record_monthly.append_rows(master, loaded)
            self.assertEqual(total, 2)
            with open(master, "rb") as fh:
                raw = fh.read()
            self.assertNotIn(b"\r\n", raw)

            # Confirm crawl_contacts.load_csv also handles BOM cleanly
            crawl_loaded = crawl_contacts.load_csv(bom_in)
            self.assertEqual(crawl_loaded[0]["Name"], "Island Drive")

            # Verify unique email delta stats against baseline
            baseline = record_monthly.extract_unique_emails(loaded)
            batch = loaded + [
                {
                    "Name": "Harbor Cars",
                    "Website": "harborcars.ca",
                    "Phone": "",
                    "Email": "hello@harborcars.ca",
                    "Location": "Halifax, NS, CA",
                    "Category": "Independent Local",
                    "Description": "Local rentals",
                }
            ]
            stats = record_monthly.format_stats("Batch", batch, baseline_emails=baseline)
            self.assertIn("Unique emails: 2", stats)
            self.assertIn("New unique vs baseline: 1", stats)


if __name__ == "__main__":
    unittest.main()
