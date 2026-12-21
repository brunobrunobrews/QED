"""The run-folder file lock: exclusion, stale recovery, and waiting without blocking the event loop."""
import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from shared import locks
from modes.tight import strategies


class FileLockTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, ".lock")

    def test_second_holder_times_out_and_release_frees_it(self):
        with locks.FileLock(self.path):
            with self.assertRaises(TimeoutError):
                with locks.FileLock(self.path, timeout=0.2):
                    pass
        with locks.FileLock(self.path, timeout=0.2):
            self.assertTrue(os.path.exists(self.path))
        self.assertFalse(os.path.exists(self.path))

    def test_stale_lock_from_crashed_writer_is_taken_over(self):
        with open(self.path, "w") as f:
            f.write("999999:0")
        old = time.time() - locks.STALE_AFTER - 5
        os.utime(self.path, (old, old))
        with locks.FileLock(self.path, timeout=1):
            pass

    def test_lock_being_deleted_is_busy_not_an_error(self):
        # Windows refuses to create a file another holder is still deleting
        # ("access denied"); a waiter must retry, as for an existing lock.
        real = os.open
        calls = []

        def deleting_then_free(*args):
            calls.append(args)
            if len(calls) == 1:
                raise PermissionError(13, "Permission denied", self.path)
            return real(*args)

        with patch.object(locks.os, "name", "nt"), patch.object(locks.os, "open", deleting_then_free):
            with locks.FileLock(self.path, timeout=1):
                pass
        self.assertEqual(len(calls), 2)

    def test_lasting_denial_reports_the_permission_error(self):
        denied = PermissionError(13, "Permission denied", self.path)
        with patch.object(locks.os, "name", "nt"), patch.object(locks.os, "open", side_effect=denied):
            with self.assertRaises(PermissionError):
                with locks.FileLock(self.path, timeout=0.2):
                    pass

    async def test_async_waiter_lets_other_tasks_run(self):
        ticks = []

        async def ticker():
            for _ in range(5):
                ticks.append(time.time())
                await asyncio.sleep(0.02)

        holder = locks.FileLock(self.path)
        holder.__enter__()
        loop = asyncio.get_running_loop()
        loop.call_later(0.15, holder.__exit__, None, None, None)
        tick = asyncio.create_task(ticker())
        async with locks.FileLock(self.path, timeout=2):
            pass
        await tick
        self.assertEqual(len(ticks), 5)


class CheckpointTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = folder.name
        self.path = Path(strategies.status_file(self.out))
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}, {id: ST6}]")
        strategies.assign(self.out, 9, "ST1")

    @unittest.skipUnless(os.name == "nt", "Windows open-file rename semantics")
    def test_live_reader_releases_status_during_assignment(self):
        with self.path.open("rb") as reader:
            with patch.object(locks.time, "sleep", side_effect=lambda _: reader.close()) as wait:
                strategies.assign(self.out, 10, "ST6")
                wait.assert_called_once()
        self.assertEqual(strategies.assigned(self.out, 9), "ST1")
        self.assertEqual(strategies.assigned(self.out, 10), "ST6")
        self.assertEqual(strategies.statuses(self.out)["ST6"]["attempts"], [10])
        self.assertFalse(self.path.with_suffix(".json.tmp").exists())

    @unittest.skipUnless(os.name == "nt", "Windows open-file rename semantics")
    def test_reader_outlives_retries_and_several_status_updates(self):
        ready = Path(str(self.path) + ".ready")
        before = self.path.read_bytes()
        with self.path.open("rb") as reader:
            with self.assertLogs("strategies", "WARNING"):
                strategies.assign(self.out, 10, "ST6")
            self.assertEqual(reader.read(), before)
            self.assertEqual(strategies.assigned(self.out, 10), "ST6")
            self.assertTrue(ready.is_file())
            strategies.mark(self.out, "ST6", "blocked", "checkpoint saved")
            self.assertEqual(strategies.statuses(self.out)["ST6"]["status"], "blocked")
        strategies.mark(self.out, "ST1", "exhausted")
        self.assertFalse(ready.exists())
        state = json.loads(self.path.read_text())
        self.assertEqual(state["assignments"], {"9": "ST1", "10": "ST6"})
        self.assertEqual(state["strategies"]["ST6"]["note"], "checkpoint saved")

    def test_restart_uses_ready_and_ignores_unfinished_tmp(self):
        ready = Path(str(self.path) + ".ready")
        state = strategies._load_status(self.out)
        state["assignments"]["10"] = "ST6"
        state["strategies"]["ST6"] = dict(status="active", attempts=[10])
        ready.write_text(json.dumps(state))
        Path(str(self.path) + ".tmp").write_text('{"assignments":')
        self.assertEqual(strategies.assign(self.out, 10, "ST1")["id"], "ST6")
        strategies.mark(self.out, "ST6", "blocked")
        self.assertFalse(ready.exists())
        self.assertEqual(strategies.statuses(self.out)["ST6"]["attempts"], [10])

    def test_bad_checkpoint_never_resets_assignments(self):
        before = self.path.read_bytes()
        Path(str(self.path) + ".ready").write_text("{")
        with self.assertRaises(json.JSONDecodeError):
            strategies.assign(self.out, 10, "ST6")
        strategies.promote_checkpoint(self.out)
        self.assertEqual(self.path.read_bytes(), before)

    def test_failed_promotion_leaves_newer_snapshot_readable(self):
        ready = Path(str(self.path) + ".ready")
        ready.write_bytes(self.path.read_bytes())
        rename = os.replace

        def interrupt(source, target):
            if Path(source) == ready:
                raise InterruptedError("process stopped after publishing")
            rename(source, target)

        with patch.object(os, "replace", side_effect=interrupt), self.assertRaises(InterruptedError):
            strategies.assign(self.out, 10, "ST6")
        self.assertEqual(strategies.assigned(self.out, 10), "ST6")
        strategies.mark(self.out, "ST6", "exhausted")
        self.assertFalse(ready.exists())
        self.assertEqual(strategies.statuses(self.out)["ST6"]["attempts"], [10])

    def test_maintenance_skips_writer_then_promotes_without_new_assignment(self):
        ready = Path(str(self.path) + ".ready")
        state = strategies._load_status(self.out)
        state["strategies"]["ST1"]["note"] = "recovered"
        ready.write_text(json.dumps(state))
        with locks.FileLock(self.path.parent / ".lock"):
            strategies.promote_checkpoint(self.out)
            self.assertTrue(ready.exists())
        strategies.promote_checkpoint(self.out)
        self.assertFalse(ready.exists())
        self.assertEqual(json.loads(self.path.read_text()), state)

    def test_busy_read_never_falls_back_to_an_older_assignment(self):
        ready = Path(str(self.path) + ".ready")
        state = strategies._load_status(self.out)
        state["assignments"]["10"] = "ST6"
        ready.write_text(json.dumps(state))
        conflict = PermissionError("file being renamed")
        conflict.winerror = 32
        with patch.object(Path, "read_text", side_effect=[conflict, ready.read_text()]):
            self.assertEqual(strategies.assigned(self.out, 10), "ST6")
        with patch.object(Path, "read_text", side_effect=conflict), patch.object(locks.time, "sleep"):
            with self.assertRaises(PermissionError):
                strategies.assigned(self.out, 10)

    def test_persistent_conflict_preserves_checkpoint_and_allows_resume(self):
        before = self.path.read_bytes()
        err = PermissionError("busy")
        err.winerror = 5
        with patch.object(locks.os, "replace", side_effect=err), patch.object(locks.time, "sleep") as wait:
            with self.assertRaises(PermissionError):
                strategies.assign(self.out, 10, "ST6")
            self.assertGreater(wait.call_count, 0)
            self.assertLess(sum(c.args[0] for c in wait.call_args_list), 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIsNone(strategies.assigned(self.out, 10))
        strategies.assign(self.out, 10, "ST6")
        strategies.assign(self.out, 10, "ST6")
        self.assertEqual(strategies.statuses(self.out)["ST6"]["attempts"], [10])

    def test_sharing_errors_retry_but_other_failures_are_immediate(self):
        for code in (32, 33, 2, 112, None):
            with self.subTest(code=code):
                error = OSError("rename failed")
                error.winerror = code
                with patch.object(locks.os, "replace", side_effect=[error, None]) as rename, \
                        patch.object(locks.time, "sleep"):
                    if code in (32, 33):
                        locks.replace_file("tmp", "final")
                        self.assertEqual(rename.call_count, 2)
                    else:
                        with self.assertRaises(OSError):
                            locks.replace_file("tmp", "final")
                        rename.assert_called_once()


if __name__ == "__main__":
    unittest.main()
