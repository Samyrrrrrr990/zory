"""Orchestrator + APScheduler. Runs scraping, enrichment, outreach, inbox checks,
and dead-lead recycling on schedule. Start with:  python main.py
On a server:  nohup python main.py > leadgen.log 2>&1 &"""
import asyncio
from apscheduler.schedulers.background import BackgroundScheduler

import config
import database as db
from scraper import scrape_google_maps
from website_checker import check_website
from email_finder import find_email_from_site
from sender import run_outreach_pipeline
from monitor import check_all_inboxes


def scrape_all():
    total = 0
    for niche in config.SCRAPE_NICHES:
        for city in config.SCRAPE_CITIES:
            try:
                total += asyncio.run(scrape_google_maps(niche, city))
            except Exception as e:
                print(f"[scrape_all] {niche}/{city} failed: {e}")
    print(f"[scrape_all] Done. {total} new leads inserted.")


def enrich_pipeline(limit=500):
    """Score websites, find conspicuously-published emails, and capture real site
    context for personalization. Leads with no published email are left
    uncontacted (never guessed). Emails already used by another lead are skipped
    (deduped) so we never email the same address twice."""
    from site_context import fetch_site_context
    leads = db.get_leads_needing_enrichment(limit)
    found = dupes = 0
    for lead in leads:
        data = check_website(lead["website"])
        db.update_lead_website_data(lead["id"], 1 if data["exists"] else 0,
                                    data["pagespeed"], data["priority"])
        res = find_email_from_site(lead["website"])
        email = res["email"]
        if not email or db.is_suppressed(email):
            continue
        if db.email_in_use(email, lead["id"]):
            db.mark_lead_status(lead["id"], "dead")  # duplicate of an existing lead
            dupes += 1
            continue
        db.update_lead_email(lead["id"], email, res["source"], res["type"])
        db.update_lead_context(lead["id"], fetch_site_context(lead["website"]))
        found += 1
    print(f"[enrich] Processed {len(leads)} leads, found {found} emails, "
          f"skipped {dupes} duplicate addresses")


def banner():
    import ui
    pm = "off" if config.PRIVATEMAIL_DAILY_LIMIT == 0 else config.PRIVATEMAIL_USER
    ui.banner()
    ui.summary("config", [
        ("database", config.DB_PATH),
        ("gmail", f"{config.GMAIL_USER}  ({config.GMAIL_DAILY_LIMIT}/day)"),
        ("privatemail", pm),
        ("model", config.OPENROUTER_MODELS[0]),
        ("niches × cities", f"{len(config.SCRAPE_NICHES)} × {len(config.SCRAPE_CITIES)}"),
        ("business", config.BUSINESS_NAME),
        ("target", "5 booked calls/day"),
    ], "accent")


def main():
    db.init_db()
    banner()
    sch = BackgroundScheduler()
    sch.add_job(scrape_all, "cron", day_of_week="mon,wed,fri", hour=5, minute=30)
    sch.add_job(enrich_pipeline, "cron", hour=6, minute=0)
    sch.add_job(run_outreach_pipeline, "cron", hour=7, minute=0)
    sch.add_job(check_all_inboxes, "interval", minutes=30)
    sch.add_job(db.recycle_dead_leads, "cron", hour=23, minute=0)
    sch.start()
    print("[main] scheduler running. Ctrl+C to stop.")
    try:
        input()
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        sch.shutdown()
        print("[main] stopped.")


if __name__ == "__main__":
    main()
