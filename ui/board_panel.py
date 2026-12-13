"""Agent board panel: follow what the agents say to each other, and inspect the lemma bank."""

import html as html_lib
import os

import streamlit as st

import board
import graphs
import lemma_bank
import tex
import theme
from widgets import notify

_TYPE_TONE = {
    "escalation": ("bad", "escalation"),
    "cannot_follow": ("warn", "cannot follow"),
    "question": ("accent", "question"),
    "answer": ("ok", "answer"),
    "info": ("neutral", "info"),
    "event": ("neutral", "event"),
}


def _render_message(m: dict) -> None:
    frm = m.get("from", "agent")
    role_color = graphs._role_color(frm)
    to_list = m.get("to") or []
    to_html = " ".join(f'<span class="qed-msg-to">@{html_lib.escape(t)}</span>' for t in to_list) or "<span>board</span>"
    tone, type_lbl = _TYPE_TONE.get(m.get("type", "info"), ("neutral", m.get("type", "info")))
    refs = f' · refs {html_lib.escape(", ".join(m["refs"]))}' if m.get("refs") else ""
    reply = f' · re #{m["reply_to"]}' if m.get("reply_to") else ""
    ts = html_lib.escape((m.get("ts") or "")[11:])

    st.html(
        f'<div class="qed-msg" style="--role-color:{role_color}">'
        f'<div class="qed-msg-head">'
        f'<span class="qed-msg-from">#{m["id"]} @{html_lib.escape(frm)}</span>'
        f'<span>→</span>{to_html}'
        f'{theme.status_badge_html(type_lbl, tone)}'
        f'<span>{refs}{reply}</span>'
        f'<span class="qed-msg-ts">{ts}</span>'
        f'</div></div>'
    )
    if m.get("text"):
        with st.container():
            st.markdown(tex.md(m["text"]))


def render_board(out_dir: str, has_map: bool = False) -> None:
    """Board section: filters, message feed, and lemma bank."""
    theme.section_header("Agent Board", "Messages exchanged among agents, escalations, and shared lemmas.")
    if not out_dir or not os.path.isdir(out_dir):
        theme.empty_state("No board yet", "The agent board appears once a run starts.")
        return

    msgs = board.read_all(out_dir)
    f1, f2, f3 = st.columns([2, 2, 1])
    with f1:
        who = st.multiselect("Agents", sorted({m["from"] for m in msgs} | set(board.ROLES)),
                             key="board_filter_agents",
                             help="Show messages from or addressed to these agents.")
    with f2:
        types = st.multiselect("Types", list(board.TYPES), key="board_filter_types",
                               default=[t for t in board.TYPES if t != "event"])
    with f3:
        last_n = st.number_input("Last", min_value=10, max_value=1000, value=60, step=10,
                                 key="board_last_n")

    shown = [m for m in msgs
             if (not types or m["type"] in types)
             and (not who or m["from"] in who or set(m.get("to", [])) & set(who))]
    open_escalations = [m for m in msgs if m["type"] in board.ESCALATION_TYPES]
    st.caption(f"{len(msgs)} messages · {len(open_escalations)} escalations · "
               f"showing {min(len(shown), int(last_n))}")

    with st.container(height=460, border=False):
        if not shown:
            theme.empty_state("No messages match", "Messages appear here as agents coordinate or escalate.")
        for m in shown[-int(last_n):]:
            _render_message(m)

    lemmas = lemma_bank.load(out_dir)
    with st.expander(f"Lemma bank ({len(lemmas)})", expanded=False):
        if not lemmas:
            st.caption("No lemmas yet. Provers add intermediate results of independent interest.")
        else:
            with st.container(height=420 if len(lemmas) > 8 else "content", border=False):
                st.markdown(tex.table(
                    [{"id": l["id"], "status": l["status"], "scope": l["scope"],
                      "from": f"@{l['author']} {l['source']['tag']} {l['source']['step']}".strip(),
                      "passing": len(l["used_in_passing"]), "failing": len(l["used_in_failing"]),
                      "statement": l["statement"]} for l in lemmas]))
            md = os.path.join(lemma_bank.bank_dir(out_dir), "LEMMAS.md")
            if os.path.exists(md):
                with open(md, encoding="utf-8") as f:
                    usage = next((ln for ln in f if ln.startswith("Bank usage")), "")
                if usage:
                    st.caption(usage.strip())

    # Avoid duplicating the bottom guidance bar once the strategy map exists.
    if has_map:
        st.caption("Tip: use the Guidance bar below with `@mentions` to post directly to the board.")
    else:
        with st.expander("Post a board message", expanded=False):
            with st.form("board_post", clear_on_submit=True, border=False):
                c1, c2 = st.columns([3, 1])
                with c1:
                    to = st.text_input("To", placeholder="@key_prover @verifiers (or @mention in the text)")
                with c2:
                    mtype = st.selectbox("Type", ["info", "question", "answer"])
                text = st.text_area("Message", height=92,
                                    placeholder="Reaches each recipient at its next agent call.")
                if st.form_submit_button("Post as @human") and text.strip():
                    msg = board.post(out_dir, "human", text, to=[to], type=mtype)
                    recipients = " ".join("@" + t for t in msg["to"]) or "the board"
                    notify(f"Posted #{msg['id']}", f"Sent to {recipients}.", {"tone": "ok"}, seconds=5)
                    st.rerun()
