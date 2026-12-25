"""Public Hybrid command language, lookups, and prompt assembly.

Layer 2 (hybrid): imports store/*, hybrid.opening, hybrid.wakes (strictly acyclic).
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import shlex
import sys

from shared import assignment_directory
from shared import board
from shared import dialogue
from shared import family_chair
from hybrid import opening as network
from shared import knowledge
from hybrid import method_watch
from hybrid import events as network_events
from shared import prompt_text
from shared import roles
from shared import settings
from store import assumptions
from store import immune as immune_store
from store import jobs as db
from store import petri as petri_store
from store import questions as question_queue
from store import tracks as track_store
from shared import subprojects as sp

BLOCK = db.BLOCK
FIELDS = re.compile(
    r"^(question|open_question|statement|proof|check|code|context|focus|resume|why|success|stop_if|conditions|"
    r"evidence|next|artifacts|obstruction|resume_when|claim|agenda|topic|sketch|facts|signal|"
    r"established|test|failure|specialty|title|target|leverage|bridge|kill|plan|track|"
    r"epitope|severity|witness|keywords|assay|attempted|reopen_if|needs|moved|source):[ \t]*",
    re.M,
)
FLAGS = {
    "public", "unless-peer", "literal", "now", "repeat", "wake", "exploratory",
    "all-active-succeed", "decision", "wait", "independent", "progress", "wait-only", "all", "any",
    "mature", "missing-step", "new-step", "recruit", "history", "theorem",
}
OPTIONS = {
    "confidence", "objective", "replaces", "panel", "n", "seat", "depends", "refs",
    "await", "mode", "thread", "note", "with", "draft", "kind", "scope", "step", "track",
    "find", "offset", "against",
}
READS = network.QUERIES | {
    "state_of_proof", "questions", "tracks", "antibodies", "petri", "mail", "context", "help", "who", "knowledge", "graph", "projects", "history", "board", "status",
}
PRIVATE = db.PRIVATE
NEW_REPORTS = 12  # In full, so that a backlog cannot fill the Synthesizer's turn. Older ones are named.
SUBMITTERS = {"strategist", "researcher", "key_prover", "detail_prover", "single_prover", "decomposer"}
RECORD = {"finding", "note", "checkpoint", "observe"}
PUBLIC = {"post", "ask", "invite", "reply", "escalate", "cannot-follow", "cancel", "wait", "thread"}
VERBS = (
    network.ACTIONS
    | READS
    | PRIVATE
    | RECORD
    | PUBLIC
    | db.CONTROL
    | {"connect", "start", "propose", "assume", "state", "track", "antibody", "paper", "volunteer", "park", "resume", "python", "sql", "pipeline", "prove", "milestone", "anomaly-stop"}
)


def split_start(head, body):
    """`start investigation Is it so?` on one line, or with plain text below: that text is the question."""
    m = re.match(r"(start\s+(?:investigation|project))[:,]?(?=\s|$)((?:\s+--(?:%s)(?!\S)|\s+--(?:%s)\s+(?!--)\S+)*)\s*(.*)$"
                 % ("|".join(FLAGS), "|".join(OPTIONS)), head)
    if not m or any(f[1] == "question" for f in FIELDS.finditer(body)):
        return head, body
    text = m[3]
    tail = re.search(r"((?:\s+--(?:%s)(?!\S)|\s+--(?:%s)\s+(?!--)\S+)+)\s*$" % ("|".join(FLAGS), "|".join(OPTIONS)), text)
    if tail:
        text = text[: tail.start()]
    if text.startswith("--") or not (text or body.strip() and not FIELDS.match(body.strip())):
        return head, body
    return m[1] + m[2] + (tail[1] if tail else ""), "question: " + (text + "\n" + body).strip()


def split_message(head, body):
    """`ask @colleague Please check...` on one line: keep the addresses, move the words to the body."""
    flags = "|".join(map(re.escape, FLAGS))
    # Without an @ the first word is the address, and only if no text follows on later lines.
    first = r"@\S+" if body.strip() else r"@?[\w/-]+[:,]?"
    m = re.match(rf"(ask|invite|post(?=\s+@))((?:\s+--(?:{flags}))*\s+{first}(?:\s+(?:@\S+|--(?:{flags})(?!\S)))*)\s+(?!--|@)(.+)", head)
    if m and not (body.strip() and (" --" in m[3] or " " not in m[3].strip())):
        head, body = m[1] + m[2], m[3] + "\n" + body
    if re.match(r"(ask|invite|post)\s", head):
        head = re.sub(r"(?<=\w)[:,](?=\s|$)", "", head)
    return head, body


_PLAN = re.compile(r"(track[ \t]+plan[ \t]+T\d+)\b:?((?:[ \t]+--new-step)?)[ \t]+(?!--)(\S.*?)((?:[ \t]+--new-step)?)[ \t]*", re.I)
_CONTRACT = re.compile(r"^(?:target|bridge|leverage|kill):", re.M)


def plan_below(head, body):
    """A plan written beside its command is the same plan as one written below it."""
    m = _PLAN.fullmatch(head)
    if not m or re.search(r"^plan:", body, re.M):
        return head, body
    plan = m[3]
    if _CONTRACT.search(body) and not FIELDS.match(plan):
        plan = "plan: " + plan
    return m[1] + (m[2] or m[4]), plan + ("\n" + body if body.strip() else "")


def split_cases(body):
    """The cases of a whole proof. Each has a statement or a Bank ID, and optionally uses: and proof:."""
    first, *parts = re.split(r"^case:[ \t]*", body, flags=re.M)
    cases = []
    for part in parts:
        statement, _, proof = re.sub(r"^proof:[ \t]*", "\0", part, count=1, flags=re.M).partition("\0")
        uses = re.search(r"^uses:[ \t]*(.*)$", statement, re.M)
        cases.append(dict(statement=re.sub(r"^uses:.*$", "", statement, flags=re.M).strip(), proof=proof.strip(),
                          depends=",".join(re.findall(r"\bL[1-9]\d*\b", uses[1])) if uses else ""))
    return first, cases


def parse(text):
    head, _, body = text.strip().partition("\n")
    if m := re.fullmatch(r"state\b:?[ \t]*(.*)", head, re.I):
        head, body = "state", (m[1] + "\n" + body).strip() if body.strip() else ""
    elif m := re.fullmatch(r"challenge\s+@?(L\d+)\b:?\s*(.*)", head, re.I):
        head, body = "antibody challenge " + m[1], (m[2] + "\n" + body).strip()
    if m := re.fullmatch(r"track\s+(T\d+)\s+(plan|bridge|target|verdict|close)\b(:?)\s*(.*)", head, re.I):
        # The track named first. "target:" and "bridge:" say that what follows is the new text.
        named = m[3] and m[2].lower() in ("target", "bridge")
        head = f"track {m[2]} {m[1]}" + ("" if named else " " + m[4])
        body = f"{m[2].lower()}: {m[4]}\n{body}" if named else body
    head, body = reason_below(*plan_below(head, body))
    head, body = split_start(*split_message(head, body))
    words = shlex.split(head, comments=False)
    if not words or words[0] not in VERBS:
        raise ValueError(f"{words[0]!r} is not a command; help lists them. A plain reply such as PASS or A RESOLVED belongs "
                         "outside the qed block." if words else "This command is empty. Use help.")
    verb = words.pop(0)
    opts, args = {}, []
    while words:
        token = words.pop(0)
        if not token.startswith("--"):
            args.append(token)
            continue
        name = token[2:]
        if name in FLAGS:
            opts[name] = True
        elif name in OPTIONS and words and not words[0].startswith("--"):
            value = words.pop(0)
            if name == "with":
                value = [value]
                while words and not words[0].startswith("--"):
                    value.append(words.pop(0))
            opts[name] = int(value) if name in ("n", "seat", "offset") else value
        else:
            raise ValueError("Unknown option or missing value: " + token)
    fields = {}
    if verb == "verify" and opts.get("theorem"):
        rest, cases = split_cases(body)
        if cases:
            body, opts["cases"] = rest, cases
    if verb not in ("python", "sql", "state", "note", "post", "reply", "ask", "invite", "observe", "milestone"):
        markers = list(FIELDS.finditer(body))
        for i, m in enumerate(markers):
            if m[1] in fields or m[1] in opts:
                raise ValueError(f"{m[1]}: appears twice. Put everything for it under one {m[1]}:.")
            fields[m[1]] = body[m.end() : markers[i + 1].start() if i + 1 < len(markers) else None].strip()
    return verb, dict(args=args, body=body.strip(), **fields, **opts)


_DECISION = re.compile(
    r"^(?=track[ \t]+open\b|track[ \t]+(?:plan|assign|bridge|target|verdict|close)[ \t]+\S|antibody[ \t]+(?:present|opsonize|remember|pass|challenge)\b|state[ \t]*:?[ \t]*$"
    r"|disposition[ \t]+\S+[ \t]+(?:open|resolved|superseded|duplicate|blocked|reopened)\b"
    r"|verify[ \t]+L\d+[ \t]+--against\b)",
    re.M,
)


_JUDGED = re.compile(
    r"(track[ \t]+(?:close[ \t]+T\d+[:,]?[ \t]+duplicate(?:[ \t]+of)?[ \t]+T\d+"
    r"|(?:bridge|target|verdict)[ \t]+T\d+(?:[:,]?[ \t]+(?:untested|plausible|verified|refuted|promote|refine|pivot|retire))?))"
    r"\b[:,.]?(?=\s|$)(.*)", re.I)


def reason_below(head, body):
    """A reason written beside a track decision is the same reason as one written below it."""
    m = _JUDGED.fullmatch(head)
    if not m or m[2].strip().startswith("--"):
        return head, body
    command = re.sub(r"[:,]|(?<=duplicate)[ \t]+of\b", "", m[1], flags=re.I)
    beside = m[2].strip()
    cited = re.match(r"(?:[\s,\[]*[LMQ]\d+\b\]?)*", beside, re.I)[0]
    rest = beside[len(cited):]
    # Unbracketed references may open the sentence: "retire M89 and L27 show..."
    said = rest.lstrip(" \t:;,.\u2014\u2013-") if not cited or cited.startswith("[") or rest[:1] in ":;." else beside
    head = " ".join([command, *re.findall(r"[LMQ]\d+", cited, re.I)])
    return head, "\n".join(x for x in (said if rest.strip() else "", body) if x.strip())


def separate(block):
    """Several track, antibody or queue decisions written in one block are each a command."""
    if not _DECISION.match(block):
        return [block]
    return [part.strip() for part in _DECISION.split(block) if part.strip()]


def extract(raw):
    plain, blocks = db.extract_blocks(raw)
    return plain, [part for block in blocks for part in separate(block)]


_DISPOSITION = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?`?disposition[ \t]+(\S+)[ \t]+(open|resolved|superseded|duplicate|blocked|reopened)\b([^\n]*)"
    r"((?:\n(?![ \t]*(?:\n|```|(?:[-*][ \t]+)?`?disposition\b))[^\n]+)*)",
    re.M | re.I,
)
_CITED = re.compile(r"(?:[\s,`\u2013-]|and\b|[LMQT]\d+\b|[0-9a-f]{24}\b)*", re.I)


def curation(plain, blocks):
    """The Synthesizer's queue decisions count wherever it writes them, several to a block or outside one."""
    fenced = re.compile(r"^```\w*[ \t]*\n((?:track[ \t]+(?:open|plan|assign|bridge|target|close)|verify[ \t]+L\d+[ \t]+--against)\b.*?)\n```[ \t]*$", re.M | re.S)
    found = [part for m in fenced.finditer(plain) for part in separate(m[1].strip())]
    plain = fenced.sub("", plain)

    def take(m):
        cited = _CITED.match(m[3])
        refs = re.findall(r"[LMQT]\d+|[0-9a-f]{24}", cited[0], re.I)
        reason = (m[3][cited.end():].strip(" `:.\u2014-") + "\n" + m[4].strip()).strip()
        found.append(" ".join(["disposition", m[1], m[2].lower(), *refs]) + "\n" + reason)
        return ""

    kept = [b for b in blocks if not _DISPOSITION.match(b)]
    for b in blocks:
        if _DISPOSITION.match(b):
            _DISPOSITION.sub(take, b)
    plain = _DISPOSITION.sub(take, plain)
    return re.sub(r"^```\w*[ \t]*\n\s*^```[ \t]*$", "", plain, flags=re.M).strip(), kept + found


