"""Round scheduling and evidence-based exchange between proof strategies.

The durable state is the strategy checkpoint. Exchange records contain only
references to completed judge reports, frozen when a fresh plan is assigned.
"""
from __future__ import annotations

import json
import re


def enabled(config):
    import settings
    return settings.parallel(config)["cross_pollinate"]


def concrete(value):
    if not isinstance(value, str):
        return False
    text = value.strip(" \t\n.*_-[]").lower()
    return bool(text and not re.fullmatch(
        r"(?:none|n/?a|unknown|unclear|tbd|not (?:stated|provided|known|applicable)|"
        r"no (?:result|progress|gap|surviving result)|nothing(?: survived(?: verification)?)?)\b.*",
        text, re.S))


def reports(st):
    """Only complete, independent assessments can open an exchange."""
    result = {}
    for sid, entry in st["strategies"].items():
        if entry.get("status") == "abandoned":
            continue
        for j in reversed(entry.get("judgments", [])):
            if (j.get("verdict") in ("VIABLE", "BLOCKED", "REFUTED")
                    and concrete(j.get("strongest")) and concrete(j.get("gap"))
                    and st["assignments"].get(str(j["attempt"])) == sid):
                result[sid] = j
                break
    return result


def freeze(st, attempt, sid):
    ready = reports(st)
    peers = {other: j["attempt"] for other, j in ready.items()
             if other != sid and sid in ready}
    st.setdefault("exchanges", {}).setdefault(str(attempt), peers)


def family(route):
    return str(route.get("family") or route["id"]).strip().casefold()


def choose(st, ranked, preferred, keep, *, first_only, allow_new, allowance):
    """Rotate between mechanisms. A completed viable round can be picked
    up by any free branch. Never steal another branch's active checkpoint."""
    entries = st["strategies"]
    reserved = {q["strategy"] for q in st.get("steering", {}).values()}
    if keep in reserved:
        return None
    if keep and entries.get(keep, {}).get("status") == "active":
        entries[keep].update(status="viable", note="Ready for another round")
    ready = reports(st)
    candidates = []
    for route in ranked:
        sid = route["id"]
        entry = entries.get(sid, {})
        attempts = entry.get("attempts", [])
        status = entry.get("status", "untried")
        if sid in reserved or status not in ("untried", "viable"):
            continue
        if status == "viable" and allowance is not None and len(attempts) >= max(allowance, entry.get("manual_until", 0)):
            continue
        if (attempts and first_only) or (not attempts and not allow_new):
            continue
        # A specific reopening or delegation takes precedence. Otherwise
        # finish independent first passes before spending the spare plans.
        depth = len(attempts)
        paired = sid in ready and len(ready) >= 2
        same_family = sum(len(entries.get(r["id"], {}).get("attempts", [])) > depth
                          for r in ranked if family(r) == family(route))
        # Give a developed pair a second pass before asking for still
        # more routes. The caller reserves the remaining first-pass slots.
        priority = (not entry.get("revisit"), not (paired and depth == 1), depth,
                    sid != preferred, same_family, sid == keep)
        candidates.append((priority, route))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def section(st, attempt, routes, read_report):
    """Bound prompt size and favor different families. Reports are leads."""
    sid = st["assignments"].get(str(attempt))
    peers = st.get("exchanges", {}).get(str(attempt), {})
    entry = st["strategies"].get(sid, {})
    lines = ["## Route independence",
             "Develop this route independently. Use only its own history and the exchanges "
             "provided here. Do not look up other routes' plans, board discussions or scratch work."]
    if entry.get("transfer") and entry["transfer"].get("attempt") == attempt:
        t = entry["transfer"]
        lines.append(f"Chair's proposed transfer from {t['source']}: {t['mechanism']}\n"
                     f"First test: {t['test']}")
    if not peers:
        return "\n".join(lines)
    lines += ["## Cross-pollination after independent review",
              "These are leads, not established lemmas. Test a specific mechanism against your "
              "own gap. Check hypotheses and reprove any borrowed claim. Preserve your route's "
              "distinct approach. Explain in the plan which transfer works or why none does."]
    source = entry.get("transfer", {}).get("source")
    order = sorted(peers, key=lambda key: (key != source,
                   family(routes.get(key, {"id": key})) == family(routes[sid]), -peers[key]))
    for other in order[:4]:
        j = next((j for j in st["strategies"].get(other, {}).get("judgments", [])
                  if j["attempt"] == peers[other]), None)
        if j:
            j = read_report(other, j)
            lines.append(f"- {other} (qed:a{j['attempt']}, {j['verdict']}) "
                         f"Result: {j['strongest']}\n  Unresolved gap: {j['gap']}")
    return "\n".join(lines)


def review_batch(st, allowance, excluded, fresh):
    """One comparison for each new pair of reports, plus a final odd report.
    Do not repeat unchanged comparisons after a restart or a declined transfer."""
    ready = reports(st)
    if len(ready) < 2:
        return {}
    last = st.get("last_exchange_review", {})
    changed = [sid for sid, j in ready.items() if j["attempt"] != last.get(sid)]
    if len(changed) < (2 if fresh else 1):
        return {}
    targets = []
    for sid, j in ready.items():
        e = st["strategies"][sid]
        if (sid not in excluded and e.get("status") == "blocked" and j["verdict"] == "BLOCKED"
                and e["attempts"][-1] == j["attempt"]
                and (allowance is None or len(e["attempts"]) < max(allowance, e.get("manual_until", 0)))):
            targets.append(sid)
    if not targets:
        return {}
    return dict(reports=ready, targets=targets, changed=changed)


def review_prompt(batch, routes, read_report):
    rows = []
    for sid, j in batch["reports"].items():
        j = read_report(sid, j)
        route = routes.get(sid, {})
        rows.append(dict(id=sid, family=route.get("family"), idea=str(route.get("core_idea", ""))[:240],
                         attempt=j["attempt"], verdict=j["verdict"], result=j["strongest"],
                         gap=j["gap"], reopen_if=j.get("reopen_if")))
    return (
        "Compare independent proof routes before adding any new strategy. Use only the supplied "
        "judge reports as evidence. Pick at most one blocked target where a DIFFERENT route's "
        "concrete result supplies a materially new mechanism for its exact gap. Prefer incompatible "
        "families. Name the necessary hypotheses and a falsifiable first test. A failed route's "
        "surviving observation is a lead only. Never import its failed assumption. Do not merely "
        "retry, invent a strategy ID, write files, or delegate. If no credible transfer exists, "
        'reply with {}. Otherwise return only JSON {"target":"ST1","source":"ST2",'
        '"mechanism":"...","test":"..."}. At least one of source or target must have new evidence.'
        f"\nAllowed targets: {batch['targets']}\nNew evidence: {batch['changed']}\n"
        + json.dumps(rows, ensure_ascii=False))


def decision(reply, batch):
    text = (reply or "").strip()
    match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.S | re.I)
    try:
        data = json.loads(match[1] if match else text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    target, source = data.get("target"), data.get("source")
    if (target not in batch["targets"] or not isinstance(source, str)
            or source not in batch["reports"] or target == source
            or not any(s in batch["changed"] for s in (target, source))
            or not all(concrete(data.get(k)) for k in ("mechanism", "test"))):
        return None
    return {k: data[k] for k in ("target", "source", "mechanism", "test")}
