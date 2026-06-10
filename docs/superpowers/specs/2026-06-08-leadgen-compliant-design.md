# Leadgen Automation — Compliant Design (Zory)

**Date:** 2026-06-08
**Status:** Approved, building

## Goal
Automated cold-email lead generation for the web agency **Zory**. Scrape public
Google Maps business listings across 10 niches × 8 Ontario cities, find each
business's **conspicuously-published** email, send AI-personalized sequences from
two accounts (Gmail = personal/founder voice, Privatemail = company-rep voice),
monitor both inboxes, classify replies, and auto-send a Calendly link on positive
replies. Target ~5 booked calls/day at 200 emails/day (150 Gmail + 50 Privatemail).

## Why compliance is load-bearing
All 8 target cities are in Ontario, Canada → **CASL** applies (strict, actively
enforced). The same rules that keep this legal also keep the sending accounts and
domains alive. The compliant build is the high-volume build over any horizon
longer than a few days.

## What changed from the original spec (deltas only)
1. **No address harvesting.** `email_finder` returns an address ONLY if it is a
   visible `mailto:` or text email published on the business's own site. No
   `info@/hello@/contact@` guessing, no SMTP RCPT probing. Source URL + type are
   recorded for the CASL audit trail.
2. **Suppression layer.** New `suppression` table checked before EVERY send.
   Opt-outs are permanent and cross-account.
3. **CASL footer on every outbound:** real sender identity, Zory's physical
   mailing address, and a working unsubscribe instruction. Plus a
   `List-Unsubscribe: <mailto:...>` header.
4. **Honest identity.** Gmail track keeps a warm, personal, real-person voice but
   is truthfully a commercial message from Zory (footer included). No pretending
   it isn't business.
5. **Throttling + warmup.** Per-account daily cap ramps from `WARMUP_START` by
   `WARMUP_STEP`/day up to the configured limit. Randomized inter-send delay and
   a business-hours window.
6. **Unsubscribe = mailto-based** (no web server): `List-Unsubscribe` header +
   plain-language opt-out line; the inbox monitor auto-detects opt-out replies and
   writes them to `suppression`. Compliant at <5k/day volume.

## Modules (each <200 lines, all DB access via `database.py`)
| File | Role |
|---|---|
| `config.py` | env constants incl. business identity, unsubscribe, warmup |
| `database.py` | SQLite schema (leads/emails_sent/calls_booked/suppression) + helpers |
| `scraper.py` | async Playwright Google Maps listing scrape |
| `website_checker.py` | HTTP check + PageSpeed → priority |
| `email_finder.py` | published-email finder (no guessing) |
| `personalizer.py` | OpenRouter copy (2 tones, 3 steps) + footer + reply classify |
| `sender.py` | dual SMTP, suppression gate, warmup/throttle, sequence |
| `monitor.py` | Gmail API + Privatemail IMAP watcher → opt-out/booking routing |
| `booker.py` | auto-Calendly reply from same account |
| `auth_gmail.py` | one-time Gmail OAuth |
| `main.py` | APScheduler orchestrator + banner |

## Data model additions
- `leads` += `email_source TEXT`, `email_source_type TEXT` (`mailto`/`contact_page`).
- `suppression(email PK, reason, source, created_at)`.

## Sequence & cadence
- Step 1 (day 0), Step 2 (≥3d after step 1, no reply, no step 2), Step 3 breakup
  (≥4d after step 2 → ~day 7, no reply, no step 3 → mark dead). Per sender.
- Every step suppression-gated and footer-stamped.

## Reply handling
- keyword pre-check + `mistral-7b:free` classify → `positive`/`negative`/`question`/`unsubscribe`.
- positive → booker sends Calendly from same account, status `booked`.
- negative/unsubscribe → `suppression` + status `dead`.
- question → `leads_manual_review.txt`.

## Sourcing for volume (compliant)
- Scrape public listings (name/phone/site/address) Mon/Wed/Fri.
- Enrich: website check + published-email find. Leads with no published email are
  never contacted (not guessed).
- Recycle `dead` no-website leads after 60 days.

## Out of scope (per original constraints)
No automation platforms, no paid scraping/email tools, no web dashboard/REST API,
no ORM, no Docker, no tests.
