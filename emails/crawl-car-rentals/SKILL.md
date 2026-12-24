---
name: crawl-car-rentals
description: Crawl private and local car rental companies across Turo markets (US, Canada, Australia, UK, France) and English-friendly Western Europe to collect websites, phone/SMS numbers, and emails into monthly CSV lead lists. Use when discovering new local car rental companies, enriching missing email or phone contacts in emails/p2p_car_rental_companies.csv, or running a monthly car rental crawl.
---

# Crawl Car Rentals

Discover independent and local car rental companies and extract their contact email and phone/SMS numbers into the 7-column outreach CSV schema.

## Target Markets

- **Tier 1 (Turo Markets, default)**: United States (`US`), Canada (`CA`), Australia (`AU`), United Kingdom (`GB`), France (`FR`).
- **Tier 2 (Western Europe, English spoken / ESL)**: Ireland (`IE`), Netherlands (`NL`), Germany (`DE`), Belgium (`BE`), Switzerland (`CH`), Austria (`AT`), Spain (`ES`), Portugal (`PT`), Italy (`IT`), Sweden (`SE`), Norway (`NO`), Denmark (`DK`).

See [regions_and_queries.md](references/regions_and_queries.md) for province/state lists, metro search queries, and chain-exclusion filters.

## CSV Schema

Preserve the exact 7-column schema used by `emails/p2p_car_rental_companies.csv`:

`Name,Website,Phone,Email,Location,Category,Description`

- Store SMS or text-capable numbers in the existing `Phone` column (do not add a separate `SMS` column).
- Do not deduplicate existing or monthly rows unless explicitly requested.
- Save monthly crawl runs to `emails/runs/car_rentals_YYYY-MM.csv` and optionally append them to `emails/p2p_car_rental_companies.csv`.

## Monthly Workflow

Track progress through these steps:

```
Task Progress:
- [ ] Step 1: Discover companies for target regions
- [ ] Step 2: Crawl company websites for Email and Phone/SMS
- [ ] Step 3: Record monthly snapshot and update master CSV
- [ ] Step 4: Verify CSV schema and contact coverage
```

All scripts use Python 3 standard library only (no `pip install` required). Run from the repository root.

### Step 1: Discover companies

**Option A: OpenStreetMap Overpass API (free, no API key)**

Query `amenity=car_rental` by country or region, automatically filtering out major global chains:

```bash
python3 emails/crawl-car-rentals/scripts/discover_companies.py \
  --source overpass \
  --region "British Columbia" \
  --country CA \
  --output emails/runs/discovered_2026-12.csv
```

For large countries (`US`, `CA`, `AU`, `FR`, `DE`), pass `--region` (state, province, or metro) one area at a time to avoid Overpass timeouts.

**Option B: Rate-limited Search API (Serper, Brave, or Google CSE)**

Set one of `SERPER_API_KEY`, `BRAVE_API_KEY`, or (`GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX`), then run:

```bash
python3 emails/crawl-car-rentals/scripts/discover_companies.py \
  --source serper \
  --countries turo \
  --queries-per-region 2 \
  --delay 2.5 \
  --output emails/runs/discovered_2026-12.csv
```

**Option C: Agent web search fallback (recommended when Overpass is degraded or no Search API key is set)**

Public Overpass mirrors frequently return HTTP 406 or 504 timeouts. If an initial region test fails on Overpass and no search API key is configured, switch immediately to `search_web` rather than waiting on retries across countries:
- Run parallel metro/city queries using the templates in [regions_and_queries.md](references/regions_and_queries.md), excluding both global chains and P2P marketplaces (`-turo -getaround -snappcar -hertz -avis -enterprise -budget -sixt -europcar`).
- Expect roughly a 50-65% email extraction rate per website. To hit a target like 100 new unique emails vs the previous master CSV, discover ~180-220 distinct independent domains (avoiding domains already present with emails in `emails/p2p_car_rental_companies.csv`).
- Write discovered companies in the 7-column CSV format before running `crawl_contacts.py`.

### Step 2: Crawl websites for Email and Phone/SMS

Enrich a newly discovered CSV (or enrich missing contacts in `emails/p2p_car_rental_companies.csv`):

```bash
python3 emails/crawl-car-rentals/scripts/crawl_contacts.py \
  --input emails/runs/discovered_2026-12.csv \
  --output emails/runs/enriched_2026-12.csv \
  --delay 1.0 \
  --timeout 10 \
  --max-pages 5 \
  --workers 4 \
  --checkpoint-every 20
```

Crawler behavior:
- Respects `robots.txt` by default and applies thread-safe per-domain delay with jitter across `--workers` concurrent domain workers.
- Automatically falls back across `https://`, `https://www.` / bare domain, and `http://` start URLs.
- Visits the homepage plus up to `--max-pages` internal links, prioritizing primary contact/about/impressum/branch paths before legal/privacy fallback pages (`mentions-legales`, `datenschutz`, `aviso-legal`, `privacy`, `terms`).
- Extracts `mailto:` links, JSON-LD (`application/ld+json`) `email`/`telephone` fields, Cloudflare `data-cfemail` obfuscated links, visible emails, and `[at]`/`(at)` obfuscated emails while filtering out noreply, compliance-only mailboxes (`dpo@`, `privacy@`, `gdpr@`, `datenschutz@`), phone-glued text fragments, asset filenames, and platform noise (`wixpress.com`, `sentry.io`, `example.com`).
- Extracts `sms:` links, "Text us"/"SMS"/WhatsApp numbers, `tel:` links, JSON-LD `telephone`, and US/CA/AU/UK/EU phone patterns into `Phone`.
- Only fills empty `Email` or `Phone` fields unless `--force` is passed.

### Step 3: Record monthly CSV

Write the validated monthly snapshot under `emails/runs/car_rentals_YYYY-MM.csv` and optionally append to `emails/p2p_car_rental_companies.csv` (without deduplicating). `record_monthly.py` automatically reports total unique emails and new unique emails compared to the baseline master CSV before appending:

```bash
python3 emails/crawl-car-rentals/scripts/record_monthly.py \
  --input emails/runs/enriched_2026-12.csv \
  --month 2026-12 \
  --append-master emails/p2p_car_rental_companies.csv
```

- Omit `--append-master` (and pass `--baseline-master emails/p2p_car_rental_companies.csv`) if you want to check new unique email counts without appending yet.
- If re-recording an in-progress monthly batch after expanding discovery, restore `emails/p2p_car_rental_companies.csv` to its pre-batch baseline first so earlier rows from the same month are not appended twice.
- Remove temporary `emails/runs/discovered_YYYY-MM.csv` and `emails/runs/enriched_YYYY-MM.csv` files after recording the final snapshot.

### Step 4: Verify output

Run the built-in tests after any script change and check coverage stats printed by `record_monthly.py`:

```bash
python3 -m unittest emails/crawl-car-rentals/scripts/test_scripts.py
```

Confirm:
- Every row has all 7 columns and valid CSV quoting.
- No major global rental chains, P2P marketplaces, or OTA aggregators slipped into new rows.
- Contact coverage and new unique emails vs the previous master CSV meet the target.

## Additional Resources

- Region lists, Turo market breakdown, query templates, and chain blocklists: [regions_and_queries.md](references/regions_and_queries.md)
