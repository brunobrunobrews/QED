"""The Orchestrator hears back from colleagues, and one failed turn does not stop the project."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hybrid import actions, commands, loop, mail, wakes
from shared import board
from shared import lemma_bank as bank
from store import jobs as db
from store import questions


class OrchestratorWakes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Test theorem", encoding="utf8")
        self.cfg = {"decomposition": {"research": {"chair_led": True}, "strategist": {"count": 3}}}
        wakes.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=1, mode="hybrid", number=4))

    def events(self):
        wakes.route(self.out, self.cfg)
        return [w["event"] for w in db.rows(self.out, "wake")]

    def turn(self, name, state="done", **fields):
        row = db.enqueue(self.out, name, "turn", "orchestrator", dict(question=name), target="strategist")
        row.update(state=state, number=5, role="strategist", seat="strategist#1", **fields)
        db.save(self.out, row)
        return row

    def say(self, actor, text, receipt, to=(), type="info", reply_to=None, **context):
        return board.post(self.out, actor, text, to=list(to), type=type, reply_to=reply_to, parse_mentions=False,
                          context=dict(chair_dispatch=receipt, **context))

    def ask(self, asker, key="ask"):
        return self.say( "strategist", "Is it so?", key, to=["researcher_j1", "researcher_j2"], type="question",
                       request=True, execution=asker["id"])

    def answer(self, question, who="researcher_j1", key="a", **context):
        return self.say( who, "Yes, L3 proves it.", key, to=["strategist"], type="answer", reply_to=question["id"], **context)

    async def test_a_message_to_yourself_is_refused_and_points_to_submit(self):
        """A lead escalated a complete proof to @strategist, itself, then waited for a review that never began."""
        self.enterContext(patch("hybrid.actions.targets", return_value=["strategist"]))
        d = dict(args=["@strategist"], body="proof: complete")
        row = dict(id="I1", target="strategist", role="strategist", line="main")
        with self.assertRaisesRegex(ValueError, "submit"):
            actions.conversation(self.out, self.cfg, row, "escalate", d, "self")
        row["target"], row["role"] = "researcher_j1", "researcher"
        self.assertTrue(actions.conversation(self.out, self.cfg, row, "escalate", d, "peer").startswith("M"))

    def test_first_final_answer_from_each_colleague_wakes_once(self):
        q = self.ask(self.turn("opening"))
        self.answer(q, key="p", progress=True)
        self.assertEqual(self.events(), [])
        self.answer(q)
        self.assertEqual([e["answers"] for e in self.events()], ["M" + str(q["id"])])
        self.answer(q, key="again")
        self.assertEqual(len(self.events()), 1)
        self.answer(q, who="researcher_j2", key="b")
        self.assertEqual(len(self.events()), 2)

    def test_waits_and_other_peoples_questions_do_not_wake(self):
        asker = self.turn("waiting", state="waiting")
        q = self.ask(asker)
        db.save(self.out, dict(asker, wait=[q["id"]]))
        self.answer(q)
        peer = self.say( "researcher_j2", "Is it so?", "peer", to=["researcher_j1"], type="question", request=True)
        self.say( "researcher_j1", "Yes.", "pa", to=["researcher_j2"], type="answer", reply_to=peer["id"])
        self.assertEqual(self.events(), [])

    async def test_a_colleague_who_fails_to_answer_is_reported(self):
        q = self.ask(self.turn("opening"))
        row = db.enqueue(self.out, "reply", "turn", "strategist",
                         dict(question="Is it so?", message=q["id"], message_from="strategist"), target="researcher_j1")
        row.update(number=6, state="running")
        db.save(self.out, row)
        with patch("hybrid.loop.perform", new=AsyncMock(side_effect=ValueError("boom"))):
            await loop.run_one(self.out, self.cfg, None, "", {}, AsyncMock(), row)
        self.assertEqual([w["event"]["unanswered"] for w in db.rows(self.out, "wake")], ["M" + str(q["id"])])

    async def failing_turn(self, name):
        row = self.turn(name, state="running", errors=2)
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="```qed\nnonsense\n```")):
            await loop.turn(self.out, self.cfg, None, row)
        db.save(self.out, row)
        return row

    async def test_failed_turn_gets_a_fresh_one_and_three_in_a_row_pause(self):
        first = await self.failing_turn("one")
        self.assertEqual((first["state"], first.get("pause")), ("failed", None))
        self.assertEqual(db.rows(self.out, "wake")[0]["event"]["failed_turn"], first["id"])
        next(iter(wakes.ready(self.out, self.cfg, [], {})))
        fresh = [r for r in db.rows(self.out) if r["target"] == "strategist" and r["state"] == "ready"]
        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]["data"]["events"][0]["failed_turn"], first["id"])
        db.save(self.out, dict(fresh[0], state="failed"))
        self.assertTrue((await self.failing_turn("three")).get("pause"))

    def test_resuming_after_a_failed_turn_retries_it_once(self):
        row = self.turn("opening", state="failed", result="Repeated unreadable or empty turn.")
        wakes.initialize(self.out, self.cfg)
        self.assertEqual([e["failed_turn"] for e in self.events()], [row["id"]])
        self.turn("later")
        db.write(self.out, "wake/" + db.key(self.events()[0]), dict(event=self.events()[0], delivered=True, created=1))
        wakes.initialize(self.out, self.cfg)
        self.assertTrue(all(w.get("delivered") for w in db.rows(self.out, "wake")))

    def test_completion_word_counts_on_any_line(self):
        for i, (text, urgent) in enumerate((
            ("**STATE.md update**\n- **Verified:** L3.\n\n`READY_TO_SUBMIT` L3", True),
            ("1. READY_TO_SUBMIT: L3", True), ("READY_TO_SUBMIT\nNo gaps remain.", True),
            ("# STATE\nREADY_TO_SUBMIT: no", False), ("L3 is not READY_TO_SUBMIT yet.", False), ("# STATE.md\nUPDATE of L3", False),
        )):
            wakes.publish(self.out, dict(id=f"s{i}", target="synthesizer", watch="synthesizer", data=dict(sources=[])), text)
            self.assertEqual(db.read(self.out, f"insights/s{i}")["signal"], urgent, text)

    def test_synthesizer_gets_wording_and_its_own_slot_for_new_results(self):
        questions.add(self.out, "researcher_j1", "Does the bound extend to the torus?")
        lemma = bank.add(self.out, "researcher_j1", "Lemma", 1, 1, 1)
        bank.independent_result(self.out, lemma, "REFUTED", "Counterexample", "no", {})
        wakes.scan(self.out, self.cfg)
        wakes.batch(self.out, flush=True)
        row = next(r for r in db.rows(self.out) if r["target"] == "synthesizer")
        self.assertIn("torus", row["data"]["evidence"][0]["questions"][0]["question"])
        self.assertEqual(mail.lane(row), "synthesis")
        self.assertEqual(mail.lane(dict(row, data=dict(evidence=[dict(delta=dict(completed_since=3))]))), "")

    async def test_only_provers_submit_and_the_author_hears_a_rejection(self):
        for role, allowed in (("messenger", False), ("literature_survey", False), ("researcher", True)):
            row = dict(id=role, role=role, target=role + "_j1", seat=role + "#1", line="l", data={})
            call = actions.execute(self.out, self.cfg, row, *commands.parse("submit\nproof: P."), "s" + role)
            if not allowed:
                with self.assertRaisesRegex(ValueError, "Only Explorers"):
                    await call
        job = db.job(self.out, (await call)[0]["id"])
        job.update(number=7, state="running")
        with patch("hybrid.review.verify_proof", new=AsyncMock(return_value=(False, "Gap in step 2"))):
            await loop.run_one(self.out, self.cfg, None, "", {}, AsyncMock(), job)
        last = board.read_all(self.out)[-1]
        self.assertEqual(last["to"], ["researcher_j1"])
        self.assertIn("Gap in step 2", last["text"])

    async def test_no_pause_while_a_proof_is_in_review(self):
        row = self.turn("asker", state="running")
        pending = db.enqueue(self.out, "s", "submit", "researcher_j1", dict(proof="P"))
        with self.assertRaisesRegex(ValueError, "Finish your turn"):
            await actions.execute(self.out, self.cfg, row, *commands.parse("pause\nNothing can change."), "p1")
        db.save(self.out, dict(pending, state="done"))
        await actions.execute(self.out, self.cfg, row, *commands.parse("pause\nNothing can change."), "p2")
        self.assertEqual(row["pause"], "Nothing can change.")


if __name__ == "__main__":
    unittest.main()
