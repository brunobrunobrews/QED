"""Provenance ledger: a stable, citable address and an attribution record
for everything an agent produces.

Addresses (stable across resumes, never reused):

- ``qed:a3/r1/p2/proof.md``      a file in attempt 3, revision 1, proof 2
- ``qed:a3/r1/decomposition.yaml``
- ``qed:strategies/strategies.yaml``, ``qed:strategies/judgments/attempt_3_ST2.md``
- ``qed:bank/L5``                 a bank entry
- ``qed:board/57``                a board message

Every agent call appends one line to ``<out>/ledger.jsonl``: who (role and
branch), which model and effort, when, which call, and the artifacts it
created or changed (detected by modification time in the places that call
may write), each with a short content hash. ``resolve`` maps an address back
to a path, so reports and agents can cite ``qed:...`` instead of paths.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time

from locks import FileLock

_ATTEMPT = re.compile(r"decomposition[\\/]attempt_(\d+)(?:[\\/]revision_(\d+)(?:[\\/]proof_(\d+))?)?[\\/]?(.*)$")
_ADDR = re.compile(r"^qed:a(\d+)(?:/r(\d+)(?:/p(\d+))?)?/?(.*)$")


def path_of(out: str) -> str:
    return os.path.join(out, "ledger.jsonl")


def address(out: str, path: str) -> str:
    rel = os.path.relpath(os.path.abspath(path), os.path.abspath(out))
    m = _ATTEMPT.match(rel)
    if m:
        a, r, p, rest = m.groups()
        parts = [f"a{a}"] + ([f"r{r}"] if r else []) + ([f"p{p}"] if p else []) + ([rest.replace("\\", "/")] if rest else [])
        return "qed:" + "/".join(parts)
    return "qed:" + rel.replace("\\", "/")


def resolve(out: str, addr: str) -> str | None:
    """Path for a file address (bank and board addresses have no file)."""
    if not addr.startswith("qed:") or addr.startswith(("qed:bank/", "qed:board/")):
        return None
    m = _ADDR.match(addr)
    if m:
        a, r, p, rest = m.groups()
        parts = [out, "decomposition", f"attempt_{a}"] + ([f"revision_{r}"] if r else []) + \
            ([f"proof_{p}"] if p else []) + ([rest] if rest else [])
        return os.path.join(*parts)
    return os.path.join(out, addr[4:])


def _sha(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:12]
    except OSError:
        return ""


def snapshot(roots: list[str]) -> dict[str, tuple[float, int]]:
    """(mtime, size) of every file under the roots (tmp/ and lock files skipped)."""
    snap = {}
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, dirnames, files in os.walk(root):
            dirnames[:] = [d for d in dirnames if d != "tmp"]
            for name in files:
                if name.startswith(".") or name.endswith((".tmp", ".lock")):
                    continue
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                    snap[full] = (st.st_mtime, st.st_size)
                except OSError:
                    pass
    return snap


def changed(before: dict, after: dict) -> list[str]:
    return sorted(p for p, v in after.items() if before.get(p) != v)


def record(out: str, call: str, author: str, model: str, artifacts: list[str],
           bank_ids: list[str] = (), board_ids: list[int] = (), started: float | None = None,
           ok: bool = True) -> dict:
    import agent_runner
    entry = {
        "activity": agent_runner.current_activity(),
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "call": call, "author": author, "model": model, "ok": ok,
        "seconds": round(time.time() - started, 1) if started else None,
        "artifacts": [{"address": address(out, p), "sha": _sha(p)} for p in artifacts]
        + [{"address": f"qed:bank/{i}", "sha": ""} for i in bank_ids]
        + [{"address": f"qed:board/{i}", "sha": ""} for i in board_ids],
    }
    with FileLock(path_of(out) + ".lock"):
        with open(path_of(out), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def entries(out: str) -> list[dict]:
    try:
        with open(path_of(out), encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def who_made(out: str, addr: str) -> list[dict]:
    """Ledger entries that created or changed ``addr``, oldest first."""
    return [e for e in entries(out) if any(a["address"] == addr for a in e["artifacts"])]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Provenance ledger of a QED run")
    ap.add_argument("dir", help="run output directory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("who", help="which agent calls made an address")
    w.add_argument("address")
    r = sub.add_parser("resolve", help="file path of an address")
    r.add_argument("address")
    sub.add_parser("list", help="every recorded call")
    a = ap.parse_args(argv)
    if a.cmd == "resolve":
        print(resolve(a.dir, a.address) or "(not a file address)")
    elif a.cmd == "who":
        for e in who_made(a.dir, a.address):
            print(f"{e['ts']}  @{e['author']}  {e['call']}  ({e['model']})")
    else:
        for e in entries(a.dir):
            arts = ", ".join(x["address"] for x in e["artifacts"]) or "-"
            print(f"{e['ts']}  @{e['author']}  {e['call']}: {arts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