def guide(verb):
    if verb == "disposition":
        return prompt_text.load("hybrid/network#dispositions")
    if verb in ("track", "tracks"):
        return prompt_text.load("hybrid/network#tracks")
    if verb in ("antibody", "antibodies", "immune"):
        return prompt_text.load("hybrid/immune")
    if verb == "connect":
        return prompt_text.load("hybrid/watch#synthesizer")
    if verb == "listen":
        return prompt_text.load("hybrid/network#operations") + "\n" + prompt_text.load("hybrid/network#settled")
    if verb in network.ACTIONS | network.QUERIES:
        return prompt_text.load("hybrid/network#operations")
    if verb in ("mail", "context"):
        return prompt_text.load("hybrid/help#lookups")
    if verb in ("allocator", "orchestrator"):
        return prompt_text.load("hybrid/orchestrator")
    topic = {
        "verify": "verify",
        "adversarial": "verify",
        "project": "start",
        "investigation": "start",
        "thread": "thread",
        "prove": "consult",
        "paper": "consult",
        "start": "start",
        "milestone": "records",
        "propose": "records",
        "assume": "assume",
    }
    section = topic.get(verb, "consult" if verb in PRIVATE else "records" if verb in RECORD else "board")
    return prompt_text.load("hybrid/help#" + section) if verb else prompt_text.load("hybrid/handbook")


