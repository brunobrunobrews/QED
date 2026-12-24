"""Editable agent instructions. Read on use so edits affect the next assignment."""
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2] / "prompts"
SECTION = re.compile(r"^## \[([a-z0-9_-]+)\][ \t]*$", re.M)
FIELD = re.compile(r"<<([a-zA-Z_]\w*)>>")


@lru_cache(maxsize=160)
def _read(path, modified, size):
    # Rendering a roster may reference the same file twenty times in one request.
    return path.read_text(encoding="utf-8-sig").strip()


def file(path, **values) -> str:
    """A whole template from any folder (a pipeline's prompts_dir), filled like load()."""
    path = Path(path)
    template = _read(path, *_stamp(path))
    # Drop optional input rows before substitution so inserted research stays intact.
    template = re.sub(r"(?m)^- [^\n`]*: `<<([a-zA-Z_]\w*)>>`[^\n]*(?:\n|$)",
                      lambda m: "" if values.get(m[1]) == "" else m[0], template)
    return fill(str(path), template, values)


def attach(prompt: str, *paths) -> str:
    """Add the text of the files a prompt names: independent reviewers have no tools to open them."""
    parts = []
    for path in dict.fromkeys(str(p) for p in paths if p):
        if Path(path).is_file():
            text = Path(path).read_text(encoding="utf-8-sig", errors="replace").strip()
            if text:
                parts.append(f"===== {path} =====\n{text}")
    return prompt + ("\n\nThe named files follow in full, so you need no file access. Return the report as your reply.\n\n"
                     + "\n\n".join(parts) if parts else "")


def _stamp(path):
    stat = path.stat()
    return stat.st_mtime_ns, stat.st_size


def fill(key, text, values):
    if not text:
        raise ValueError(f"Empty prompt: {key}")
    missing = set(FIELD.findall(text)) - values.keys()
    if missing:
        raise ValueError(f"{key}: missing prompt values {sorted(missing)}")
    return FIELD.sub(lambda m: str(values[m[1]]), text)


_LEGACY_PREFIXES = (
    ("agents/", "roles/"),
    ("standalone/", "roles/"),
    ("collaboration/", "shared/"),
    ("guides/loose_math", "loose/loose_math"),
    ("guides/", "shared/"),
    ("orchestrator/", "tight/orchestrator/"),
)


def _resolve_path(name: str) -> Path:
    path = ROOT / (name + ".md")
    if path.is_file():
        return path
    for old_prefix, new_prefix in _LEGACY_PREFIXES:
        if name.startswith(old_prefix):
            alt = ROOT / (new_prefix + name[len(old_prefix):] + ".md")
            if alt.is_file():
                return alt
    return path


# Shared and role texts are written with the names Tight and Loose use. A Hybrid run names each agent after its organ.
# Settings and saved records keep their lowercase ids.
organ_names = ContextVar("organ_names", default=False)
_ORGANS = {"Orchestrator": "Attention Allocator", "Strategist": "Opening Reader", "Loose Researcher": "Explorer",
           "Researcher": "Explorer", "Teacher": "Field Synthesizer", "Cartographer": "Field Synthesizer",
           "Connector": "Field Synthesizer", "Extractor": "Field Synthesizer", "Adversarial Reviewer": "Immune System"}
_FORMER = re.compile(r"\b([Aa] )?(" + "|".join(sorted(_ORGANS, key=len, reverse=True)) + r")(s?)\b")


def _named_after_organs(text: str) -> str:
    def name(m):
        new = _ORGANS[m[2]]
        return (m[1][0] + ("n " if new[0] in "AEIO" else " ") if m[1] else "") + new + m[3]
    return _FORMER.sub(name, text).replace("@orchestrator", "@allocator")


def load(key: str, **values) -> str:
    """Load a document or one named section. Insert data once, never as template code."""
    name, _, section = key.partition("#")
    path = _resolve_path(name)
    stat = path.stat()
    text = _read(path, stat.st_mtime_ns, stat.st_size)
    if section:
        parts = SECTION.split(text)
        matches = [body.strip() for title, body in zip(parts[1::2], parts[2::2]) if title == section]
        if len(matches) != 1:
            raise ValueError(f"{path}: expected exactly one section [{section}]")
        text = matches[0]
    if organ_names.get() and name.startswith(("shared/", "roles/")):
        text = _named_after_organs(text)
    return fill(key, text, values)


def question_role(role):
    if re.fullmatch(r"strategist_\d+", role):
        return "panel"
    return {"strategist": "orchestrator", "network": "messenger",
            "teacher": "synthesizer", "cartographer": "synthesizer",
            "connector": "synthesizer", "extractor": "synthesizer",
            "adversarial": "immune", "adversarial_reviewer": "immune", "loose_prover": "key_prover",
            "lemma_verifier": "detailed_verifier", "escalated_verifier": "detailed_verifier",
            "loose_verifier": "detailed_verifier"}.get(role, role)


def standing(role):
    """Only reflective questions here. No workspace, tool or output instructions."""
    role = question_role(role)
    parts = [role]
    if role in ("panel", "researcher"):
        parts.append("inquiry")
    if role in ("researcher", "key_prover", "single_prover", "detail_prover", "decomposer"):
        parts.append("reflection")
    if role in ("researcher", "key_prover", "single_prover", "detail_prover", "decomposer",
                "orchestrator", "synthesizer"):
        parts.append("peers")
    parts.append("frame")
    return "\n".join(load("hybrid/questions#" + part) for part in parts)
