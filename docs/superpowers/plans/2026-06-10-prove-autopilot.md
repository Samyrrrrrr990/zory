# Prove the Autopilot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove the already-built follow-up engine and reply→book loop are correct, fully offline, and add a `simulate-reply` mock-reply harness — before building the v3 control-room TUI.

**Architecture:** Add a pytest suite that drives the *existing* `sender.run_outreach_pipeline` and `monitor` routing against a throwaway temp DB with all network (SMTP/IMAP/OpenRouter) stubbed and `time.sleep` neutered. A one-line `database._conn()` refactor lets tests and a new offline `simulator.py` inject a different DB path at runtime. The simulator runs a fake inbound reply through the **real** routing path against a sandbox copy of the DB, mutating nothing real.

**Tech Stack:** Python 3.9, pytest, sqlite3, `rich` (existing `ui` module). No new runtime deps.

> **IMPORTANT framing — characterization vs. TDD:**
> - **Tasks 2 & 3** test code that *already exists*. The tests are expected to **PASS on first run** (they document/lock current behavior). If one **FAILS**, do **not** edit the test to make it pass — you've found a real bug: invoke `superpowers:systematic-debugging`, fix the production code, then re-run.
> - **Task 4** (`simulate-reply`) is **new code** under strict red-green TDD: test fails first, then implement.

> **Standard test command (run from repo root):**
> ```bash
> ./venv/bin/python -m pytest tests/ -v
> ```
> `python -m` puts the repo root on `sys.path` so `import sender`, `import database`, etc. resolve; pytest auto-loads `tests/conftest.py`.

---

## File structure

| File | Responsibility | Action |
|------|----------------|--------|
| `requirements-dev.txt` | dev-only deps (pytest) | create |
| `database.py` | resolve `config.DB_PATH` at call time; add `get_or_create_contacted_lead` helper | modify |
| `tests/conftest.py` | autouse fixtures (temp DB, pinned caps, offline stubs) + `make_lead`/`log_step` fixtures | create |
| `tests/test_followup_engine.py` | FU1–FU8 characterization tests | create |
| `tests/test_reply_loop.py` | RL1–RL6 characterization tests | create |
| `simulator.py` | offline mock-reply runner against a sandbox DB; returns a result dict | create |
| `tests/test_simulator.py` | SR1–SR4 tests for the simulator | create |
| `cli.py` | `simulate-reply` subcommand that renders the simulator result | modify |
| `README.md` | "Testing" + "Simulate a reply" sections | modify |

---

## Task 1: Dev env + DB-path refactor + test foundation

**Files:**
- Create: `requirements-dev.txt`
- Modify: `database.py:6` (import), `database.py:9-12` (`_conn`), `database.py:298-300` (`__main__` print)
- Create: `tests/conftest.py`

- [ ] **Step 1: Create `requirements-dev.txt`**

```text
# Dev-only dependencies. Install: ./venv/bin/pip install -r requirements-dev.txt
pytest>=7,<9
```

- [ ] **Step 2: Install pytest into the venv**

Run: `./venv/bin/pip install -r requirements-dev.txt`
Expected: installs `pytest` (and `pluggy`, `iniconfig`); `./venv/bin/python -m pytest --version` prints a version.

- [ ] **Step 3: Refactor `database.py` to resolve the DB path at call time**

This is the enabling change: tests and `simulator.py` set `config.DB_PATH` at runtime and the next `_conn()` must honor it. Verified by a passing isolation test in Step 5 (characterization, not red-green — we must never write a test that pollutes the real `leads.db`).

In `database.py`, change the import (line 6) from:

```python
from config import DB_PATH
```

to:

```python
import config
```

Change `_conn()` (lines 9-12) from:

```python
def _conn():
    c = sqlite3.connect(DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c
```

to:

```python
def _conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c
```

Change the `__main__` block at the bottom (line ~300) from:

```python
    print("[database] tables ready at", DB_PATH)
```

to:

```python
    print("[database] tables ready at", config.DB_PATH)
```

- [ ] **Step 4: Write `tests/conftest.py` (autouse fixtures + factories)**

