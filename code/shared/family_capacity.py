"""Bound actual provider calls across a linked project family, including nested helpers."""
import asyncio
from contextlib import asynccontextmanager
import errno
import contextvars
import time
import os
from pathlib import Path
import uuid

from shared import prompt_text
from shared import safe_stop
from shared import settings
from shared.locks import FileLock

CHANNEL = contextvars.ContextVar("network_channel",default="")
PRIORITY = contextvars.ContextVar("family_dispatch",default=(3,""))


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


def ticket_order(ticket, served, now):
    # Age eligible ordinary work into the reply class. Priority zero remains urgent.
    rank=ticket["rank"]
    if 1 < rank < 4 and now-ticket["created"] >= 60:
        rank=1
    return rank, served.get(ticket["line"],0), ticket["created"], ticket["id"]


async def acquire(folder,capacity,root):
    """File locks own slots. Tickets order eligible callers across sibling processes."""
    import launch_guard
    from shared import subprojects as sp
    rank,line=PRIORITY.get()
    ident=uuid.uuid4().hex
    folder.mkdir(parents=True,exist_ok=True)
    file=folder/(ident+".ticket")
    ticket=dict(id=ident,rank=rank,line=Path(root).name+"/"+line,pid=os.getpid(),created=time.time())
    history=folder/"rotation.json"
    try:
        async with FileLock(folder/".queue.lock"):
            sp.write(file,ticket)
        while True:
            await safe_stop.checkpoint()
            async with FileLock(folder/".queue.lock"):
                queue=[]
                for path in folder.glob("*.ticket"):
                    row=sp.read_object(path)
                    if not row or not launch_guard.alive(row["pid"]):
                        path.unlink(missing_ok=True)
                    else:
                        queue.append(row)
                now=time.time()
                served=sp.read_object(history)
                first=min(queue,key=lambda r:ticket_order(r,served,now))
                if first["id"]==ident:
                    slot=reserve(folder,capacity)
                    if slot:
                        try:
                            file.unlink(missing_ok=True)
                            waiting={r["line"] for r in queue}
                            served={k:v for k,v in served.items() if k in waiting}
                            served[ticket["line"]]=now
                            sp.write(history,served)
                            return slot
                        except BaseException:
                            slot.close()
                            raise
            await asyncio.sleep(.2)
    finally:
        file.unlink(missing_ok=True)


@asynccontextmanager
async def turn(root, run, cfg, cwd, call):
    if not root or not run:
        yield ""
        return
    from shared import knowledge
    from shared import family_chair
    from modes.tight import investigations
    parent = next(knowledge.family(Path(root)))
    family_config = cfg if parent == Path(root).resolve() else family_chair.config_for(parent)
    capacity = settings.parallel(family_config)["max_concurrent_agents"]
    if not investigations.authorized(root, investigations.CURRENT.get()):
        raise investigations.Withdrawn()
    folder=parent/"research"/".capacity"
    channel=CHANNEL.get()
    if channel=="referee" or call.startswith(("private_lemma_","private_critic_")):
        folder=folder/"referee"
        capacity=max(2,capacity)
    elif (channel and family_config.get("network",{}).get("communication_capacity",True)
            and ((channel=="messenger" and call.startswith("private_messenger_"))
                 or (channel in ("reply","synthesis") and call.startswith("turn_")))):
        folder=folder/channel
        capacity=1
    from shared import model_runner
    active=model_runner._ACTIVE.get(safe_stop.current_call.get())
    if active is not None:
        active["capacity_lane"]=folder.name if folder.name in ("messenger","reply","synthesis","referee") else "research"
        active["queued_for_slot"]=True
    slot=await acquire(folder,capacity,root)
    if active is not None:
        active["queued_for_slot"]=False
    monitor = None
    try:
        await safe_stop.checkpoint()
        if not investigations.authorized(root, investigations.CURRENT.get()):
            raise investigations.Withdrawn()
        hint = ""
        if cwd and not call.startswith(("private_", "exchange_")):
            name = ".qed-message-" + uuid.uuid4().hex + ".md"
            monitor = asyncio.create_task(notices(root,run,Path(cwd)/name))
            hint = "\n\n" + prompt_text.load("shared/investigations#mailbox", file=name)
        yield hint
    finally:
        slot.close()
        if monitor:
            monitor.cancel()
            await asyncio.gather(monitor,return_exceptions=True)
