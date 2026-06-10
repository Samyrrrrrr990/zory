# Slice 1 — Prove the Autopilot

- **Date:** 2026-06-10
- **Status:** Approved (design) — ready for implementation plan
- **Project:** Zory leadgen v3.0
- **Author:** brainstormed with Claude Code

---

## 1. Context

Zory is a hardcoded Python cold-email pipeline (scrape → enrich → 3-step
sequence over two sender accounts → monitor inboxes → auto-book on positive
reply). The stated goal is 5 booked calls/day on autopilot.

A code+data review on 2026-06-10 produced a finding that reframes the v3 work:

**Two of the three "must-fix" engines already exist and are wired up.**

- **Follow-up engine** — `sender.run_outreach_pipeline` (sender.py:185–197)
  already runs the Step 2 and Step 3 loops, backed by
  `database.get_followup_leads` (database.py:181). `main.py:75` already
  schedules it daily. It has "never fired" only because:

  ```
  First send:                         2026-06-09 (yesterday)
  Oldest Step-1 email:                1.03 days old
  Step-1 leads now >=3 days old:      0   (Step 2 triggers at >=3 days)
  Replies seen:                       0
  ```

  Nothing is old enough to be due. The June 9 batch becomes due for Step 2
  on ~June 12 and Step 3 on ~June 16. The engine is not missing — it is
  **unproven and not yet aged in**.

- **Reply→book loop** — `monitor._process` → `personalizer.classify_reply` →
  `monitor.handle_reply` → `booker.send_booking_reply` is connected
  end-to-end and scheduled every 30 minutes. It shows 0 replies because the
  system has been live for one day with 25 sends. It is **built but never
  tested** against a real or mock reply.

The highest-value first move is therefore **proof, not rebuild**: lock the
existing behavior in with tests and an offline mock-reply harness, so the
loops are trustworthy when leads age into follow-up and replies arrive.

### Environment facts (verified)

- venv is **Python 3.9.6** (CLAUDE.md says 3.11+ — that doc is wrong; all new
  code must be 3.9-compatible: no `match`, no runtime `X | Y` unions).
- **pytest is not installed** — this slice adds it as a dev dependency.
- `rich` is already a dependency.

## 2. Goal

Make the already-built follow-up engine and reply→book loop **provably
correct, offline** — no real SMTP sends, no real inbox access, no OpenRouter
calls — and give the operator a visible mock-reply demo.

### Non-goals (explicitly deferred to later slices)

- The `rich` control-room TUI / live dashboard — **Slice 2**.
- Global `print()` → logging-shim migration — **Slice 2** (with the UI work).
- MX / deliverability enrichment (published-only, no harvesting) — **Slice 3**.
- PyPI / pipx packaging — **final slice**.
- Any real sending, real inbox polling, or LLM calls inside this slice.

## 3. Behaviors to prove (acceptance criteria)

### Follow-up engine — `tests/test_followup_engine.py`

| ID  | Given                                                                 | When pipeline runs | Then |
|-----|-----------------------------------------------------------------------|--------------------|------|
| FU1 | Step-1 email, replied=0, sent_at ≥3 days ago, status=contacted, capacity left | runs | Step-2 email recorded + in outbox; lead stays `contacted` |
| FU2 | Same as FU1 but sent_at = 2 days ago                                  | runs | No Step-2 email; nothing in outbox for it |
| FU3 | Step-2 email, replied=0, sent_at ≥4 days ago, status=contacted        | runs | Step-3 email sent **and** lead marked `dead` |
| FU4 | Any sequence email with replied=1                                     | runs | No follow-up of any step is sent |
| FU5 | Lead's email is in `suppression`                                      | runs | No follow-up sent |
| FU6 | Sender's daily cap already reached                                    | runs | No follow-ups sent this run |
| FU7 | `get_active_send_days`=0 on send day                                  | n/a  | `effective_cap` == `WARMUP_START` |
| FU8 | Step-1 sent exactly 3 local-days ago                                  | runs | Treated as **due** (boundary, localtime-consistent) |

### Reply loop — `tests/test_reply_loop.py`

Driven through `monitor._process` / `handle_reply` with the classification
injected (no live LLM); `send_via_smtp` stubbed to capture.

| ID  | Given a reply classified as… | Then |
|-----|------------------------------|------|
| RL1 | positive                     | lead `replied`→`booked`; `calls_booked` row; booking email in outbox from the same account; suppression unchanged |
| RL2 | negative                     | address in `suppression`; lead `dead`; email flagged replied; **no** booking email |
| RL3 | unsubscribe                  | same as RL2, suppression reason = `unsubscribe` |
| RL4 | question                     | manual-review file appended (address + snippet); **no** booking; **no** suppression |
| RL5 | reply from unknown address (no matching lead) | `_process` returns False; no DB change; no exception |
| RL6 | positive but `send_via_smtp` returns False    | **no** `calls_booked` row; lead stays `replied`, not `booked` |