def lookup(out, cfg, actor, verb, args):
    if verb in network.QUERIES:
        return network.query(out, verb, args)
    if verb == "help":
        return guide(args[0] if args else "")
    if verb == "state_of_proof":
        return question_queue.read_state(out)
    if verb == "questions":
        from hybrid import initiative
        return initiative.catalogue(out, board.read_all(out))
    if verb == "tracks":
        return track_store.views(out, cfg=cfg)
    if verb == "antibodies":
        scan = immune_store.danger_scan(out, cfg=cfg)
        return dict(
            antibodies=scan["antibodies"],
            opsonizations=scan["opsonizations"],
            danger=[
                {k: a[k] for k in ("target", "kind", "danger", "threshold", "stage", "anergic", "presentations", "matched_antibodies")}
                for a in scan["assessments"][:12]
            ],
        )
    if verb == "petri":
        if args and petri_store.clean_id(args[0]):
            return petri_store.get_specimen(out, args[0]) or {"error": f"Unknown specimen {args[0]}."}
        return petri_store.all_specimens(out)
    if verb == "who":
        return dict(
            methodologists=method_watch.seats(cfg),
            roles=dialogue.specialties(cfg, out),
            addresses={a:v for a,v in assignment_directory.describe(out).items()
                       if settings.research_mode(cfg) != "hybrid" or board.hybrid_handle(a)==a},
            roster=[r for r in db.rows(out, "roster")
                    if settings.research_mode(cfg) != "hybrid" or r["role"] not in board.HYBRID_ALIASES],
            family=[r for r in network.family_roster(out)
                    if settings.research_mode(cfg) != "hybrid" or r["role"] not in board.HYBRID_ALIASES],
            human=db.profile(out, cfg),
        )
    if verb == "projects":
        return [
            dict(
                project=p.name,
                question=sp.read(p / "problem.tex"),
                children=[{k: r.get(k) for k in ("id", "theorem", "report", "state", "mode")} for r in sp.requests(p)],
            )
            for p in knowledge.visible(out)
        ]
    if verb == "history":
        if args and args[0].startswith("family/"):
            person = args[0][7:]
            seats = {(r["project"], r["seat"]) for r in network.family_roster(out) if r["identity"] == person}
            return [
                dict(r, project=p.name)
                for p in knowledge.visible(out)
                for r in db.rows(p, "pages")
                if (p.name, r["seat"]) in seats
            ]
        return [
            r
            for r in db.rows(out, "pages")
            if r["seat"] == (args[0].lstrip("@") if args else actor) or (args and r["address"] == args[0].lstrip("@"))
        ]
    if verb == "status":
        if not args:
            return settings_view(out, cfg)
        return [
            dict(
                id=r["id"],
                state=r["state"],
                reason=r.get("reason"),
                kind=r["kind"],
                revision=r["revision"],
                question=r["data"].get("question") if r["kind"] == "investigation" else None,
            )
            for r in db.rows(out)
            if not args or r["id"] in args
        ]
    if verb == "graph":
        return [item for item in knowledge.records(out) if item["kind"] == "dependencies"]
    if verb == "knowledge":
        if not args:
            return knowledge.recent(out, 12)
        if args[:1] == ["history"]:
            name = args[-1]
            return [
                v
                for p in knowledge.visible(out)
                for v in db.rows(p, "versions")
                if name in (v["id"], p.name + "/" + v["id"])
            ]
        return knowledge.search(out, " ".join(args[1:] if args[:1] == ["search"] else args))
    posts = board.read_all(out)
    if args[:1] == ["thread"]:
        ids = {int(args[-1].lstrip("#TM"))}
        for m in posts:
            if m["reply_to"] in ids:
                ids.add(m["id"])
        return [signed(m) for m in posts if m["id"] in ids]
    if args[:1] == ["search"]:
        return [signed(m) for m in posts if " ".join(args[1:]).casefold() in m["text"].casefold()]
    return [signed(m) for m in posts[-40:]]


