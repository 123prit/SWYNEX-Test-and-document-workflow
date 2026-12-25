# Runbook: mock lead routing

## 1. What this is
A local webhook (port 5000) routes synthetic leads and delivers them to a mock CRM and mock
notification service (port 50001). It sends nothing to real people or systems.

## 2. Setup
Needs Python 3.8 or newer. No packages to install. Open two terminals in this folder.

- Terminal 1: `python mock_api.py`
- Terminal 2: `python server.py`
- Check: open http://127.0.0.1:5000/ in a browser.

Use a third terminal for the commands below. In Windows PowerShell type `curl.exe` instead of `curl`.
If `python` is not found, try `python3` or `py`.

## 3. Daily operation
Send a lead:

    curl -X POST --data-binary "@samples/normal.json" http://127.0.0.1:5000/webhook/lead

Check for failed events (an empty list means none):

    curl http://127.0.0.1:5000/deadletter

See what the mocks received:

    curl http://127.0.0.1:5000/records

## 4. Response codes
| Code | Meaning | Action |
|---|---|---|
| 200 | Handled | None |
| 400 | Empty or unreadable JSON | Fix the request and resend |
| 409 | Repeat, conflict or dead-letter event | Read `reason`. See 5.3 and 5.4 |
| 422 | Invalid field | Correct the field and resend |
| 502 | Delivery failed, event is in dead letter | See 5.1 |

## 5. Incidents

### 5.1 Delivery failed (502)
1. Check terminal 2 for the target (`/crm` or `/notify`) and the error.
2. If the mock service is stopped, restart it: `python mock_api.py`.
3. If it was a 4xx error, a resend will not help. Find the cause first.
4. List failed events: `curl http://127.0.0.1:5000/deadletter`
5. Requeue each one: `curl -X POST http://127.0.0.1:5000/requeue/EVENT-9103`
6. Confirm the response is 200 and the event is gone from the list.

Practice drill: stop terminal 1 with Ctrl+C, send `samples/outage.json`, then follow the steps above.

### 5.2 Webhook not responding
1. Restart it: `python server.py`. Stored events and dead letters are kept.
2. Resend any request that got no response. A finished event returns 409 and is not sent again.
   An interrupted event resumes with its remaining tries.

### 5.3 Duplicate (409 "Duplicate event_id")
The event was already delivered. No action.

### 5.4 Conflict (409 "same event_id, different data")
Do not requeue. Compare with the original, then fix the sender. A real change needs a new `event_id`.

### 5.5 Port already in use
Close the older copy of the program. On macOS, AirPlay Receiver may use port 5000: turn it off.

## 6. Restart and reset
Stop with Ctrl+C. `state.db` remembers events. To reset a practice run, stop both programs, delete
`state.db`, and start again. Never delete it to get past a duplicate warning in live use, because
events could be sent twice.

The mock services keep records in memory, so restarting `mock_api.py` empties them. The webhook
still treats those events as delivered.

## 7. Escalation (practice roles)
Ask your mentor if an event fails again after one requeue, a conflict cannot be explained, or
`state.db` is damaged. Record the event ID, time, response and terminal output.
