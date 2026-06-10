"""HTTP reachability check + Google PageSpeed (free tier) → priority score."""
import requests
from config import PAGESPEED_API_KEY

PAGESPEED_URL = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"


def _normalize(url):
    url = (url or "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    return url


def _pagespeed(url):
    """Return mobile performance score 0-100, or 0 on any failure."""
    try:
        params = {"url": url, "strategy": "mobile"}
        if PAGESPEED_API_KEY:
            params["key"] = PAGESPEED_API_KEY
        r = requests.get(PAGESPEED_URL, params=params, timeout=60)
        score = r.json()["lighthouseResult"]["categories"]["performance"]["score"]
        return int(round(score * 100))
    except Exception as e:
        print(f"[website_checker] pagespeed failed for {url}: {e}")
        return 0


def check_website(url):
    """Return {'exists': bool, 'pagespeed': int, 'priority': int}.
    priority: 1 no site, 2 score<50, 3 score 50-74, 4 score 75+."""
    url = _normalize(url)
    if not url:
        return {"exists": False, "pagespeed": 0, "priority": 1}
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
        exists = r.status_code < 400
    except Exception as e:
        print(f"[website_checker] unreachable {url}: {e}")
        exists = False
    if not exists:
        return {"exists": False, "pagespeed": 0, "priority": 1}
    score = _pagespeed(url)
    if score < 50:
        priority = 2
    elif score < 75:
        priority = 3
    else:
        priority = 4
    return {"exists": True, "pagespeed": score, "priority": priority}


if __name__ == "__main__":
    import sys
    test = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"
    print(f"[website_checker] {test} ->", check_website(test))
