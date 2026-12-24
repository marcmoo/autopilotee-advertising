#!/usr/bin/env python3
"""Discover private/local car rental companies across Turo markets and Western Europe.

Supports:
  - overpass: Free OpenStreetMap Overpass API (no API key required)
  - serper:   Serper.dev Google Search API (SERPER_API_KEY)
  - brave:    Brave Search API (BRAVE_API_KEY)
  - google_cse: Google Custom Search JSON API (GOOGLE_CSE_API_KEY + GOOGLE_CSE_CX)

Outputs the 7-column CSV schema used by emails/p2p_car_rental_companies.csv:
  Name,Website,Phone,Email,Location,Category,Description
"""

import argparse
import csv
import json
import os
import random
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Iterable, List, Optional, Tuple

CSV_COLUMNS = [
    "Name",
    "Website",
    "Phone",
    "Email",
    "Location",
    "Category",
    "Description",
]

TURO_COUNTRIES = ["US", "CA", "AU", "GB", "FR"]
WEST_EU_COUNTRIES = [
    "IE",
    "NL",
    "DE",
    "BE",
    "CH",
    "AT",
    "ES",
    "PT",
    "IT",
    "SE",
    "NO",
    "DK",
]

# Brave Search API validates `country` against a fixed allowlist that excludes IE.
BRAVE_SUPPORTED_COUNTRIES = {
    "US",
    "CA",
    "AU",
    "GB",
    "FR",
    "NL",
    "DE",
    "BE",
    "CH",
    "AT",
    "ES",
    "PT",
    "IT",
    "SE",
    "NO",
    "DK",
}

DEFAULT_METROS: Dict[str, List[str]] = {
    "US": ["Los Angeles", "Miami", "Austin", "Denver", "Phoenix", "Seattle", "Honolulu"],
    "CA": ["Toronto", "Vancouver", "Montreal", "Calgary", "Ottawa", "Halifax"],
    "AU": ["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide", "Hobart"],
    "GB": ["London", "Manchester", "Edinburgh", "Birmingham", "Bristol", "Glasgow"],
    "FR": ["Paris", "Lyon", "Marseille", "Nice", "Bordeaux", "Toulouse"],
    "IE": ["Dublin", "Cork", "Galway"],
    "NL": ["Amsterdam", "Rotterdam", "Utrecht"],
    "DE": ["Berlin", "Munich", "Frankfurt", "Hamburg"],
    "BE": ["Brussels", "Antwerp", "Ghent"],
    "CH": ["Zurich", "Geneva", "Basel"],
    "AT": ["Vienna", "Salzburg", "Innsbruck"],
    "ES": ["Madrid", "Barcelona", "Malaga", "Palma de Mallorca"],
    "PT": ["Lisbon", "Porto", "Faro"],
    "IT": ["Milan", "Rome", "Florence", "Venice"],
    "SE": ["Stockholm", "Gothenburg", "Malmo"],
    "NO": ["Oslo", "Bergen", "Tromso"],
    "DK": ["Copenhagen", "Aarhus"],
}

COUNTRY_NAMES: Dict[str, str] = {
    "US": "United States",
    "CA": "Canada",
    "AU": "Australia",
    "GB": "United Kingdom",
    "FR": "France",
    "IE": "Ireland",
    "NL": "Netherlands",
    "DE": "Germany",
    "BE": "Belgium",
    "CH": "Switzerland",
    "AT": "Austria",
    "ES": "Spain",
    "PT": "Portugal",
    "IT": "Italy",
    "SE": "Sweden",
    "NO": "Norway",
    "DK": "Denmark",
}

EXCLUDED_DOMAINS = {
    "zipcar.com",
    "turo.com",
    "getaround.com",
    "drivy.com",
    "ubercarshare.com",
    "miles-mobility.com",
    "fireflycarrental.com",
    "kayak.com",
    "expedia.com",
    "booking.com",
    "rentalcars.com",
    "carrentals.com",
    "discovercars.com",
    "autoeurope.com",
    "momondo.com",
    "check24.de",
    "billiger-mietwagen.de",
    "skyscanner.com",
    "priceline.com",
    "hotwire.com",
    "orbitz.com",
    "tripadvisor.com",
    "trustpilot.com",
    "yelp.com",
    "yellowpages.com",
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "reddit.com",
    "wikipedia.org",
    "google.com",
    "youtube.com",
    "tiktok.com",
    "x.com",
    "twitter.com",
}

