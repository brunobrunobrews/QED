"""Read-only Activity labels for saved research jobs, including pre-upgrade runs."""
from collections import Counter
import re

import agents_panel
from shared import board
from hybrid import commands as hybrid_commands
from shared import subprojects

WATCH = {"methodologist": "Research efficiency review", "teacher": "Knowledge synthesis", "connector": "Cross-route connections",
         "cartographer": "Dependency analysis", "extractor": "Evidence extraction",
         "strategy": "Independent strategy review"}
DECISIONS = {"start": "Start", "summon": "Summon", "prioritize": "Prioritize",
             "redirect": "Redirect", "invite": "Invite", "pause": "Pause",
             "submit": "Submit", "post": "Post", "reply": "Reply", "send": "Send",
             "brief": "Brief", "interview": "Interview", "pollinate": "Pollinate",
             "seminar": "Seminar", "report": "Report", "abandon": "Abandon"}


def _job(folder, key):
    if not isinstance(key,str) or not re.fullmatch(r"I[a-f0-9]{24}", key):
        return {}
    path = folder / "jobs" / (key + ".json")
    if not path.resolve().is_relative_to(folder.resolve()):
        return {}
    return subprojects.read_object(path)


def _choices(folder, job):
    # Only show successful public verbs and the questions of linked public work.
    # Command arguments, tool output and private review packets stay private.
    choices = []
    for turn in job.get("conversation", []):
        for item in turn.get("effects", []):
            verb = item.get("action")
            if verb not in DECISIONS or "error" in item:
                continue
            value = item.get("result")
            value = value if isinstance(value, dict) else {}
            child = _job(folder, value.get("id"))
            choice = dict(label=DECISIONS[verb])
            if child and child.get("kind") not in hybrid_commands.PRIVATE:
                kind = child.get("kind", "").replace("_"," ")
                if kind and kind != "turn":
                    choice["label"] += " " + kind
                choice.update(target=child.get("target"), state=child.get("state"),
                              question=child.get("data", {}).get("question"))
            choices.append(choice)
    return choices


def describe(folder, row):
    kind = row["action"]
    if kind not in ("turn", "investigation"):
        return {}
    job = _job(folder, row.get("execution"))
    data = job.get("data", {})
    handle = row.get("agent") or job.get("target") or ""
    base = board.base_handle(handle)
    name = {**agents_panel.NAME, **agents_panel.HYBRID_NAME}.get(base, base.replace("_"," ").title()) or "Agent"
    if handle != base:
        name += " · @" + handle
    reason = row.get("reason")
    if reason in ("turn","Programme update","Opening sitting","idle","investigation"):
        reason = ""
    state = job.get("state")
    fields = dict(agent=name, state=state)
    watch = job.get("watch") or data.get("watch")
    if base == "strategist":
        choices = _choices(folder, job)
        if choices:
            counts = Counter(c["label"] for c in choices)
            title = " · ".join(label + (f" ×{count}" if count > 1 else "") for label,count in counts.items())
            reason = next((c["question"] for c in choices if c.get("question")), reason)
            fields["choices"] = choices
        elif job.get("end"):
            title = "Wait for " + str(job["end"])
        elif job.get("pause"):
            title = "Pause research"
            reason = job["pause"]
        elif row.get("done") and "end-sitting" in (row.get("result") or []):
            title = "Close sitting"
        else:
            title = "Open research" if row.get("question") == "Opening sitting" else "Review progress"
        if job.get("sitting"):
            fields["sitting"] = job["sitting"]
    elif kind == "reading":
        title = "Independent opening reading"
        reason = data.get("exposure","original").capitalize()
    elif kind == "investigation":
        title = "Choose a research question" if data.get("opening_peer") else "Investigation"
        reason = row.get("question") or reason
    elif watch or base in WATCH and not row.get("question"):
        title = WATCH.get(watch or base, "Evidence review")
        n = len(data.get("sources") or [])
        if n:
            title += f" · {n} source" + ("s" if n != 1 else "")
        result = row.get("result")
        if isinstance(result, str):
            text = result.strip().removeprefix("UPDATE").lstrip(" —\n")
            if text.startswith(("{", "[", "```")):
                sources = [s.rsplit("/",1)[-1].split("@")[0] for s in data.get("sources",[]) if isinstance(s,str)]
                reason = ", ".join(sources) or reason
            else:
                reason = text
    elif data.get("message"):
        title = "Respond to M" + str(data["message"])
    elif base == "methodologist":
        title = "Research efficiency"
    else:
        title = "Research request"
    fields.update(caption=title, preview=reason if isinstance(reason,str) else "")
    return fields
