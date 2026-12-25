"""Task 04 tests. Run: python run_tests.py  (local mocks only, no real outreach)"""
import csv, json, os, re, subprocess, sys, time, urllib.request, urllib.error
from pathlib import Path

os.chdir(Path(__file__).parent)
os.environ["SWYNEX_DB"] = "state.db"
APP, MOCK = "http://127.0.0.1:5000", "http://127.0.0.1:50001"
rows, procs = [], {}
log = open("run-log.txt", "w")

def start(name, script):
    procs[name] = subprocess.Popen([sys.executable, "-u", script], stdout=log, stderr=log)
    time.sleep(1)
    assert procs[name].poll() is None, script + " did not start (is the port in use?)"

def stop(name):
    procs[name].kill(); procs[name].wait()

def call(url, body=None):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, body), timeout=15) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)

def sample(name): return call(APP + "/webhook/lead", Path(f"samples/{name}.json").read_bytes())
def send(event): return call(APP + "/webhook/lead", json.dumps(event).encode())
def requeue(eid): return call(f"{APP}/requeue/{eid}", b"")
def dead(): return call(APP + "/deadletter")[1]
def calls(): return call(MOCK + "/_calls")[1]
def held(path): return len(call(MOCK + path)[1])

def check(tid, case, expected, observed, evidence):
    rows.append([tid, case, expected, observed, "PASS" if expected == observed else "FAIL", evidence])

def fresh():
    for n in list(procs): stop(n)
    Path("state.db").unlink(missing_ok=True)
    start("mock", "mock_api.py"); start("server", "server.py")

try:
    fresh()
    c, r = sample("normal")
    check("T01", "Normal input", "200 ASSIGNED, CRM holds 1", f"{c} {r['state']}, CRM holds {held('/crm')}", "samples/normal.json")
    c, r = sample("empty")
    check("T02", "Missing or empty input", "400, CRM calls 1", f"{c}, CRM calls {calls()['/crm']}", r["reason"])
    c, r = sample("invalid")
    check("T03", "Constraint violation", "422, CRM calls 1", f"{c}, CRM calls {calls()['/crm']}", r["reason"])
    c, r = sample("corrected")
    check("T04", "Corrected event after rejection", "200", str(c), "samples/corrected.json")
    before = calls()["/crm"]
    codes = [sample("normal")[0] for _ in range(10)]
    check("T05", "Same event repeated 10 times", "10 x 409, 0 new calls",
          f"{codes.count(409)} x 409, {calls()['/crm'] - before} new calls", "Duplicate event_id")

    fresh()
    events = json.load(open("mock-input.json"))
    passes = [[send(e) for e in events] for _ in range(3)]
    codes = [c for p in passes for c, _ in p]
    check("T06", "24 records sent 3 times", "24 x 200, 48 x 409, CRM 15, notify 5",
          f"{codes.count(200)} x 200, {codes.count(409)} x 409, CRM {calls()['/crm']}, notify {calls()['/notify']}",
          "routed-output.csv (first pass)")
    with open("routed-output.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([*events[0], "http_code", "routing_state", "owner", "delivered_to"])
        for e, (c, r) in zip(events, passes[0]):
            w.writerow([*e.values(), c, r["state"], r["owner"], " ".join(r.get("delivered_to", []))])

    # Runbook drill: notification/CRM service outage and recovery
    fresh(); stop("mock")
    ids = ["EVENT-9103", "EVENT-9201", "EVENT-9202"]
    codes = [sample("outage")[0]] + [send({"event_id": i, "lead_id": i.replace("EVENT", "LEAD"),
             "segment": "Enterprise", "status": "open", "attempt": 3})[0] for i in ids[1:]]
    check("T07", "Outage: 3 events sent while mock is down", "[502, 502, 502], 3 dead letters",
          f"{codes}, {len(dead())} dead letters", " ".join(dead()))
    c, _ = requeue(ids[0])
    check("T08", "Requeue while still down", "502, 3 dead letters", f"{c}, {len(dead())} dead letters", "nothing lost")
    stop("server"); start("server", "server.py")
    check("T09", "Dead letters survive server restart", "3", str(len(dead())), "state.db")
    start("mock", "mock_api.py")
    codes = [requeue(i)[0] for i in dead()]
    check("T10", "Recover: requeue all", "[200, 200, 200], 0 dead, CRM 3, notify 2",
          f"{codes}, {len(dead())} dead, CRM {held('/crm')}, notify {held('/notify')}", "mock /crm and /notify")
    c, _ = requeue(ids[0])
    check("T11", "Requeue an already delivered event", "404", str(c), "not in dead letter")

    stop("server")
    try:
        sample("normal"); got = "accepted"
    except urllib.error.URLError:
        got = "connection refused"
    start("server", "server.py")
    a, b = sample("normal")[0], sample("normal")[0]
    check("T12", "Webhook down, sender resends later", "connection refused, 200, 409", f"{got}, {a}, {b}", "one delivery")

    urls = {u for p in [*Path(".").glob("*.py"), Path("ui.html")]
            for u in re.findall(r"https?://([A-Za-z0-9.\-]+)", p.read_text(encoding="utf-8"))}
    check("T13", "No real outreach", "127.0.0.1 only", ", ".join(sorted(urls)) + " only", "scan of URLs in code")
finally:
    for n in list(procs): stop(n)
    Path("state.db").unlink(missing_ok=True)

with open("validation-template.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["test_id", "test_case", "expected", "observed", "pass_fail", "evidence"])
    w.writerows(rows)
lines = [f"{r[0]} {r[4]} | expected {r[2]} | observed {r[3]} | {r[1]}" for r in rows]
lines.append(f"Task 04: {sum(r[4] == 'PASS' for r in rows)}/{len(rows)} passed")
reg = subprocess.run([sys.executable, "regression.py"], capture_output=True, text=True)
lines.append("Task 03 regression: " + (reg.stdout.strip().splitlines() or [reg.stderr])[-1])
Path("test-summary.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(reg.returncode or any(r[4] == "FAIL" for r in rows))
