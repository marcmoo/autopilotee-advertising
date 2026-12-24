#!/usr/bin/env python3
"""Crawl car rental company websites to extract Email and Phone/SMS numbers.

Reads a 7-column CSV (Name,Website,Phone,Email,Location,Category,Description),
fetches each company's homepage and internal contact/about/location pages,
and fills missing Email and Phone fields (storing SMS/text numbers in Phone).

Uses Python 3 standard library only, respects robots.txt, applies per-domain
rate limiting, and writes atomic checkpoints so long runs can resume safely.
"""

import argparse
import concurrent.futures
import csv
import html
import json
import os
import random
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from html.parser import HTMLParser
from typing import Dict, List, Optional, Set, Tuple

CSV_COLUMNS = [
    "Name",
    "Website",
    "Phone",
    "Email",
    "Location",
    "Category",
    "Description",
]

USER_AGENT = "AutopiloteeLeadCrawler/1.0 (+https://carsharingwhitelabel.com)"

PRIMARY_CONTACT_HINTS = (
    "contact",
    "contact-us",
    "contactus",
    "contactez",
    "nous-contacter",
    "kontakt",
    "kontakt-os",
    "contacto",
    "contatti",
    "impressum",
    "support",
    "customer-service",
    "klantenservice",
    "location",
    "locations",
    "branches",
    "depots",
    "about",
    "about-us",
    "over-ons",
    "om-oss",
    "reservation",
    "reservations",
    "book",
    "faq",
    "help",
)

SECONDARY_LEGAL_HINTS = (
    "legal",
    "mentions-legales",
    "datenschutz",
    "aviso-legal",
    "privacy",
    "terms",
    "condizioni",
    "politica",
)

CONTACT_PATH_HINTS = PRIMARY_CONTACT_HINTS + SECONDARY_LEGAL_HINTS

BLOCK_TAGS = {
    "p",
    "div",
    "br",
    "li",
    "tr",
    "td",
    "th",
    "section",
    "header",
    "footer",
    "article",
    "aside",
    "main",
    "nav",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dd",
    "dt",
    "blockquote",
    "address",
}

JUNK_EMAIL_DOMAINS = {
    "example.com",
    "example.org",
    "example.net",
    "domain.com",
    "email.com",
    "yoursite.com",
    "yourdomain.com",
    "sentry.io",
    "sentry-next.wixpress.com",
    "wixpress.com",
    "wix.com",
    "squarespace.com",
    "wordpress.org",
    "wordpress.com",
    "w3.org",
    "schema.org",
    "googleapis.com",
    "googleusercontent.com",
    "cloudflare.com",
    "gravatar.com",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "linkedin.com",
    "youtube.com",
    "google.com",
    "apple.com",
    "godaddy.com",
    "shopify.com",
    "webflow.com",
}

PARKED_OR_BROKER_DOMAINS = {
    "hugedomains.com",
    "afternic.com",
    "sedo.com",
    "dan.com",
    "godaddy.com",
    "parkingcrew.net",
    "bodis.com",
    "sav.com",
    "namecheap.com",
    "domainmarket.com",
    "buydomains.com",
    "uniregistry.com",
}

ASSET_EXTENSIONS = (
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".webp",
    ".ico",
    ".css",
    ".js",
    ".woff",
    ".woff2",
    ".pdf",
)

PREFERRED_EMAIL_PREFIXES = (
    "reservations",
    "booking",
    "bookings",
    "rentals",
    "rental",
    "info",
    "contact",
    "hello",
    "sales",
    "support",
    "office",
    "team",
)

EMAIL_REGEX = re.compile(
    r"\b[a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,253}\.[a-zA-Z]{2,12}\b"
)

