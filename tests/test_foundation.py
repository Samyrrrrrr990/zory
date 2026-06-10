import sqlite3
import config


def test_temp_db_is_isolated_and_writable(temp_db, make_lead):
    """Writes land in the temp DB the fixture configured (proves the
    call-time config.DB_PATH refactor), not the real leads.db."""
    assert str(config.DB_PATH) == str(temp_db)          # fixture redirected us
    assert "Desktop/leadgen/leads.db" not in str(config.DB_PATH)
    lead_id = make_lead(email="iso@acme.test")
    with sqlite3.connect(str(temp_db)) as c:
        n = c.execute("SELECT COUNT(*) FROM leads WHERE id=?", (lead_id,)).fetchone()[0]
    assert n == 1
