"""SR1-SR4: the offline mock-reply simulator runs the real routing path
against a sandbox copy of the DB and never mutates the real (here: temp) DB."""
import database as db


def test_SR1_positive_renders_booking_and_leaves_real_db_untouched(make_lead, offline):
    import simulator
    make_lead(email="sim@acme.test", sender_account="gmail", status="contacted")
    result = simulator.simulate_reply("sim@acme.test", "positive")
    assert result["kind"] == "positive"
    assert result["action"] == "booking link sent"
    assert result["email"] is not None
    assert "calendly.com/test/15min" in result["email"]["body"]
    assert result["final_status"] == "booked"          # happened in the sandbox
    assert db.get_lead_by_email("sim@acme.test")["status"] == "contacted"  # real DB untouched (SR4)


def test_SR2_negative_shows_suppression(make_lead, offline):
    import simulator
    make_lead(email="simno@acme.test", sender_account="gmail", status="contacted")
    result = simulator.simulate_reply("simno@acme.test", "negative")
    assert result["action"] == "suppressed + marked dead"
    assert result["final_status"] == "dead"
    assert db.get_lead_by_email("simno@acme.test")["status"] == "contacted"  # real DB untouched
    assert not db.is_suppressed("simno@acme.test")     # suppression happened only in sandbox


def test_SR3_question_shows_manual_review(make_lead, offline):
    import simulator
    make_lead(email="simq@acme.test", sender_account="gmail", status="contacted")
    result = simulator.simulate_reply("simq@acme.test", "question")
    assert result["action"] == "flagged for manual review"
    assert result["email"] is None                     # nothing is sent for a question


def test_SR4_unknown_address_is_created_in_sandbox_only(offline):
    import simulator
    result = simulator.simulate_reply("ghost@acme.test", "positive")
    assert result["final_status"] == "booked"
    assert db.get_lead_by_email("ghost@acme.test") is None  # never created in the real DB


def test_SR_cli_parser_accepts_simulate_reply():
    import cli
    args = cli.build_parser().parse_args(
        ["simulate-reply", "--from", "x@y.test", "--kind", "positive"])
    assert args.cmd == "simulate-reply"
    assert args.from_ == "x@y.test"
    assert args.kind == "positive"
