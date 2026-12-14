"""The run-folder file lock: exclusion, stale recovery, and waiting without blocking the event loop."""
import asyncio
import os
import tempfile
import time
import unittest

import locks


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


if __name__ == "__main__":
    unittest.main()
