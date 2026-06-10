# CLAUDE.md — Leadgen Automation System

## Project Overview
A fully hardcoded Python lead generation system for a web agency. Scrapes local businesses from Google Maps, finds emails, sends AI-personalized cold email sequences via two separate email accounts (Gmail personal tone + Privatemail company sales tone), monitors both inboxes, classifies replies with a free OpenRouter model, and auto-sends a Calendly booking link on positive replies.

**Goal:** 5 booked calls/day on autopilot.
**Daily volume:** 200 emails/day total (150 Gmail + 50 Privatemail)
**Pipeline math:** 200 sends × 6% reply rate × 45% positive = ~5.4 bookings/day

---

## Architecture

```
leadgen/
├── CLAUDE.md
├── main.py                 ← Orchestrator + APScheduler
├── config.py               ← All env vars via python-dotenv
├── database.py             ← SQLite schema + all query helpers
├── scraper.py              ← Playwright async Google Maps scraper
├── website_checker.py      ← HTTP check + Google PageSpeed API (free tier)
├── email_finder.py         ← Scrape email from site pages + fallback chain
├── personalizer.py         ← OpenRouter API → per-lead email copy (3 steps, 2 tones)
├── sender.py               ← Dual-account SMTP sender + 3-step sequence logic
├── monitor.py              ← Dual-inbox Gmail API + Privatemail IMAP watcher
├── booker.py               ← Auto-reply Calendly link on positive reply
├── auth_gmail.py           ← One-time Gmail OAuth setup
├── requirements.txt
├── .env
└── .env.example
```

---

## Tech Stack

| Layer | Tool |
|---|---|
| Language | Python 3.11+ |
| Database | SQLite (leads.db) |
| Scraping | Playwright async + BeautifulSoup |
| Email sending | smtplib — Gmail SMTP + Privatemail SMTP |
| Inbox monitoring | Gmail API (OAuth) + imaplib (Privatemail) |
| AI copy + classification | OpenRouter API (free models) |
| Scheduling | APScheduler |
| Hosting | Oracle Cloud Always Free VM (Ubuntu 22) |

---

## Environment Variables (.env)

```env
# --- LEAD SOURCING ---
SCRAPE_NICHES=contractors,plumbers,electricians,dentists,landscapers,roofers,hvac,auto repair,law firms,accounting firms
SCRAPE_CITIES=Toronto,Mississauga,Vaughan,Brampton,Markham,Richmond Hill,Oakville,Burlington

# --- OPENROUTER ---
OPENROUTER_API_KEY=sk-or-...
# Free models to use (in priority order, fallback if one is rate limited):
# meta-llama/llama-3.3-70b-instruct:free
# mistralai/mistral-7b-instruct:free
# google/gemma-2-9b-it:free

# --- GMAIL (Personal tone — feels like a real person reaching out) ---
GMAIL_USER=yourname@gmail.com
GMAIL_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
GMAIL_DAILY_LIMIT=150
GMAIL_SENDER_NAME=Alex Carter        # Use a real first+last name, not a company

# --- PRIVATEMAIL (Company sales rep tone) ---
PRIVATEMAIL_USER=sales@yourcompany.com
PRIVATEMAIL_PASSWORD=yourpassword
PRIVATEMAIL_SMTP_HOST=mail.privateemail.com
PRIVATEMAIL_SMTP_PORT=465
PRIVATEMAIL_IMAP_HOST=mail.privateemail.com
PRIVATEMAIL_IMAP_PORT=993
PRIVATEMAIL_DAILY_LIMIT=50
PRIVATEMAIL_SENDER_NAME=Jordan Mills | WebCo   # First name + company

# --- BOOKING ---
CALENDLY_LINK=https://calendly.com/you/15min

# --- OPTIONAL ---
PAGESPEED_API_KEY=
```

---

## Database Schema

### `leads`
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| business_name | TEXT | |
| address | TEXT | |
| phone | TEXT | |
| website | TEXT | |
| email | TEXT | |
| niche | TEXT | |
| city | TEXT | |
| has_website | INTEGER | 0 or 1 |
| pagespeed_score | INTEGER | 0–100 mobile |
| assigned_sender | TEXT | `gmail` or `privatemail` — assigned on first contact |
| status | TEXT | `new` → `contacted` → `replied` → `booked` → `dead` |
| priority | INTEGER | 1=no website, 2=bad speed, 3=ok site — used for send order |
| created_at | TEXT | ISO timestamp |

### `emails_sent`
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| lead_id | INTEGER FK | |
| sender | TEXT | `gmail` or `privatemail` |
| step | INTEGER | 1, 2, or 3 |
| subject | TEXT | |
| body | TEXT | |
| sent_at | TEXT | ISO timestamp |
| replied | INTEGER | 0 or 1 |

