"""Webhook receiver: POST http://127.0.0.1:5000/webhook/lead"""
import json, time, urllib.request, urllib.error
from http.client import HTTPException
from pathlib import Path
from http.server import HTTPServer
from mock_api import Handler as Base
from rules import route, REVIEW
import store

MOCK = "http://127.0.0.1:50001"
TARGETS = {"ASSIGNED": ["/crm"], "RETRY": ["/crm"], "ESCALATED": ["/crm", "/notify"], "CLOSED": []}
FIELDS = ["event_id", "lead_id", "segment", "status", "attempt"]
MAX_TRIES = 3       # per event and target, until a person requeues it
BASE_DELAY = 0.5    # seconds: wait 0.5 after try 1, 1.0 after try 2

def send(path, body):
    req = urllib.request.Request(MOCK + path, json.dumps(body).encode(),
        {"Content-Type": "application/json", "Idempotency-Key": body["event_id"]})
    urllib.request.urlopen(req, timeout=3).close()

def send_with_retries(db, eid, path, body):
    """Return (ok, tries used)."""
    tries, done = store.delivery(db, eid, path)
    if done:
        return True, tries
    while tries < MAX_TRIES:
        tries += 1
        store.save(db, eid, path, tries, 0)     # saved BEFORE sending: a crash cannot reset it
        try:
            send(path, body)
        except (OSError, HTTPException) as e:
            code = getattr(e, "code", None)
            print(f"{eid} {path} try {tries} failed: {code or e}", flush=True)
            if code and 400 <= code < 500 and code != 429:
                break                           # permanent: retrying cannot help
            if tries < MAX_TRIES:
                time.sleep(BASE_DELAY * 2 ** (tries - 1))
        else:
            store.save(db, eid, path, tries, 1)
            return True, tries
    return False, tries

def deliver(db, event):
    eid = str(event["event_id"]).strip()
    state, owner, reason = route(event)
    result = {"event_id": eid, "state": state, "owner": owner, "reason": reason}
    tries = {}
    for path in TARGETS[state]:
        ok, tries[path] = send_with_retries(db, eid, path, {**event, **result})
        if not ok:
            store.set_status(db, eid, "dead_letter")
            return 502, {**result, "tries": tries,
                         "reason": f"Delivery to {path} failed, moved to dead letter"}
    store.set_status(db, eid, "delivered")
    return 200, {**result, "tries": tries, "delivered_to": TARGETS[state]}

def quarantine(code, reason, eid=None):
    body = {"state": "QUARANTINE", "owner": REVIEW, "reason": reason}
    return code, ({"event_id": eid, **body} if eid else body)

def handle(raw, db):
    try:
        event = json.loads(raw)
        assert isinstance(event, dict) and event
    except Exception:
        return quarantine(400, "Empty or invalid JSON")
    clean = {k: "" if event.get(k) is None else str(event.get(k)).strip() for k in FIELDS}
    eid = clean["event_id"]
    old, status = store.get(db, eid)
    if old is not None:
        if any(str(old.get(k, "")).strip() != clean[k] for k in FIELDS):
            return quarantine(409, "Conflict: same event_id, different data", eid)
        if status == "delivered":
            return quarantine(409, "Duplicate event_id", eid)
        if status == "dead_letter":
            return quarantine(409, "Duplicate of a dead-letter event, requeue it", eid)
        return deliver(db, old)                 # interrupted earlier: finish it
    state, owner, reason = route(event)
    if state == "QUARANTINE":                   # not stored, so a corrected event is accepted
        return 422, {"event_id": eid, "state": state, "owner": owner, "reason": reason}
    store.add(db, eid, event)
    return deliver(db, event)

def requeue(eid, db):
    """Manual recovery: give a dead-letter event a fresh set of tries."""
    event, status = store.get(db, eid)
    if status != "dead_letter":
        return 404, {"error": "not in dead letter"}
    store.reset_unfinished(db, eid)
    store.set_status(db, eid, "pending")
    return deliver(db, event)

class Webhook(Base):
    def do_POST(self):
        db = store.connect()
        try:
            if self.path == "/webhook/lead":
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, body = handle(raw, db)
            elif self.path.startswith("/requeue/"):
                code, body = requeue(self.path[len("/requeue/"):], db)
            else:
                code, body = 404, {"error": "unknown endpoint"}
        finally:
            db.close()
        print(code, json.dumps(body), flush=True)
        self.reply(code, body)

    def do_GET(self):
        if self.path == "/":
            page = (Path(__file__).parent / "ui.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            return self.wfile.write(page)
        if self.path == "/deadletter":
            db = store.connect()
            ids = store.dead_letters(db)
            db.close()
            return self.reply(200, ids)
        if self.path == "/records":
            try:
                got = {k: json.load(urllib.request.urlopen(MOCK + "/" + k, timeout=3))
                       for k in ("crm", "notify")}
            except OSError:
                return self.reply(502, {"error": "Mock service is not running"})
            return self.reply(200, got)
        self.reply(404, {"error": "use POST"})

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 5000), Webhook).serve_forever()
