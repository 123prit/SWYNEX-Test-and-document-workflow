"""Starts both servers, runs the tests, sends the 24 records. Run by run_tests.py"""
import csv, json, os, subprocess, sys, threading, time, urllib.request, urllib.error
from pathlib import Path

os.chdir(Path(__file__).parent)
os.environ["SWYNEX_DB"] = "state.db"
log = open("regression-log.txt", "w")

def reset_db():
    Path("state.db").unlink(missing_ok=True)

def start(script):
    p = subprocess.Popen([sys.executable, "-u", script], stdout=log, stderr=log)
    time.sleep(1)
    assert p.poll() is None, script + " did not start (is the port in use?)"
    return p

def stop(p):
    p.kill(); p.wait()

def call(url, body=None):
    if body is not None and not isinstance(body, bytes):
        body = json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body), timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)

def post(body): return call("http://127.0.0.1:5000/webhook/lead", body)
def requeue(eid): return call("http://127.0.0.1:5000/requeue/" + eid, b"")
def mockget(path): return call("http://127.0.0.1:50001" + path)[1]
def fault(path, times, code=503, accept=False):
    call("http://127.0.0.1:50001/_fault", {"path": path, "times": times, "code": code, "accept": accept})
def calls(): return mockget("/_calls")

def ev(n, **kw):
    return {"event_id": f"EVENT-{n}", "lead_id": f"LEAD-{n}", "segment": "Enterprise",
            "status": "open", "attempt": 1, **kw}

rows = []
def check(tid, case, expected, observed, evidence):
    rows.append([tid, case, expected, observed, "PASS" if expected == observed else "FAIL", evidence])

def run(tid, case, expected, action):
    """expected/observed: 'HTTP-code crm-calls notify-calls'."""
    before = calls()
    code, r = action()
    after = calls()
    observed = f"{code} crm={after['/crm'] - before['/crm']} notify={after['/notify'] - before['/notify']}"
    check(tid, case, expected, observed, f"{r.get('reason')}; tries={r.get('tries', {})}")

procs = {}
try:
    reset_db()
    procs["mock"], procs["server"] = start("mock_api.py"), start("server.py")
    run("G01", "Normal input", "200 crm=1 notify=0", lambda: post(ev(9001)))
    run("G02", "Missing or empty input", "400 crm=0 notify=0", lambda: post(b""))
    run("G03", "Constraint violation (attempt 5)", "422 crm=0 notify=0", lambda: post(ev(9002, attempt=5)))
    run("G04", "Duplicate event", "409 crm=0 notify=0", lambda: post(ev(9001)))
    run("G05", "Same event_id, different data", "409 crm=0 notify=0", lambda: post(ev(9001, lead_id="LEAD-0000")))
    fault("/crm", 2)
    run("G06", "Fails twice, then succeeds", "200 crm=3 notify=0", lambda: post(ev(9006)))
    fault("/crm", 99)
    run("G07", "Retry limit reached", "502 crm=3 notify=0", lambda: post(ev(9007)))
    run("G08", "Resend of dead-letter event", "409 crm=0 notify=0", lambda: post(ev(9007)))
    fault("/crm", 0)
    run("G09", "Requeue after recovery", "200 crm=1 notify=0", lambda: requeue("EVENT-9007"))
    fault("/crm", 1, code=400)
    run("G10", "Permanent error is not retried", "502 crm=1 notify=0", lambda: post(ev(9010)))
    fault("/notify", 99)
    run("G11", "CRM succeeds, notification fails", "502 crm=1 notify=3", lambda: post(ev(9011, attempt=3)))
    fault("/notify", 0)
    run("G12", "Requeue sends only the missing part", "200 crm=0 notify=1", lambda: requeue("EVENT-9011"))
    fault("/crm", 1, accept=True)
    run("G13", "Delivered but reply lost", "200 crm=2 notify=0", lambda: post(ev(9013)))
    copies = sum(x["event_id"] == "EVENT-9013" for x in mockget("/crm"))
    check("G14", "Receiver keeps one copy after resend", "1", str(copies), "records for EVENT-9013 in mock /crm")

    stop(procs["server"]); procs["server"] = start("server.py")
    run("G15", "Duplicate after server restart", "409 crm=0 notify=0", lambda: post(ev(9001)))

    fault("/crm", 99)
    first = calls()["/crm"]
    def doomed():
        try: post(ev(9016))
        except Exception: pass     # the server is killed during this request
    t = threading.Thread(target=doomed); t.start()
    while calls()["/crm"] == first:
        time.sleep(0.02)
    stop(procs["server"]); t.join()
    procs["server"] = start("server.py")
    run("G16", "Crash during retry keeps the limit", "502 crm=2 notify=0", lambda: post(ev(9016)))

    stop(procs["mock"])
    code, r = post(ev(9017))
    check("G17", "Mock service down", "502 tries=3", f"{code} tries={r['tries'].get('/crm')}", r["reason"])

    # clean state for the 24 practice records, then replay them
    stop(procs["server"]); reset_db()
    procs["mock"], procs["server"] = start("mock_api.py"), start("server.py")
    events = json.load(open("mock-input.json"))
    out = []
    for e in events:
        c, r = post(e)
        out.append([*e.values(), c, r["state"], r["owner"], " ".join(r.get("delivered_to", [])),
                    sum(r.get("tries", {}).values())])
    before = calls()
    replay = [post(e)[0] for e in events]
    check("G18", "Replay all 24 records", "24 x 409, 0 new calls",
          f"{replay.count(409)} x 409, {sum(calls().values()) - sum(before.values())} new calls",
          "replay of mock-input.json")
    crm, notes = mockget("/crm"), mockget("/notify")
finally:
    for p in procs.values():
        stop(p)
    reset_db()

def save(name, header, data):
    with open(name, "w", newline="") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(data)

save("regression-results.csv", ["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"], rows)
save("regression-routed-output.csv", [*events[0], "http_code", "routing_state", "owner", "delivered_to", "delivery_calls"], out)
json.dump(crm, open("mock-crm-records.json", "w"), indent=1)
json.dump(notes, open("mock-notifications.json", "w"), indent=1)
states = [o[6] for o in out]
summary = [f"{r[0]} {r[4]} | expected {r[2]} | observed {r[3]} | {r[1]}" for r in rows]
summary.append(f"{sum(r[4] == 'PASS' for r in rows)}/{len(rows)} passed. 24 records: "
               f"{ {s: states.count(s) for s in sorted(set(states))} } CRM: {len(crm)} notifications: {len(notes)}")
Path("regression-summary.txt").write_text("\n".join(summary) + "\n")
print("\n".join(summary))
sys.exit(any(r[4] == "FAIL" for r in rows))
