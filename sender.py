"""Dual-account SMTP sender + the 3-step outreach sequence.

Every send is gated by the suppression list, carries the CASL footer + a
List-Unsubscribe header, and respects a per-account warmup ramp, daily cap,
randomized delay, and business-hours window. Never contacts a lead from both
accounts (assigned_sender is sticky)."""
import ssl
import time
import random
import smtplib
from datetime import datetime
from email.message import EmailMessage

import config
import database as db
from personalizer import generate_email, build_footer

TONE = {"gmail": "personal", "privatemail": "sales_rep"}


def _account(sender):
    if sender == "gmail":
        return ("smtp.gmail.com", 465, config.GMAIL_USER, config.GMAIL_APP_PASSWORD,
                f"{config.GMAIL_SENDER_NAME} <{config.GMAIL_USER}>")
    return (config.PRIVATEMAIL_SMTP_HOST, config.PRIVATEMAIL_SMTP_PORT,
            config.PRIVATEMAIL_USER, config.PRIVATEMAIL_PASSWORD,
            f"{config.PRIVATEMAIL_SENDER_NAME} <{config.PRIVATEMAIL_USER}>")


def send_via_smtp(to, subject, body, sender_account):
    """Send one email. Returns True/False; never raises. One reconnect retry."""
    host, port, user, pw, from_hdr = _account(sender_account)
    msg = EmailMessage()
    msg["From"] = from_hdr
    msg["To"] = to
    msg["Subject"] = subject
    msg["List-Unsubscribe"] = f"<mailto:{config.UNSUBSCRIBE_EMAIL}?subject=unsubscribe>"
    msg.set_content(body)
    for attempt in (1, 2):
        try:
            with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(),
                                  timeout=30) as smtp:
                smtp.login(user, pw)
                smtp.send_message(msg)
            return True
        except Exception as e:
            print(f"[sender:{sender_account}] SMTP attempt {attempt} failed: {e}")
            if attempt == 1:
                time.sleep(3)
    return False


def effective_cap(sender):
    """Warmup-ramped daily cap: WARMUP_START + WARMUP_STEP*prior_send_days, capped."""
    limit = config.GMAIL_DAILY_LIMIT if sender == "gmail" else config.PRIVATEMAIL_DAILY_LIMIT
    ramp = config.WARMUP_START + config.WARMUP_STEP * db.get_active_send_days(sender)
    return min(limit, ramp)


def _within_hours():
    return config.SEND_HOUR_START <= datetime.now().hour < config.SEND_HOUR_END


def _jitter():
    time.sleep(random.randint(config.SEND_DELAY_MIN, config.SEND_DELAY_MAX))


def _lead_context(lead):
    keys = lead.keys() if hasattr(lead, "keys") else []
    return lead["site_context"] if "site_context" in keys and lead["site_context"] else ""


def _send_step(lead, step, sender, dry_run=False):
    """Compose + send one sequence email. Returns True on success.
    DB is written only after a successful send (failed sends are not 'contacted').
    dry_run prints the email and writes nothing."""
    email = (lead["email"] or "").lower()
    if not email or db.is_suppressed(email):
        return False
    try:
        copy = generate_email(lead["business_name"], lead["niche"], lead["city"],
                              bool(lead["has_website"]), lead["pagespeed_score"],
                              step, TONE[sender], context=_lead_context(lead))
    except Exception as e:
        print(f"[sender:{sender}] copy gen failed for {lead['business_name']}: {e}")
        return False
    body = copy["body"].replace("[CALENDLY_LINK]", config.CALENDLY_LINK) + build_footer(sender)
    if dry_run:
        print(f"\n===== DRY RUN [{sender}] step {step} -> {lead['business_name']} <{email}> =====")
        print(f"SUBJECT: {copy['subject']}\n{body}\n")
        return True
    if send_via_smtp(email, copy["subject"], body, sender):
        db.log_email_sent(lead["id"], sender, step, copy["subject"], body)
        print(f"[sender:{sender}] Step {step} -> {lead['business_name']} <{email}>")
        return True
    return False


