"""Async Playwright scraper for public Google Maps business listings.

Collects name / address / phone / website only (public directory data). Emails
are NOT taken here — they are found later, only if conspicuously published on the
business's own site (see email_finder.py).

Note: Google Maps' DOM changes periodically; the selectors below may need a
refresh over time. Failures are isolated per-listing and never crash the run.
"""
import asyncio
from playwright.async_api import async_playwright
from database import insert_lead

SEARCH_URL = "https://www.google.com/maps/search/{q}"


async def _text(page, selector):
    try:
        el = await page.query_selector(selector)
        return (await el.inner_text()).strip() if el else ""
    except Exception:
        return ""


async def _attr(page, selector, attr):
    try:
        el = await page.query_selector(selector)
        return (await el.get_attribute(attr)) or "" if el else ""
    except Exception:
        return ""


async def scrape_google_maps(niche, city, max_results=200):
    query = f"{niche} in {city}".replace(" ", "+")
    inserted = 0
    scraped = 0
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page()
            await page.goto(SEARCH_URL.format(q=query), timeout=60000)
            try:
                await page.wait_for_selector("div[role='feed']", timeout=20000)
            except Exception:
                print(f"[scraper] {niche} / {city} -> no feed found, skipping")
                await browser.close()
                return 0

            feed = await page.query_selector("div[role='feed']")
            for _ in range(15):
                try:
                    await page.evaluate(
                        "(el) => el.scrollBy(0, el.scrollHeight)", feed)
                except Exception:
                    break
                await page.wait_for_timeout(1200)

            cards = await page.query_selector_all("a.hfpxzc")
            for card in cards[:max_results]:
                try:
                    await card.click()
                    await page.wait_for_timeout(1400)
                    name = await _text(page, "h1.DUwDvf")
                    if not name:
                        continue
                    scraped += 1
                    address = await _text(page, "button[data-item-id='address']")
                    phone = await _text(page, "button[data-item-id^='phone']")
                    website = await _attr(page, "a[data-item-id='authority']", "href")
                    if insert_lead(name, address, phone, website, niche, city):
                        inserted += 1
                except Exception:
                    continue  # isolate per-listing failures
            await browser.close()
    except Exception as e:
        print(f"[scraper] {niche} / {city} fatal: {e}")
        return 0
    print(f"[scraper] {niche} / {city} -> scraped {scraped}, inserted {inserted} new")
    return inserted


if __name__ == "__main__":
    from database import init_db
    init_db()
    n = asyncio.run(scrape_google_maps("plumbers", "Oakville", max_results=10))
    print(f"[scraper] test inserted {n}")
