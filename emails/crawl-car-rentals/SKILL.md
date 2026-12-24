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

**Option C: Agent web search fallback**

When no search API key is set and deeper coverage than Overpass is needed, run `search_web` using the query templates in [regions_and_queries.md](references/regions_and_queries.md) and write rows in the 7-column CSV format.

### Step 2: Crawl websites for Email and Phone/SMS

Enrich a newly discovered CSV (or enrich missing contacts in `emails/p2p_car_rental_companies.csv`):

```bash
python3 emails/crawl-car-rentals/scripts/crawl_contacts.py \
  --input emails/runs/discovered_2026-12.csv \
  --output emails/runs/enriched_2026-12.csv \
  --delay 1.5 \
  --max-pages 5 \
  --checkpoint-every 20
```

Crawler behavior:
- Respects `robots.txt` by default and applies per-domain delay with jitter.
- Visits the homepage plus up to `--max-pages` internal links matching contact, about, location, or reservation paths (English and European languages).
- Extracts `mailto:` links, visible emails, and `[at]`/`(at)` obfuscated emails while filtering out noreply, asset filenames, and platform noise (`wixpress.com`, `sentry.io`, `example.com`).
- Extracts `sms:` links, "Text us"/"SMS"/WhatsApp numbers, `tel:` links, and US/CA/AU/UK/EU phone patterns into `Phone`.
- Only fills empty `Email` or `Phone` fields unless `--force` is passed.

### Step 3: Record monthly CSV

Write the validated monthly snapshot under `emails/runs/car_rentals_YYYY-MM.csv` and optionally append to `emails/p2p_car_rental_companies.csv` (without deduplicating):

```bash
python3 emails/crawl-car-rentals/scripts/record_monthly.py \
  --input emails/runs/enriched_2026-12.csv \
  --month 2026-12 \
  --append-master emails/p2p_car_rental_companies.csv
```

Omit `--append-master` to only save the monthly snapshot under `emails/runs/`.

### Step 4: Verify output

Run the built-in tests after any script change and check coverage stats printed by `record_monthly.py`:

```bash
python3 -m unittest emails/crawl-car-rentals/scripts/test_scripts.py
```

Confirm:
- Every row has all 7 columns and valid CSV quoting.
- No major global rental chains or OTA aggregators slipped into new rows.
- Contact coverage (Email and/or Phone) increased as expected.

## Additional Resources

- Region lists, Turo market breakdown, query templates, and chain blocklists: [regions_and_queries.md](references/regions_and_queries.md)
