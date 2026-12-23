"""Durable provider conversations. A new turn and a retry of an unfinished turn are distinct."""
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import uuid

from shared import safe_stop
from shared.locks import read_json, replace_file

_SCOPE = ContextVar("qed_session_scope", default=None)
CURRENT = ContextVar("qed_provider_turn", default=None)
INDEPENDENT = {"strategy_judge", "adversarial", "adversarial_reviewer", "lemma_verifier", "structural_verifier",
               "detailed_verifier", "loose_verifier", "escalated_verifier"}
WATCHER_AGENTS = {"research/synthesizer", "research/immune", "research/teacher", "research/connector",
                  "research/cartographer", "research/extractor", "research/methodologist"}
COORDINATOR_AGENTS = {"research/strategist", "research/synthesizer", "research/immune", "research/teacher",
                      "research/methodologist", "discussion/strategist", "discussion/synthesizer",
                      "discussion/immune", "discussion/teacher", "discussion/methodologist"}
WATCHER_MAX_TURNS = 2
COORDINATOR_MAX_TURNS = 4
WORKER_MAX_TURNS = 10
DEFAULT_MAX_TURNS = 16
WATCHER_MAX_CONTEXT_TOKENS = 48_000
COORDINATOR_MAX_CONTEXT_TOKENS = 120_000
WORKER_MAX_CONTEXT_TOKENS = 180_000
DEFAULT_MAX_CONTEXT_TOKENS = 200_000