def build_preview(n=3, sender="gmail"):
    """Return up to n composed step-1 emails (no send, no DB write) as dicts:
    {business, to, subject, body}. Used by the CLI to render preview cards."""
    db.init_db()
    out = []
    for lead in db.get_preview_leads(n):
        email = (lead["email"] or "").lower()
        if not email or db.is_suppressed(email):
            continue
        try:
            copy = generate_email(lead["business_name"], lead["niche"], lead["city"],
                                  bool(lead["has_website"]), lead["pagespeed_score"],
                                  1, TONE[sender], context=_lead_context(lead))
        except Exception as e:
            print(f"[sender] preview gen failed for {lead['business_name']}: {e}")
            continue
        body = copy["body"].replace("[CALENDLY_LINK]", config.CALENDLY_LINK) + build_footer(sender)
        out.append({"business": lead["business_name"], "to": email,
                    "subject": copy["subject"], "body": body})
    return out


def preview(n=3, sender="gmail"):
    """Plain-text preview (module self-test). The CLI uses build_preview + cards."""
    db.init_db()
    leads = db.get_preview_leads(n)
    if not leads:
        print("[sender] no emailable leads to preview — run scrape + enrich first")
        return
    for lead in leads:
        _send_step(lead, 1, sender, dry_run=True)


def assign_and_queue_new_leads():
    """Assign uncontacted leads to a sender based on priority + remaining capacity."""
    g_room = effective_cap("gmail") - db.get_daily_send_count("gmail")
    p_room = effective_cap("privatemail") - db.get_daily_send_count("privatemail")
    assigned = 0
    for lead in db.get_unassigned_new_leads(2000):
        if db.is_suppressed(lead["email"]):
            db.add_suppression(lead["email"], "already-suppressed")
            continue
        pr = lead["priority"]
        if pr <= 2 and g_room > 0:
            target = "gmail"; g_room -= 1
        elif pr >= 3 and p_room > 0:
            target = "privatemail"; p_room -= 1
        elif g_room > 0:
            target = "gmail"; g_room -= 1
        elif p_room > 0:
            target = "privatemail"; p_room -= 1
        else:
            break  # both full -> leave for tomorrow
        db.assign_sender(lead["id"], target)
        assigned += 1
    print(f"[sender] assigned {assigned} new leads")


def run_outreach_pipeline(max_send=None):
    """Send today's batch. max_send (optional) lowers this run's cap; it can never
    exceed the warmup cap — raise WARMUP_START/STEP in .env to ramp faster."""
    if not _within_hours():
        print("[sender] outside send window, skipping outreach run")
        return
    assign_and_queue_new_leads()
    totals = {"gmail": 0, "privatemail": 0}
    seen_emails = set()  # never send to the same address twice in one run
    for sender in ("gmail", "privatemail"):
        remaining = effective_cap(sender) - db.get_daily_send_count(sender)
        if max_send is not None:
            remaining = min(remaining, max_send - sum(totals.values()))
        if remaining <= 0:
            print(f"[sender:{sender}] daily cap reached, skipping")
            continue
        # Step 1 — new leads
        for lead in db.get_new_leads_for_sender(sender, remaining):
            if remaining <= 0 or not _within_hours():
                break
            email = (lead["email"] or "").lower()
            if email in seen_emails:
                db.mark_lead_status(lead["id"], "dead")  # duplicate address this run
                continue
            if _send_step(lead, 1, sender):
                db.mark_lead_status(lead["id"], "contacted")
                seen_emails.add(email)
                totals[sender] += 1; remaining -= 1; _jitter()
        # Step 2 — follow-ups (step 1 sent >=3 days ago)
        for lead in db.get_followup_leads(sender, 1, 3):
            if remaining <= 0 or not _within_hours():
                break
            if _send_step(lead, 2, sender):
                totals[sender] += 1; remaining -= 1; _jitter()
        # Step 3 — breakup (step 2 sent >=4 days ago -> ~day 7), then mark dead
        for lead in db.get_followup_leads(sender, 2, 4):
            if remaining <= 0 or not _within_hours():
                break
            if _send_step(lead, 3, sender):
                db.mark_lead_status(lead["id"], "dead")
                totals[sender] += 1; remaining -= 1; _jitter()
    print(f"[sender] Done. Gmail: {totals['gmail']} sent. "
          f"Privatemail: {totals['privatemail']} sent.")


if __name__ == "__main__":
    db.init_db()
    print("[sender] effective caps -> gmail:", effective_cap("gmail"),
          "privatemail:", effective_cap("privatemail"))