# Match major multinational rental chains across any ccTLD (.ie, .es, .it, .nl, .co.uk, .com.au, etc.)
EXCLUDED_CHAIN_DOMAIN_REGEX = re.compile(
    r"^(?:[a-z0-9-]+\.)*"
    r"(?:hertz|avis|enterprise|enterpriserentacar|nationalcar|alamo|sixt|thrifty|"
    r"dollar|europcar|zipcar|goldcar|interrent|keddy|miles-mobility|autoeurope|"
    r"kayak|expedia|skyscanner|tripadvisor|yelp)"
    r"\.[a-z]{2,6}(?:\.[a-z]{2,3})?$",
    re.IGNORECASE,
)

EXCLUDED_BUDGET_DOMAIN_REGEX = re.compile(
    r"^(?:[a-z0-9-]+\.)*budget\.[a-z]{2,6}(?:\.[a-z]{2,3})?$",
    re.IGNORECASE,
)

EXCLUDED_BRAND_REGEX = re.compile(
    r"\b(?:"
    r"hertz|avis|enterprise(?:\s+rent[\s-]a[\s-]car|\s+car)?|national\s+car|"
    r"alamo(?:\s+rent[\s-]a[\s-]car)?|sixt|thrifty(?:\s+car)?|dollar\s+rent|"
    r"europcar|zipcar|keddy|goldcar|firefly|flizzr|interrent|virtuo|"
    r"share\s+now|free2move|u[\s-]?haul"
    r")\b",
    re.IGNORECASE,
)

OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

USER_AGENT = "AutopiloteeLeadCrawler/1.0 (+https://carsharingwhitelabel.com)"


def sanitize_cell(value: str) -> str:
    """Collapse newlines/whitespace and neutralize spreadsheet formula triggers."""
    cleaned = re.sub(r"[\r\n\t]+", " ", (value or "")).strip()
    cleaned = re.sub(r" {2,}", " ", cleaned)
    if cleaned and cleaned[0] in ("=", "@"):
        cleaned = "'" + cleaned
    return cleaned


def first_osm_value(raw: str) -> str:
    """Return the first non-empty value from a semicolon-delimited OSM tag."""
    for part in (raw or "").split(";"):
        item = part.strip()
        if item:
            return item
    return ""


def normalize_domain(url: str) -> str:
    """Return lowercase root domain without www. prefix."""
    if not url:
        return ""
    raw = first_osm_value(url)
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.netloc or "").lower().split(":")[0]
    return host.removeprefix("www.")


def clean_website(url: str) -> str:
    """Normalize website string to match existing CSV style (domain or domain/path)."""
    if not url:
        return ""
    raw = first_osm_value(url)
    if not re.match(r"^https?://", raw, re.IGNORECASE):
        raw = "https://" + raw
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.netloc or "").lower().split(":")[0].removeprefix("www.")
    path = parsed.path.rstrip("/")
    return f"{host}{path}" if path else host


def is_excluded_company(
    name: str,
    website: str,
    include_budget_licensees: bool = False,
    extra_brand_text: str = "",
) -> bool:
    """Return True if the company matches a major global chain or aggregator."""
    domain = normalize_domain(website)
    if domain:
        if EXCLUDED_CHAIN_DOMAIN_REGEX.match(domain):
            return True
        if not include_budget_licensees and EXCLUDED_BUDGET_DOMAIN_REGEX.match(domain):
            return True
        for blocked in EXCLUDED_DOMAINS:
            if domain == blocked or domain.endswith("." + blocked):
                return True

    combined_name = " ".join(part.strip() for part in (name or "", extra_brand_text or "") if part and part.strip())
    if not combined_name:
        return True
    if EXCLUDED_BRAND_REGEX.search(combined_name):
        return True
    if not include_budget_licensees and re.search(r"\bbudget\b", combined_name, re.IGNORECASE):
        return True
    if combined_name.lower() in {"enterprise", "national", "alamo", "thrifty", "dollar", "avis", "hertz"}:
        return True
    return False


