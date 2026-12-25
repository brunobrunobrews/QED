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

import functools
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

    # LaTeX written without delimiters gets them; then bold / italics only outside math.
    t = "".join(p if i % 2 else auto(p) for i, p in enumerate(_MATH.split(t)))
    parts = _MATH.split(t)
    return "".join(p if i % 2 else _text_only(p) for i, p in enumerate(parts))


# Every snapshot converts the whole board again; the text of a message never changes.
@functools.lru_cache(maxsize=4096)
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



# ---------------------------------------------------------------------------
# LaTeX without delimiters ("T_k^2 - T_{k-1}^2 = k^3"), as agents often write it
# ---------------------------------------------------------------------------

# A token is surely math if it has x_ / x^ after a lone letter, a closing bracket or a digit,
# a backslash command, or a comparison written in ASCII.
_STRONG = re.compile(r"(?<![A-Za-z])[A-Za-z][_^]|[)}\]\d'][_^]|\\[A-Za-z]+|[<>!]=")
_WEAK_CHARS = re.compile(r"^[A-Za-z0-9()+\-*/=<>|.,'\[\]{}!^_\\]+$")
_FUNCS = {"sin", "cos", "tan", "log", "ln", "exp", "max", "min", "gcd", "lcm", "mod", "det", "deg"}
_OPS = {"=", "+", "-", "*", "/", "<", ">", "<=", ">=", "!=", "|", "·", "−", "≤", "≥", "→"}


_FILE = re.compile(r"\w\.(?:md|py|jsonl?|txt|tex|lean|ya?ml|csv|log|pdf|html|sqlite|db|ipynb|sage)\b")


def _kind(tok: str) -> str:
    """'S' surely math, 'W' could be (operand or operator), 'N' prose."""
    if tok in ("<=", ">=", "!="):
        return "S"
    if tok in _OPS:
        return "W"
    if "**" in tok or "__" in tok or "://" in tok or ":\\" in tok or tok.startswith(("\\\\", "`")) or "$" in tok \
            or _FILE.search(tok):
        return "N"
    body = tok.rstrip(".,;:")
    if not body or not _WEAK_CHARS.match(body):
        return "N"
    if _STRONG.search(body):
        return "S"
    words = re.findall(r"[A-Za-z]+", body)
    if all(len(w) == 1 and w not in ("a", "A", "I") or w in _FUNCS for w in words):
        return "W"
    return "N"


def _mathify(run: str) -> str:
    run = run.replace(">=", r"\ge ").replace("<=", r"\le ").replace("!=", r"\ne ")
    return "$" + run + "$"


def auto(text: str) -> str:
    """Put $…$ around runs of LaTeX written without delimiters. Conservative:
    a run needs at least one surely-math token (x_k, x^2, \cmd, >=), and
    snake_case names, paths and URLs are left alone."""
    if not text or not _STRONG.search(text) or text.count("$") % 2:   # lone $ (a price): leave it
        return text
    parts = re.split(r"(\s+)", text)
    toks = parts[0::2]
    kinds = [_kind(t) if t else "N" for t in toks]
    out, i = [], 0
    while i < len(toks):
        if kinds[i] == "N":
            out.append(toks[i]); i += 1
            continue
        j = i
        while j + 1 < len(toks) and kinds[j + 1] != "N" and not toks[j].endswith((".", ",", ";", ":")):
            j += 1
        if "S" not in kinds[i:j + 1]:
            out.extend(toks[i:j + 1]); i = j + 1
            continue
        lo, hi = i, j                       # no operator alone at either end
        while lo < hi and toks[lo] in _OPS:
            lo += 1
        while hi > lo and toks[hi] in _OPS:
            hi -= 1
        tail = toks[hi][len(toks[hi].rstrip(".,;:")):]
        body = " ".join(toks[lo:hi + 1])[: len(" ".join(toks[lo:hi + 1])) - len(tail) or None]
        out.extend(toks[i:lo])
        out.append(_mathify(body) + tail)
        out.extend(toks[hi + 1:j + 1])
        i = j + 1
    # put the original whitespace back between tokens
    seps = parts[1::2]
    res = []
    for k, t in enumerate(out):
        res.append(t)
        if k < len(out) - 1:
            res.append(" ")
    rebuilt = "".join(res)
    return rebuilt if len(seps) == len(toks) - 1 and all(x == " " for x in seps) else _keep_ws(text, rebuilt)


def _keep_ws(orig: str, rebuilt: str) -> str:
    """auto() joins with single spaces; keep the original line breaks instead."""
    lines = orig.split("\n")
    return "\n".join(auto(l) for l in lines) if len(lines) > 1 else rebuilt


# ---------------------------------------------------------------------------
# LaTeX as plain Unicode, for places that cannot typeset (canvas labels)
# ---------------------------------------------------------------------------

_SYM = {"cdots": "⋯", "ldots": "…", "dots": "…", "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠",
        "neq": "≠", "sum": "∑", "prod": "∏", "infty": "∞", "in": "∈", "notin": "∉", "to": "→",
        "rightarrow": "→", "Rightarrow": "⇒", "implies": "⇒", "iff": "⇔", "cdot": "·", "times": "×",
        "pm": "±", "mid": "|", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩", "emptyset": "∅",
        "forall": "∀", "exists": "∃", "partial": "∂", "nabla": "∇", "sqrt": "√", "equiv": "≡",
        "approx": "≈", "sim": "∼", "mathbb{N}": "ℕ", "mathbb{Z}": "ℤ", "mathbb{Q}": "ℚ", "mathbb{R}": "ℝ",
        "mathbb{C}": "ℂ", "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
        "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "lambda": "λ", "mu": "μ", "nu": "ν",
        "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "phi": "φ", "varphi": "φ", "chi": "χ",
        "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Sigma": "Σ",
        "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "chi_": "χ"}
_SUP = str.maketrans("0123456789+-=()niklmjx", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵏˡᵐʲˣ")
_SUB = str.maketrans("0123456789+-=()aehijklmnoprstuvx", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")
_SUP_OK = set("0123456789+-=()niklmjx")
_SUB_OK = set("0123456789+-=()aehijklmnoprstuvx")


def plain(text: str) -> str:
    """Readable Unicode for LaTeX (T_k^2 → Tₖ², \\frac{a}{b} → a/b); keeps what it cannot map."""
    if not text:
        return text or ""
    t = re.sub(r"\$\$?|\\\(|\\\)|\\\[|\\\]", "", text)
    t = re.sub(r"\\(?:mathrm|mathbf|mathit|text|operatorname)\{([^{}]*)\}", r"\1", t)
    t = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)", t)
    t = re.sub(r"\\(left|right|big|Big|bigg|Bigg)\b", "", t)
    t = re.sub(r"\\(mathbb\{[A-Z]\}|[A-Za-z]+)", lambda m: _SYM.get(m.group(1), m.group(0)), t)
    t = t.replace("\\{", "{").replace("\\}", "}").replace(">=", "≥").replace("<=", "≤").replace("!=", "≠")

    def script(m, table, ok):
        body = m.group(2) if m.group(2) is not None else m.group(3)
        body = body.replace("-", "-")
        return body.translate(table) if body and set(body) <= ok else m.group(0)
    t = re.sub(r"(\^)(?:\{([^{}]*)\}|([0-9A-Za-z+\-]))", lambda m: script(m, _SUP, _SUP_OK), t)
    t = re.sub(r"(_)(?:\{([^{}]*)\}|([0-9A-Za-z+\-]))", lambda m: script(m, _SUB, _SUB_OK), t)
    return t.replace(" - ", " − ")