# Compact turns and retries find these markers; edit the prompt files freely, not these.
QUESTION = "# The question\n"
ANSWERS = "\n\n# What answers it and when to stop\n"
INTERNAL = {"chair_dispatch", "line", "execution", "delivery", "message", "message_from", "events", "receipt"}


def refusals(turn):
    return [(e["command"] + ": " if e.get("command") else "") + e["error"] for e in turn.get("effects") or () if e.get("error")]


UNUSED_REPORTS = 6


def unused_reports(out, state_brief):
    """Explorers' reports that the last synthesis could have used and nothing has cited, newest last."""
    from shared import lemma_bank, provider_sessions
    read = question_queue.last_read(db.read(out, "account"))
    messages = board.read_all(out)
    texts = [state_brief or "", json.dumps(lemma_bank.load(out), default=str)]
    texts += [str(t.get("plan") or "") for t in track_store.all_tracks(out)]
    cited = set(re.findall(r"\bM\d+\b", " ".join(texts)))
    for m in messages:
        cited |= set(re.findall(r"\bM\d+\b", m["text"])) - {"M" + str(m["id"])}
        cited |= {str(r) for r in m.get("refs") or ()}
    refs = {j["report_ref"]: float(j.get("finished") or 0) for j in db.rows(out) if j.get("report_ref") and not j.get("watch")}
    return [dict(report="M" + str(m["id"]), author=m["from"], text=m["text"][:1200]) for m in messages
            if "M" + str(m["id"]) in refs and "M" + str(m["id"]) not in cited
            and refs["M" + str(m["id"])] <= read][-UNUSED_REPORTS:]


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items() if k not in INTERNAL and v not in (None, "", [], {})}
    if isinstance(value, list):
        return [clean(v) for v in value]
    return value


def sections(material):
    """Labelled material: text stays text, records stay compact JSON."""
    parts = []
    for key_name, value in clean(material).items():
        if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
            value = "\n".join(value)
        body = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
        parts.append(f"## {key_name.replace('_', ' ').capitalize()}\n{body}")
    return "\n\n".join(parts)


def assemble(role, question, material, reference, private=False, asker=None, watch=False):
    """One renderer for initial turns, isolated readings and restarts."""
    role = role_key(role)
    header = prompt_text.standing(role)
    if role == "panel":
        header += "\n" + prompt_text.load("hybrid/questions#panel_private" if private else "hybrid/questions#panel_public")
        header += "\n" + prompt_text.load("hybrid/questions#panel_turn")
    elif role == "literature_survey":
        header += "\n" + prompt_text.load("hybrid/questions#survey_turn")
    if private:
        data = json.dumps(material, ensure_ascii=False, default=str)
        result = f"{QUESTION}{header}\n{question}\n{data}{ANSWERS}" + prompt_text.load("hybrid/questions#review")
    else:
        asked = f"{asker}: {question}\n\n" if asker and question else f"{question}\n\n" if question else ""
        answer = "return_orchestrator" if role == "orchestrator" else "return"
        watched = "hybrid/watch#" + ("immune-visit" if role == "immune" else "return")
        result = (
            f"{QUESTION}{asked}## Standing questions\nYour standing question: {header}\n\n{sections(material)}{ANSWERS}"
            + prompt_text.load(watched if watch else "hybrid/questions#" + answer)
        )
    return family_chair.without_meters(result + "\n\n# Reference\n" + reference)


def role_key(role):
    return prompt_text.question_role(role)


def settings_view(out, cfg):
    parent = db.root(out)
    source = cfg if parent == Path(out).resolve() else family_chair.config_for(parent)
    return dict(
        limit=settings.parallel(source)["max_concurrent_agents"],
        queued_calls=len(list((parent / "research" / ".capacity").glob("*.ticket"))),
        current=[
            dict(id=r["id"], state=r["state"], kind=r["kind"], who=r["target"], question=r["data"].get("question"))
            for r in db.current_jobs(out, cfg)
            if r["state"] not in db.FINAL
        ],
    )


def sender(handle):
    """Who wrote this. An agent's message must never read as the human director's word."""
    if handle == "human":
        return "the human director"
    if handle in ("orchestrator", "harness"):
        return "the Harness, an automatic notice"
    return f"@{board.public_handle(handle)}, a fellow agent and not the human director"


def signed(m):
    """A message as agents read it: who sent it in words, and the addresses they can use."""
    return dict(m, **({"from": sender(m["from"])} if m.get("from") else {}),
                **({"to": [board.public_handle(h) for h in m["to"]]} if m.get("to") else {}))


def mailbox(out, row, args=(), since=None):
    """Newest page plus an exclusive ID cursor. New arrivals cannot shift an older page."""
    before = None
    if args:
        if len(args) != 2 or args[0] != "before" or not re.fullmatch(r"M?[1-9]\d*", args[1]):
            raise ValueError("Expected mail or mail before M123.")
        before = int(args[1].lstrip("M"))
    messages = board.read_all(out)
    names = {row["target"], row["role"]}
    aliases = "synthesizer" in names and db.read(out, "sitting").get("mode", "hybrid") == "hybrid"
    posts = [m for m in messages if (before is None or m["id"] < before)
             and (names.intersection(m["to"]) or aliases
                  and any(board.hybrid_handle(addr)=="synthesizer" for addr in m["to"]))]
    fresh = [m for m in posts if since is not None and m["id"] > since]
    posts = posts[: len(posts) - len(fresh)]
    page = posts[-30:]
    result = dict(
        mail=page,
        earlier=len(posts) - len(page),
        older=f"mail before M{page[0]['id']}" if len(posts) > len(page) else None,
    )
    if since is not None:
        result["new"] = [dict(m, receipt=db.read(out, db.receipt(m["id"], row["target"])).get("state")) for m in fresh]
    return result


