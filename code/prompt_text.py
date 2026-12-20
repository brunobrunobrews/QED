"""Editable agent instructions. Read on use so edits affect the next assignment."""
from functools import lru_cache
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1] / "prompts"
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


def load(key: str, **values) -> str:
    """Load a document or one named section. Insert data once, never as template code."""
    name, _, section = key.partition("#")
    path = ROOT / (name + ".md")
    stat = path.stat()
    text = _read(path, stat.st_mtime_ns, stat.st_size)
    if section:
        parts = SECTION.split(text)
        matches = [body.strip() for title, body in zip(parts[1::2], parts[2::2]) if title == section]
        if len(matches) != 1:
            raise ValueError(f"{path}: expected exactly one section [{section}]")
        text = matches[0]
    return fill(key, text, values)