# Require explicit bracketed obfuscation for [at]/(at)/{at} so ordinary prose
# like "car at Heathrow. Book online" can never match.
OBFUSCATED_EMAIL_REGEX = re.compile(
    r"\b([a-zA-Z0-9._%+\-]{1,64})\s*(?:\[at\]|\(at\)|\{at\})\s*"
    r"([a-zA-Z0-9.\-]{1,253})(?:\s*(?:\[dot\]|\(dot\)|\{dot\})\s*|\.)([a-zA-Z]{2,12}(?:\.[a-zA-Z]{2,6})?)\b",
    re.IGNORECASE,
)

# Horizontal-only separators so adjacent block elements never merge across newlines.
_HSEP = r"[ \t\u00a0.\-/]"

# Covers international (+CC with optional (0) trunk, 1-5 digit area codes, 2-8 digit blocks),
# NANP (1-800-555-0199, (310) 555-0142), FR (01 42 68 55 00), UK (07700 900123, 020 7946 0958),
# DE/EU (089 1234567), and 8-digit DK/NO (12 34 56 78).
PHONE_REGEX = re.compile(
    rf"(?<!\d)(?:"
    rf"\+\d{{1,3}}(?:{_HSEP}?\(0\)|{_HSEP}+)(?:\(?\d{{1,5}}\)?{_HSEP}?)(?:\d{{2,8}}(?:{_HSEP}\d{{2,6}}){{0,4}})"
    rf"|(?:1{_HSEP})?\(\d{{3}}\){_HSEP}?\d{{3}}{_HSEP}\d{{4}}"
    rf"|1{_HSEP}\d{{3}}{_HSEP}\d{{3}}{_HSEP}\d{{4}}"
    rf"|0[1-9](?:{_HSEP}\d{{2}}){{4}}"
    rf"|0\d{{1,4}}{_HSEP}\d{{3,8}}(?:{_HSEP}\d{{2,4}})?"
    rf"|\d{{3}}{_HSEP}\d{{3}}{_HSEP}\d{{4}}"
    rf"|\d{{2}}(?:{_HSEP}\d{{2}}){{3}}"
    rf")(?!\d)"
)

SMS_CONTEXT_REGEX = re.compile(
    r"(?:sms|text[ \t]+us|text[ \t]+or[ \t]+call|call[ \t]+or[ \t]+text|whatsapp|text[ \t]+message)"
    r"[^0-9+(\n]{0,35}(\+?\(?\d[\d \t\u00a0().\-/]{6,20}\d)",
    re.IGNORECASE,
)


def normalize_host(netloc: str) -> str:
    """Return lowercase hostname without :port or leading www. prefix."""
    host = (netloc or "").strip().lower().split(":")[0]
    return host.removeprefix("www.")


def is_parked_domain(host: str) -> bool:
    for blocked in PARKED_OR_BROKER_DOMAINS:
        if host == blocked or host.endswith("." + blocked):
            return True
    return False


def decode_cfemail(encoded: str) -> str:
    """Decode Cloudflare data-cfemail hex-obfuscated email strings."""
    hex_str = (encoded or "").strip()
    if len(hex_str) < 4 or len(hex_str) % 2 != 0:
        return ""
    try:
        key = int(hex_str[:2], 16)
        chars = [chr(int(hex_str[i : i + 2], 16) ^ key) for i in range(2, len(hex_str), 2)]
        return "".join(chars)
    except ValueError:
        return ""


def _walk_jsonld(node: object, emails: List[str], phones: List[str]) -> None:
    """Recursively collect email and telephone values from parsed JSON-LD."""
    if isinstance(node, dict):
        for k, v in node.items():
            low_k = str(k).lower()
            if low_k == "email":
                if isinstance(v, str):
                    emails.append(v)
                elif isinstance(v, list):
                    emails.extend(item for item in v if isinstance(item, str))
            elif low_k in ("telephone", "phone"):
                if isinstance(v, str):
                    phones.append(v)
                elif isinstance(v, list):
                    phones.extend(item for item in v if isinstance(item, str))
            else:
                _walk_jsonld(v, emails, phones)
    elif isinstance(node, list):
        for item in node:
            _walk_jsonld(item, emails, phones)


