"""Find a business's CONSPICUOUSLY-PUBLISHED email from its own website.

CASL-compliant: we only return an address the business has published on its own
site (visible mailto: link or text on homepage / contact / about pages). We do
NOT guess addresses (info@, hello@ ...) and we do NOT SMTP-probe — both are
address-harvesting techniques prohibited under CASL/PIPEDA.

find_email_from_site(url) -> {"email": str, "source": str, "type": str}
(empty email if nothing is published).
"""
import re
import requests
from urllib.parse import urlparse, urljoin
from bs4 import BeautifulSoup

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ZoryOutreach/1.0)"}
CONTACT_PATHS = ["", "/contact", "/contact-us", "/about", "/about-us"]

# Third-party / infrastructure domains that show up in page source but are not
# the business's real contact address.
JUNK_DOMAINS = {
    "example.com", "sentry.io", "wix.com", "wixpress.com", "wordpress.org",
    "wordpress.com", "w3.org", "schema.org", "googletagmanager.com",
    "google-analytics.com", "googleapis.com", "gstatic.com", "amazonaws.com",
    "cloudflare.com", "jquery.com", "fontawesome.com", "fonts.com",
    "squarespace.com", "shopify.com", "godaddy.com", "sentry-next.wixpress.com",
}
FILE_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")


def _normalize(url):
    url = (url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def _domain(value):
    try:
        host = urlparse(value if "://" in value else "https://" + value).netloc
        return host.lower().lstrip("www.")
    except Exception:
        return ""


def _is_valid(email):
    email = email.lower()
    if email.endswith(FILE_EXTS):
        return False
    dom = email.split("@")[-1]
    if dom in JUNK_DOMAINS:
        return False
    if any(dom.endswith("." + j) or dom == j for j in JUNK_DOMAINS):
        return False
    return True


def _harvest_page(html):
    """Return list of (email, type) found on a page: mailto links first, then text."""
    found = []
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip().lower()
            if EMAIL_RE.fullmatch(addr) and _is_valid(addr):
                found.append((addr, "mailto"))
    for m in EMAIL_RE.findall(soup.get_text(" ")):
        addr = m.lower()
        if _is_valid(addr):
            found.append((addr, "contact_page"))
    return found


def find_email_from_site(url):
    base = _normalize(url)
    empty = {"email": "", "source": "", "type": ""}
    if not base:
        return empty
    site_dom = _domain(base)
    candidates = []  # (email, type, page_url)
    for path in CONTACT_PATHS:
        page = urljoin(base, path) if path else base
        try:
            r = requests.get(page, timeout=15, headers=HEADERS)
            if r.status_code >= 400 or not r.text:
                continue
            for addr, kind in _harvest_page(r.text):
                candidates.append((addr, kind, page))
        except Exception as e:
            print(f"[email_finder] {page}: {e}")
            continue
    if not candidates:
        return empty
    # Prefer an address on the business's own domain, then a mailto, then anything.
    candidates.sort(key=lambda c: (
        0 if site_dom and c[0].endswith("@" + site_dom) else 1,
        0 if c[1] == "mailto" else 1,
    ))
    addr, kind, page = candidates[0]
    print(f"[email_finder] {site_dom or base} -> {addr} ({kind})")
    return {"email": addr, "source": page, "type": kind}


if __name__ == "__main__":
    import sys
    test = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    print("[email_finder]", find_email_from_site(test))
