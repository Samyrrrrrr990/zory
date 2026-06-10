"""Characterization tests for the reply -> classify -> route loop.
classify_reply is stubbed per-test; the real handle_reply/booker run offline."""
import config
import database as db
import monitor
import booker


def test_RL1_positive_books_call(make_lead, log_step, offline, monkeypatch):
    make_lead(email="yes@acme.test", sender_account="gmail", status="contacted")
    log_step(db.get_lead_by_email("yes@acme.test")["id"], step=1, days_ago=1)
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "positive")
    assert monitor._process("yes@acme.test", "sounds great", "gmail") is True
    row = db.get_lead_by_email("yes@acme.test")
    assert row["status"] == "booked"
    assert db.get_stats()["calls_booked"] == 1
    assert any("calendly.com/test/15min" in e["body"] for e in offline)
    assert not db.is_suppressed("yes@acme.test")


def test_RL2_negative_suppresses_and_kills(make_lead, offline, monkeypatch):
    make_lead(email="no@acme.test", sender_account="gmail", status="contacted")
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "negative")
    monitor._process("no@acme.test", "not interested", "gmail")
    assert db.is_suppressed("no@acme.test")
    assert db.get_lead_by_email("no@acme.test")["status"] == "dead"
    assert offline == []  # no booking email sent


def test_RL3_unsubscribe_suppresses(make_lead, offline, monkeypatch):
    make_lead(email="unsub@acme.test", sender_account="gmail", status="contacted")
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "unsubscribe")
    monitor._process("unsub@acme.test", "unsubscribe me", "gmail")
    assert db.is_suppressed("unsub@acme.test")
    assert db.get_lead_by_email("unsub@acme.test")["status"] == "dead"


def test_RL4_question_flags_manual_review(make_lead, offline, monkeypatch):
    make_lead(email="ask@acme.test", sender_account="gmail", status="contacted")
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "question")
    monitor._process("ask@acme.test", "how much does it cost?", "gmail")
    with open(config.MANUAL_REVIEW_FILE, encoding="utf-8") as f:
        contents = f.read()
    assert "ask@acme.test" in contents
    assert offline == []                          # no booking
    assert not db.is_suppressed("ask@acme.test")  # not suppressed


def test_RL5_unknown_sender_is_ignored(offline, monkeypatch):
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "positive")
    assert monitor._process("stranger@nowhere.test", "hi", "gmail") is False
    assert db.get_stats()["calls_booked"] == 0


def test_RL6_booking_send_failure_does_not_book(make_lead, offline, monkeypatch):
    make_lead(email="flaky@acme.test", sender_account="gmail", status="contacted")
    monkeypatch.setattr(monitor, "classify_reply", lambda body: "positive")
    monkeypatch.setattr(booker, "send_via_smtp", lambda *a, **k: False)  # SMTP fails
    monitor._process("flaky@acme.test", "yes!", "gmail")
    assert db.get_stats()["calls_booked"] == 0
    assert db.get_lead_by_email("flaky@acme.test")["status"] == "replied"  # not booked