class PageExtractor(HTMLParser):
    """Extract links, mailto/tel/sms hrefs, Cloudflare emails, JSON-LD, and visible text."""

    def __init__(self) -> None:
        super().__init__()
        self.links: List[str] = []
        self.mailto_emails: List[str] = []
        self.sms_numbers: List[str] = []
        self.tel_numbers: List[str] = []
        self.text_chunks: List[str] = []
        self.jsonld_blocks: List[str] = []
        self._skip_depth = 0
        self._in_jsonld = False
        self._jsonld_buf: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        low_tag = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}

        cf_encoded = attr_map.get("data-cfemail", "")
        if cf_encoded:
            decoded = decode_cfemail(cf_encoded)
            if decoded:
                self.mailto_emails.append(decoded)

        if low_tag == "script":
            self._skip_depth += 1
            if "ld+json" in attr_map.get("type", "").lower():
                self._in_jsonld = True
                self._jsonld_buf = []
            return
        if low_tag in ("style", "svg"):
            self._skip_depth += 1
            return
        if low_tag in BLOCK_TAGS:
            self.text_chunks.append("\n")
        if low_tag == "a":
            # Prevent adjacent <a> elements (e.g. tel: followed by mailto:) from merging text.
            self.text_chunks.append(" ")
            href = attr_map.get("href", "")
            if not href:
                return
            low_href = href.lower()
            if "/cdn-cgi/l/email-protection#" in low_href:
                encoded = href.split("#", 1)[1].split("?", 1)[0]
                decoded = decode_cfemail(encoded)
                if decoded:
                    self.mailto_emails.append(decoded)
                return
            if low_href.startswith("mailto:"):
                raw_email = urllib.parse.unquote(href[7:].split("?")[0]).strip()
                if raw_email:
                    self.mailto_emails.append(raw_email)
            elif low_href.startswith("sms:"):
                raw_sms = urllib.parse.unquote(href[4:].split("?")[0]).strip()
                if raw_sms:
                    self.sms_numbers.append(raw_sms)
            elif low_href.startswith("tel:"):
                raw_tel = urllib.parse.unquote(href[4:].split("?")[0]).strip()
                if raw_tel:
                    self.tel_numbers.append(raw_tel)
            elif (
                "wa.me/" in low_href
                or "api.whatsapp.com/send" in low_href
                or low_href.startswith("whatsapp://send")
            ):
                m = re.search(r"(?:wa\.me/|phone=)(\+?\d{8,15})", href, re.IGNORECASE)
                if m:
                    self.sms_numbers.append("+" + m.group(1).lstrip("+"))
            else:
                self.links.append(href)

    def handle_endtag(self, tag: str) -> None:
        low_tag = tag.lower()
        if low_tag == "script":
            if self._in_jsonld:
                block = "".join(self._jsonld_buf).strip()
                if block:
                    self.jsonld_blocks.append(block)
                self._in_jsonld = False
                self._jsonld_buf = []
            if self._skip_depth > 0:
                self._skip_depth -= 1
        elif low_tag in ("style", "svg") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif low_tag in BLOCK_TAGS:
            self.text_chunks.append("\n")
        elif low_tag == "a":
            self.text_chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if self._in_jsonld and data:
            self._jsonld_buf.append(data)
        elif self._skip_depth == 0 and data:
            self.text_chunks.append(data)


