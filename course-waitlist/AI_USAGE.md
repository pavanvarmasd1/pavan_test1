## Verification

- `python3 -m unittest discover -v` → **Ran 20 tests, OK** (run in the AI session, Python 3.9.6).
- Tests map to the brief: available capacity, full capacity, duplicate enroll, FIFO promotion,
  prerequisite failure, invalid and repeated drops, skip-and-retain policy, no queue-jump,
  and two multi-threaded tests (parallel enroll with duplicates; parallel double drops).
- **Not verified:** that the tests fail when the logic is wrong (see row 8); concurrency tests
  are probabilistic under the GIL. The submitter should read `service.py` line by line and,
  ideally, hand-mutate a few conditions to confirm tests fail before submitting.
