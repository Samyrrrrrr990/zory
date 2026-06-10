"""Pull a compact, REAL snippet of a business's website so the personalizer can
reference something true about them. Only on-page text is returned — never
invented. This is what turns a templated email into a personal one."""
import re
import requests
from urllib.parse import urljoin
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ZoryOutreach/1.0)"}


def _clean(t):
    return re.sub(r"\s+", " ", t or "").strip()


def _normalize(url):
    url = (url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def fetch_site_context(url, max_chars=700):
    """Return a short 'Title / Description / Headings / first paragraph' digest
    of the homepage, or '' if unavailable."""
    url = _normalize(url)
    if not url:
        return ""
    try:
        r = requests.get(url, timeout=15, headers=HEADERS)
        if r.status_code >= 400 or not r.text:
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()
        bits = []
        if soup.title and soup.title.string:
            bits.append("Title: " + _clean(soup.title.string))
        desc = soup.find("meta", attrs={"name": "description"})
        if desc and desc.get("content"):
            bits.append("Description: " + _clean(desc["content"]))
        headings = []
        for h in soup.find_all(["h1", "h2"]):
            txt = _clean(h.get_text())
            if txt and txt.lower() not in [x.lower() for x in headings]:
                headings.append(txt)
            if len(headings) >= 4:
                break
        if headings:
            bits.append("Headings: " + " / ".join(headings))
        for p in soup.find_all("p"):
            txt = _clean(p.get_text())
            if len(txt) > 60:
                bits.append("Excerpt: " + txt)
                break
        return " | ".join(bits)[:max_chars]
    except Exception as e:
        print(f"[site_context] {url}: {e}")
        return ""


if __name__ == "__main__":
    import sys
    test = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    print("[site_context]", fetch_site_context(test))
