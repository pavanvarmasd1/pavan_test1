# Design Specification: Course Waitlist

## Scope and service boundary

One `CourseOffering` object owns the enrolled set, the waitlist and the capacity for a single
offering. In scope: `enroll`, `drop`, FIFO promotion. Out of scope: catalog, multiple
offerings/terms, payments, identity, UI, persistence.

## Data model (in-memory)

| Field | Type | Meaning |
|---|---|---|
| `capacity` | int >= 0 | max enrolled learners |
| `prerequisites` | frozenset[str] | course ids a learner must have completed |
| `_completed` | dict[learner -> set[course]] | stub transcript, set via `set_completed` |
| `_enrolled` | set[str] | seated learners |
| `_waitlist` | list[str] | learners in join order (index 0 = front) |

## API

`enroll(learner_id) -> Result`, `drop(learner_id) -> Result`. `Result` has `status`
(enum), `message`, and `promoted` (learner seated by a drop, else `None`). Invalid input and
repeats return a status rather than raising, so callers get a clear result and state is never
touched. Statuses: `ENROLLED`, `WAITLISTED`, `ALREADY_ENROLLED`, `ALREADY_WAITLISTED`,
`INELIGIBLE`, `DROPPED`, `LEFT_WAITLIST`, `NOT_REGISTERED`, `INVALID`. Constructor arguments
that are invalid raise `ValueError` (programmer error, not a request).

## Invariants

1. `len(enrolled) <= capacity`
2. A learner is never both enrolled and waitlisted; the waitlist has no duplicates.
3. Waitlist order is join order; only a drop of that learner removes them (or promotion).
4. Anyone enrolled or promoted satisfied the prerequisites at that moment.
5. A free seat is never given to a new arrival while anyone is waiting (no queue-jumping).

## Assumptions (prerequisite and waitlist policy)

- **Prerequisite rule:** eligible iff the learner has completed **all** listed prerequisites.
  No prerequisites means everyone is eligible. A learner with no transcript record is ineligible
  when prerequisites exist.
- **At join:** an ineligible learner is rejected (`INELIGIBLE`), never waitlisted, whether or
  not the course is full.
- **At promotion (ineligible waiter at the front):** eligibility is re-checked. An ineligible
  waiter is **skipped but keeps their position**. The earliest *eligible* waiter is promoted.
  The skipped learner is reconsidered, ahead of later joiners, at the next free seat. This
  applies uniformly for every drop. If no waiter is eligible the seat stays open.
- A waitlisted learner who calls `drop` leaves the waitlist (`LEFT_WAITLIST`); no seat is freed.
- A learner who drops and re-enrolls joins the back of the queue.

## Concurrency

Single process: one `threading.Lock` per offering guards every read and write of the state,
so each operation (including drop + promotion) is atomic. Read views return copies. Chosen over
finer-grained locking because the critical sections are tiny and correctness is the priority.
For a persistent store, replace the lock with a DB transaction locking the offering row, and
enforce uniqueness of (offering, learner) with a constraint.

## Tradeoffs

- Status results instead of exceptions: simpler for callers/API mapping, at the cost of
  needing to check `status`.
- Skip-and-retain over skip-and-remove: fair to the learner (they may regain eligibility) but
  allows an ineligible learner to hold queue position; documented as a follow-up risk.
- No policy engine: prerequisite rule is a fixed subset check, per scope.
