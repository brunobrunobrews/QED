"""LaTeX in read-only text → Markdown that Streamlit renders with KaTeX.

Streamlit's Markdown renders ``$…$`` and ``$$…$$`` with KaTeX, but Markdown
eats the backslash of ``\\(`` and ``\\[`` before KaTeX sees them, and it knows
nothing of LaTeX environments. ``md`` rewrites those forms so agents' messages,
proofs and reports show their mathematics typeset:

- ``\\(…\\)`` → ``$…$``; ``\\[…\\]`` → ``$$…$$``
- equation / align / gather / multline (starred or not) → display math
- theorem-like environments → a bold label ("**Lemma (name).**"); proof → *Proof.* … ∎
- itemize / enumerate → Markdown lists
- ``\\textbf``, ``\\emph``, ``\\textit`` outside math → bold / italics

Code fences and inline code are left alone.
"""

from __future__ import annotations

import re

_THEOREMS = ("theorem", "lemma", "proposition", "corollary", "conjecture", "claim", "definition",
             "remark", "example", "observation", "fact", "assumption", "hypothesis", "notation")
_DISPLAY = r"(?:equation|align|gather|multline|eqnarray|alignat|flalign)\*?"
_CODE = re.compile(r"(```.*?```|`[^`\n]*`)", re.S)
_MATH = re.compile(r"(\$\$.*?\$\$|(?<![\\$])\$(?!\s)[^$\n]+?(?<![\s\\])\$)", re.S)


def _text_only(t: str) -> str:
    """Commands that make sense outside math."""
    t = re.sub(r"\\textbf\{([^{}]*)\}", r"**\1**", t)
    t = re.sub(r"\\(?:emph|textit)\{([^{}]*)\}", r"*\1*", t)
    t = re.sub(r"\\(?:qed|blacksquare)\b", "∎", t)
    return t


def _convert(t: str) -> str:
    t = re.sub(r"\\\[(.+?)\\\]", lambda m: f"\n\n$$\n{m.group(1).strip()}\n$$\n\n", t, flags=re.S)
    t = re.sub(r"\\\((.+?)\\\)", lambda m: f"${m.group(1).strip()}$", t, flags=re.S)

    def display(m):
        env, body = m.group(1), m.group(2).strip()
        body = re.sub(r"\\(?:label|tag|nonumber|notag)(?:\{[^}]*\})?", "", body)
        if env.startswith(("equation", "multline")):
            inner = body
        elif env.startswith("gather"):
            inner = f"\\begin{{gathered}}{body}\\end{{gathered}}"
        else:  # align, alignat, flalign, eqnarray: KaTeX's aligned works in any mode
            inner = f"\\begin{{aligned}}{body.replace('&=&', '&=')}\\end{{aligned}}"
        return f"\n\n$$\n{inner}\n$$\n\n"
    t = re.sub(rf"\\begin\{{({_DISPLAY})\}}(.*?)\\end\{{\1\}}", display, t, flags=re.S)

    names = "|".join(_THEOREMS)

    def label(m):
        env, opt = m.group(1), m.group(3)
        return f"\n\n**{env.capitalize()}{f' ({opt.strip()})' if opt else ''}.** "
    t = re.sub(rf"\\begin\{{({names})(\*?)\}}(?:\[([^\]]*)\])?", label, t)
    t = re.sub(rf"\\end\{{(?:{names})\*?\}}", "\n\n", t)
    t = re.sub(r"\\begin\{proof\}(?:\[([^\]]*)\])?", lambda m: f"\n\n*{m.group(1) or 'Proof'}.* ", t)
    t = re.sub(r"\\end\{proof\}", " ∎\n\n", t)
    t = re.sub(r"\\begin\{(?:itemize|enumerate)\}|\\end\{(?:itemize|enumerate)\}", "\n", t)
    t = re.sub(r"\\item\s*", "\n- ", t)

    # Bold / italics only outside math.
    parts = _MATH.split(t)
    return "".join(p if i % 2 else _text_only(p) for i, p in enumerate(parts))


def md(text: str | None) -> str:
    if not text:
        return text or ""
    parts = _CODE.split(text)
    return "".join(p if i % 2 else _convert(p) for i, p in enumerate(parts))


def _cell(v, clip: int) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.2f}"
    t = " ".join(md(str(v)).replace("$$", "$").split())
    if clip and len(t) > clip:
        cut = t[:clip]
        if cut.count("$") % 2:          # never leave a formula open
            cut = cut[: cut.rindex("$")]
        t = cut.rstrip() + "…"
    return t.replace("|", "\|")


def table(rows: list[dict], clip: int = 140) -> str:
    """A Markdown table whose cells keep their mathematics typeset (st.dataframe
    shows LaTeX as source). Long cells are cut at ``clip`` characters."""
    if not rows:
        return ""
    cols = list(rows[0])
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(_cell(r.get(c), clip) for c in cols) + " |" for r in rows]
    return "\n".join(out)