def is_valid_email(email: str) -> bool:
    """Filter out junk, noreply, and asset-like pseudo-emails."""
    e = email.strip().strip(".,;:<>\"'()[]").lower()
    if "@" not in e or len(e) > 120:
        return False
    local, domain = e.rsplit("@", 1)
    if not local or not domain or "." not in domain:
        return False
    if any(e.endswith(ext) for ext in ASSET_EXTENSIONS):
        return False
    if local.startswith(
        (
            "noreply",
            "no-reply",
            "donotreply",
            "do-not-reply",
            "mailer-daemon",
            "dpo",
            "privacy",
            "gdpr",
            "datenschutz",
            "rgpd",
            "abuse",
            "dmca",
            "postmaster",
            "webmaster",
            "hostmaster",
        )
    ):
        return False
    # Reject phone-number fragments glued to visible email text (e.g. "532-2030info@...")
    if re.match(r"^\d{3,6}[-.]\d{3,4}[a-z]", local):
        return False
    for junk in JUNK_EMAIL_DOMAINS:
        if domain == junk or domain.endswith("." + junk):
            return False
    return True


def clean_email(raw: str) -> str:
    """Extract and validate a clean email address from raw mailto/text strings."""
    text = (raw or "").strip()
    while text.lower().startswith("mailto:"):
        text = text[7:].strip()
    text = text.lstrip("/")
    m = EMAIL_REGEX.search(text)
    if not m:
        return ""
    cand = m.group(0).strip(".,;:<>\"'()[]")
    return cand if is_valid_email(cand) else ""


def score_email(
    email: str, site_domain: str, structured_emails: Optional[Set[str]] = None
) -> Tuple[int, int, int, str]:
    """Lower tuple sorts first (higher priority)."""
    low = email.lower()
    local, domain = low.rsplit("@", 1)
    same_domain = 0 if (site_domain and (domain == site_domain or domain.endswith("." + site_domain))) else 1
    is_structured = 0 if (structured_emails and low in structured_emails) else 1
    prefix_rank = 10
    for idx, pref in enumerate(PREFERRED_EMAIL_PREFIXES):
        if local == pref or local.startswith(pref):
            prefix_rank = idx
            break
    return (same_domain, is_structured, prefix_rank, low)


def normalize_phone(raw: str) -> str:
    """Validate and clean a phone/SMS candidate; return empty string if invalid."""
    cleaned = re.sub(r"[^\d+\-().\s/]", "", raw).strip()
    cleaned = re.sub(r"[ \t\u00a0]+", " ", cleaned)
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) < 8 or len(digits) > 15:
        return ""
    # Reject obvious repeated digits (e.g. 0000000000)
    if len(set(digits)) <= 2:
        return ""
    # Reject ISO dates (YYYY-MM-DD / YYYY/MM/DD) and DD.MM.YYYY dates
    if re.match(r"^(19|20)\d{2}[-./]\d{2}[-./]\d{2}$", cleaned):
        return ""
    if re.match(r"^\d{2}[-./]\d{2}[-./](19|20)\d{2}$", cleaned):
        return ""
    return cleaned


