"""SQLite schema + every DB helper. No inline SQL anywhere else.
Each function opens and closes its own connection (no global mutable state)."""
import sqlite3
import datetime
from contextlib import closing
import config


def _conn():
    c = sqlite3.connect(config.DB_PATH, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def _now():
    return datetime.datetime.now().isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business_name TEXT, address TEXT, phone TEXT, website TEXT,
    email TEXT, niche TEXT, city TEXT,
    has_website INTEGER DEFAULT 0,
    pagespeed_score INTEGER DEFAULT 0,
    assigned_sender TEXT,
    status TEXT DEFAULT 'new',
    priority INTEGER DEFAULT 3,
    email_source TEXT, email_source_type TEXT,
    site_context TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS emails_sent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER, sender TEXT, step INTEGER,
    subject TEXT, body TEXT, sent_at TEXT, replied INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS calls_booked (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id INTEGER, booked_at TEXT
);
CREATE TABLE IF NOT EXISTS suppression (
    email TEXT PRIMARY KEY, reason TEXT, source TEXT, created_at TEXT
);
"""


def _migrate(c):
    """Add columns introduced after a DB was first created (idempotent)."""
    cols = [r[1] for r in c.execute("PRAGMA table_info(leads)").fetchall()]
    if "site_context" not in cols:
        c.execute("ALTER TABLE leads ADD COLUMN site_context TEXT")


def init_db():
    with closing(_conn()) as c:
        c.executescript(SCHEMA)
        _migrate(c)
        c.commit()


# --- Inserts / lead lifecycle ---------------------------------------------

def insert_lead(business_name, address, phone, website, niche, city):
    """Insert a scraped lead. Skip duplicates: same business_name+city, or the
    same non-empty website (two listings for one business)."""
    with closing(_conn()) as c:
        if c.execute("SELECT 1 FROM leads WHERE business_name=? AND city=?",
                     (business_name, city)).fetchone():
            return False
        if website and c.execute("SELECT 1 FROM leads WHERE website=?",
                                 (website,)).fetchone():
            return False
        priority = 1 if not website else 3
        c.execute(
            "INSERT INTO leads(business_name,address,phone,website,niche,city,"
            "has_website,priority,status,created_at) VALUES(?,?,?,?,?,?,?,?,'new',?)",
            (business_name, address, phone, website, niche, city,
             1 if website else 0, priority, _now()))
        c.commit()
        return True


def get_leads_needing_enrichment(limit=500):
    with closing(_conn()) as c:
        return c.execute(
            "SELECT * FROM leads WHERE status='new' AND (email IS NULL OR email='') "
            "AND website IS NOT NULL AND website!='' LIMIT ?", (limit,)).fetchall()


def get_leads_no_website_needing_enrichment(limit=500):
    with closing(_conn()) as c:
        return c.execute(
            "SELECT * FROM leads WHERE status='new' AND (email IS NULL OR email='') "
            "AND (website IS NULL OR website='') LIMIT ?", (limit,)).fetchall()


def update_lead_email(lead_id, email, source="", source_type=""):
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET email=?, email_source=?, email_source_type=? WHERE id=?",
                  ((email or "").lower(), source, source_type, lead_id))
        c.commit()


def update_lead_website_data(lead_id, has_website, pagespeed_score, priority):
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET has_website=?, pagespeed_score=?, priority=? WHERE id=?",
                  (has_website, pagespeed_score, priority, lead_id))
        c.commit()


def assign_sender(lead_id, sender):
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET assigned_sender=? WHERE id=?", (sender, lead_id))
        c.commit()


def mark_lead_status(lead_id, status):
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET status=? WHERE id=?", (status, lead_id))
        c.commit()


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


# --- Selecting work --------------------------------------------------------

# Emails already sent to (via ANY lead) — used to prevent duplicate outreach to
# the same address when two leads share it. Lower-cased so a casing difference
# between two scraped rows can never sneak a second email past the guard.
_ALREADY_EMAILED = ("SELECT LOWER(l2.email) FROM emails_sent es JOIN leads l2 "
                    "ON es.lead_id=l2.id WHERE l2.email IS NOT NULL AND l2.email!=''")
_SUPPRESSED = "SELECT LOWER(email) FROM suppression"


def get_unassigned_new_leads(limit=1000):
    with closing(_conn()) as c:
        return c.execute(
            "SELECT * FROM leads WHERE status='new' AND assigned_sender IS NULL "
            "AND email IS NOT NULL AND email!='' "
            f"AND LOWER(email) NOT IN ({_SUPPRESSED}) "
            f"AND LOWER(email) NOT IN ({_ALREADY_EMAILED}) "
            "ORDER BY priority ASC LIMIT ?", (limit,)).fetchall()


def get_new_leads_for_sender(sender, limit):
    with closing(_conn()) as c:
        return c.execute(
            "SELECT * FROM leads WHERE status='new' AND assigned_sender=? "
            "AND email IS NOT NULL AND email!='' "
            f"AND LOWER(email) NOT IN ({_SUPPRESSED}) "
            f"AND LOWER(email) NOT IN ({_ALREADY_EMAILED}) "
            "ORDER BY priority ASC LIMIT ?", (sender, limit)).fetchall()


def get_preview_leads(limit):
    """Emailable 'new' leads (any/no assignment) for dry-run previews."""
    with closing(_conn()) as c:
        return c.execute(
            "SELECT * FROM leads WHERE status='new' "
            "AND email IS NOT NULL AND email!='' "
            f"AND LOWER(email) NOT IN ({_SUPPRESSED}) "
            f"AND LOWER(email) NOT IN ({_ALREADY_EMAILED}) "
            "ORDER BY priority ASC LIMIT ?", (limit,)).fetchall()


def email_in_use(email, exclude_lead_id=None):
    """True if another lead row already holds this email (enrichment dedup)."""
    e = (email or "").lower()
    with closing(_conn()) as c:
        if exclude_lead_id is not None:
            return c.execute("SELECT 1 FROM leads WHERE email=? AND id!=?",
                             (e, exclude_lead_id)).fetchone() is not None
        return c.execute("SELECT 1 FROM leads WHERE email=?", (e,)).fetchone() is not None


def update_lead_context(lead_id, context):
    with closing(_conn()) as c:
        c.execute("UPDATE leads SET site_context=? WHERE id=?", (context or "", lead_id))
        c.commit()


def get_followup_leads(sender, prev_step, days_ago):
    """Leads who got `prev_step` from `sender` >= days_ago days back, no reply,
    no `prev_step+1` yet, still active (status='contacted'), not suppressed."""
    with closing(_conn()) as c:
        return c.execute(
            "SELECT DISTINCT l.* FROM leads l "
            "JOIN emails_sent e ON e.lead_id=l.id AND e.sender=? AND e.step=? "
            "WHERE e.replied=0 AND date(e.sent_at) <= date('now','localtime',?) "
            "AND l.status='contacted' AND l.assigned_sender=? "
            f"AND LOWER(l.email) NOT IN ({_SUPPRESSED}) "
            "AND NOT EXISTS (SELECT 1 FROM emails_sent e2 "
            "WHERE e2.lead_id=l.id AND e2.step=?)",
            (sender, prev_step, f"-{days_ago} days", sender, prev_step + 1)).fetchall()
# NOTE: SQLite date('now') is UTC; _now() stores local time. All "today"/relative
# comparisons below use the 'localtime' modifier so both sides agree on the day.


def get_lead_by_email(email):
    with closing(_conn()) as c:
        return c.execute("SELECT * FROM leads WHERE email=? LIMIT 1",
                         ((email or "").lower(),)).fetchone()


def get_last_subject(lead_id):
    with closing(_conn()) as c:
        row = c.execute("SELECT subject FROM emails_sent WHERE lead_id=? "
                        "ORDER BY id DESC LIMIT 1", (lead_id,)).fetchone()
        return row["subject"] if row else ""


# --- Logging sends / replies / bookings -----------------------------------

def log_email_sent(lead_id, sender, step, subject, body):
    with closing(_conn()) as c:
        c.execute("INSERT INTO emails_sent(lead_id,sender,step,subject,body,sent_at,replied)"
                  " VALUES(?,?,?,?,?,?,0)", (lead_id, sender, step, subject, body, _now()))
        c.commit()


def mark_email_replied(lead_id):
    with closing(_conn()) as c:
        c.execute("UPDATE emails_sent SET replied=1 WHERE lead_id=?", (lead_id,))
        c.commit()


def log_call_booked(lead_id):
    with closing(_conn()) as c:
        c.execute("INSERT INTO calls_booked(lead_id,booked_at) VALUES(?,?)", (lead_id, _now()))
        c.commit()


# --- Throttle / warmup counters -------------------------------------------

def get_daily_send_count(sender):
    with closing(_conn()) as c:
        return c.execute("SELECT COUNT(*) FROM emails_sent WHERE sender=? "
                         "AND date(sent_at)=date('now','localtime')", (sender,)).fetchone()[0]


def get_active_send_days(sender):
    """Distinct prior dates this sender has sent on (drives warmup ramp)."""
    with closing(_conn()) as c:
        return c.execute("SELECT COUNT(DISTINCT date(sent_at)) FROM emails_sent "
                         "WHERE sender=? AND date(sent_at) < date('now','localtime')", (sender,)).fetchone()[0]


# --- Suppression (CASL opt-outs, permanent, cross-account) -----------------

def add_suppression(email, reason, source=""):
    with closing(_conn()) as c:
        c.execute("INSERT OR IGNORE INTO suppression(email,reason,source,created_at)"
                  " VALUES(?,?,?,?)", ((email or "").lower(), reason, source, _now()))
        c.commit()


def is_suppressed(email):
    with closing(_conn()) as c:
        return c.execute("SELECT 1 FROM suppression WHERE email=?",
                         ((email or "").lower(),)).fetchone() is not None


# --- Reporting -------------------------------------------------------------

def get_stats():
    """Snapshot of the funnel for the CLI `stats` command."""
    with closing(_conn()) as c:
        g = lambda q: c.execute(q).fetchone()[0]
        return {
            "leads_total": g("SELECT COUNT(*) FROM leads"),
            "with_email": g("SELECT COUNT(*) FROM leads WHERE email IS NOT NULL AND email!=''"),
            "status_new": g("SELECT COUNT(*) FROM leads WHERE status='new'"),
            "status_contacted": g("SELECT COUNT(*) FROM leads WHERE status='contacted'"),
            "status_replied": g("SELECT COUNT(*) FROM leads WHERE status='replied'"),
            "status_booked": g("SELECT COUNT(*) FROM leads WHERE status='booked'"),
            "status_dead": g("SELECT COUNT(*) FROM leads WHERE status='dead'"),
            "emails_sent_total": g("SELECT COUNT(*) FROM emails_sent"),
            "sent_today_gmail": g("SELECT COUNT(*) FROM emails_sent WHERE sender='gmail' "
                                  "AND date(sent_at)=date('now','localtime')"),
            "sent_today_privatemail": g("SELECT COUNT(*) FROM emails_sent WHERE sender='privatemail' "
                                        "AND date(sent_at)=date('now','localtime')"),
            "calls_booked": g("SELECT COUNT(*) FROM calls_booked"),
            "suppressed": g("SELECT COUNT(*) FROM suppression"),
        }


# --- Maintenance -----------------------------------------------------------

def recycle_dead_leads():
    with closing(_conn()) as c:
        cur = c.execute(
            "UPDATE leads SET status='new', assigned_sender=NULL "
            "WHERE status='dead' AND has_website=0 AND date(created_at) < date('now','localtime','-60 days')")
        c.commit()
        print(f"[database] recycled {cur.rowcount} dead no-website leads")
        return cur.rowcount


if __name__ == "__main__":
    init_db()
    print("[database] tables ready at", config.DB_PATH)
