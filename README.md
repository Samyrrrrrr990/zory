# Zory Leadgen — Dual-Sender Cold Outreach (CASL-compliant)

Automated B2B lead generation: scrape public Google Maps listings, find each
business's **conspicuously-published** email, send AI-personalized sequences from
two accounts (Gmail = personal voice, Privatemail = company-rep voice), watch both
inboxes, and auto-book positive replies via Calendly. Target ~5 calls/day at
200 emails/day.

## Compliance (read this)
This system targets Ontario businesses, so **CASL** applies. It is built to stay
inside the rules — keep it that way:
- **Only conspicuously-published business emails are used.** No address guessing,
  no SMTP probing. Leads with no published email are never contacted.
- **Every email carries** a real sender identity, your physical mailing address,
  and a working unsubscribe line + `List-Unsubscribe` header.
- **Opt-outs are permanent and cross-account** (the `suppression` table).
- **Warmup + throttling** keep sending volume human and accounts healthy.
- You are responsible for keeping `BUSINESS_MAILING_ADDRESS` and
  `UNSUBSCRIBE_EMAIL` accurate, and for honoring every opt-out. Don't raise caps
  faster than the warmup ramp, and don't reuse the same lead across both accounts
  (the code prevents this — don't work around it).

## Setup
1. `pip install -r requirements.txt && playwright install chromium`
2. `cp .env.example .env` and fill **every** value. Required before sending:
   `OPENROUTER_API_KEY`, `BUSINESS_MAILING_ADDRESS`, `UNSUBSCRIBE_EMAIL`,
   both email accounts, and `CALENDLY_LINK`.
3. **Gmail:**
   - Enable 2FA, then create an App Password at myaccount.google.com/apppasswords
     (used for SMTP sending).
   - Google Cloud Console → enable Gmail API → create an OAuth **Desktop app**
     client → download `credentials.json` into this folder.
   - Run `python auth_gmail.py` once to produce `token.json` (inbox reading).
4. **Privatemail:** just SMTP/IMAP credentials in `.env` — no OAuth.
5. **OpenRouter:** sign up at openrouter.ai for a free API key (free models).
6. Start: `python main.py`  (server: `nohup python main.py > leadgen.log 2>&1 &`)

## Schedule (built into main.py)
| When | Job |
|---|---|
| Mon/Wed/Fri 05:30 | scrape all niche × city combos |
| Daily 06:00 | enrich: website score + published-email find |
| Daily 07:00 | outreach: step 1 + follow-ups (warmup-capped) |
| Every 30 min | check both inboxes, classify, auto-book |
| Daily 23:00 | recycle 60-day-old dead no-website leads |

## The CLI — run anything yourself (`python cli.py <command>`)
A `rich`-powered terminal UI: branded banner, grouped command menu, a funnel
dashboard, and email previews rendered as cards (violet→teal theme).
```
python cli.py                                    # branded banner + command menu
python cli.py init                              # create the database
python cli.py scrape --niche dentists --city Toronto
python cli.py scrape --all                       # every niche x city
python cli.py enrich                             # find emails + real site context
python cli.py send --dry-run --max 3             # PREVIEW emails, send nothing
python cli.py send                               # send today's batch (warmup-capped)
python cli.py send --max 10                      # send at most 10 this run
python cli.py pipeline                           # enrich then send, one shot
python cli.py monitor                            # check inbox once, classify, auto-book
python cli.py simulate-reply --from x@biz.com --kind positive   # mock a reply (sandbox, sends nothing)
python cli.py stats                              # funnel snapshot (sends/replies/bookings)
python cli.py run                                # start the scheduler daemon
python cli.py auth                               # one-time Gmail OAuth
```
`send --dry-run` is the way to eyeball the AI copy before it goes out. `--max`
can only *lower* the day's volume — the warmup cap (`WARMUP_START`/`WARMUP_STEP`
in `.env`) is the hard ceiling; raise those to ramp faster.

## Duplicate protection
- Same business re-scraped (name+city, or same website) → skipped at insert.
- Same lead → never emailed the same step twice (status + per-step check).
- **Two different leads sharing one email address → only one is ever contacted**
  (deduped at enrichment and again at send time).
- Opt-outs (`suppression`) are permanent and block all future sends.

## Test modules independently
```
python config.py                 # verify env loads, flags missing required values
python database.py               # create leads.db
python website_checker.py URL    # check + pagespeed
python email_finder.py URL       # show published email (if any)
python site_context.py URL       # show the real site snippet used for personalization
python scraper.py                # scrape a small sample
python personalizer.py           # reply classification smoke test
python sender.py                 # show warmup caps
python monitor.py                # one inbox pass
```

## Automated tests
Offline test suite — no network, no real sends, no inbox access, never touches
`leads.db`:
```
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m pytest tests/ -v
```
`tests/test_followup_engine.py` and `tests/test_reply_loop.py` are
**characterization tests** that lock in the existing engines' behavior — a
failure means a real regression, not a stale test.

## Simulate a reply (no sending)
Run a mock inbound reply through the real classify → route → book path against a
**sandbox copy** of the DB. Sends nothing, mutates no real data:
```
python cli.py simulate-reply --from owner@business.com --kind positive
python cli.py simulate-reply --from owner@business.com --kind question
```

## Warmup note
Daily caps start at `WARMUP_START` (default 20/account) and ramp by `WARMUP_STEP`
(20) per active sending day up to your configured limits (150 / 50). This is
deliberate: blasting full volume from cold accounts gets them flagged. Leave it.

## Tuning send pace
`SEND_DELAY_MIN/MAX` (seconds) space out sends so they look human; the daily
run can take hours by design. For a fast manual test, temporarily set both to 0.
`SEND_HOUR_START/END` confine sending to business hours.
