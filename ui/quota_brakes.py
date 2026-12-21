"""Weekly remaining-quota brakes for a Harness project and its attached children."""
from pathlib import Path
import sys

_CODE_DIR = str(Path(__file__).resolve().parents[1] / "code")
if _CODE_DIR not in sys.path:
    sys.path.insert(0, _CODE_DIR)

from kernel.brakes import CodexMeter, _codex, _valid, _weekly, readings, rules  # noqa: E402,F401
import projects  # noqa: E402
import subproject_manager as manager  # noqa: E402


def tree_root(path):
    seen = set()
    while path not in seen:
        seen.add(path)
        parent, _ = manager.parent_request(path, waiting_only=False)
        if not parent:
            break
        path = parent
    return path


def assigned(quick):
    return {str(quick[k[:-9] + "_provider"]) + "/" + v: quick[k[:-9]]
            for k, v in quick.items() if k.endswith("_model_id") and v}


def snapshot(cfg, path=None, *, monitor=False):
    """Combine attached projects. A disabled model never borrows a sibling model's rule."""
    local = rules(cfg)
    other = {}
    names = {}
    members = [path]
    if path:
        root = tree_root(path)
        members = [root, *manager.descendants(root)]
    for member in members:
        settings = cfg if member == path else projects.config(member)
        if member != path:
            for key, percent in rules(settings).items():
                other[key] = max(other.get(key, 0), percent)
        names.update(assigned(projects.quick(settings)))
        if member and projects.running(member):
            for call in projects.heartbeat(member).get("active", []):
                if call.get("provider") and call.get("model"):
                    names.setdefault(call["provider"] + "/" + call["model"], call["model"])
    watched = {key: max(local.get(key, 0), other.get(key, 0))
               for key in names if key in local or key in other}
    if monitor and not watched:
        return {}
    meters = readings(watched if monitor else names)
    rows = []
    hit = None
    for key in sorted(set(names) | set(local) | set(other)):
        label = names.get(key, key.split("/", 1)[1])
        meter = meters.get(key)
        threshold = watched.get(key)
        if threshold and meter and meter["remaining"] <= threshold and not hit:
            hit = (f'{label} has {meter["remaining"]:g}% weekly quota remaining '
                   f'(brake at {threshold}%). Safe Stop Now applies to the entire project tree.')
        rows.append(dict(key=key, label=label, assigned=key in names, meter=meter,
                         other=other.get(key), threshold=threshold))
    return {"models": rows, "hit": hit}


def reason(path):
    report = snapshot(projects.config(path), path, monitor=True)
    # Keep provider readings in the controller. Retire the legacy workspace cache.
    target = Path(path, ".research-quota.json")
    try:
        if target.is_file() and target.stat().st_size > 3:
            from shared import subprojects
            subprojects.write(target, {})
    except OSError:
        pass  # A stale cache cannot disable the brake.
    return report.get("hit")
