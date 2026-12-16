"""Bound actual provider calls across a linked project family, including nested helpers."""
import asyncio
from contextlib import asynccontextmanager
import errno
import os
from pathlib import Path
import uuid

import prompt_text
import safe_stop
import settings


def reserve(folder, count):
    """Nonblocking, process-owned slots. Closing a handle or losing a process frees it."""
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(count):
        handle = (folder/f"{number}.slot").open("a+b")
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            continue
        return handle


async def notices(root, run, file):
    """Only send CONTINUE to a turn that was actually asked to wrap up."""
    sent = None
    try:
        while True:
            wanted = sent
            if safe_stop.requested(root, run):
                wanted = "wrap" if safe_stop.stop_state(root, run).get("wrap_up") else None
            elif sent == "wrap" and safe_stop.wrap_cancelled(root, run):
                wanted = "continue"
            if wanted != sent:
                try:
                    if wanted:
                        # Atomic replacement prevents partial reads and a stale WRAP_UP
                        # while an abort or subsequent stop is being delivered.
                        message = safe_stop.wrap_message(cancelled=wanted == "continue")
                        tmp = file.with_suffix(".tmp")
                        try:
                            tmp.write_text(message, encoding="utf8")
                            os.replace(tmp, file)
                        finally:
                            tmp.unlink(missing_ok=True)
                    else:
                        file.unlink(missing_ok=True)
                    sent = wanted
                except OSError:
                    pass  # Retry on the next tick if a Windows reader holds the file.
            await asyncio.sleep(.4)
    finally:
        if sent:
            try:
                file.unlink(missing_ok=True)
            except OSError:
                pass


@asynccontextmanager
async def turn(root, run, cfg, cwd, call):
    if not root or not run:
        yield ""
        return
    import knowledge
    import family_chair
    import investigations
    parent = next(knowledge.family(Path(root)))
    family_config = cfg if parent == Path(root).resolve() else family_chair.config_for(parent)
    capacity = settings.parallel(family_config)["max_concurrent_agents"]
    while True:
        await safe_stop.checkpoint()
        if not investigations.authorized(root, investigations.CURRENT.get()):
            raise investigations.Withdrawn()
        slot = reserve(parent/"research"/".capacity", capacity)
        if slot:
            break
        await asyncio.sleep(.2)
    monitor = None
    try:
        await safe_stop.checkpoint()
        hint = ""
        if cwd and not call.startswith(("private_", "exchange_")):
            name = ".qed-message-" + uuid.uuid4().hex + ".md"
            monitor = asyncio.create_task(notices(root,run,Path(cwd)/name))
            hint = "\n\n" + prompt_text.load("investigations#mailbox", file=name)
        yield hint
    finally:
        slot.close()
        if monitor:
            monitor.cancel()
            await asyncio.gather(monitor,return_exceptions=True)
