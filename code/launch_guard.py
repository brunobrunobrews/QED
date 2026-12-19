"""A UI runner must finish Board delivery and retain its parent slot before work."""
import json
import os
from pathlib import Path
import sys
import time


def alive(p: int) -> bool:
    if os.name == "nt":
        # Avoid a blocking tasklist subprocess on every UI poll.
        import _winapi
        if not 0 < p <= 0xffffffff:
            return False
        try:
            handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, p)
        except OSError as exc:
            # Only discard the PID file when Windows says the PID is invalid.
            return exc.winerror != 87
        try:
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_TIMEOUT
        finally:
            _winapi.CloseHandle(handle)
    try:
        # Check /proc/<pid>/stat on Linux to avoid treating zombie children as alive
        stat_p = f"/proc/{p}/stat"
        if os.path.exists(stat_p):
            st = open(stat_p, encoding="utf-8", errors="ignore").read()
            rp = st.rfind(")")
            if rp != -1 and st[rp + 2:rp + 3] == "Z":
                return False
        os.kill(p, 0)
        return True
    except OSError:
        return False


def _read(path):
    with open(path, encoding="utf8") as stream:
        return json.load(stream)


def attached(chain=None):
    """Bind a launch to the exact ancestry, including each parent process."""
    if chain is None and not os.environ.get("QED_PARENT_CHAIN"):
        return True
    try:
        for parent, pid, request, slot in (chain if chain is not None else json.loads(os.environ["QED_PARENT_CHAIN"])):
            stored = _read(Path(parent, ".ui_pid"))
            if (stored.get("pid") if isinstance(stored, dict) else stored) != pid or not alive(pid):
                return False
            row = _read(Path(parent, "subprojects", request + ".json"))
            if (row.get("state") not in ("launching", "started") or row.get("id") != request
                    or (row.get("slot") or row.get("branch") or "b1") != slot):
                return False
            registry = Path(parent, "decomposition", "branches.json")
            if row.get("execution"):
                folder=Path(parent,"research","hybrid")
                if (folder/"closure.json").is_file():
                    return False
                job=_read(folder/"jobs"/(row["execution"]+".json"))
                if job.get("state") not in ("running","child"):
                    return False
            if registry.exists() and not row.get("research"):
                branch = _read(registry).get("branches", {}).get(slot, {})
                if branch.get("status") in ("done", "exhausted"):
                    return False
    except (ValueError, OSError, AttributeError, TypeError):
        return False
    return True


def wait_for_board(root, token):
    while token:
        gate = _read(Path(root, ".qed-start.json"))
        if gate["token"] != token:
            raise RuntimeError("This launch was replaced.")
        if gate["state"] == "ready":
            break
        if gate["state"] != "sending" or not alive(gate["owner"]):
            raise RuntimeError("Board delivery interrupted. Continue to retry.")
        time.sleep(.15)
    if not attached():
        raise RuntimeError("The parent branch is no longer waiting for this child.")


if __name__ == "__main__":
    wait_for_board(sys.argv[1], os.environ.get("QED_BOARD_GATE"))
