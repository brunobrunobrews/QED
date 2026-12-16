"""Reviewable local proposals. Never check out, execute, merge or publish model code."""
import ast
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = re.compile(r"(?:code|ui|prompts|docs)/[a-zA-Z0-9_./-]+\.(?:py|tsx?|css|md|html)$")


def name(out):
    return "codex/methodologist-" + hashlib.sha256(str(Path(out).resolve()).encode()).hexdigest()[:12]


def git(*args, data=None, index=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    if index:
        env["GIT_INDEX_FILE"] = str(index)
    p = subprocess.run(["git", "--no-pager", *args], input=data, cwd=ROOT, env=env,
                       encoding="utf-8", capture_output=True, timeout=20)
    if p.returncode:
        raise ValueError(p.stderr.strip() or "Could not read the QED repository")
    return p.stdout


def tip(out):
    return git("for-each-ref", "--format=%(objectname)", "refs/heads/" + name(out)).strip()


def allowed(path):
    return (isinstance(path, str) and SOURCE.fullmatch(path) and
            all(part and not part.startswith(".") and part not in
                ("proof_runs", "dist", "node_modules") for part in path.split("/")))


def inspect(out, path=None):
    ref = tip(out) or git("rev-parse", "HEAD").strip()
    if not path:
        return dict(branch=name(out), base=ref, files=[s for s in
                    git("ls-tree", "-r", "--name-only", ref).splitlines() if allowed(s)])
    if not allowed(path):
        raise ValueError("Choose a tracked Harness source file.")
    listing = git("ls-tree", ref, "--", path)
    if not listing.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError("Expected a tracked regular file.")
    return dict(base=ref, path=path, text=git("cat-file", "blob", ref + ":" + path))


def _checks(original, files, tests):
    """Replay declarative regression checks without running model-generated code."""
    if not isinstance(tests, list) or not tests:
        raise ValueError("Provide regression checks for the proposal.")
    checked = set()
    for test in tests:
        if not isinstance(test, dict) or not isinstance(test.get("path"), str):
            raise ValueError("Invalid regression check.")
        path = test["path"]
        value = test.get("value")
        kind = test.get("kind")
        if (path not in files or kind not in ("contains", "excludes") or
                not isinstance(value, str) or not value.strip()):
            raise ValueError("Give each changed file a concrete regression check.")
        if (value in original[path]) == (kind == "contains") or (value in files[path]) != (kind == "contains"):
            raise ValueError("Check must fail on the base and pass on the proposal: " + path)
        checked.add(path)
    if checked != set(files):
        raise ValueError("Missing regression check for a changed file.")


def propose(out, proposal, receipt):
    """Apply exact replacements against a pinned snapshot via a private temporary index."""
    ref = "refs/heads/" + name(out)
    previous = tip(out)
    if previous and git("log", "-1", "--format=%B", previous).strip().endswith("QED-Action: " + receipt):
        return previous
    base = previous or git("rev-parse", "HEAD").strip()
    if proposal.get("base") != base:
        raise ValueError("Stale source. Inspect again.")
    changes = proposal.get("edits")
    if not isinstance(changes, list) or not changes:
        raise ValueError("Supply exact source edits.")
    files = {}
    original = {}
    for edit in changes:
        if not isinstance(edit, dict) or not allowed(path := edit.get("path")):
            raise ValueError("Only tracked Harness source files are editable.")
        if path not in files:
            source = inspect(out, path)
            if source["base"] != base:
                raise ValueError("Source changed during review.")
            original[path] = files[path] = source["text"]
        before, after = edit.get("before"), edit.get("after")
        if not isinstance(before, str) or not before or files[path].count(before) != 1 or not isinstance(after, str):
            raise ValueError("Each original passage must match exactly once.")
        files[path] = files[path].replace(before, after, 1)
    _checks(original, files, proposal.get("checks"))
    for path, content in files.items():
        if path.endswith(".py"):
            ast.parse(content, filename=path)
    with tempfile.TemporaryDirectory(prefix="qed-index-") as tmp:
        index = Path(tmp, "index")
        git("read-tree", base, index=index)
        for path, content in files.items():
            mode = git("ls-tree", base, "--", path).split()[0]
            blob = git("hash-object", "-w", "--stdin", data=content).strip()
            git("update-index", "--cacheinfo", mode, blob, path, index=index)
        tree = git("write-tree", index=index).strip()
    if tree == git("rev-parse", base + "^{tree}").strip():
        raise ValueError("No change.")
    if git("symbolic-ref", "-q", "HEAD").strip() == ref:
        raise ValueError("The proposal branch must not be checked out.")
    message = "Methodologist proposal: " + proposal["reason"].splitlines()[0] + "\n\nQED-Action: " + receipt
    commit = git("commit-tree", tree, "-p", base, "-F", "-", data=message).strip()
    git("update-ref", ref, commit, previous or "0" * len(base))
    return commit


def review(out):
    branch = name(out)
    head = tip(out)
    if not head:
        # Keep an existing pre-migration proposal visible until the first new proposal.
        old = branch.replace("codex/methodologist-", "codex/chair-")
        head = git("for-each-ref", "--format=%(objectname)", "refs/heads/" + old).strip()
        if not head:
            return dict(branch=branch)
        branch = old
    return dict(branch=branch, commit=head,
                proposals=git("log", "--format=%h %s", "HEAD.." + head).splitlines(),
                diff=git("diff", "--no-ext-diff", "--no-textconv",
                "HEAD..." + head), command="git merge --no-ff " + head)