def mail(out, row):
    return mailbox(out, row)["mail"]


def _hybrid_programme_snapshot(out, cfg, folder, n):
    """Lightweight Hybrid-native programme view (no Tight/Loose monolith imports)."""
    history = [sp.read_object(folder / f"{i}.json") for i in range(max(1, n - 6), n)]
    prior = [
        {k: record.get(k) for k in ("number", "action", "reason", "memo", "agent", "return_when", "panel")}
        for record in history
    ]
    return dict(
        theorem=sp.read(Path(out, "problem.tex")),
        brief=board.brief(out),
        branch_capacity=settings.parallel(cfg)["max_concurrent_agents"],
        teacher=family_chair.child_briefs(out)[:3],
        recent=knowledge.recent(out, 4),
        roles=[h for h in dialogue.eligible(cfg, out) if h != "strategist"],
        addresses={a:v for a,v in assignment_directory.describe(out).items()
                   if settings.research_mode(cfg) != "hybrid" or board.hybrid_handle(a)==a},
        board=board.format_messages([m for m in board.read_all(out) if not (m.get("context") or {}).get("wrap_up")][-8:]),
        directed=board.directed_focus(out, "strategist"),
        previous=prior,
        last_result=history[-1].get("result")
        if history and history[-1].get("action") not in ("inspect", "propose", "pipeline")
        else None,
        seminar_enabled=settings.research(cfg, out)["seminar"],
        action_number=n,
        journal="research/hybrid/<number>.json",
        next_assignment_suffix=f"_j{n}",
    )


def context(out, cfg, row, args):
    """Public reference material for this seat. Private reviews bypass this interface."""
    if list(args) == ["review"] and row.get("watch") == "methodologist":
        return dict(
            theorem=sp.read(Path(out, "problem.tex")),
            brief=board.brief(out),
            evidence=row["data"].get("evidence", []),
            sources=row["data"].get("sources", []),
        )
    if list(args) == ["handoff"]:
        return db.read(out, "opening-released").get("handoff", "")
    if list(args) in (["synthesizer"], ["teacher"]):
        return db.read(out, "account")
    if list(args) == ["recent"]:
        return knowledge.recent(out, 4)
    if row["role"] != "strategist":
        raise ValueError("Available here: context teacher, context recent, context handoff.")
    if list(args) == ["family"]:
        return [
            dict(project=p.name, **{k: v for k, v in db.overview(p, cfg, include_profile=False).items() if k in ("work", "capacity", "colleagues")})
            for p in knowledge.visible(out)
            if p == Path(out).resolve() or db.root(out) == Path(out).resolve()
        ]
    if knowledge.independent(out):
        raise ValueError("Independent inquiry has local evidence only.")
    programme = dict(_hybrid_programme_snapshot(out, cfg, db.folder(out), row["number"]))
    programme.pop("resources", None)
    programme["child_briefs"] = programme.pop("teacher", [])
    if not args:
        return sorted(set(programme) | {"family", "synthesizer", "recent"})
    if len(args) != 1 or args[0] not in programme:
        raise ValueError("Use context for the programme index.")
    return programme[args[0]]


