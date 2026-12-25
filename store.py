"""Persistent memory for idempotency (key = event_id). Survives restarts."""
import json, os, sqlite3

def connect():
    db = sqlite3.connect(os.environ.get("SWYNEX_DB", "state.db"), isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY, "
               "payload TEXT, status TEXT)")          # pending / delivered / dead_letter
    db.execute("CREATE TABLE IF NOT EXISTS deliveries(event_id TEXT, target TEXT, "
               "tries INTEGER, done INTEGER, PRIMARY KEY(event_id, target))")
    return db

def get(db, eid):
    row = db.execute("SELECT payload, status FROM events WHERE event_id=?", (eid,)).fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)

def add(db, eid, payload):
    db.execute("INSERT INTO events VALUES(?,?,'pending')", (eid, json.dumps(payload)))

def set_status(db, eid, status):
    db.execute("UPDATE events SET status=? WHERE event_id=?", (status, eid))

def delivery(db, eid, target):
    """Return (tries used, done)."""
    db.execute("INSERT OR IGNORE INTO deliveries VALUES(?,?,0,0)", (eid, target))
    return db.execute("SELECT tries, done FROM deliveries WHERE event_id=? AND target=?",
                      (eid, target)).fetchone()

def save(db, eid, target, tries, done):
    db.execute("UPDATE deliveries SET tries=?, done=? WHERE event_id=? AND target=?",
               (tries, done, eid, target))

def reset_unfinished(db, eid):
    db.execute("UPDATE deliveries SET tries=0 WHERE event_id=? AND done=0", (eid,))

def dead_letters(db):
    return [r[0] for r in db.execute("SELECT event_id FROM events WHERE status='dead_letter'")]