def extract_contacts_from_html(
    page_html: str, base_url: str
) -> Tuple[List[str], List[str], List[str], List[str], List[str]]:
    """Return (emails, sms_numbers, tel_href_numbers, tel_text_numbers, candidate_contact_links)."""
    parser = PageExtractor()
    parser.feed(page_html)
    visible_text = html.unescape("".join(parser.text_chunks))

    jsonld_emails: List[str] = []
    jsonld_phones: List[str] = []
    for raw_block in parser.jsonld_blocks:
        try:
            parsed_ld = json.loads(raw_block)
        except Exception:
            continue
        _walk_jsonld(parsed_ld, jsonld_emails, jsonld_phones)

    emails: List[str] = []
    for raw in parser.mailto_emails + jsonld_emails:
        for part in re.split(r"[,;]", raw):
            cleaned = clean_email(part)
            if cleaned:
                emails.append(cleaned)
    for m in EMAIL_REGEX.findall(visible_text):
        cleaned = clean_email(m)
        if cleaned:
            emails.append(cleaned)
    for local, dom, tld in OBFUSCATED_EMAIL_REGEX.findall(visible_text):
        cleaned = clean_email(f"{local}@{dom}.{tld}")
        if cleaned:
            emails.append(cleaned)

    sms_numbers: List[str] = []
    for raw in parser.sms_numbers:
        norm = normalize_phone(raw)
        if norm:
            sms_numbers.append(norm)
    for m in SMS_CONTEXT_REGEX.findall(visible_text):
        norm = normalize_phone(m)
        if norm:
            sms_numbers.append(norm)

    tel_href_numbers: List[str] = []
    for raw in parser.tel_numbers + jsonld_phones:
        norm = normalize_phone(raw)
        if norm:
            tel_href_numbers.append(norm)

    tel_text_numbers: List[str] = []
    for m in PHONE_REGEX.findall(visible_text):
        norm = normalize_phone(m)
        if norm:
            tel_text_numbers.append(norm)

    base_parsed = urllib.parse.urlparse(base_url)
    base_host = normalize_host(base_parsed.netloc)
    primary_links: List[str] = []
    secondary_links: List[str] = []
    seen_links: Set[str] = set()
    for href in parser.links:
        joined = urllib.parse.urljoin(base_url, href).split("#")[0]
        p = urllib.parse.urlparse(joined)
        if p.scheme not in ("http", "https"):
            continue
        if normalize_host(p.netloc) != base_host:
            continue
        low_path = p.path.lower()
        if joined in seen_links:
            continue
        if any(hint in low_path for hint in PRIMARY_CONTACT_HINTS):
            seen_links.add(joined)
            primary_links.append(joined)
        elif any(hint in low_path for hint in SECONDARY_LEGAL_HINTS):
            seen_links.add(joined)
            secondary_links.append(joined)

    return emails, sms_numbers, tel_href_numbers, tel_text_numbers, primary_links + secondary_links


def build_candidate_start_urls(website: str) -> List[str]:
    """Build ordered fallback start URLs covering www/bare host and https/http."""
    w = (website or "").strip()
    if not w:
        return []
    raw = w if re.match(r"^https?://", w, re.IGNORECASE) else "https://" + w
    parsed = urllib.parse.urlparse(raw)
    netloc = parsed.netloc
    path_q = parsed.path + (f"?{parsed.query}" if parsed.query else "")
    urls: List[str] = []

    def add(u: str) -> None:
        if u not in urls:
            urls.append(u)

    add(f"{parsed.scheme.lower()}://{netloc}{path_q}")
    if parsed.scheme.lower() == "http":
        add(f"https://{netloc}{path_q}")
    if netloc.lower().startswith("www."):
        bare = netloc[4:]
        add(f"https://{bare}{path_q}")
    else:
        add(f"https://www.{netloc}{path_q}")
    add(f"http://{netloc}{path_q}")
    if netloc.lower().startswith("www."):
        add(f"http://{netloc[4:]}{path_q}")
    return urls


def wait_for_domain_slot(
    host: str,
    delay: float,
    last_request_at: Dict[str, float],
    state_lock: Optional[threading.Lock] = None,
) -> None:
    """Enforce thread-safe per-domain rate limiting across pages and rows."""
    sleep_for = 0.0
    if state_lock is not None:
        with state_lock:
            now = time.monotonic()
            prev = last_request_at.get(host)
            if prev is not None:
                target = prev + delay + random.uniform(0.1, 0.5)
                if now < target:
                    sleep_for = target - now
                    last_request_at[host] = target
                else:
                    last_request_at[host] = now
            else:
                last_request_at[host] = now
        if sleep_for > 0:
            time.sleep(sleep_for)
        return

    prev = last_request_at.get(host)
    if prev is not None:
        target = delay + random.uniform(0.1, 0.5)
        elapsed = time.monotonic() - prev
        if elapsed < target:
            time.sleep(target - elapsed)
    last_request_at[host] = time.monotonic()


