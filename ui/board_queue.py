"""Durable, project-local requests for direct Board replies.

Keep drafts out of the agent inbox until explicit continuation. A quota timer,
a server restart, and polling the Board must never dispatch them.
"""
from pathlib import Path
import json
import uuid

import board
import locks
import projects
import quota_brakes
import subproject_manager
import subprojects


def _file(root):
    return Path(root, "board", "queued_asks.json")


def _lock(root):
    folder = _file(root).parent
    folder.mkdir(exist_ok=True)
    return locks.FileLock(str(folder / ".asks.lock"))


def pending(root):
    try:
        return json.loads(_file(root).read_text("utf8"))
    except FileNotFoundError:
        return []


def active(root, pid=None):
    return (projects.running(root) and (pid is None or projects.pid(root) == pid)
            and not subproject_manager.stopping(root) and not quota_brakes.reason(root))


def submit(root, target, text, recipients, reply_to, review):
    with _lock(root):
        item = dict(target=target, text=text, to=recipients, reply_to=reply_to, review=review)
        if active(root):
            return _post(root, item), projects.pid(root)
        item["key"] = uuid.uuid4().hex
        subprojects.write(_file(root), [*pending(root), item])
        return None, None


def cancel(root, key):
    with _lock(root):
        items = pending(root)
        keep = [i for i in items if i["key"] != key]
        if len(keep) == len(items):
            return False
        subprojects.write(_file(root), keep)
        return True


def _post(root, item):
    return board.post(root, "human", item["text"], to=item["to"], type="question",
                      reply_to=item["reply_to"], parse_mentions=False,
                      context={"queued_ask": item["key"]} if "key" in item else None)


def claim(root, pid):
    """Serialize servers and cancellation. Only claim one call at a time."""
    with _lock(root):
        items = pending(root)
        while items and active(root, pid):
            item = items.pop(0)
            # A crash between posting and removing must not duplicate a request.
            msg = next((m for m in board.read_all(root)
                        if m["from"] == "human" and m.get("context", {}).get("queued_ask") == item["key"]), None)
            if not msg:
                msg = _post(root, item)
            subprojects.write(_file(root), items)
            return item, msg
