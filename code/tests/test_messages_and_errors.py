"""What agents read when a command is refused, and who a message says it is from. Disposable families only. No live providers."""
import contextvars
import tempfile
import unittest
from pathlib import Path

from hybrid import actions
from hybrid import commands as cmd
from hybrid import review
from hybrid import wakes as dispatch
from shared import board, lemma_bank, prompt_text
from store import jobs as db
from store import questions, tracks


class MessagesAndErrors(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Every flat graph is 3-colorable.")
        self.cfg = {"decomposition": {"research": {"chair_led": True}, "strategist": {"count": 3}}}
        dispatch.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(serial=2, mode="hybrid", number=4))
        tracks.open_track(self.out, "strategist", title="Flows", target="Flows exist", bridge="Implies the theorem",
                          kill_condition="A counterexample", plan="First missing step: a bound.")
        questions.add(self.out, "researcher_j1", "Is the bound sharp?", track="T1")
        self.row = dict(target="researcher_j1", role="researcher", id="turn", seat="researcher#1", line="work", data={})

    async def act(self, text, **row):
        verb, d = cmd.parse(text)
        return (await actions.execute(self.out, self.cfg, dict(self.row, **row), verb, d, "s/" + text))[0]

    async def refused(self, text, *parts, **row):
        with self.assertRaises(ValueError) as caught:
            await self.act(text, **row)
        for part in parts:
            self.assertIn(part, str(caught.exception), text)

    async def test_a_refusal_says_what_would_work(self):
        """Each command here is one an agent really wrote and then had to guess at."""
        item = lemma_bank.add(self.out, "detailed_verifier", "Bridgeless graphs flow.", 0, 0, 0)
        lemma_bank.independent_result(self.out, item, "VERIFIED", "Checked.", "The proof.", {})
        letter = board.post(self.out, "researcher_j2", "Only for you.", to=["researcher_j1"])["id"]
        reader = dict(role="synthesizer", target="synthesizer", seat="synthesizer#1")
        await self.refused("PASS", "'PASS' is not a command", "outside the qed block")
        await self.refused("disposition Q1 blocked L1\nIt waits.", "L1 is already verified", "disposition Q1 resolved L1", **reader)
        await self.refused(f"disposition Q1 reopened M{letter}\nNew.", f"M{letter} was sent to a colleague", **reader)
        await self.refused("track target T1 For every graph, flows exist.", "after target: on the next line", "refuted")
        await self.refused("track assign T1 @researcher_j2", "start investigation --track T1 --with @researcher_j2")
        await self.refused("track open T4\ntitle: Cuts\nkill: A gap", "still needs target:, bridge: on")
        await self.refused("track bridge T1 plausible", "why the target of T1 gives the theorem")
        await self.refused("invite 2 researchers to look at cuts", "2 is not an address", "lines below")
        await self.refused("wait on the independent T1 check", "listen settled current")
        with self.assertRaisesRegex(ValueError, "L2 is not verified"):
            review.conflict(self.out, ["L1", "L2"])

    async def test_a_track_can_be_named_first_and_a_wait_can_be_a_sentence(self):
        await self.act("track T1 target: Every flow is nowhere zero")
        self.assertEqual(tracks.get(self.out, "T1")["target"], "Every flow is nowhere zero")
        asked = board.post(self.out, "researcher_j1", "Any bound?", to=["strategist"], type="question")["id"]
        await self.act(f"wait on reply M{asked} while I work")

    def test_a_message_says_who_sent_it(self):
        def hybrid():
            prompt_text.organ_names.set(True)
            return [cmd.signed(dict(id=1, text="Hi", **{"from": who}, to=["strategist"])) for who in ("strategist", "orchestrator", "human")]
        agent, harness, human = contextvars.copy_context().run(hybrid)
        self.assertEqual(agent["from"], "@allocator, a fellow agent and not the human director")
        self.assertEqual((harness["from"], human["from"]), ("the Harness, an automatic notice", "the human director"))
        self.assertEqual(agent["to"], ["allocator"])

    def test_assigned_work_says_who_assigned_it(self):
        def question(actor):
            row = db.enqueue(self.out, "i/" + actor, "investigation", actor, dict(question="Is it so?", track="T1"), target="researcher_j1")
            row.update(role="researcher", seat="researcher#1", number=1)
            return cmd.prompt(self.out, self.cfg, row).split("# The question\n", 1)[1].split("\n")[0]
        self.assertEqual(question("strategist"), "From @orchestrator, a fellow agent and not the human director: Is it so?")
        self.assertEqual(question("human"), "From the human director: Is it so?")
        self.assertEqual(question("researcher_j1"), "Is it so?")


if __name__ == "__main__":
    unittest.main()