```python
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
```

- [ ] **Step 5: Write the isolation smoke test**

Create `tests/test_foundation.py`:

```python
import sqlite3
import config
import database as db


def test_temp_db_is_isolated_and_writable(temp_db, make_lead):
    """Writes land in the temp DB the fixture configured (proves the
    call-time config.DB_PATH refactor), not the real leads.db."""
    assert str(config.DB_PATH) == str(temp_db)          # fixture redirected us
    assert "Desktop/leadgen/leads.db" not in str(config.DB_PATH)
    lead_id = make_lead(email="iso@acme.test")
    with sqlite3.connect(str(temp_db)) as c:
        n = c.execute("SELECT COUNT(*) FROM leads WHERE id=?", (lead_id,)).fetchone()[0]
    assert n == 1
```

- [ ] **Step 6: Run the foundation test**

Run: `./venv/bin/python -m pytest tests/test_foundation.py -v`
Expected: **PASS**. (If it fails because writes don't land in the temp file, the Step 3 refactor is wrong — fix `_conn()` to use `config.DB_PATH`.)

- [ ] **Step 7: Commit**

```bash
git add requirements-dev.txt database.py tests/conftest.py tests/test_foundation.py
git commit -m "test: offline harness + call-time DB path resolution

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 2: Prove the follow-up engine (FU1–FU8)

**Files:**
- Create: `tests/test_followup_engine.py`
- Read for reference: `sender.py:157-199` (`run_outreach_pipeline`), `database.py:181-195` (`get_followup_leads`), `sender.py:53-57` (`effective_cap`)

> These are **characterization** tests: expect PASS against existing code. A FAIL = real bug → `superpowers:systematic-debugging`.

- [ ] **Step 1: Write FU1–FU8**

```python
"""Characterization tests for the 3-step follow-up engine (sender.py).
Expected to PASS against the existing implementation; a failure means a real
bug in the engine, not the test."""
import sqlite3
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
```

- [ ] **Step 2: Run the follow-up suite**

Run: `./venv/bin/python -m pytest tests/test_followup_engine.py -v`
Expected: **8 PASSED**. If any fail, you found a latent bug — debug the engine, do not weaken the test.

- [ ] **Step 3: Commit**

```bash
git add tests/test_followup_engine.py
git commit -m "test: characterize the 3-step follow-up engine (FU1-FU8)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 3: Prove the reply→book loop (RL1–RL6)

**Files:**
- Create: `tests/test_reply_loop.py`
- Read for reference: `monitor.py:39-65` (`handle_reply`, `_process`), `booker.py:18-41` (`send_booking_reply`)

> Characterization tests. Driven through `monitor._process` with `classify_reply` monkeypatched, so the real lookup + routing + booker run, but no LLM/SMTP.

- [ ] **Step 1: Write RL1–RL6**

```python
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
    assert offline == []                      # no booking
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
```

- [ ] **Step 2: Run the reply-loop suite**

Run: `./venv/bin/python -m pytest tests/test_reply_loop.py -v`
Expected: **6 PASSED**. A failure is a real bug → debug production code.

- [ ] **Step 3: Commit**

```bash
git add tests/test_reply_loop.py
git commit -m "test: characterize the reply->classify->book loop (RL1-RL6)

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 4: Build the `simulate-reply` harness (strict TDD)

**Files:**
- Modify: `database.py` (add `get_or_create_contacted_lead`)
- Create: `simulator.py`
- Create: `tests/test_simulator.py`
- Modify: `cli.py` (add `simulate-reply` subcommand)

- [ ] **Step 1: Write the failing simulator test**

Create `tests/test_simulator.py`:

```python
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
```

- [ ] **Step 2: Run it — verify it fails**

Run: `./venv/bin/python -m pytest tests/test_simulator.py -v`
Expected: **FAIL** — `ModuleNotFoundError: No module named 'simulator'`.

- [ ] **Step 3: Add the `get_or_create_contacted_lead` DB helper**

In `database.py`, in the "Inserts / lead lifecycle" section (after `mark_lead_status`, ~line 122), add:

```python
def get_or_create_contacted_lead(email, sender_account):
    """For the reply simulator: return the lead for this address, creating a
    throwaway 'contacted' one if none exists. (Sandbox use only.)"""
    e = (email or "").lower()
    with closing(_conn()) as c:
        row = c.execute("SELECT * FROM leads WHERE email=? LIMIT 1", (e,)).fetchone()
        if row:
            return row
        c.execute(
            "INSERT INTO leads(business_name,address,phone,website,email,niche,city,"
            "has_website,priority,assigned_sender,status,created_at) "
            "VALUES('Simulated Lead','-','-','',?,'contractors','Toronto',0,1,?,'contacted',?)",
            (e, sender_account, _now()))
        c.commit()
        return c.execute("SELECT * FROM leads WHERE email=? LIMIT 1", (e,)).fetchone()
```

- [ ] **Step 4: Create `simulator.py`**

```python
"""Offline mock-reply simulator.

Runs a fake inbound reply through the REAL routing path (monitor.handle_reply
-> booker) against a SANDBOX COPY of the database, so it proves the loop end to
end while sending nothing and mutating no real data. Returns a result dict the
CLI renders."""
import os
import shutil
import tempfile

import config
import database as db
import sender
import booker
import monitor

ACTIONS = {
    "positive": "booking link sent",
    "negative": "suppressed + marked dead",
    "unsubscribe": "suppressed + marked dead",
    "question": "flagged for manual review",
}


def simulate_reply(addr, kind, body=""):
    """Return {addr, kind, action, email, final_status}. Real DB is untouched."""
    addr = (addr or "").lower()
    if not addr or kind not in ACTIONS:
        raise ValueError("addr required; kind must be one of " + ", ".join(ACTIONS))

    real_path = config.DB_PATH
    fd, sandbox = tempfile.mkstemp(suffix=".sandbox.db")
    os.close(fd)
    captured = []

    def _capture(to, subject, b, account):
        captured.append({"to": to, "subject": subject, "body": b, "account": account})
        return True

    old_sender_smtp, old_booker_smtp = sender.send_via_smtp, booker.send_via_smtp
    try:
        if os.path.exists(real_path):
            shutil.copyfile(real_path, sandbox)
        config.DB_PATH = sandbox
        db.init_db()
        lead = db.get_or_create_contacted_lead(addr, "gmail")
        sender.send_via_smtp = _capture
        booker.send_via_smtp = _capture
        monitor.handle_reply(lead, kind, addr, lead["assigned_sender"] or "gmail",
                             body=body or "interested, let's talk")
        final = db.get_lead_by_email(addr)
        final_status = final["status"] if final else None
    finally:
        sender.send_via_smtp, booker.send_via_smtp = old_sender_smtp, old_booker_smtp
        config.DB_PATH = real_path
        try:
            os.remove(sandbox)
        except OSError:
            pass

    return {"addr": addr, "kind": kind, "action": ACTIONS[kind],
            "email": captured[0] if captured else None, "final_status": final_status}
```

- [ ] **Step 5: Run the simulator tests — verify they pass**

Run: `./venv/bin/python -m pytest tests/test_simulator.py -v`
Expected: **4 PASSED**.

- [ ] **Step 6: Wire `simulate-reply` into the CLI**

In `cli.py`, add the handler (near the other `cmd_*` functions):

```python
def cmd_simulate_reply(a):
    import simulator
    if not a.from_ or a.kind not in simulator.ACTIONS:
        ui.err("usage: [accent]simulate-reply --from a@b.com "
               "--kind positive|negative|unsubscribe|question[/]")
        return
    ui.header("simulate-reply", "sandbox · nothing sent · real DB untouched")
    with ui.spinner("running the reply through the real routing path…"):
        r = simulator.simulate_reply(a.from_, a.kind, a.body or "")
    ui.info(f"from [accent]{r['addr']}[/] · classified [bold]{r['kind']}[/] → {r['action']}")
    if r["email"]:
        ui.email_card(r["email"]["to"], r["email"]["subject"], r["email"]["body"])
    ui.ok(f"sandbox lead status would become: [brand]{r['final_status'] or '—'}[/]")
```

Add to the `COMMANDS` list (after the `monitor` row):

```python
    ("simulate-reply", "--from --kind", "mock a reply end-to-end (sandbox)", "outreach"),
```

In `build_parser()`, register the subparser (near the `monitor` parser):

```python
    sim = sub.add_parser("simulate-reply")
    sim.add_argument("--from", dest="from_")
    sim.add_argument("--kind")
    sim.add_argument("--body", default="")
```

Add to the `HANDLERS` dict:

```python
    "simulate-reply": cmd_simulate_reply,
```

- [ ] **Step 7: Add a CLI wiring test**

Append to `tests/test_simulator.py`:

```python
def test_SR_cli_parser_accepts_simulate_reply():
    import cli
    args = cli.build_parser().parse_args(
        ["simulate-reply", "--from", "x@y.test", "--kind", "positive"])
    assert args.cmd == "simulate-reply"
    assert args.from_ == "x@y.test"
    assert args.kind == "positive"
```

- [ ] **Step 8: Run the full simulator file**

Run: `./venv/bin/python -m pytest tests/test_simulator.py -v`
Expected: **5 PASSED**.

- [ ] **Step 9: Manual smoke (renders a real card; mutates nothing)**

Run: `./venv/bin/python cli.py simulate-reply --from demo@acme.test --kind positive`
Expected: a rich panel showing classification → "booking link sent" → the booking email with the Calendly link; ends with "sandbox lead status would become: booked". Confirm `git status` shows no change to `leads.db`.

- [ ] **Step 10: Commit**

```bash
git add database.py simulator.py cli.py tests/test_simulator.py
git commit -m "feat: simulate-reply harness — mock a reply end-to-end in a sandbox

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

---

## Task 5: Full-suite verification + docs

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Run the entire suite**

Run: `./venv/bin/python -m pytest tests/ -v`
Expected: **all PASS** (1 foundation + 8 follow-up + 6 reply + 5 simulator = 20).

- [ ] **Step 2: Add a "Testing" + "Simulate a reply" section to `README.md`**

Append:

```markdown
## Testing

Offline test suite — no network, no real sends, no inbox access, never touches
`leads.db`:

```bash
./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python -m pytest tests/ -v
```

Tests in `tests/test_followup_engine.py` and `tests/test_reply_loop.py` are
**characterization tests** that lock in the behavior of the existing engines —
a failure means a real regression, not a stale test.

## Simulate a reply (no sending)

Run a mock inbound reply through the real classify → route → book path against
a sandbox copy of the DB:

```bash
python cli.py simulate-reply --from owner@business.com --kind positive
python cli.py simulate-reply --from owner@business.com --kind question
```
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: testing + simulate-reply usage

Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>"
```

- [ ] **Step 4: Final check**

Run: `git log --oneline main..slice-1-prove-autopilot`
Expected: 5 commits (foundation, follow-up tests, reply tests, simulator, docs). Slice 1 done; ready for the Slice 2 control-room TUI on proven engines.

---

## Self-review notes (author)

- **Spec coverage:** FU1–FU8 → Task 2; RL1–RL6 → Task 3; SR1–SR4 → Task 4; R1 (`_conn` refactor) → Task 1 Step 3; R2 (`requirements-dev.txt`) → Task 1 Steps 1–2. All spec acceptance IDs map to a task.
- **Monkeypatch targets** are bound names: `sender.send_via_smtp` + `booker.send_via_smtp` (both, since booker does `from sender import send_via_smtp`); `sender.generate_email`; `monitor.classify_reply`. Verified against the actual `from … import …` lines.
- **No real-DB risk:** `temp_db` is autouse and redirects `config.DB_PATH`; the simulator copies + sandboxes and restores `config.DB_PATH` in a `finally`.
- **Type/name consistency:** `simulate_reply` returns `{addr, kind, action, email, final_status}`; the CLI handler and all SR tests read exactly those keys.
