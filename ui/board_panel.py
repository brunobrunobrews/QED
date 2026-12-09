"""Agent board panel: follow what the agents say to each other, and post to them."""

import os

import streamlit as st
import tex

import board
import lemma_bank

_ICONS = {
    "orchestrator": "🧭", "human": "🧑", "decomposer": "🗺️", "key_prover": "🏛️",
    "detail_prover": "🔧", "single_prover": "✍️", "regulator": "⚖️",
    "structural_verifier": "🔎", "detailed_verifier": "🔬", "literature_survey": "📚",
    "proof_summary": "📝",
}
_TYPE_BADGE = {
    "escalation": ":red[**escalation**]",
    "cannot_follow": ":orange[**cannot follow**]",
    "question": ":blue[**question**]",
    "answer": ":green[**answer**]",
    "info": "info",
    "event": ":gray[event]",
}


def _render_message(m: dict) -> None:
    to = " ".join(f"`@{t}`" for t in m.get("to", [])) or "*(board)*"
    refs = f" · refs {', '.join(m['refs'])}" if m.get("refs") else ""
    reply = f" · re #{m['reply_to']}" if m.get("reply_to") else ""
    with st.chat_message(m["from"], avatar=_ICONS.get(m["from"], "🤖")):
        st.markdown(
            f"**#{m['id']} @{m['from']}** → {to} · {_TYPE_BADGE.get(m['type'], m['type'])}"
            f"{refs}{reply} · :gray[{m['ts'][11:]}]"
        )
        if m.get("text"):
            st.markdown(tex.md(m["text"]))


def render_board(out_dir: str) -> None:
    """Board section: filters, message list, and a form to post as @human."""
    st.subheader("Agent Board")
    if not out_dir or not os.path.isdir(out_dir):
        st.caption("The board appears once a run has an output directory.")
        return

    msgs = board.read_all(out_dir)
    f1, f2, f3 = st.columns([2, 2, 1])
    with f1:
        who = st.multiselect("Agents", sorted({m["from"] for m in msgs} | set(board.ROLES)),
                             key="board_filter_agents",
                             help="Show messages from or to these agents.")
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

    with st.container(height=480):
        if not shown:
            st.caption("No messages yet.")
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

    with st.form("board_post", clear_on_submit=True):
        c1, c2 = st.columns([3, 1])
        with c1:
            to = st.text_input("To", placeholder="@key_prover @verifiers (or @mention in the text)")
        with c2:
            mtype = st.selectbox("Type", ["info", "question", "answer"])
        text = st.text_area("Message", height=100,
                            placeholder="Reaches each recipient at its next agent call.")
        if st.form_submit_button("Post as @human") and text.strip():
            msg = board.post(out_dir, "human", text, to=[to], type=mtype)
            st.toast(f"Posted #{msg['id']} to "
                     f"{' '.join('@' + t for t in msg['to']) or 'the board'}")
            st.rerun()