### `calls_booked`
| Column | Type | Notes |
|---|---|---|
| id | INTEGER PK | |
| lead_id | INTEGER FK | |
| booked_at | TEXT | ISO timestamp |

---

## Two-Sender Strategy

### Gmail — "Personal Outreach" Tone
- Sender name: real first + last name (e.g. "Alex Carter")
- Feels like a freelancer or solo dev reaching out personally
- Warm, direct, conversational — reads like a human typed it
- Subject lines: no caps, no buzzwords (e.g. "quick question about your site")
- Sign-off: first name only
- Target: higher-priority leads (no website, very bad pagespeed)
- Volume: 150/day

### Privatemail — "Sales Rep" Tone
- Sender name: First name + company (e.g. "Jordan Mills | WebCo")
- Feels like an outbound rep at a small agency
- Professional but not corporate — friendly, value-focused
- Subject lines: slightly more formal (e.g. "Website opportunity for [Business]")
- Sign-off: full name + company + optional phone
- Target: lower-priority leads (mediocre website, exists but could be better)
- Volume: 50/day

### Assignment Logic
- Priority 1 leads (no website) → Gmail first
- Priority 2 leads (pagespeed < 50) → Gmail if quota allows, else Privatemail
- Priority 3 leads (ok site) → Privatemail
- Once a lead is assigned a sender in `assigned_sender`, all follow-ups use the same sender
- Never contact the same lead from both accounts

---

## Email Sequence (per sender, independent timing)

**Step 1 (Day 0):** Personalized cold intro. Hook specific to situation.
**Step 2 (Day +3):** Follow-up. New angle. Assume busy, not uninterested.
**Step 3 (Day +7):** Breakup. Friendly. No pressure. Door open. Mark dead.

Reply handling:
- `positive` → auto-send Calendly link from same sender account
- `negative` / `unsubscribe` → mark dead, never contact again from either account
- `question` → flag for manual review (log to stdout + leads_manual_review.txt)

---

## OpenRouter Free Models

Use these models in order of preference. If one returns an error or empty response, fall back to the next:

1. `meta-llama/llama-3.3-70b-instruct:free` — best quality, use for email generation
2. `mistralai/mistral-7b-instruct:free` — fast, good for reply classification
3. `google/gemma-2-9b-it:free` — fallback

OpenRouter API base URL: `https://openrouter.ai/api/v1/chat/completions`
Auth header: `Authorization: Bearer {OPENROUTER_API_KEY}`
Also send: `HTTP-Referer: https://leadgen.local` and `X-Title: LeadGen`

---

## Lead Sourcing — Hitting Volume

To send 200 quality emails/day you need ~400–600 new enriched leads/week entering the pipeline (accounting for emails not found). Achieve this by:

1. **Google Maps scraping** — 10 niches × 8 cities = 80 combinations, ~25 results each = 2,000 raw leads/week. Run scraper Mon/Wed/Fri.
2. **Priority scoring** — immediately after scraping, check website + score. Leads with no website or pagespeed < 50 jump the queue.
3. **Email finding** — scrape homepage/contact/about. If nothing found, try common patterns: `info@domain`, `hello@domain`, `contact@domain` — do a quick SMTP verify (RCPT TO check, no email sent) to confirm deliverability.
4. **Dead lead recycling** — after 60 days, reset `dead` leads with no website back to `new` (business may have changed).

---

## Coding Conventions

- All DB access through helper functions in `database.py` — no inline SQL elsewhere
- All API calls wrapped in try/except with `[module] action` print logging
- No global mutable state — each function opens/closes its own sqlite3 connection
- Playwright scraping is async via `asyncio.run()` — all other code is sync
- Email bodies stored in DB before sending — if SMTP fails, retry without regenerating
- Never hardcode credentials — always from `config.py`
- Files stay under 200 lines — split into submodules if needed

---

## Error Handling Rules

- Scraper: skip individual listing on exception, continue loop
- SMTP send fails: do NOT mark as contacted, log and skip
- Gmail API token expired: print re-auth instructions, exit gracefully
- IMAP connection fails: log error, skip inbox check for this cycle
- OpenRouter API fails: retry once after 3s with next free model, then skip lead
- PageSpeed fails: set score to 0, continue — it's optional

---

## What Claude Code Should NOT Do

- No n8n, Zapier, Make, or any automation platform
- No paid scraping services
- No paid email sending tools
- No web dashboard or REST API
- No ORM — raw sqlite3 only
- No Docker unless asked
- No tests unless asked
- Never contact the same lead from both Gmail and Privatemail