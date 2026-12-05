import threading
import unittest

from waitlist import CourseOffering, Status


def make(capacity=2, prereqs=("INTRO",), learners=("a", "b", "c", "d", "e")):
    course = CourseOffering("ADV101", capacity, prereqs)
    for learner in learners:
        course.set_completed(learner, prereqs)
    return course


class EnrollmentTests(unittest.TestCase):
    def test_enroll_when_capacity_available(self):
        c = make()
        r = c.enroll("a")
        self.assertEqual(r.status, Status.ENROLLED)
        self.assertEqual(c.enrolled(), {"a"})
        self.assertEqual(c.waitlist(), [])

    def test_waitlisted_when_full(self):
        c = make(capacity=1)
        c.enroll("a")
        r = c.enroll("b")
        self.assertEqual(r.status, Status.WAITLISTED)
        self.assertEqual(c.enrolled(), {"a"})
        self.assertEqual(c.waitlist(), ["b"])

    def test_zero_capacity_goes_straight_to_waitlist(self):
        c = make(capacity=0)
        self.assertEqual(c.enroll("a").status, Status.WAITLISTED)

    def test_duplicate_enroll_does_not_duplicate(self):
        c = make(capacity=1)
        c.enroll("a")
        self.assertEqual(c.enroll("a").status, Status.ALREADY_ENROLLED)
        c.enroll("b")
        self.assertEqual(c.enroll("b").status, Status.ALREADY_WAITLISTED)
        self.assertEqual(c.enrolled(), {"a"})
        self.assertEqual(c.waitlist(), ["b"])

    def test_prerequisite_failure_not_enrolled_or_waitlisted(self):
        c = make(capacity=1)
        c.set_completed("x", [])
        r = c.enroll("x")
        self.assertEqual(r.status, Status.INELIGIBLE)
        self.assertIn("INTRO", r.message)
        c.enroll("a")
        self.assertEqual(c.enroll("x").status, Status.INELIGIBLE)  # also when full
        self.assertEqual(c.waitlist(), [])
        self.assertNotIn("x", c.enrolled())

    def test_unknown_learner_is_ineligible_when_prereqs_required(self):
        self.assertEqual(make().enroll("ghost").status, Status.INELIGIBLE)

    def test_no_prerequisites_means_everyone_eligible(self):
        c = CourseOffering("OPEN101", 1)
        self.assertEqual(c.enroll("anyone").status, Status.ENROLLED)

    def test_invalid_requests(self):
        c = make()
        for bad in ("", "   ", None, 7):
            self.assertEqual(c.enroll(bad).status, Status.INVALID)
            self.assertEqual(c.drop(bad).status, Status.INVALID)
        self.assertEqual(c.enrolled(), frozenset())
        self.assertEqual(c.waitlist(), [])

    def test_invalid_construction(self):
        for cap in (-1, "3", None, True):
            with self.assertRaises(ValueError):
                CourseOffering("X", cap)
        with self.assertRaises(ValueError):
            CourseOffering("", 1)


class DropAndPromotionTests(unittest.TestCase):
    def test_drop_promotes_fifo(self):
        c = make(capacity=1)
        for who in ("a", "b", "c", "d"):
            c.enroll(who)
        r = c.drop("a")
        self.assertEqual(r.status, Status.DROPPED)
        self.assertEqual(r.promoted, "b")
        self.assertEqual(c.enrolled(), {"b"})
        self.assertEqual(c.waitlist(), ["c", "d"])
        self.assertEqual(c.drop("b").promoted, "c")

    def test_drop_with_empty_waitlist_just_frees_seat(self):
        c = make(capacity=1)
        c.enroll("a")
        r = c.drop("a")
        self.assertEqual(r.status, Status.DROPPED)
        self.assertIsNone(r.promoted)
        self.assertEqual(c.enroll("b").status, Status.ENROLLED)

    def test_repeated_drop_is_clear_and_harmless(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")
        c.drop("a")
        r = c.drop("a")
        self.assertEqual(r.status, Status.NOT_REGISTERED)
        self.assertEqual(c.enrolled(), {"b"})  # b not displaced, no extra promotion
        self.assertEqual(c.waitlist(), [])

    def test_drop_of_never_registered_learner(self):
        c = make()
        self.assertEqual(c.drop("zzz").status, Status.NOT_REGISTERED)

    def test_waitlisted_learner_can_leave_without_freeing_a_seat(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")
        c.enroll("c")
        r = c.drop("b")
        self.assertEqual(r.status, Status.LEFT_WAITLIST)
        self.assertEqual(c.enrolled(), {"a"})
        self.assertEqual(c.waitlist(), ["c"])

    def test_ineligible_front_waiter_is_skipped_but_keeps_position(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")  # front
        c.enroll("c")
        c.set_completed("b", [])  # b loses eligibility while waiting
        r = c.drop("a")
        self.assertEqual(r.promoted, "c")
        self.assertEqual(c.enrolled(), {"c"})
        self.assertEqual(c.waitlist(), ["b"])  # retained
        # b regains eligibility; next free seat goes to b ahead of new joiners
        c.set_completed("b", ["INTRO"])
        c.enroll("d")
        self.assertEqual(c.waitlist(), ["b", "d"])
        self.assertEqual(c.drop("c").promoted, "b")

    def test_all_waiters_ineligible_leaves_seat_open_and_queue_intact(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")
        c.set_completed("b", [])
        r = c.drop("a")
        self.assertIsNone(r.promoted)
        self.assertEqual(c.enrolled(), frozenset())
        self.assertEqual(c.waitlist(), ["b"])

    def test_new_arrival_cannot_jump_queue_into_open_seat(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")
        c.set_completed("b", [])
        c.drop("a")  # seat open, b skipped
        r = c.enroll("c")
        self.assertEqual(r.status, Status.WAITLISTED)
        self.assertEqual(c.waitlist(), ["b", "c"])

    def test_readded_after_drop_goes_to_back(self):
        c = make(capacity=1)
        c.enroll("a")
        c.enroll("b")
        c.enroll("c")
        c.drop("b")
        c.enroll("b")
        self.assertEqual(c.waitlist(), ["c", "b"])


class ConcurrencyTests(unittest.TestCase):
    def test_parallel_enrollment_never_exceeds_capacity(self):
        learners = [f"l{i}" for i in range(200)]
        c = make(capacity=10, learners=learners)
        barrier = threading.Barrier(len(learners))

        def go(who):
            barrier.wait()
            c.enroll(who)
            c.enroll(who)  # duplicate

        threads = [threading.Thread(target=go, args=(w,)) for w in learners]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(c.enrolled()), 10)
        wl = c.waitlist()
        self.assertEqual(len(wl), 190)
        self.assertEqual(len(set(wl)), 190)
        self.assertFalse(c.enrolled() & set(wl))

    def test_parallel_drops_promote_each_waiter_once(self):
        learners = [f"l{i}" for i in range(40)]
        c = make(capacity=10, learners=learners)
        for w in learners:
            c.enroll(w)
        seated = sorted(c.enrolled())
        barrier = threading.Barrier(len(seated) * 2)

        def go(who):
            barrier.wait()
            c.drop(who)

        threads = [threading.Thread(target=go, args=(w,)) for w in seated for _ in (0, 1)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(c.enrolled()), 10)  # exactly 10 promoted, no over-promotion
        self.assertEqual(len(c.waitlist()), 20)
        self.assertFalse(c.enrolled() & set(c.waitlist()))


if __name__ == "__main__":
    unittest.main()
