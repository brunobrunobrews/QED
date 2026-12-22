"""What the Synthesizer settles is settled, and nobody is offered it again."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from hybrid import commands, initiative, loop, wakes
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
            status="verified", scope="general", kind="lemma", depends=[], source=dict(attempt=0, strategy="s"), note="") for i in ("L1", "L2")]))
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

    async def test_ordinary_prose_is_not_a_decision(self):
        text = "Disposition Q1 remains open.\nThe disposition Q2 resolved L1 was wrong."
        self.assertEqual(commands.curation(text, []), (text, []))

    def test_a_posted_follow_up_is_the_same_question(self):
        board.post(self.out, "researcher_j1", "claim: A bound.\nopen_question: Is claim 1 true?", context=dict(research=True))
        self.assertEqual([q["qid"] for q in self.leads()], ["Q1", "Q2", "Q3", "Q4", "Q5"])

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