def prompt(out, cfg, row):
    role = row["role"]
    data = row["data"]
    theorem = sp.read(Path(out, "problem.tex"))
    question = data.get("question") or data.get("body") or ""
    inputs = {
        k: v
        for k, v in data.items()
        if k not in ("question", "delivery", "args") and not (k == "body" and (v == question or parse_fields(v, data)))
    }
    if data.get("retrospective") and row.get("watch") == "synthesizer":
        return assemble("synthesizer", "Read the archived sources.", inputs,
                        prompt_text.load("hybrid/watch#retrospective"), watch=True)
    if row.get("comparisons"):
        inputs["comparisons"] = row["comparisons"]
    if data.get("sample"):
        inputs["sample"] = [
            {
                k: q[k]
                for k in (
                    "source", "author", "why", "sources", "conditions", "evidence",
                    "connection", "related_track", "recommendations", "previous_reports", "active_neighbors", "pheromone", "track_tension",
                )
                if q.get(k)
            }
            for q in data["sample"]
        ]
    identity = next((r for r in db.rows(out, "roster") if r["seat"] == row["seat"]), {})
    if identity.get("specialty"):
        inputs["specialty"] = identity["specialty"]
    if identity.get("origin"):
        inputs["handoff"] = dict(origin=identity["origin"], history="history family/" + identity["identity"])
    if row.get("kind") == "investigation" or role in ("synthesizer", "teacher"):
        from hybrid import initiative
        inputs["colleagues"] = initiative.connections(out, row, question)
    inbox = mailbox(out, row)
    profile = db.profile(out, cfg)
    state_brief = question_queue.read_state(out)
    material = dict(
        theorem=theorem,
        brief=board.brief(out),
        inputs=inputs,
        latest=row.get("answers"),
        continuation=row.get("continuation"),
        project=Path(out).name,
        human=profile,
    )
    independent_start = (data.get("perspective") == "alternative" and not row.get("conversation")
                         and row["kind"] == "investigation" and not data.get("returning"))
    if independent_start:
        from shared import lemma_bank
        # The prevailing plan is accessible on demand. Keep evidence and corrections in view.
        facts = lemma_bank.load(out)
        material["established"] = {c["id"]:c["statement"] for c in facts if c["status"]=="verified"}
        material["corrections"] = {c["id"]:[c["statement"],c.get("note")] for c in facts
                                   if c["status"]=="refuted" or c["status"]=="proposed" and c.get("note")}
        material["known_failures"] = immune_store.digest(out)
    elif state_brief and role not in ("synthesizer", "teacher"):
        material["state_of_proof"] = state_brief
        question_queue.record_state_read(out, row["target"])
    if (not row.get("watch") or role in track_store.CURATORS) and role != "strategist" and not row.get("conversation"):
        before = [r for r in db.rows(out) if r.get("target") == row["target"] and r["id"] != row["id"] and r.get("conversation")]
        if before and (missed := refusals(max(before, key=lambda r: r.get("started") or r["created"])["conversation"][-1])):
            material["refused_last_time"] = missed
    if not independent_start and (needed := assumptions.digest(out)):
        material["assumed_not_proved"] = needed
    if inbox["mail"]:
        material["mail"] = dict(latest=inbox["mail"][-1]["id"], count=len(inbox["mail"]) + inbox["earlier"])
    human = next(
        (
            m
            for m in reversed(board.read_all(out))
            if m["from"] == "human"
            and (row["target"] in m["to"] or role in m["to"])
            and not m["context"].get("wrap_up")
            and not m["context"].get("contribute")
            and m["type"] != "event"
        ),
        None,
    )
    if human and human["text"] != question and not any(e.get("message") == human for e in data.get("events", [])):
        material["last_director_post"] = dict(id=human["id"], text=human["text"])
    prior = row.get("conversation", [])[-4:]
    if prior:
        material["prior"] = [dict(item) for item in prior]
        if material["latest"] and material["prior"][-1].get("effects") == material["latest"]:
            material["prior"][-1].pop("effects")
    mode = settings.research_mode(cfg)
    is_worker = role not in ("strategist", "synthesizer", "teacher", "methodologist")
    workspace_path = str(db.worker_workspace(out, row, create=False)) if (mode == "hybrid" and is_worker) else str(out)
    reference = [
        prompt_text.load(
            "hybrid/opening#coordinator" if mode == "hybrid" and not is_worker else "hybrid/opening#colleague",
            address=board.public_handle(row["target"]),
            seat=row["seat"],
            mode=mode.title(),
            workspace=workspace_path,
            project_root=str(out),
        )
    ]
    if independent_start:
        reference.append(prompt_text.load("hybrid/opening#alternative"))
    if data.get("sample"):
        reference.append(prompt_text.load("hybrid/opening#initiative"))
    if is_worker and not row.get("watch") and not independent_start:
        near = {data.get("track")} | {q.get("track") for q in data.get("sample") or ()}
        if stuck := {tid: found for tid, found in immune_store.matched_patterns(out).items() if tid in near}:
            inputs["failure_patterns"] = stuck
            reference.append(prompt_text.load("hybrid/opening#failure-pattern"))
    if row.get("kind") == "investigation":
        steps = {q["track"] for q in data.get("sample") or () if q.get("standing") and q.get("track") and not q.get("mutate") and not q.get("apart")}
        steps |= {data["track"]} if data.get("missing-step") else set()
        mutates = {q["track"] for q in data.get("sample") or () if q.get("mutate") and q.get("track")}
        taken_up = steps
        steps = [t for t in (track_store.get(out, tid) for tid in sorted(steps | mutates)) if t]
        if steps and not independent_start:
            jobs_now = db.rows(out)
            all_tracks = track_store.all_tracks(out)
            inputs["missing_step"] = [dict(track=t["id"], target=t["target"], plan=t.get("plan") or "",
                                           **({"fuller_plan": kept} if (kept := track_store.fuller_plan(t, all_tracks)) else {}),
                                           reports=track_store.step_state(t, jobs_now)["reports"]) for t in steps]
            if taken_up:
                reference.append(prompt_text.load("hybrid/opening#missing-step"))
        if mutates and not independent_start:
            if tried := [a for t in steps if t["id"] in mutates for a in track_store.approaches_tried(t, db.rows(out))]:
                inputs["approaches_tried"] = tried
            reference.append(prompt_text.load("hybrid/opening#mutate-guide"))
        if any(q.get("apart") for q in data.get("sample") or ()) and not independent_start:
            reference.append(prompt_text.load("hybrid/opening#assumed"))
        if (buds := [q["bud"] for q in data.get("sample") or () if q.get("bud")]) and not independent_start:
            inputs["attempts_so_far"] = {lid: assumptions.tried(db.rows(out), lid) for lid in buds}
            reference.append(prompt_text.load("hybrid/opening#bud-guide", ref=buds[0]))
        if any(q.get("whole") for q in data.get("sample") or ()) and not independent_start:
            from shared import lemma_bank
            inputs["verified"] = {c["id"]: c["statement"] for c in lemma_bank.load(out) if c["status"] == "verified"}
            if so_far := assumptions.drafts_markdown(out):
                inputs["whole_proof_so_far"] = so_far
        if data.get("founding") and not independent_start:
            reference.append(prompt_text.load("hybrid/opening#founding", track=data["track"]))
        petri_digest = petri_store.digest(out)
        if petri_digest and not independent_start:
            inputs["petri_specimens"] = petri_digest
        if data.get("returning") and not data.get("founding"):
            reference.append(prompt_text.load("hybrid/opening#returning", report=data["returning"]))
        if data.get("daughter") and not independent_start:
            reference.append(prompt_text.load("hybrid/opening#daughter", parent=data["daughter"]))
        elif any(q.get("active_neighbors") for q in data.get("sample") or ()):
            reference.append(prompt_text.load("hybrid/opening#beside"))
    if row.get("kind") == "investigation" and mode == "hybrid" and role != "immune" and not data.get("track") and not data.get("opening_peer") and not knowledge.independent(out):
        seeking = any(q.get("theorem") for q in data.get("sample") or ())
        if seeking:
            reference.append(prompt_text.load("hybrid/opening#route"))
        elif not any(q.get("connection") or q.get("whole") or q.get("assumed") or q.get("bud") for q in data.get("sample",[])):
            reference.append(prompt_text.load("hybrid/opening#unattached"))
    if any(q.get("connection") for q in data.get("sample",[])):
        reference.append(prompt_text.load("hybrid/opening#revisit"))
    if role in ("synthesizer", "teacher"):
        reference.append(prompt_text.load("hybrid/network#dispositions"))
    if knowledge.independent(out):
        reference.append(prompt_text.load("hybrid/network#sealed"))
    if profile.get("available"):
        reference.append(prompt_text.load("hybrid/help#human"))
    if mode != "hybrid":
        reference.append(
            prompt_text.load("hybrid/help#leadership", leader="the Tight pipeline" if mode == "tight" else "one Loose Key Prover")
        )
    if role in roles.PROVERS:
        focused = not settings.research(cfg, out)["prover_residency"]
        reference.append(prompt_text.load("hybrid/opening#focused" if focused else "hybrid/opening#residency"))
    if role == "strategist" and not previous_sitting(out, row) and db.read(out, "migration"):
        material["previous_handoffs"] = [
            dict(id=m["id"], author=m["from"], text=m["text"])
            for m in board.read_all(out)
            if m["type"] == "answer" or board.address(m["from"])
        ][-3:]
    if role == "strategist":
        material["changed"] = changes(out, row)
        material["action_number"] = row["number"]
        material["methodologist_follow_up"] = method_watch.advice_outcomes(
            board.read_all(out), db.current_jobs(out, cfg), db.rows(out, "tracks"), viewer=row["target"])
        open_q = question_queue.open_queue(out)
        if open_q:
            material["open_queue"] = [{k: q[k] for k in ("id", "track", "question", "depends", "priority") if q.get(k)} for q in open_q[:12]]
        track_views = track_store.views(out, cfg=cfg)
        if track_views:
            material["tracks"] = track_views
            from hybrid import initiative
            material["attention"] = initiative.attention(out, db.rows(out))
        ab_digest = immune_store.digest(out)
        if ab_digest:
            material["memory_antibodies"] = ab_digest
        ops = immune_store.all_opsonizations(out)
        if ops:
            material["active_opsonizations"] = ops[-8:]
        if data.get("question") == "Opening sitting":
            opened = db.read(out, "opening-released")
            if opened:
                material["opening_researchers"] = opened["peers"]
                material["readings"] = opened["panel"]
                material["survey"] = opened.get("survey")
                material["handoff"] = opened.get("handoff")
        if change := teacher_change(out, row):
            material["synthesizer_account"] = change
        reference.append(prompt_text.load("hybrid/opening#orchestrator"))
    elif row.get("watch"):
        watch_kind = row["watch"]
        if watch_kind == "immune":
            reference.append(prompt_text.load("hybrid/immune"))
            material["memory_antibodies"] = immune_store.all_antibodies(out)
            material["active_opsonizations"] = immune_store.all_opsonizations(out)
            circling = {t["target"]: t["circling"] for e in data.get("evidence") or () if isinstance(e, dict)
                        for t in e.get("targets") or () if t.get("circling")}
            if circling:
                work = {j["id"]: j for j in db.rows(out)}
                def before(tid, since):
                    """What the step was called when Immune last looked, if someone has reworded it since."""
                    was = next((h["previous"] for h in (track_store.get(out, tid) or {}).get("history") or ()
                                if h.get("previous") and h["ts"] > since), None)
                    return {"before": {k: was[k] for k in ("target", "plan") if was.get(k)}} if was else {}
                material["circling"] = [dict(track=tid, attempts=c["attempts"], **before(tid, c["since"]),
                                             reports=[dict(report=work[i].get("report_ref", ""), author=work[i]["target"],
                                                           text=str(work[i].get("result"))[:4000]) for i in c["work"] if i in work])
                                        for tid, c in circling.items()]
                material["unused_reports"] = unused_reports(out, state_brief)
            if matched := immune_store.matched_patterns(out):
                material["failure_patterns"] = matched
            material["tracks"] = track_store.views(out, cfg=cfg)
        else:
            section = "synthesizer" if watch_kind in ("synthesizer", "teacher", "connector", "cartographer", "extractor") else watch_kind
            try:
                reference.append(prompt_text.load("hybrid/watch#" + section))
            except (KeyError, ValueError):
                reference.append(prompt_text.load("hybrid/watch#synthesizer"))
        if watch_kind == "methodologist":
            method_watch.compact_review(out, cfg, row, material)
            reference.append(prompt_text.load("hybrid/network#compact"))
            material["personal_listeners"] = [
                {k: r[k] for k in ("revision", "trigger", "target", "text", "unless_peer") if k in r}
                for r in network_events.records(out)
                if r["kind"] == "listen" and r["author"] == row["target"] and r["active"]
            ]
            reference.append(prompt_text.load("hybrid/watch#follow-up"))
        if watch_kind in ("synthesizer", "teacher"):
            if untested := track_store.untested_bridges(out):
                material["untested_bridges"] = untested
            last_read = question_queue.last_read(db.read(out, "account"))
            # Everything finished since it last read, not only what was labelled as an attempt on a missing step.
            finished = sorted((j for j in db.rows(out) if j.get("report_ref") and not j.get("watch") and not j.get("declined")
                               and float(j.get("finished") or 0) > last_read), key=lambda j: j["finished"])
            material["new_reports"] = [dict(report=j["report_ref"], by=j["target"], text=str(j.get("result"))[:4000],
                                            **({"attempt_on_step_of": tried} if (tried := sorted(track_store.step_tracks(j))) else {}))
                                       for j in finished[-NEW_REPORTS:]]
            material["earlier_new_reports"] = [j["report_ref"] for j in finished[:-NEW_REPORTS]]
    if role in ("synthesizer", "teacher"):
        # It has no tools, so it needs the field in front of it whenever it works, also when a colleague asks something.
        from hybrid import initiative
        from shared import lemma_bank
        material.update(initiative.recommendation_context(out, cfg, "synthesizer"))
        if matched := immune_store.matched_patterns(out):
            material["failure_patterns"] = matched
        account = db.read(out, "account")
        material["previous_state"] = state_brief or account
        material["notes_since_account"] = [n for n in question_queue.notes(out, account) if n != account.get("latest")]
        if account.get("summary") and question_queue.last_read(account) <= account["summary_at"]:
            material["left_out"] = account.get("left_out")  # Shown once, right after the rewrite.
        # Curators can reconcile a Board result even when its Bank ID never appeared in the prose.
        current = lemma_bank.load(out)
        cited = set(re.findall(r"\bL[1-9]\d*\b", question_queue._strip_tracks_block(state_brief) + "\n" + question))
        seen = {lid: status for status in ("verified", "refuted")
                for lid in account.get(status + "_snapshot", ())}
        recent = {c["id"] for c in current[-6:]}
        material["bank_reconciliation"] = [
            {k: c[k] for k in ("id","statement","status","depends") if c.get(k)}
            for c in current if (c["id"] in cited or
                seen.get(c["id"], "pending") != (c["status"] if c["status"] in ("verified","refuted") else "pending") or
                c["id"] in recent)
        ]
        material["tracks"] = track_store.views(out, cfg=cfg)
        material["memory_antibodies"] = immune_store.digest(out)
    if role in ("strategist", "methodologist"):
        reference.append(prompt_text.load("hybrid/watch#anomaly"))
    if role == "methodologist" and not row.get("watch"):
        material["review_history"] = method_watch.review_context(out, cfg, db.current_jobs(out, cfg), viewer=row["target"])
    asker = None
    if data.get("message_from") and data.get("message"):
        asker = f"From {sender(data['message_from'])} (M{data['message']})"
    elif row.get("kind") == "investigation" and row.get("actor") not in (None, "", "harness", "orchestrator", row.get("target")):
        asker = f"From {sender(row['actor'])}"
    return assemble(
        role_key(role),
        question if question != theorem else "",
        {k: v for k, v in material.items() if v},
        "\n".join(reference),
        asker=asker,
        watch=bool(row.get("watch")),
    )