def http_request_json(
    url: str,
    method: str = "GET",
    data: Optional[bytes] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 45,
    max_retries: int = 3,
    base_backoff: float = 2.0,
) -> dict:
    """Execute HTTP request with exponential backoff + jitter on 429/5xx."""
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    for attempt in range(max_retries + 1):
        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 502, 503, 504) and attempt < max_retries:
                sleep_s = base_backoff * (2 ** attempt) + random.uniform(0.3, 1.2)
                print(f"[rate-limit/retry] HTTP {exc.code}, sleeping {sleep_s:.1f}s...", file=sys.stderr)
                time.sleep(sleep_s)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt < max_retries:
                sleep_s = base_backoff * (2 ** attempt) + random.uniform(0.3, 1.2)
                print(f"[network retry] {exc}, sleeping {sleep_s:.1f}s...", file=sys.stderr)
                time.sleep(sleep_s)
                continue
            raise
    raise RuntimeError(f"Exhausted retries for {url}")


def parse_overpass_elements(
    elements: Iterable[dict],
    default_country: str,
    default_region: str = "",
    include_budget_licensees: bool = False,
    include_no_contact: bool = False,
) -> List[Dict[str, str]]:
    """Convert OSM Overpass elements into 7-column CSV rows."""
    rows: List[Dict[str, str]] = []
    for el in elements:
        tags = el.get("tags") or {}
        name = sanitize_cell(tags.get("name") or tags.get("operator") or "")
        brand_extra = " ".join(
            p for p in (tags.get("brand", ""), tags.get("operator", "")) if p
        )
        raw_website = (
            tags.get("website")
            or tags.get("contact:website")
            or tags.get("url")
            or ""
        )
        website = clean_website(raw_website)
        if is_excluded_company(
            name,
            website,
            include_budget_licensees=include_budget_licensees,
            extra_brand_text=brand_extra,
        ):
            continue

        # Prefer SMS-tagged phone if present, otherwise phone / contact:phone
        raw_phone = (
            tags.get("contact:sms")
            or tags.get("sms")
            or tags.get("phone")
            or tags.get("contact:phone")
            or tags.get("contact:mobile")
            or ""
        )
        phone = sanitize_cell(first_osm_value(raw_phone))
        raw_email = tags.get("email") or tags.get("contact:email") or ""
        email = sanitize_cell(first_osm_value(raw_email))

        if not include_no_contact and not (website or phone or email):
            continue

        city = sanitize_cell(tags.get("addr:city") or tags.get("addr:suburb") or "")
        state = sanitize_cell(tags.get("addr:state") or tags.get("addr:province") or default_region)
        country = sanitize_cell(tags.get("addr:country") or default_country)
        loc_parts = [p for p in (city, state, country) if p]
        location = ", ".join(loc_parts)

        description = sanitize_cell(tags.get("description") or "OSM amenity=car_rental")

        rows.append(
            {
                "Name": name,
                "Website": website,
                "Phone": phone,
                "Email": email,
                "Location": location,
                "Category": "Independent Local",
                "Description": description,
            }
        )
    return rows


def build_overpass_query(country: str, region: str = "", timeout: int = 60, limit: int = 500) -> str:
    """Build Overpass QL query supporting NL (admin_level=3) and English/local region names."""
    country = country.upper()
    if region:
        safe_region = region.replace("\\", "\\\\").replace('"', '\\"')
        return (
            f"[out:json][timeout:{timeout}];\n"
            f'area["ISO3166-1"="{country}"]["boundary"="administrative"]->.country;\n'
            f"(\n"
            f'  area["name"="{safe_region}"](area.country);\n'
            f'  area["name:en"="{safe_region}"](area.country);\n'
            f'  area["int_name"="{safe_region}"](area.country);\n'
            f'  area["ISO3166-2"="{country}-{safe_region}"](area.country);\n'
            f")->.searchArea;\n"
            f"(\n"
            f'  node["amenity"="car_rental"](area.searchArea);\n'
            f'  way["amenity"="car_rental"](area.searchArea);\n'
            f");\n"
            f"out tags {limit};"
        )
    return (
        f"[out:json][timeout:{timeout}];\n"
        f'area["ISO3166-1"="{country}"]["boundary"="administrative"]->.searchArea;\n'
        f"(\n"
        f'  node["amenity"="car_rental"](area.searchArea);\n'
        f'  way["amenity"="car_rental"](area.searchArea);\n'
        f");\n"
        f"out tags {limit};"
    )


