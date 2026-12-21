"""The strategist panel regroups every ``stagnation_after`` attempts without progress."""
import tempfile
import unittest

from shared import settings
from modes.tight import strategies


class StagnationReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.attempt = 0

    def fail(self, n, reward=0.0):
        for _ in range(n):
            self.attempt += 1
            strategies.record_reward(self.out, f"ST{self.attempt}", self.attempt, reward)

    def review(self):
        """What a completed REFRAME round records."""
        strategies._update(self.out, lambda st: (
            st.setdefault("runs", []).append(dict(mode="REFRAME", attempt=self.attempt + 1, new=3)),
            st.update(last_reframe_at=len(st.get("progress", [])))))

    def due(self, cap=0):
        return strategies.reframe_due(self.out, 3, cap)

    def test_regroups_after_every_three_failed_attempts(self):
        due_at = []
        for _ in range(12):
            self.fail(1)
            if self.due():
                due_at.append(self.attempt)
                self.review()
        self.assertEqual(due_at, [3, 6, 9, 12])

    def test_progress_postpones_the_review(self):
        self.fail(2)
        self.fail(1, reward=0.4)
        self.assertFalse(self.due())
        self.fail(2)
        self.assertFalse(self.due())
        self.fail(1)
        self.assertTrue(self.due())

    def test_cap_still_limits_reviews_when_set(self):
        self.fail(3)
        self.review()
        self.fail(3)
        self.assertFalse(self.due(cap=1))
        self.assertTrue(self.due(cap=2))

    def test_default_has_no_cap(self):
        self.assertEqual(settings.strategist({})["max_reframes"], 0)

    def test_window_zero_turns_reviews_off(self):
        self.fail(9)
        self.assertFalse(strategies.reframe_due(self.out, 0, 0))


if __name__ == "__main__":
    unittest.main()