def previous_sitting(out, row):
    return max(
        (r.get("started") or 0 for r in db.rows(out) if r.get("target") == "strategist" and r["id"] != row.get("id") and r.get("started")),
        default=0,
    )


def changes(out, row, limit=12):
    """One line per new result, question waiting on the Attention Allocator and @human message since its last sitting."""
    last = previous_sitting(out, row)
    posts = [m for m in board.read_all(out) if datetime.strptime(m["ts"], "%Y-%m-%d %H:%M:%S").timestamp() >= last and m["type"] != "event"]
    answered = {m.get("reply_to") for m in board.read_all(out) if m["from"] == "strategist"}
    lines = []
    for m in posts:
        text = " ".join(m["text"].split())
        text = text[:140] + ("…" if len(text) > 140 else "")
        mine = "strategist" in m["to"]
        if m["from"] == "human" and mine:
            lines.append(f"M{m['id']} @human: {text}")
        elif mine and m["type"] == "question" and m["id"] not in answered:
            lines.append(f"M{m['id']} @{board.public_handle(m['from'])} waits on you: {text}")
        elif m["type"] == "answer" or m["context"].get("research") or m["context"].get("record"):
            lines.append(f"M{m['id']} @{board.public_handle(m['from'])} reported: {text}")
    if len(lines) > limit:
        lines = lines[-limit:] + [f"…{len(lines) - limit} earlier: mail or board"]
    return lines


