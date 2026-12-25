"""Routing rules carried over from Task 01."""
OWNERS = {"Enterprise": "Swynex Senior Account Executive",
          "Mid-market": "Swynex Mid-Market Sales Team",
          "Small business": "Swynex SMB Team"}
REVIEW = "Swynex Human Review Queue"

def route(event):
    """Return (state, owner, reason)."""
    r = {k: "" if v is None else str(v).strip() for k, v in event.items()}
    bad = [f for f in ("event_id", "lead_id") if not r.get(f)]
    if r.get("segment") not in OWNERS: bad.append("segment")
    if r.get("status") not in ("open", "pending", "closed"): bad.append("status")
    if r.get("attempt") not in ("1", "2", "3"): bad.append("attempt")
    if bad:
        return "QUARANTINE", REVIEW, "Missing/invalid: " + " ".join(bad)
    if r["status"] == "closed":
        return "CLOSED", "No owner (archive)", "status=closed"
    if r["attempt"] == "3":
        return "ESCALATED", "Swynex Sales Manager", "attempt limit reached"
    state = "ASSIGNED" if r["status"] == "open" else "RETRY"
    return state, OWNERS[r["segment"]], "status=" + r["status"]