def can_fetch_url(
    url: str,
    robot_cache: Dict[str, Optional[urllib.robotparser.RobotFileParser]],
    delay: float,
    last_request_at: Dict[str, float],
    state_lock: Optional[threading.Lock] = None,
) -> bool:
    parsed = urllib.parse.urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    host = normalize_host(parsed.netloc)
    if state_lock is not None:
        with state_lock:
            cached = origin in robot_cache
            rp = robot_cache.get(origin)
    else:
        cached = origin in robot_cache
        rp = robot_cache.get(origin)

    if not cached:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(f"{origin}/robots.txt")
        try:
            wait_for_domain_slot(host, delay, last_request_at, state_lock=state_lock)
            req = urllib.request.Request(f"{origin}/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=8) as resp:
                lines = resp.read(200_000).decode("utf-8", errors="replace").splitlines()
                rp.parse(lines)
        except Exception:
            rp = None
        if state_lock is not None:
            with state_lock:
                robot_cache[origin] = rp
        else:
            robot_cache[origin] = rp

    if rp is None:
        return True
    try:
        return rp.can_fetch(USER_AGENT, url)
    except Exception:
        return True


def fetch_html(url: str, timeout: int) -> Tuple[str, str]:
    """Fetch URL and return (final_url, html_text)."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,fr;q=0.5,de;q=0.5",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if ctype and "html" not in ctype and "xml" not in ctype and "text" not in ctype:
            return resp.geturl(), ""
        raw = resp.read(1_500_000)
        return resp.geturl(), raw.decode("utf-8", errors="replace")


def crawl_company(
    website: str,
    max_pages: int,
    delay: float,
    timeout: int,
    respect_robots: bool,
    robot_cache: Dict[str, Optional[urllib.robotparser.RobotFileParser]],
    last_request_at: Dict[str, float],
    state_lock: Optional[threading.Lock] = None,
) -> Tuple[str, str]:
    """Crawl a company website and return (best_email, best_phone_or_sms)."""
    start_urls = build_candidate_start_urls(website)
    if not start_urls:
        return "", ""
    site_domain = normalize_host(urllib.parse.urlparse(start_urls[0]).netloc)

    visited: Set[str] = set()
    queue: List[str] = []
    found_emails: List[str] = []
    found_sms: List[str] = []
    found_tel_href: List[str] = []
    found_tel_text: List[str] = []

    # Try fallback start URLs (https -> bare/www -> http) until one succeeds
    first_final_url = ""
    first_html = ""
    for candidate in start_urls:
        if respect_robots and not can_fetch_url(
            candidate, robot_cache, delay, last_request_at, state_lock=state_lock
        ):
            continue
        host = normalize_host(urllib.parse.urlparse(candidate).netloc)
        wait_for_domain_slot(host, delay, last_request_at, state_lock=state_lock)
        try:
            first_final_url, first_html = fetch_html(candidate, timeout=timeout)
            visited.add(candidate)
            visited.add(first_final_url)
            break
        except Exception:
            visited.add(candidate)
            continue

    if not first_final_url or not first_html:
        return "", ""

    final_host = normalize_host(urllib.parse.urlparse(first_final_url).netloc)
    if is_parked_domain(final_host):
        return "", ""

    emails, sms_nums, tel_hrefs, tel_texts, next_links = extract_contacts_from_html(
        first_html, first_final_url
    )
    found_emails.extend(emails)
    found_sms.extend(sms_nums)
    found_tel_href.extend(tel_hrefs)
    found_tel_text.extend(tel_texts)

    for link in next_links:
        if link not in visited and link not in queue:
            queue.append(link)
    if not next_links:
        p = urllib.parse.urlparse(first_final_url)
        for fallback_path in ("/contact", "/contact-us", "/impressum", "/about"):
            fb_url = f"{p.scheme}://{p.netloc}{fallback_path}"
            if fb_url not in visited:
                queue.append(fb_url)

    pages_fetched = 1
    while queue and pages_fetched < max_pages:
        if found_emails and (found_sms or found_tel_href):
            break
        url = queue.pop(0)
        if url in visited:
            continue
        if respect_robots and not can_fetch_url(
            url, robot_cache, delay, last_request_at, state_lock=state_lock
        ):
            continue
        visited.add(url)
        host = normalize_host(urllib.parse.urlparse(url).netloc)
        wait_for_domain_slot(host, delay, last_request_at, state_lock=state_lock)
        try:
            final_url, page_html = fetch_html(url, timeout=timeout)
        except Exception:
            continue
        visited.add(final_url)
        pages_fetched += 1
        if not page_html:
            continue
        if is_parked_domain(normalize_host(urllib.parse.urlparse(final_url).netloc)):
            continue

        emails, sms_nums, tel_hrefs, tel_texts, more_links = extract_contacts_from_html(
            page_html, final_url
        )
        # On legal/privacy pages, only keep same-domain emails so regulator addresses
        # (e.g. cnpd.pt, aepd.es, ico.org.uk) linked in privacy notices are ignored.
        low_final_path = urllib.parse.urlparse(final_url).path.lower()
        is_legal_only = any(h in low_final_path for h in SECONDARY_LEGAL_HINTS) and not any(
            h in low_final_path for h in PRIMARY_CONTACT_HINTS
        )
        if is_legal_only and site_domain:
            emails = [
                e
                for e in emails
                if e.lower().rsplit("@", 1)[-1] == site_domain
                or e.lower().rsplit("@", 1)[-1].endswith("." + site_domain)
            ]
        found_emails.extend(emails)
        found_sms.extend(sms_nums)
        found_tel_href.extend(tel_hrefs)
        found_tel_text.extend(tel_texts)

        for link in more_links:
            if link not in visited and link not in queue:
                queue.append(link)

    best_email = ""
    if found_emails:
        # Case-insensitive dedupe while keeping original casing
        by_lower: Dict[str, str] = {}
        for e in found_emails:
            by_lower.setdefault(e.lower(), e)
        ranked = sorted(by_lower.values(), key=lambda e: score_email(e, site_domain))
        best_email = ranked[0]

    # Priority: explicit SMS/text > tel: href > plain-text phone regex
    if found_sms:
        best_phone = found_sms[0]
    elif found_tel_href:
        best_phone = found_tel_href[0]
    elif found_tel_text:
        best_phone = found_tel_text[0]
    else:
        best_phone = ""
    return best_email, best_phone


def load_csv(path: str) -> List[Dict[str, str]]:
    with open(path, "r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in CSV_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"{path} is missing required columns: {missing}")
        return [{col: (row.get(col) or "") for col in CSV_COLUMNS} for row in reader]


def save_csv(path: str, rows: List[Dict[str, str]]) -> None:
    abs_path = os.path.abspath(path)
    parent = os.path.dirname(abs_path)
    os.makedirs(parent, exist_ok=True)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8", dir=parent, delete=False, prefix=".tmp_crawl_"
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
        description="Crawl websites in a 7-column car rental CSV for Email and Phone/SMS."
    )
    parser.add_argument("--input", required=True, help="Input CSV path.")
    parser.add_argument("--output", required=True, help="Output CSV path.")
    parser.add_argument("--delay", type=float, default=1.5, help="Per-domain delay in seconds (default: 1.5).")
    parser.add_argument("--timeout", type=int, default=12, help="HTTP timeout in seconds (default: 12).")
    parser.add_argument("--max-pages", type=int, default=5, help="Max pages per domain (default: 5).")
    parser.add_argument("--limit", type=int, default=0, help="Max rows to crawl (0 = all).")
    parser.add_argument(
        "--checkpoint-every",
        type=int,
        default=20,
        help="Write atomic checkpoint CSV every N crawled rows (default: 20).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-crawl rows even if Email and Phone are already populated.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent domain workers (default: 4; per-domain delay still enforced).",
    )
    parser.add_argument(
        "--ignore-robots",
        action="store_true",
        help="Skip robots.txt checks (not recommended).",
    )
    args = parser.parse_args()

    rows = load_csv(args.input)
    robot_cache: Dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}
    last_request_at: Dict[str, float] = {}
    state_lock = threading.Lock()
    domain_cache: Dict[str, Tuple[str, str]] = {}

    # Collect unique websites needing a crawl while preserving row assignments.
    pending_by_key: Dict[str, List[Dict[str, str]]] = {}
    ordered_keys: List[Tuple[str, str, str]] = []
    for row in rows:
        website = (row.get("Website") or "").strip()
        if not website:
            continue
        has_email = bool((row.get("Email") or "").strip())
        has_phone = bool((row.get("Phone") or "").strip())
        if not args.force and has_email and has_phone:
            continue
        cache_key = website.lower().rstrip("/")
        if cache_key not in pending_by_key:
            if args.limit and len(ordered_keys) >= args.limit:
                continue
            pending_by_key[cache_key] = []
            ordered_keys.append((cache_key, website, row.get("Name", "")))
        pending_by_key[cache_key].append(row)

    crawled = 0
    new_emails = 0
    new_phones = 0
    workers = max(1, args.workers)

    def _run_one(item: Tuple[int, str, str, str]) -> Tuple[int, str, str, str, str]:
        idx, key, website, name = item
        print(f"[{idx}/{len(ordered_keys)}] Crawling {website} ({name})...", file=sys.stderr)
        email, phone = crawl_company(
            website=website,
            max_pages=args.max_pages,
            delay=args.delay,
            timeout=args.timeout,
            respect_robots=not args.ignore_robots,
            robot_cache=robot_cache,
            last_request_at=last_request_at,
            state_lock=state_lock,
        )
        return idx, key, website, email, phone

    work_items = [(i + 1, k, w, n) for i, (k, w, n) in enumerate(ordered_keys)]

    try:
        if workers == 1:
            results_iter = (_run_one(item) for item in work_items)
            for _, key, _, email, phone in results_iter:
                domain_cache[key] = (email, phone)
                crawled += 1
                for row in pending_by_key[key]:
                    has_email = bool((row.get("Email") or "").strip())
                    has_phone = bool((row.get("Phone") or "").strip())
                    if email and (args.force or not has_email):
                        row["Email"] = email
                        new_emails += 1
                    if phone and (args.force or not has_phone):
                        row["Phone"] = phone
                        new_phones += 1
                if args.checkpoint_every and crawled % args.checkpoint_every == 0:
                    save_csv(args.output, rows)
                    print(f"[checkpoint] Saved progress at {crawled} crawled websites.", file=sys.stderr)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_run_one, item) for item in work_items]
                for fut in concurrent.futures.as_completed(futures):
                    _, key, _, email, phone = fut.result()
                    domain_cache[key] = (email, phone)
                    crawled += 1
                    for row in pending_by_key[key]:
                        has_email = bool((row.get("Email") or "").strip())
                        has_phone = bool((row.get("Phone") or "").strip())
                        if email and (args.force or not has_email):
                            row["Email"] = email
                            new_emails += 1
                        if phone and (args.force or not has_phone):
                            row["Phone"] = phone
                            new_phones += 1
                    if args.checkpoint_every and crawled % args.checkpoint_every == 0:
                        save_csv(args.output, rows)
                        print(f"[checkpoint] Saved progress at {crawled} crawled websites.", file=sys.stderr)
    except KeyboardInterrupt:
        save_csv(args.output, rows)
        print(
            f"\n[interrupted] Saved checkpoint to {args.output} "
            f"(crawled: {crawled}, new Emails: {new_emails}, new Phones: {new_phones}).",
            file=sys.stderr,
        )
        return 130

    save_csv(args.output, rows)
    print(
        f"Done. Crawled {crawled} websites -> {args.output} "
        f"(new Emails: {new_emails}, new Phones: {new_phones})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