def teacher_change(out, row):
    """The Field Synthesizer's account only when it changed since the previous sitting or may be stale."""
    account = db.read(out, "account")
    last = previous_sitting(out, row)
    if not account or (not account.get("stale") and account.get("created", 0) <= last):
        return None
    text = account.get("statement", "")
    return dict(
        stale=bool(account.get("stale")),
        updated=account.get("created"),
        sources=len(account.get("sources", [])),
        inspect="context teacher",
        summary=text[:600] + ("…" if len(text) > 600 else ""),
        **({"warning": "A Bank entry it relied on was refuted or changed."} if account.get("stale") else {}),
    )


def parse_fields(body, data):
    if not isinstance(body, str) or not FIELDS.match(body):
        return False
    fields = list(FIELDS.finditer(body))
    return all(
        data.get(m[1]) == body[m.end() : fields[i + 1].start() if i + 1 < len(fields) else None].strip()
        for i, m in enumerate(fields)
    )


def legacy(raw, role):
    """Read older replies without accepting a caller-supplied status or identity."""
    commands_list = []
    for action in board.parse_response_posts(raw):
        if action.get("text"):
            commands_list.append("post " + " ".join(action.get("to") or []) + "\n" + action["text"])
    cleaned = board.strip_posts(raw).strip()
    match = re.fullmatch(r"```qed-([\w-]+)\s*\n(.*?)\n```", cleaned, re.S)
    try:
        data = json.loads(match[2] if match else cleaned)
    except ValueError:
        return cleaned, commands_list
    if not isinstance(data, dict):
        return cleaned, commands_list
    verb = match[1] if match else data.get("action") if role == "strategist" else None
    if not isinstance(verb, str):
        return cleaned, commands_list
    if verb in ("summon", "ping", "consult", "brief"):
        name = str(data.get("to", ""))
        if not re.fullmatch(r"@?\w+", name):
            return cleaned, commands_list
        command = "post " + name if verb == "brief" else "ask " + name + " --wait"
    elif verb in ("pollinate", "interview", "seminar"):
        command = "thread open " + ("pollination" if verb == "pollinate" else verb)
        data["agenda" if verb == "seminar" else "topic"] = data.get("question", "")
    elif verb == "independent":
        command = "strategize --independent"
    elif verb == "verify_memory":
        command = "verify " + str(data.get("verification_source", ""))
    elif verb in VERBS and verb != "anomaly-stop":
        command = verb
    else:
        return cleaned, commands_list
    fields = "\n".join(k + ": " + v for k, v in data.items() if isinstance(v, str) and FIELDS.fullmatch(k + ":"))
    body = (
        data.get("text")
        or (fields if verb not in ("pause", "summon", "consult", "ping") else "")
        or data.get("question")
        or data.get("reason", "")
    )
    return "", commands_list + [command + "\n" + str(body)]
