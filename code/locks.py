"""Cross-process file locks for run folders.

One kind of lock guards every shared run file (board, strategy status, branch
records, lemma bank, ledger, Safe Stop, subproject requests, UI config). It is
an exclusive lock file holding an owner token:

* ``with FileLock(path):`` blocks the thread (sync callers, short critical sections).
* ``async with FileLock(path):`` waits with ``asyncio.sleep`` so the event loop
  keeps running other branches while it waits.

A lock file older than ``STALE_AFTER`` seconds is treated as left behind by a
crashed writer and removed. Critical sections must therefore stay short and
must never await a model call or another branch.

Lock order. When a section needs two locks, take them in this order and never
the reverse, or two branches can deadlock:

    1. subprojects  (``<run>/subprojects/.lock``)
    2. strategies   (``<run>/strategies/.lock``)
    3. branches     (``<run>/branches.json.lock``)
    4. any single-file lock (board, lemma bank, ledger, selection)

Safe Stop locks (``.qed-stop.lock``) are taken root first, then each child, and
never while holding one of the locks above.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path

STALE_AFTER = 15.0
ORDER = ("subprojects", "strategies", "branches", "file")


def windows_file_busy(exc):
    # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
    # The Windows C runtime can report an open() sharing conflict as
    # EACCES without preserving winerror.
    code = getattr(exc, "winerror", None)
    return code in (5, 32, 33) or (code is None and os.name == "nt" and isinstance(exc, PermissionError))


def retry_file_io(operation, *args, **kwargs):
    """Retry a single read or rename, never a whole state change or model call."""
    for delay in (0.002, 0.008, 0.02, 0.04, 0.08, 0.16, 0.32):
        try:
            return operation(*args, **kwargs)
        except OSError as exc:
            if not windows_file_busy(exc):
                raise
            time.sleep(delay)
    return operation(*args, **kwargs)


def read_json(path):
    """Close the snapshot before parsing. A busy file is never an empty record."""
    return json.loads(retry_file_io(Path(path).read_text, encoding="utf-8"))


def replace_file(source, destination):
    """Publish a finished file atomically, even if a Windows reader briefly holds it."""
    retry_file_io(os.replace, source, destination)


class FileLock:
    """Exclusive lock on ``path`` (sync or async), with ownership verification."""

    def __init__(self, path: str, timeout: float = 10.0):
        self.path, self.timeout = str(path), timeout
        self.token = f"{os.getpid()}:{time.time_ns()}"
        self.fd = -1
        self.denied: OSError | None = None

    def _try(self) -> bool:
        self.denied = None
        try:
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(self.fd, self.token.encode("utf-8"))
            return True
        except FileExistsError:
            self._break_stale()
            return False
        except OSError as exc:
            # Windows denies creating a lock file that its last holder is
            # still deleting. That is a busy lock: wait, as for one that exists.
            if not windows_file_busy(exc):
                raise
            self.denied = exc
            return False

    def _break_stale(self) -> None:
        try:
            st = os.stat(self.path)
            if time.time() - st.st_mtime > max(self.timeout, STALE_AFTER):
                with open(self.path, encoding="utf-8", errors="ignore") as f:
                    stale = f.read().strip()
                # Re-check the mtime so a freshly re-acquired lock is never removed.
                if os.stat(self.path).st_mtime == st.st_mtime and stale != self.token:
                    os.remove(self.path)
        except OSError:
            pass

    def _busy(self):
        # Still denied at the deadline: a real permission problem, not a holder.
        return self.denied or TimeoutError(f"lock busy: {self.path}")

    def __enter__(self):
        deadline = time.time() + self.timeout
        while not self._try():
            if time.time() > deadline:
                raise self._busy()
            time.sleep(0.05)
        return self

    async def __aenter__(self):
        deadline = time.time() + self.timeout
        while not self._try():
            if time.time() > deadline:
                raise self._busy()
            await asyncio.sleep(0.05)
        return self

    def __exit__(self, *exc):
        if self.fd >= 0:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = -1
        try:
            with open(self.path, encoding="utf-8", errors="ignore") as f:
                mine = f.read().strip() == self.token
            if mine:
                os.remove(self.path)
        except OSError:
            pass

    async def __aexit__(self, *exc):
        self.__exit__(*exc)
