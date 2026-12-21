"""The attempt store owns the layout and a locked status record per run."""
import os
import tempfile
import threading
import unittest

from modes.tight import attempt_store as store


class AttemptStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name

    def test_layout(self):
        self.assertEqual(store.proof_dir(self.out, 2, 1, 3),
                         os.path.join(self.out, "decomposition", "attempt_2", "revision_1", "proof_3"))
        for a in (3, 1, 10):
            os.makedirs(store.attempt_dir(self.out, a))
        self.assertEqual(store.attempts(self.out), [1, 3, 10])

    def test_unset_fields_keep_their_value_and_markdown_is_rendered(self):
        store.set_status(self.out, state="PROVING", attempt=4, recent_activity="key step")
        store.set_status(self.out, state="VERIFYING")
        s = store.status(self.out)
        self.assertEqual((s["state"], s["attempt"], s["recent_activity"]), ("VERIFYING", 4, "key step"))
        with open(os.path.join(self.out, "decomposition", "STATUS.md"), encoding="utf-8") as f:
            self.assertIn("| Attempt | 4 |", f.read())

    def test_runs_from_before_the_record_read_their_markdown(self):
        os.makedirs(store.root(self.out))
        with open(os.path.join(store.root(self.out), "STATUS.md"), "w", encoding="utf-8") as f:
            f.write(store.render({"state": "COMPLETED", "attempt": 7, "recent_activity": "done"}))
        s = store.status(self.out)
        self.assertEqual((s["state"], s["attempt"], s["recent_activity"]), ("COMPLETED", 7, "done"))

    def test_parallel_branches_never_lose_the_record(self):
        def write(i):
            for n in range(15):
                store.set_status(self.out, state=f"B{i}", attempt=i * 100 + n)
        threads = [threading.Thread(target=write, args=(i,)) for i in range(1, 5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        s = store.status(self.out)
        self.assertIn(s["state"], {"B1", "B2", "B3", "B4"})
        self.assertEqual(s["attempt"] % 100, 14)


if __name__ == "__main__":
    unittest.main()