def digest(*parts):
    return sha256(json.dumps(parts, default=str, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def independent(address):
    from shared import board
    return board.base_handle(address) in INDEPENDENT


@contextmanager
def restricted(project, address, *, isolated=False, prefix="qed-review-"):
    """A stable, separate working directory for recurring tool-free conversations.
    Blind readings keep their disposable workspace and never inherit a research thread.
    """
    project = Path(project).resolve()
    if isolated or not address or independent(address):
        token = _SCOPE.set(False)
        try:
            with tempfile.TemporaryDirectory(prefix=prefix) as scratch:
                yield scratch
        finally:
            _SCOPE.reset(token)
        return
    identity = "discussion/" + address
    scratch = Path(tempfile.gettempdir(), "qed-conversations", digest(project, identity)[:32])
    scratch.mkdir(parents=True, exist_ok=True)
    token = _SCOPE.set((project, identity))
    try:
        yield str(scratch)
    finally:
        _SCOPE.reset(token)


def project_root(cwd) -> Path:
    """Resolve a per-worker scratch workspace back to its owning project root."""
    folder = Path(cwd).resolve()
    parts = folder.parts
    if len(parts) >= 4 and parts[-2] == "workspaces" and parts[-3] == "hybrid" and parts[-4] == "research":
        return folder.parents[3]
    return folder


def identity(name, cwd):
    from shared import agent_runner
    from shared import model_runner as mr
    if not cwd or not name or name.startswith(("handoff_", "loose_save_", "probe", "smoke")):
        return None
    job = agent_runner.current_activity()
    folder = project_root(cwd)
    if name.endswith("_subagent"):
        helper = job.get("helper_id")
        return (folder, "helper/"+helper) if helper else None
    if name.startswith(("private_", "exchange_", "methodologist_")):
        if job.get("handle") in INDEPENDENT or name.startswith(("private_idea","private_lemma_","private_critic_","private_structure_")):
            return None
        return _SCOPE.get() or None
    if name.startswith("board_chat_"):
        target = name[len("board_chat_"):].rsplit("_", 1)[0]
        return (folder, "board/"+target) if target and not independent(target) else None
    if name.startswith(("turn_", "investigation_", "hybrid_")):
        target = job.get("address") or job.get("handle")
        if not target and (match := re.fullmatch(r"(?:turn|investigation|hybrid)_(.+)_\d+",name)):
            target = match[1]
        if not target or independent(target) or job.get("handle") in INDEPENDENT:
            return None
        scope = job.get("question_scope") or ""
        if scope and target not in ("strategist", "teacher", "methodologist", "connector", "cartographer", "extractor"):
            return folder, f"research/{target}/{scope}"
        return folder, "research/"+target
    if name.startswith("loose_prover_"):
        return folder, "loose/"+name.rsplit("_r", 1)[0]
    if name.endswith(("_screen", "_escalated")) or "verify" in name.lower():
        return None
    handle = mr._model_handle(name)
    if not handle or independent(handle):
        return None
    # Keep a panel seat across proposal and critique, separate from its peers and chair.
    if handle in {"key_prover","detail_prover","single_prover","decomposer","regulator"}:
        attempt = re.search(r"_a(\d+)(?:_|$)", name)
        line = job.get("attempt") or (attempt[1] if attempt else "main")
        return folder, f"pipeline/{handle}/{mr.branch() or 'main'}/{line}"
    return folder, "pipeline/"+handle


def rewind(project):
    """Manual rewind and forks invalidate older conversations. Continue never calls this."""
    directory = Path(project, "research", "provider-sessions")
    directory.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex
    temp = directory / (token+".tmp")
    temp.write_text(token, encoding="ascii")
    replace_file(temp, directory / "epoch")


def valid(sid):
    return isinstance(sid, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}", sid))


def lost(message):
    """Only a rejected or exhausted session justifies replaying a turn in a fresh one."""
    return bool(re.search(
        r"(?:no|unknown|invalid|missing|expired|cannot find|could not find|failed to (?:load|resume)) "
        r"(?:saved |matching |a )?(?:conversation|thread|session|rollout)\b|"
        r"(?:conversation|thread|session|rollout)\b[^\n]{0,120}(?:not found|does not exist|expired|unavailable)|"
        r"cannot change this thread's model provider|"
        r"context_length_exceeded|context window (?:is )?full|exceeds the context window",
        message, re.I))


class Turn:
    def __init__(self, path, record, fingerprint, *, max_turns=0, max_context_tokens=0, agent=""):
        self.path = path
        self.fingerprint = fingerprint
        self.agent = agent or str(record.get("agent") or "")
        self.max_context_tokens = int(max_context_tokens or 0)
        self.old = record if record.get("fingerprint") == fingerprint else {}
        self.turns = int(self.old.get("turns") or 0)
        self.context_tokens = int(self.old.get("context_tokens") or 0)
        self.cumulative_tokens = int(self.old.get("cumulative_tokens") or 0)
        token_over = bool(max_context_tokens and self.context_tokens >= max_context_tokens)
        # When real provider context telemetry is present, rotate on context pressure with a
        # generous 2x turn safety ceiling; when absent (0), fall back to max_turns cleanly.
        effective_turn_cap = (max_turns * 2) if (max_turns and max_context_tokens and self.context_tokens > 0) else max_turns
        turn_over = bool(effective_turn_cap and self.turns >= effective_turn_cap)
        if token_over or turn_over:
            # Rotate long-lived threads cleanly before provider compaction degrades recall/caches.
            self.old = {}
            self.turns = 0
            self.context_tokens = 0
            self.cumulative_tokens = 0
        self.previous = self.old.get("session", "")
        if not valid(self.previous):
            self.previous = ""
        self.generation = self.old.get("generation") or uuid.uuid4().hex
        self.session = ""
        self.sent = list(self.old.get("sent") or [])

    def record_usage(self, *, context_tokens: int = 0, total_tokens: int = 0):
        """Record live provider context window occupancy and cumulative token traffic."""
        ctx = int(context_tokens or 0)
        tot = int(total_tokens or 0)
        if ctx > 0:
            self.context_tokens = ctx
        if tot > 0:
            self.cumulative_tokens += tot

    def save(self, sid, *, completed=False):
        if sid and completed:
            self.turns += 1
        elif not sid:
            self.turns = 0
            self.context_tokens = 0
            self.cumulative_tokens = 0
        data = dict(
            fingerprint=self.fingerprint,
            agent=self.agent,
            generation=self.generation,
            session=sid,
            sent=self.sent if sid else [],
            turns=self.turns,
            context_tokens=self.context_tokens if sid else 0,
            max_context_tokens=self.max_context_tokens,
            cumulative_tokens=self.cumulative_tokens if sid else 0,
        )
        temp = self.path.with_suffix("."+uuid.uuid4().hex+".tmp")
        temp.write_text(json.dumps(data), encoding="utf8")
        replace_file(temp, self.path)

    def forget(self):
        self.previous = self.session = ""
        self.save("")

    def prompt(self, full):
        """On a live conversation, a section it already holds byte for byte is named, not resent.
        A cold start, model switch, permission change or lost thread receives everything.
        Only exact repeats are omitted, so a misplaced section boundary costs tokens, never content."""
        from hybrid.mailbox import INBOX
        head, marker, live = full.partition(INBOX)
        blocks = [b for b in re.split(r"(?m)^(?=#{1,2} )", head) if b]
        digests = [digest(b) for b in blocks]
        known = set(self.sent) if self.previous else set()
        self.sent = sorted(known | set(digests))
        if not known:
            return full
        kept, named = [], []
        for block, key in zip(blocks, digests):
            title = block.split("\n", 1)[0].lstrip("#").strip()
            # Earlier turns of this conversation are already in it.
            if key in known or title == "Prior":
                named.append(title or "opening")
            else:
                kept.append(block)
        if not named:
            return full
        note = "(Already in this conversation and unchanged, so not repeated: " + "; ".join(named) + ".)\n\n"
        return note + "".join(kept) + marker + live


@asynccontextmanager
async def conversation(name, cwd, provider, model, options, progress=None, *, max_turns=None, max_context_tokens=None):
    from shared import family_capacity
    who = identity(name, cwd) if not (progress or {}).get("saving") else None
    if not who:
        yield None
        return
    project, agent = who
    if max_turns is None:
        if agent in COORDINATOR_AGENTS or agent in WATCHER_AGENTS:
            max_turns = COORDINATOR_MAX_TURNS
        elif agent.startswith("research/"):
            max_turns = WORKER_MAX_TURNS
        else:
            max_turns = DEFAULT_MAX_TURNS
    if max_context_tokens is None:
        if agent in WATCHER_AGENTS:
            max_context_tokens = WATCHER_MAX_CONTEXT_TOKENS
        elif agent in COORDINATOR_AGENTS:
            max_context_tokens = COORDINATOR_MAX_CONTEXT_TOKENS
        elif agent.startswith("research/"):
            max_context_tokens = WORKER_MAX_CONTEXT_TOKENS
        else:
            max_context_tokens = DEFAULT_MAX_CONTEXT_TOKENS
    directory = project / "research" / "provider-sessions" / digest(agent)[:32]
    path = directory / "current.json"
    goal = project / "problem.tex"
    # A copied project, changed theorem, new provider, or altered tool boundary starts clean.
    epoch = directory.parent / "epoch"
    revision = epoch.read_text("ascii") if epoch.exists() else ""
    fingerprint = digest(project, revision, goal.read_bytes() if goal.is_file() else None, agent, provider,
                         model, {k:options.get(k) for k in ("cli_path","tools","permission_mode",
                                                          "approval_mode","provider","_methodologist")})
    # OS locks, never short-lived journal locks, span provider calls and release on process exit.
    while (lease := family_capacity.reserve(directory, 1)) is None:
        await safe_stop.delay(.15)
    try:
        try:
            data = read_json(path)
        except (FileNotFoundError, ValueError):
            data = {}
        turn = Turn(
            path,
            data if isinstance(data, dict) else {},
            fingerprint,
            max_turns=max_turns,
            max_context_tokens=max_context_tokens,
            agent=agent,
        )
        if not turn.old:
            # Only an existing in-place Loose checkpoint predating this registry can seed it.
            legacy = (progress or {}).get("session_id")
            if (not data and not revision and agent.startswith("loose/") and valid(legacy)
                    and progress.get("session_provider") == provider and progress.get("session_model") == model
                    and not progress.get("_new_session")):
                turn.previous = legacy
            turn.save(turn.previous)
        token = CURRENT.set(turn)
        try:
            yield turn
            turn.save(turn.session if valid(turn.session) else "", completed=True)
        finally:
            CURRENT.reset(token)
    finally:
        lease.close()
