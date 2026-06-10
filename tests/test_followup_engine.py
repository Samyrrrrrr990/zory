"""Characterization tests for the 3-step follow-up engine (sender.py).
Expected to PASS against the existing implementation; a failure means a real
bug in the engine, not the test."""
import config
import database as db
import sender
from conftest import steps_for


def test_FU1_step2_fires_after_three_days(make_lead, log_step, offline):
    lead_id = make_lead(email="due@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=3, replied=0)
    sender.run_outreach_pipeline()
    assert 2 in steps_for(lead_id)
    assert any(e["account"] == "gmail" for e in offline)


def test_FU2_no_step2_before_three_days(make_lead, log_step, offline):
    lead_id = make_lead(email="early@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=2, replied=0)
    sender.run_outreach_pipeline()
    assert 2 not in steps_for(lead_id)


def test_FU3_step3_fires_and_marks_dead(make_lead, log_step, offline):
    lead_id = make_lead(email="breakup@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=8, replied=0)
    log_step(lead_id, step=2, sender_account="gmail", days_ago=4, replied=0)
    sender.run_outreach_pipeline()
    assert 3 in steps_for(lead_id)
    row = db.get_lead_by_email("breakup@acme.test")
    assert row["status"] == "dead"


def test_FU4_replied_lead_gets_no_followup(make_lead, log_step, offline):
    lead_id = make_lead(email="replied@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=5, replied=1)
    sender.run_outreach_pipeline()
    assert steps_for(lead_id) == [1]


def test_FU5_suppressed_lead_gets_no_followup(make_lead, log_step, offline):
    lead_id = make_lead(email="stop@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=5, replied=0)
    db.add_suppression("stop@acme.test", "unsubscribe")
    sender.run_outreach_pipeline()
    assert steps_for(lead_id) == [1]


def test_FU6_daily_cap_blocks_followups(make_lead, log_step, offline, monkeypatch):
    # Force effective cap to 0 -> sender is skipped entirely this run.
    monkeypatch.setattr(config, "WARMUP_START", 0)
    monkeypatch.setattr(config, "WARMUP_STEP", 0)
    lead_id = make_lead(email="capped@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=5, replied=0)
    sender.run_outreach_pipeline()
    assert 2 not in steps_for(lead_id)


def test_FU7_effective_cap_equals_warmup_start_on_day_zero(monkeypatch):
    monkeypatch.setattr(config, "WARMUP_START", 20)
    monkeypatch.setattr(config, "WARMUP_STEP", 20)
    monkeypatch.setattr(config, "GMAIL_DAILY_LIMIT", 150)
    # Fresh temp DB => no prior send days => cap == WARMUP_START.
    assert sender.effective_cap("gmail") == 20


def test_FU8_boundary_exactly_three_days_is_due(make_lead, log_step, offline):
    lead_id = make_lead(email="boundary@acme.test", sender_account="gmail", status="contacted")
    log_step(lead_id, step=1, sender_account="gmail", days_ago=3, replied=0)
    sender.run_outreach_pipeline()
    assert 2 in steps_for(lead_id)