### `simulate-reply` CLI command

| ID  | Command | Then |
|-----|---------|------|
| SR1 | `zory simulate-reply --from x@y.com --kind positive`  | rich card: classified=positive → booking action + the booking email that would be sent |
| SR2 | `--kind negative`  | card shows suppression action |
| SR3 | `--kind question`  | card shows manual-review action |
| SR4 | any of the above   | the real `leads.db` is **unchanged** (runs on a sandbox copy) |

### Refactor + dev env

| ID  | Then |
|-----|------|
| R1  | `database._conn()` resolves `config.DB_PATH` at call time; all existing flows behave identically |
| R2  | `requirements-dev.txt` adds `pytest`; full suite runs green under Python 3.9 |

## 4. Architecture

### Test foundation — `tests/conftest.py`

- **`temp_db`** — set `config.DB_PATH` to a `tmp_path` file, call
  `db.init_db()`, yield, restore. (Enabled by the R1 refactor.)
- **`outbox`** — monkeypatch `sender.send_via_smtp` to append
  `(to, subject, body, account)` to a list instead of sending; no-op
  `sender._jitter` (it sleeps 90–300 s); force `sender._within_hours` → True.
- **`fake_llm`** — stub `personalizer.generate_email` to return deterministic
  `{"subject", "body"}`; stub `personalizer.classify_reply` to a value the
  test sets. No network.
- **factories** — `make_lead(**overrides)` inserts a lead;
  `log_step(lead_id, step, sender, days_ago=…, replied=0)` inserts an
  `emails_sent` row with a **backdated** `sent_at` (local time).

All fixtures are offline and deterministic; no test may touch the network,
the real DB, or real credentials.

### `simulate-reply` command (in `cli.py`, thin)

1. Copy the real `leads.db` to a temp **sandbox** file; point `config.DB_PATH`
   at it for the duration (restored in a `finally`).
2. Ensure a `contacted` lead exists for `--from` in the sandbox (insert a
   throwaway one if needed) so `get_lead_by_email` resolves.
3. Stub `sender.send_via_smtp` to **capture** the outgoing email instead of
   sending.
4. Call `monitor.handle_reply(lead, classification=<--kind>, …)` — the real
   routing path.
5. Render the outcome through `ui` as a card: address → classification →
   action taken → the email that would be sent → resulting sandbox lead
   status. Real data is never mutated.

`--kind` forces the classification (deterministic demo, no LLM). The default
is the sandbox path; a later flag could opt into the live DB, but that is not
required for this slice.

### Enabling refactor — `database.py`

Change `_conn()` from the import-bound `DB_PATH` to `config.DB_PATH` resolved
at call time:

```python
import config
def _conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    ...
```

~1 line of real change; every existing call path is unaffected when
`config.DB_PATH` is static. This is what lets tests and the sandbox inject a
different database without editing the environment.

## 5. Conventions honored

- New queries (if any) become helpers in `database.py` — no inline SQL
  elsewhere.
- New command output routes through the `ui` module, not `print()`.
- pytest is added **because the user explicitly asked** ("test it with mock
  replies first"), overriding CLAUDE.md's default "no tests".
- All new code is Python 3.9-compatible.
- Files stay under ~200 lines; test files may be split by concern.

## 6. Risks / open questions

- **Date boundaries (FU8):** SQLite `date('now')` is UTC while `_now()` stores
  local time; `get_followup_leads` already uses the `localtime` modifier.
  Tests pin the boundary so a future change can't silently shift follow-up
  timing by a day.
- **`simulate-reply` sandbox isolation:** must restore `config.DB_PATH` in a
  `finally` even on exceptions, or a crash could leave the process pointed at
  the temp DB. Covered by SR4.
- **booker on send failure (RL6):** confirms `calls_booked` is only written
  after a successful send, so a transient SMTP failure never produces a phantom
  booking.

## 7. Definition of done

- `pytest` green for all FU/RL cases above under Python 3.9.
- `zory simulate-reply --kind {positive,negative,question}` each render a
  correct rich card; the real `leads.db` is provably untouched.
- No test or simulation makes a real network call, real send, or real inbox
  fetch.
- `requirements-dev.txt` present; `database._conn()` refactor in place with all
  existing flows still working.

## 8. Roadmap (context only — each its own spec)

1. **Slice 1 — Prove the autopilot** ← this spec.
2. **Slice 2 — Control-room TUI:** live `rich` dashboard (follow-ups due today,
   replies awaiting action, manual-review queue, reply-rate by
   niche/sender/step) + the `print()`→logging migration. Built on proven
   engines.
3. **Slice 3 — Compliant enrichment:** keep published-only; add MX +
   deliverability validation to cut bounces. No harvesting (honors the CASL
   guardrail).
4. **Final — Packaging:** `pyproject.toml` + entry point → `pipx install zory`
   (PyPI, not npm). Public-vs-private release decided separately.
