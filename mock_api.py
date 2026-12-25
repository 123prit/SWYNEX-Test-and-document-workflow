"""Local stand-ins for a CRM and a notification service (port 50001)."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

STORE = {"/crm": {}, "/notify": {}}   # keyed by event_id, so resends do not add copies
CALLS = {"/crm": 0, "/notify": 0}
FAULTS = {}   # test only: {path: {"times": n, "code": 503, "accept": false}}

class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path == "/_fault":
            fault = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            FAULTS[fault.pop("path")] = fault
            return self.reply(200, {"ok": True})
        if self.path not in STORE:
            return self.reply(404, {"error": "unknown endpoint"})
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CALLS[self.path] += 1
        fault = FAULTS.get(self.path)
        if fault and fault["times"] > 0:
            fault["times"] -= 1
            if fault.get("accept"):   # stored, but the reply reports failure
                STORE[self.path][body["event_id"]] = body
            return self.reply(fault["code"], {"error": "simulated"})
        STORE[self.path][body["event_id"]] = body
        print("MOCK", self.path, body["event_id"], flush=True)
        self.reply(200, {"received": body["event_id"]})

    def do_GET(self):
        if self.path == "/_calls":
            return self.reply(200, CALLS)
        if self.path not in STORE:
            return self.reply(404, {"error": "unknown endpoint"})
        self.reply(200, list(STORE[self.path].values()))

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 50001), Handler).serve_forever()