def discover_overpass(
    country: str,
    region: str = "",
    timeout: int = 60,
    limit: int = 500,
    include_budget_licensees: bool = False,
    include_no_contact: bool = False,
) -> List[Dict[str, str]]:
    """Query OpenStreetMap Overpass for amenity=car_rental in a country or region."""
    query = build_overpass_query(country, region=region, timeout=timeout, limit=limit)
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_err: Optional[Exception] = None
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            data = http_request_json(
                endpoint,
                method="POST",
                data=payload,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json, */*",
                },
                timeout=timeout + 15,
            )
            return parse_overpass_elements(
                data.get("elements", []),
                default_country=country.upper(),
                default_region=region,
                include_budget_licensees=include_budget_licensees,
                include_no_contact=include_no_contact,
            )
        except Exception as exc:
            last_err = exc
            print(f"[overpass fallback] {endpoint} failed: {exc}", file=sys.stderr)
    raise RuntimeError(f"All Overpass endpoints failed: {last_err}")


def build_search_queries(country: str, region: str = "", max_queries: int = 2) -> List[Tuple[str, str]]:
    """Generate rate-limit-friendly search queries for a country/region."""
    country = country.upper()
    targets = [region] if region else DEFAULT_METROS.get(country, [COUNTRY_NAMES.get(country, country)])
    term = "car hire" if country in {"GB", "AU", "IE"} else "car rental"
    queries: List[Tuple[str, str]] = []
    for loc in targets[:max_queries]:
        loc_label = f"{loc}, {country}"
        q = f'independent local {term} "{loc}" -hertz -avis -enterprise -budget -sixt -europcar -expedia -kayak'
        queries.append((loc_label, q))
    return queries


def build_brave_params(query: str, country: str) -> Dict[str, str]:
    """Build Brave Search query params, mapping unsupported country codes (like IE) to ALL."""
    code = country.upper()
    brave_country = code if code in BRAVE_SUPPORTED_COUNTRIES else "ALL"
    return {"q": query, "country": brave_country, "count": "20"}


def search_serper(query: str, country: str, api_key: str) -> List[dict]:
    body = json.dumps({"q": query, "gl": country.lower(), "num": 20}).encode("utf-8")
    data = http_request_json(
        "https://google.serper.dev/search",
        method="POST",
        data=body,
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
    )
    return [
        {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "snippet": item.get("snippet", ""),
        }
        for item in data.get("organic", [])
    ]


def search_brave(query: str, country: str, api_key: str) -> List[dict]:
    params = urllib.parse.urlencode(build_brave_params(query, country))
    data = http_request_json(
        f"https://api.search.brave.com/res/v1/web/search?{params}",
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
    )
    return [
        {
            "title": item.get("title", ""),
            "link": item.get("url", ""),
            "snippet": item.get("description", ""),
        }
        for item in data.get("web", {}).get("results", [])
    ]


def search_google_cse(query: str, country: str, api_key: str, cx: str) -> List[dict]:
    params = urllib.parse.urlencode(
        {"key": api_key, "cx": cx, "q": query, "gl": country.lower(), "num": 10}
    )
    data = http_request_json(f"https://www.googleapis.com/customsearch/v1?{params}")
    return [
        {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "snippet": item.get("snippet", ""),
        }
        for item in data.get("items", [])
    ]


def discover_via_search(
    source: str,
    countries: List[str],
    region: str,
    queries_per_region: int,
    delay: float,
    include_budget_licensees: bool = False,
) -> List[Dict[str, str]]:
    """Run rate-limited search API queries across selected countries."""
    rows: List[Dict[str, str]] = []
    for country in countries:
        for loc_label, query in build_search_queries(country, region, queries_per_region):
            try:
                if source == "serper":
                    api_key = os.environ.get("SERPER_API_KEY", "")
                    if not api_key:
                        raise SystemExit("SERPER_API_KEY is not set.")
                    results = search_serper(query, country, api_key)
                elif source == "brave":
                    api_key = os.environ.get("BRAVE_API_KEY", "")
                    if not api_key:
                        raise SystemExit("BRAVE_API_KEY is not set.")
                    results = search_brave(query, country, api_key)
                elif source == "google_cse":
                    api_key = os.environ.get("GOOGLE_CSE_API_KEY", "")
                    cx = os.environ.get("GOOGLE_CSE_CX", "")
                    if not api_key or not cx:
                        raise SystemExit("GOOGLE_CSE_API_KEY and GOOGLE_CSE_CX must be set.")
                    results = search_google_cse(query, country, api_key, cx)
                else:
                    raise SystemExit(f"Unsupported search source: {source}")
            except SystemExit:
                raise
            except Exception as exc:
                print(f"[{source} error] Skipping {loc_label}: {exc}", file=sys.stderr)
                continue

            for item in results:
                raw_title = item.get("title") or ""
                link = item.get("link") or ""
                # Filter on the untruncated title so suffixes like "| Hertz" or "- Enterprise" are caught
                if is_excluded_company(
                    raw_title, link, include_budget_licensees=include_budget_licensees
                ):
                    continue
                display_title = sanitize_cell(raw_title.split("|")[0].split(" - ")[0])
                rows.append(
                    {
                        "Name": display_title,
                        "Website": clean_website(link),
                        "Phone": "",
                        "Email": "",
                        "Location": sanitize_cell(loc_label),
                        "Category": "Independent Local",
                        "Description": sanitize_cell(item.get("snippet") or ""),
                    }
                )
            time.sleep(delay + random.uniform(0.2, 0.8))
    return rows


def resolve_countries(spec: str) -> List[str]:
    low = spec.strip().lower()
    if low == "turo":
        return list(TURO_COUNTRIES)
    if low == "west-eu":
        return list(WEST_EU_COUNTRIES)
    if low == "all":
        return list(TURO_COUNTRIES) + list(WEST_EU_COUNTRIES)
    return [c.strip().upper() for c in spec.split(",") if c.strip()]


def write_csv(path: str, rows: List[Dict[str, str]]) -> None:
    abs_path = os.path.abspath(path)
    parent = os.path.dirname(abs_path)
    os.makedirs(parent, exist_ok=True)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8", dir=parent, delete=False, prefix=".tmp_discover_"
        ) as tf:
            tmp_path = tf.name
            writer = csv.DictWriter(tf, fieldnames=CSV_COLUMNS, lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow({col: row.get(col, "") for col in CSV_COLUMNS})
        os.replace(tmp_path, abs_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Discover private/local car rental companies across Turo markets and Western Europe."
    )
    parser.add_argument(
        "--source",
        choices=["overpass", "serper", "brave", "google_cse"],
        default="overpass",
        help="Discovery backend (default: overpass, free with no API key).",
    )
    parser.add_argument(
        "--countries",
        default="turo",
        help="Preset (turo, west-eu, all) or comma-separated ISO codes (e.g. US,CA,AU,GB,FR).",
    )
    parser.add_argument(
        "--country",
        default="",
        help="Single ISO country code shortcut (overrides --countries).",
    )
    parser.add_argument(
        "--region",
        default="",
        help="Optional state, province, or city name (recommended for Overpass in large countries).",
    )
    parser.add_argument(
        "--queries-per-region",
        type=int,
        default=2,
        help="Number of metro queries per country for search APIs (default: 2).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=500,
        help="Max elements per Overpass query (default: 500).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=2.5,
        help="Base delay in seconds between API requests (default: 2.5).",
    )
    parser.add_argument(
        "--include-licensees",
        action="store_true",
        help="Keep independent Budget licensees instead of excluding all Budget matches.",
    )
    parser.add_argument(
        "--include-no-contact",
        action="store_true",
        help="Keep Overpass pins that have no website, phone, or email tags.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Output CSV path (7-column schema).",
    )
    args = parser.parse_args()

    countries = [args.country.upper()] if args.country else resolve_countries(args.countries)
    all_rows: List[Dict[str, str]] = []

    if args.source == "overpass":
        for idx, country in enumerate(countries):
            if idx > 0:
                time.sleep(args.delay + random.uniform(0.3, 1.0))
            print(f"[overpass] Querying {country} (region={args.region or 'all'})...", file=sys.stderr)
            try:
                rows = discover_overpass(
                    country,
                    region=args.region,
                    limit=args.limit,
                    include_budget_licensees=args.include_licensees,
                    include_no_contact=args.include_no_contact,
                )
                print(f"[overpass] Found {len(rows)} independent entries in {country}", file=sys.stderr)
                all_rows.extend(rows)
            except Exception as exc:
                print(f"[overpass error] Skipping {country}: {exc}", file=sys.stderr)
    else:
        all_rows = discover_via_search(
            source=args.source,
            countries=countries,
            region=args.region,
            queries_per_region=args.queries_per_region,
            delay=args.delay,
            include_budget_licensees=args.include_licensees,
        )

    write_csv(args.output, all_rows)
    with_email = sum(1 for r in all_rows if r.get("Email"))
    with_phone = sum(1 for r in all_rows if r.get("Phone"))
    print(
        f"Wrote {len(all_rows)} rows to {args.output} "
        f"(with Email: {with_email}, with Phone: {with_phone})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
