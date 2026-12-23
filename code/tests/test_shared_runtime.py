"""Offline regression coverage for the three leadership policies."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from shared import board
from hybrid import loop as engine
from store import jobs as db
from modes.loose import prover as loose_prover
from shared import safe_stop


class SharedRuntime(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = temp.name
        self.proof = Path(self.out, "proof.md")
        Path(self.out, "problem.tex").write_text("Is 2 prime?")
        self.cfg = {"prover":{"mode":"tight"}, "decomposition":{
            "parallel":{"max_concurrent_agents":1, "branches":4},
            "strategist":{"enabled":True}, "hitl":{"mode":"hitl"}}}
        self.runner = agent_runner.Scripted({"turn_synthesizer_closeout":"Verified 2."})
        self.enterContext(agent_runner.use(self.runner))
        self.enterContext(patch("shared.safe_stop.crash_stop"))

    async def run_lead(self, callback):
        return await asyncio.wait_for(engine.run(self.out, self.cfg, None, "", {}, None, callback), 30)

    async def test_pipeline_keeps_stage_gate_on_continue(self):
        lead = AsyncMock(return_value=None)
        with patch("shared.hitl.active_gate",return_value={"kind":"plan"}):
            await self.run_lead(lead)
            await self.run_lead(lead)
        lead.assert_awaited_once()
        self.assertEqual(db.rows(self.out)[0]["state"], "pipeline_wait")
        self.proof.write_text("Unverified")
        self.assertIsNone(await self.run_lead(lead))
        self.assertEqual(lead.await_count, 2)
        self.assertEqual([r["kind"] for r in db.rows(self.out)], ["tight"])
        self.assertEqual(self.runner.names(), [])
        self.assertFalse(db.read(self.out, "closure"))

    async def test_loose_receipt_and_synthesizer_close_once(self):
        self.cfg["prover"]["mode"] = "loose"
        async def prove():
            self.proof.write_text("Prime")
            return "Prime"
        lead = AsyncMock(side_effect=prove)
        for _ in range(2):
            self.assertEqual(await self.run_lead(lead), "Prime")
        lead.assert_awaited_once()
        self.assertEqual(self.runner.names(), ["turn_synthesizer_closeout"])
        self.assertEqual(db.read(self.out,"closure")["state"], "complete")

    async def test_switch_parks_interrupted_driver(self):
        pending = db.enqueue(self.out,"old","turn","human",{},target="strategist")
        with self.assertRaises(safe_stop.SafeStop):
            await self.run_lead(AsyncMock(side_effect=safe_stop.SafeStop()))
        self.cfg["prover"]["mode"]="loose"
        await self.run_lead(AsyncMock(return_value=None))
        self.cfg["prover"]["mode"]="tight"
        await self.run_lead(AsyncMock(return_value=None))
        self.assertEqual(db.job(self.out,pending["id"])["state"], "ready")
        self.assertEqual(sorted(r["kind"] for r in db.rows(self.out) if r["state"]=="done"),["loose","tight"])
        self.assertFalse(self.runner.calls)

    async def test_one_lead_with_legacy_parallel_checkpoints(self):
        Path(self.out,"loose").mkdir()
        loose_prover._save_state(self.out,{"branch_state":{"b1":{}, "b2":{"last_completed_round":2}}})
        with patch("modes.loose.prover._run_optional_brainstorm",return_value=""), \
             patch("modes.loose.prover._run_branch",return_value=None) as branch:
            await loose_prover.run_loose_prover(problem_file="",output_dir=self.out,config=self.cfg,
                                               prompts_dir="",claude_opts={})
        branch.assert_awaited_once()
        self.assertEqual(branch.await_args.kwargs["branch"],"b1")
        state=loose_prover.load_state(self.out)
        self.assertEqual(state["branches"],1)
        self.assertIn("b2",state["branch_state"])

    async def test_single_slot_can_answer_while_lead_is_between_calls(self):
        self.cfg["prover"]["mode"]="loose"
        self.runner.script={"turn_teacher_":"Check the parity case."}
        msg=board.post(self.out,"human","What is missing?",to=["teacher"],type="question",
                       context={"director":True,"thread":"discussion","request":True})
        async def lead():
            while not any(m.get("reply_to")==msg["id"] for m in board.read_all(self.out)):
                await asyncio.sleep(.05)
        await self.run_lead(lambda: asyncio.wait_for(lead(), 12))
        self.assertEqual(len(self.runner.names()),1)

    async def test_public_lead_has_mail_private_review_does_not(self):
        self.cfg["prover"]["mode"]="loose"
        async def lead():
            for name in ("loose_prover_main_r1","private_lemma"):
                await agent_runner.call(call_name=name,prompt="Stage",working_dir=self.out,config=self.cfg)
        self.runner.script={"loose_prover_main_r1":"Draft","private_lemma":"Review"}
        await self.run_lead(lead)
        self.assertIn("inbox.json",self.runner.calls[0]["prompt"])
        self.assertNotIn("inbox.json",self.runner.calls[1]["prompt"])
        self.assertEqual(db.rows(self.out,"roster")[0]["role"],"key_prover")
        self.assertEqual(sum(bool(m["context"].get("opening")) for m in board.read_all(self.out)),1)
