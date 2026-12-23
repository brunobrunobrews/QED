"""What the Synthesizer settles is settled, and nobody is offered it again."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from hybrid import commands, initiative, loop, review, wakes
from shared import board
from store import jobs as db
from store import questions


class Curation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Goal", encoding="utf8")
        self.cfg = {"decomposition": {"research": {"chair_led": True}}}
        wakes.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=1))
        (self.out / "lemmas").mkdir()
        (self.out / "lemmas" / "lemmas.json").write_text(json.dumps([dict(id=i, ts="", author="researcher_j1", statement=i,
            status="verified", scope="general", kind="lemma", depends=[], independent=dict(verdict="VERIFIED", evidence="Argument."), source=dict(attempt=0, strategy="s"), note="") for i in ("L1", "L2")]))
        for n in range(1, 6):
            questions.add(self.out, "researcher_j1", f"Is claim {n} true?")

    def turn_row(self, key):
        row = db.enqueue(self.out, key, "turn", "orchestrator", dict(sources=[key], watch="synthesizer"), target="synthesizer")
        return dict(row, number=1, role="synthesizer", seat="synthesizer#1", watch="synthesizer")

    def leads(self):
        return [q for q in initiative.catalogue(self.out, board.read_all(self.out)) if q["status"] in ("open", "reopened")]

    async def test_decisions_count_however_they_are_written(self):
        reply = ("L1 settles two questions.\n\n```text\ndisposition Q1 resolved L1\nThe lemma states the same claim.\n\n"
                 "disposition Q2 duplicate Q1\nBoth ask the same.\n```\n\n- disposition Q3 superseded L1–L2 — A stronger result.\n\n"
                 "```qed\ndisposition Q4 resolved L2\nSettled.\ndisposition Q5 resolved L9\nNo such lemma.\n```\nClosing line.")
        row = self.turn_row("a")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        db.save(self.out, row)
        self.assertEqual(ask.await_count, 1)
        self.assertEqual({q["id"]: q["status"] for q in questions.all_questions(self.out)},
                         {"Q1": "resolved", "Q2": "duplicate", "Q3": "superseded", "Q4": "resolved", "Q5": "open"})
        self.assertEqual([q["qid"] for q in self.leads()], ["Q5"])
        brief = db.read(self.out, "account")["statement"]
        self.assertIn("L1 settles two questions.", brief)
        self.assertIn("Closing line.", brief)
        self.assertNotIn("disposition", brief)
        self.assertEqual(row["state"], "done", "a refusal must not ask for a second reply that replaces the brief")
        again = self.turn_row("b")
        self.assertIn("Cite existing public messages", commands.prompt(self.out, self.cfg, again).split("# Reference")[0])

    async def test_the_synthesizer_can_have_two_conflicting_lemmas_reread(self):
        reply = ("L1 and L2 cannot both be right.\n\n```qed\nverify L1 --against L2\ndisposition Q1 resolved L2\nSettled.\n```\n"
                 "```text\nverify L2 --against L1\n```\n```qed\nverify\nstatement: X\nproof: Y\n```\nClosing line.")
        row = self.turn_row("a")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=reply)) as ask:
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual((ask.await_count, row["state"]), (1, "done"), "the brief is written, so nothing waits for the Referees")
        self.assertIn("Closing line.", db.read(self.out, "account")["statement"])
        self.assertNotIn("--against", db.read(self.out, "account")["statement"])
        checks = [j for j in db.rows(self.out) if j["kind"] == "verify"]
        self.assertEqual([(j["data"]["args"], j["data"]["against"]) for j in checks], [(["L1"], "L2")])
        db.save(self.out, row)
        heard = commands.prompt(self.out, self.cfg, self.turn_row("b"))
        self.assertIn("already rereading L2 beside L1", heard)
        self.assertIn("Explorers verify lemmas", heard)

        db.save(self.out, dict(checks[0], state="done"))
        db.write(self.out, review.conflict(self.out, ["L1", "L2"])[1], dict(verdict="REEXAMINED"))
        again = self.turn_row("c")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Brief.\n```qed\nverify L1 --against L2\n```")):
            await loop.turn(self.out, self.cfg, None, again)
        self.assertEqual(len([j for j in db.rows(self.out) if j["kind"] == "verify"]), 1)
        self.assertIn("neither has changed", str(again["conversation"]))

    async def test_ordinary_prose_is_not_a_decision(self):
        text = "Disposition Q1 remains open.\nThe disposition Q2 resolved L1 was wrong."
        self.assertEqual(commands.curation(text, []), (text, []))

    def test_a_posted_follow_up_is_the_same_question(self):
        board.post(self.out, "researcher_j1", "claim: A bound.\nopen_question: Is claim 1 true?", context=dict(research=True))
        self.assertEqual([q["qid"] for q in self.leads()], ["Q1", "Q2", "Q3", "Q4", "Q5"])

    async def test_probe_contract_can_evolve_with_the_missing_step(self):
        from hybrid import actions, method_watch
        from store import tracks, immune
        row = dict(id="a", role="researcher", target="researcher_j1", line="a", data={})
        async def act(command):
            return (await actions.execute(self.out, self.cfg, row, *commands.parse(command), "src"))[0]
        with self.assertRaisesRegex(ValueError, "plan"):
            await act("track open --exploratory\ntitle: Dual\ntarget: Translate\nkill: No distinction")
        first = await act("track open --exploratory\ntitle: Dual\ntarget: Translate\nkill: No distinction\nplan: Test a cut")
        self.assertTrue(first["exploratory"])
        with self.assertRaisesRegex(ValueError, "bridge"):
            await act("track bridge T1 verified\nSeems fine")
        edited = await act("track plan T1\nTest the cut")
        self.assertEqual(immune.target_revision("track",first), immune.target_revision("track",edited))
        method_watch.publish(self.out, dict(id="m",target="methodologist",data={}), "**UPDATE — change target**")
        new = await act("track plan T1 --new-step\nplan: Missing cut lemma\ntarget: New target\nbridge: Reduction\nleverage: Fewer cases\nkill: Counterexample")
        self.assertEqual(new["target"], "New target")
        self.assertFalse(new["exploratory"])
        self.assertEqual(new["history"][-1]["previous"]["target"], "Translate")
        self.assertNotEqual(immune.target_revision("track",first), immune.target_revision("track",new))
        updated = tracks.update_plan(self.out,"synthesizer","synthesizer","T1","Different wording")
        self.assertEqual(immune.target_revision("track",new), immune.target_revision("track",updated))
        self.assertTrue(any(r["event"].get("methodology") for r in db.rows(self.out,"wake")))
        changes = method_watch.review_context(self.out,self.cfg,[])["outcomes"]
        self.assertEqual(changes[-1]["contract_changes"][-1]["action"],"revise_plan")

    def test_methodologist_can_correct_earlier_advice_in_a_separate_conversation(self):
        from hybrid import method_watch
        m = dict(ts="2026-12-01 09:00:00", **{"from":"methodologist"}, to=["strategist"])
        messages = [dict(m, id=158, context={"methodology":True}, text="**UPDATE** Retire T1"),
                    dict(m, id=165, context={}, text="M158 relied on a bad witness.", reply_to=164),
                    dict(m, id=166, context={}, text="M158 private aside", to=["researcher_j2"])]
        outcome, = method_watch.advice_outcomes(messages, [], [], viewer="strategist")
        self.assertEqual([m["ref"] for m in outcome["follow_up"]], ["M165"])

    def test_letters_and_queue_ids_name_the_right_lead(self):
        sample = [q for q in self.leads() if q["qid"] in ("Q4", "Q1")][::-1]
        text = initiative.description(sample)
        self.assertIn("\nA (Q4) ", text)
        for reply, want in (("A OPEN\nx", "Q4"), ("Q1 OPEN\nx", "Q1"), ("Q2 OPEN\nx", None)):
            row = dict(data=dict(sample=sample, question=text))
            initiative.record_choice(row, reply)
            self.assertEqual(list(row.get("choices", {})), [q["key"] for q in sample if q["qid"] == want])

    async def test_each_track_keeps_its_own_plan(self):
        from store import tracks
        ids = [tracks.open_track(self.out, "researcher_j1", title=t, target="A", bridge="A gives the goal", kill_condition="K",
                                 plan=f"{t} chain")["id"] for t in ("Flows", "Discharging")]
        row = self.turn_row("c")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Both need L3.\n```text\ntrack plan T1\nL1 verified.\nMissing: Q2.\n```")):
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual([tracks.get(self.out, t)["plan"] for t in ids], ["L1 verified.\nMissing: Q2.", "Discharging chain"])
        state = questions.read_state(self.out)
        self.assertIn("Missing: Q2.", state)
        self.assertIn("Discharging chain", state)

    async def test_every_decision_in_a_shared_block_counts(self):
        from store import tracks
        tid = tracks.open_track(self.out, "researcher_j1", title="Flows", target="A", bridge="A gives the goal", kill_condition="K",
                                plan="Old")["id"]
        row = self.turn_row("d")
        answer = ("Q4 repeats Q1.\n```qed\ndisposition Q4 duplicate Q1\nSame question.\n\n"
                  f"track plan {tid}\n1. L1 holds.\n2. Missing: Q2.\ntrack assign Q2 {tid}\n```")
        with patch("hybrid.loop.ask", new=AsyncMock(return_value=answer)):
            await loop.turn(self.out, self.cfg, None, row)
        self.assertEqual([e.get("error") for e in row["conversation"][-1]["effects"]], [None] * 3)
        self.assertEqual(tracks.get(self.out, tid)["plan"], "1. L1 holds.\n2. Missing: Q2.")
        body = "post @all\nWe could write\ntrack plan T1\nand see."
        self.assertEqual(commands.extract(f"```qed\n{body}\n```")[1], [body])

    def test_presenting_an_inherited_antibody_wakes_immune_once(self):
        from store import immune, tracks
        born = immune.all_antibodies(self.out)
        self.assertEqual([a["id"] for a in born], ["A1", "A2", "A3"])
        wakes.initialize(self.out, self.cfg)
        self.assertEqual(len(immune.all_antibodies(self.out)), 3)     # Continue adds no copies
        tid = tracks.open_track(self.out, "researcher_j1", title="Finite cases for every n", target="Every n, not a small case",
                                bridge="B", kill_condition="K")["id"]
        tracks.update_bridge(self.out, "researcher_j1", "researcher", tid, status="verified", reason="Classical")
        for n in range(3):                       # a longer run would alarm Immune by itself
            job = db.enqueue(self.out, f"n{n}", "investigation", "harness", dict(question=f"n={n}?", track=tid), target="researcher_j2")
            db.save(self.out, dict(job, state="done", finished=job["created"] + 1, banked=["L1"]))
        def danger():
            return immune.danger_scan(self.out)["assessments"][0]
        self.assertEqual((danger()["next_stage"], danger()["matched_antibodies"]), (0, []))     # words alone never wake it
        immune.present(self.out, "synthesizer", tid, "A1", why="Only cases, no general step")
        self.assertEqual(danger()["next_stage"], 1)
        immune.mark_wake_issued(self.out, [(tid, danger()["revision"], 1)])
        immune.record_pass(self.out, "immune", tid, attempted="Looked", why="survived_probe", reopen_if="New bridge")
        self.assertTrue(immune.present(self.out, "strategist", tid, "A1", why="Again")["already_presented"])
        self.assertEqual(danger()["next_stage"], 0)


if __name__ == "__main__":
    unittest.main()
