# Swynex Task 04: Test and document workflow

Built on Task 03. Synthetic data, local mocks only.

## Run the tests
Python 3.8 or newer, standard library only. Ports 5000 and 50001 must be free
(stop any running copy first). It deletes `state.db`.

    python run_tests.py

## Original to output
`practice-data.csv` / `mock-input.json` (same 24 records) > webhook > checks and routing >
mock CRM and notification > `routed-output.csv`. See `workflow-map.png`.

## Files
| File | Purpose |
|---|---|
| RUNBOOK.md, RUNBOOK.pdf | Main deliverable |
| validation-template.csv | T01 to T13: expected, observed, evidence |
| test-summary.txt, run-log.txt | Evidence |
| regression-* | Task 03 tests G01 to G18, rerun |
| run_tests.py, regression.py | Test code |
| samples/ | Labeled synthetic requests used by the runbook |

## Changes from Task 03
The workflow code is unchanged. Added the runbook, recovery tests and sample requests.

## Assumptions
`attempt` is the lead's attempt number (3 escalates), separate from the 3 delivery tries.
Escalation contacts in the runbook are practice roles.

## Limitations
No authentication, alerts or concurrency. Dead letters must be checked by hand. Mock records are
lost on restart. Tests cover the listed cases only and do not measure load. Port 5000 and the
runbook's curl commands may behave differently between operating systems.
