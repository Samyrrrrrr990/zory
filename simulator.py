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
