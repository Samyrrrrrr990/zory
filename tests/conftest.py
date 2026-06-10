"""Offline test harness for the Zory pipeline.

Every test runs against a throwaway temp DB with all network (SMTP, IMAP,
OpenRouter) stubbed and time.sleep neutered. Nothing here touches the real
leads.db, real inboxes, or the network."""
import sqlite3
import datetime as dt
import pytest

import config
import database as db
import sender
import booker
import monitor  # noqa: F401  (imported so tests can monkeypatch monitor.classify_reply)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """Point the whole app at a throwaway DB + manual-review file."""
    db_file = tmp_path / "test_leads.db"
    monkeypatch.setattr(config, "DB_PATH", str(db_file))
    monkeypatch.setattr(config, "MANUAL_REVIEW_FILE", str(tmp_path / "manual_review.txt"))
    db.init_db()
    return db_file


@pytest.fixture(autouse=True)
def pin_config(monkeypatch):
    """Deterministic caps + booking link, independent of the user's .env."""
    monkeypatch.setattr(config, "WARMUP_START", 500)
    monkeypatch.setattr(config, "WARMUP_STEP", 500)
    monkeypatch.setattr(config, "GMAIL_DAILY_LIMIT", 500)
    monkeypatch.setattr(config, "PRIVATEMAIL_DAILY_LIMIT", 500)
    monkeypatch.setattr(config, "CALENDLY_LINK", "https://calendly.com/test/15min")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No network: capture SMTP sends, neuter sleeps/hour-gate, stub LLM copy.

    Returns the captured-sends list so a test can request `offline` by name."""
    sent = []

    def _capture(to, subject, body, account):
        sent.append({"to": to, "subject": subject, "body": body, "account": account})
        return True

    # send_via_smtp is a module global in sender, and imported into booker.
    monkeypatch.setattr(sender, "send_via_smtp", _capture)
    monkeypatch.setattr(booker, "send_via_smtp", _capture)
    monkeypatch.setattr(sender, "_jitter", lambda: None)
    monkeypatch.setattr(sender, "_within_hours", lambda: True)
    # generate_email / build_footer are imported into the sender/booker namespaces.
    monkeypatch.setattr(sender, "generate_email",
                        lambda *a, **k: {"subject": "test subject",
                                         "body": "test body [CALENDLY_LINK]"})
    monkeypatch.setattr(sender, "build_footer", lambda account: "\n\n-- test footer --")
    monkeypatch.setattr(booker, "build_footer", lambda account: "\n\n-- test footer --")
    return sent


@pytest.fixture
def make_lead():
    """Factory: insert a lead and return its id. Defaults to an emailable,
    gmail-assigned, already-contacted lead (ready for follow-up tests)."""
    def _make(business_name="Acme Co", email="owner@acme.test", sender_account="gmail",
              status="contacted", priority=1, city="Toronto", niche="contractors",
              website="https://acme.test", has_website=1, pagespeed=40):
        db.insert_lead(business_name, "123 St", "555-1212", website, niche, city)
        with sqlite3.connect(config.DB_PATH) as c:  # test infra reads id directly
            lead_id = c.execute("SELECT id FROM leads WHERE business_name=? AND city=?",
                                (business_name, city)).fetchone()[0]
        db.update_lead_email(lead_id, email)
        db.update_lead_website_data(lead_id, has_website, pagespeed, priority)
        db.assign_sender(lead_id, sender_account)
        db.mark_lead_status(lead_id, status)
        return lead_id
    return _make


@pytest.fixture
def log_step():
    """Factory: insert an emails_sent row with a backdated (local-time) sent_at."""
    def _log(lead_id, step, sender_account="gmail", days_ago=0, replied=0,
             subject="hi", body="b"):
        sent_at = (dt.datetime.now() - dt.timedelta(days=days_ago)).isoformat()
        with sqlite3.connect(config.DB_PATH) as c:
            c.execute("INSERT INTO emails_sent(lead_id,sender,step,subject,body,sent_at,replied)"
                      " VALUES(?,?,?,?,?,?,?)",
                      (lead_id, sender_account, step, subject, body, sent_at, replied))
            c.commit()
    return _log


def steps_for(lead_id):
    """Helper: list of step numbers recorded for a lead (test assertions)."""
    with sqlite3.connect(config.DB_PATH) as c:
        return [r[0] for r in c.execute(
            "SELECT step FROM emails_sent WHERE lead_id=? ORDER BY step", (lead_id,))]
