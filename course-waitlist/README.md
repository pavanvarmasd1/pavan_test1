# Course Waitlist

Enrollment, drop and FIFO waitlist promotion for **one course offering**. No starter project
was supplied, so this uses the assessment's fallback: a small in-memory Python service.

- Design: [DESIGN.md](DESIGN.md)
- AI prompt and use record: [AI_USAGE.md](AI_USAGE.md)

## Setup and run

Requires Python 3.9+ and nothing else (standard library only).

```bash
python3 -m unittest discover -v
```

Usage:

```python
from waitlist import CourseOffering

course = CourseOffering("ADV101", capacity=2, prerequisites=["INTRO"])
course.set_completed("alice", ["INTRO"])
print(course.enroll("alice"))   # Result(status=Status.ENROLLED, ...)
print(course.drop("alice"))     # Result(status=Status.DROPPED, ..., promoted=<next eligible waiter or None>)
```

## Limitations and follow-up risks

- **In-memory only.** State is lost on restart; thread-safe within one process, not across
  processes. A real store needs a transaction (or `SELECT ... FOR UPDATE` on the offering row)
  in place of the lock.
- **Eligibility is a stub.** "Completed courses" is a dict set via `set_completed`; a real
  integration would read the registrar's transcript.
- **Eligibility is re-checked only at join and at promotion.** An enrolled learner whose record
  later changes is not removed.
- **Ineligible waiters can block a seat indefinitely.** If every waiter is ineligible, the seat
  stays open and new arrivals queue behind them (by design, see DESIGN.md); needs a waitlist
  expiry/cleanup policy in production.
- **No notification** is sent on promotion; the caller reads `Result.promoted`.
- `list.remove`/`in` on the waitlist are O(n); fine at course scale, not for huge queues.
- Concurrency tests are probabilistic under the GIL; they catch gross races but are not a proof.
