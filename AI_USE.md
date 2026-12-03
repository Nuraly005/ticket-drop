# AI Use Statement

## Tools used
- Claude (scaffolding, drafting, docs polish)

## What AI was used for
- Drafting the initial structure of `worker.py`, `admin_api.py`,
  `test_worker.py`, `test_admin_api.py`, `fault_injection.sh`, `hold.js`.
- Documentation polish for this file and presentation text.

## What was NOT AI-generated (reviewed, adapted, executed by the author)
- The worker's `SKIP LOCKED` claim query was chosen after reading the
  PostgreSQL docs and the existing `release_hold` contract.
- Every test was executed locally against a real PostgreSQL test database;
  coverage was measured with `pytest-cov` and the HTML report is committed.
- Fault-injection and k6 scripts were run on a live stack; logs and raw
  k6 output are committed in `reports/`.
- All AI-suggested code was reviewed, adapted to this project's schema, and
  executed before merging.
