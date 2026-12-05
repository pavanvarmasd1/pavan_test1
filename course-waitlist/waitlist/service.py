"""Enrollment, drop and FIFO waitlist promotion for a single course offering."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import Enum
from typing import Dict, FrozenSet, Iterable, List, Optional, Set


class Status(Enum):
    ENROLLED = "ENROLLED"
    WAITLISTED = "WAITLISTED"
    ALREADY_ENROLLED = "ALREADY_ENROLLED"
    ALREADY_WAITLISTED = "ALREADY_WAITLISTED"
    INELIGIBLE = "INELIGIBLE"
    DROPPED = "DROPPED"
    LEFT_WAITLIST = "LEFT_WAITLIST"
    NOT_REGISTERED = "NOT_REGISTERED"
    INVALID = "INVALID"


@dataclass(frozen=True)
class Result:
    status: Status
    message: str
    # Learner promoted from the waitlist as a side effect of a drop, if any.
    promoted: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.status in (
            Status.ENROLLED,
            Status.WAITLISTED,
            Status.DROPPED,
            Status.LEFT_WAITLIST,
        )


class CourseOffering:
    """One offering with a fixed capacity, a prerequisite rule and a FIFO waitlist.

    Invariants (hold whenever the internal lock is not held):
      * len(enrolled) <= capacity
      * no learner is in both `enrolled` and `waitlist`
      * `waitlist` has no duplicates and is ordered by join time
      * every enrolled learner satisfied the prerequisites when enrolled/promoted
    """

    def __init__(self, course_id: str, capacity: int,
                 prerequisites: Iterable[str] = ()) -> None:
        if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 0:
            raise ValueError("capacity must be a non-negative integer")
        if not course_id or not isinstance(course_id, str):
            raise ValueError("course_id must be a non-empty string")
        self.course_id = course_id
        self.capacity = capacity
        self.prerequisites: FrozenSet[str] = frozenset(prerequisites)
        self._completed: Dict[str, Set[str]] = {}
        self._enrolled: Set[str] = set()
        self._waitlist: List[str] = []
        self._lock = threading.Lock()

    # ---- learner records (stand-in for the registrar's transcript) ----

    def set_completed(self, learner_id: str, courses: Iterable[str]) -> None:
        """Replace a learner's completed-course record."""
        with self._lock:
            self._completed[learner_id] = set(courses)

    # ---- read-only views (return copies) ----

    def enrolled(self) -> FrozenSet[str]:
        with self._lock:
            return frozenset(self._enrolled)

    def waitlist(self) -> List[str]:
        with self._lock:
            return list(self._waitlist)

    # ---- operations ----

    def enroll(self, learner_id: str) -> Result:
        if not _valid_id(learner_id):
            return Result(Status.INVALID, "learner_id must be a non-empty string")
        with self._lock:
            if learner_id in self._enrolled:
                return Result(Status.ALREADY_ENROLLED, f"{learner_id} is already enrolled")
            if learner_id in self._waitlist:
                return Result(Status.ALREADY_WAITLISTED,
                              f"{learner_id} is already on the waitlist "
                              f"(position {self._waitlist.index(learner_id) + 1})")
            if not self._eligible(learner_id):
                missing = sorted(self.prerequisites - self._completed.get(learner_id, set()))
                return Result(Status.INELIGIBLE,
                              f"{learner_id} is missing prerequisites: {', '.join(missing)}")
            # Waitlist must be empty for a direct seat: a free seat with a non-empty
            # waitlist can only exist if every waiter is currently ineligible, and
            # those waiters keep their place ahead of new arrivals.
            if len(self._enrolled) < self.capacity and not self._waitlist:
                self._enrolled.add(learner_id)
                return Result(Status.ENROLLED, f"{learner_id} enrolled")
            self._waitlist.append(learner_id)
            return Result(Status.WAITLISTED,
                          f"{learner_id} waitlisted at position {len(self._waitlist)}")

    def drop(self, learner_id: str) -> Result:
        if not _valid_id(learner_id):
            return Result(Status.INVALID, "learner_id must be a non-empty string")
        with self._lock:
            if learner_id in self._waitlist:
                self._waitlist.remove(learner_id)
                return Result(Status.LEFT_WAITLIST, f"{learner_id} removed from waitlist")
            if learner_id not in self._enrolled:
                return Result(Status.NOT_REGISTERED,
                              f"{learner_id} is neither enrolled nor waitlisted")
            self._enrolled.remove(learner_id)
            promoted = self._promote_locked()
            msg = f"{learner_id} dropped"
            if promoted:
                msg += f"; {promoted} promoted from waitlist"
            return Result(Status.DROPPED, msg, promoted=promoted)

    # ---- internals ----

    def _eligible(self, learner_id: str) -> bool:
        return self.prerequisites <= self._completed.get(learner_id, set())

    def _promote_locked(self) -> Optional[str]:
        """Promote the earliest *eligible* waiter into the free seat, if any.

        Policy: an ineligible waiter is SKIPPED but RETAINS their queue position,
        so they are reconsidered ahead of later joiners on the next free seat.
        """
        if len(self._enrolled) >= self.capacity:
            return None
        for learner_id in self._waitlist:
            if self._eligible(learner_id):
                self._waitlist.remove(learner_id)
                self._enrolled.add(learner_id)
                return learner_id
        return None


def _valid_id(learner_id: object) -> bool:
    return isinstance(learner_id, str) and bool(learner_id.strip())
