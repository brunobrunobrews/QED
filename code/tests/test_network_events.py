import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from shared import board
from shared import flow_events
from hybrid import commands as cmd
from store import jobs as db
from shared import knowledge
from shared import lemma_bank as bank
from shared import model_runner
from hybrid import events as net
from hybrid import opening


class NetworkEvents(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)

    def send(self,raw,who="teacher"):
        verb,d=cmd.parse(raw)
        return net.record(self.out,{"target":who},verb,d,raw+who)

    def test_retired_network_verbs_are_rejected(self):
        for retired in ("community\nSmall graphs", "practice\nDraw a diagram", "adopt r1",
                        "retire r1", "join M1", "leave M1", "argument L1 L2\nconditions: none\nproof: p",
                        "share obstacle\nBlocked", "specialize\nSmall cases", "match r1 M1\nLink",
                        "introduce @a @b\nCompare", "in-progress", "opportunities"):
            with self.subTest(verb=retired.split()[0]):
                with self.assertRaises(ValueError):
                    cmd.parse(retired)

    def test_semantic_is_passive(self):
        self.send("listen finding involutions")
        board.post(self.out,"key_prover","Self-inverse permutations",context=dict(research=True))
        net.notify(self.out,board.read_all(self.out))
        # Retired connector no longer receives push signals; direct keyword hits still deliver passively.
        self.assertFalse([s for s in db.rows(self.out,"signals") if s["target"]=="connector"])
        board.post(self.out,"key_prover","These involutions split cleanly",context=dict(research=True))
        net.notify(self.out,board.read_all(self.out))
        notices=[m for m in board.read_all(self.out) if m["context"].get("listener")]
        self.assertEqual(len(notices),1)
        self.assertFalse(notices[0]["context"]["request"])

    def test_frame_and_scope(self):
        self.send("listen claim L1")
        opening.capture(self.out)
        opening.capture(self.out)
        self.send("listen claim L2")
        opening.capture(self.out)
        frames=opening.playback(self.out)["timeline"]
        self.assertEqual(len(frames),2)
        self.assertEqual(len(opening.playback(self.out,frames[0]["created"])["records"]),1)
        db.write(self.out,"exposure",dict(independent=True))
        self.assertRaises(ValueError,opening.playback,self.out,frames[0]["created"])

    def test_claim_listener_and_correction(self):
        bank.add(self.out,"teacher","Claim",1,1,1)
        self.send("listen claim L1 --repeat")
        net.notify(self.out,[])
        self.assertFalse(db.rows(self.out,"listener"))
        with patch("shared.lemma_bank.get",return_value=dict(status="verified",statement="A")):
            pins=opening.pin_support(self.out,"Apply L1.",{})
            self.assertFalse(opening.support_changes(self.out,pins))
            net.notify(self.out,[])
            net.notify(self.out,[])
        self.assertTrue(opening.support_changes(self.out,pins))
        self.assertEqual(len(db.rows(self.out,"listener")),1)

    def test_flow_privacy(self):
        token=flow_events.scope.set((self.out,"strategist","turn_strategist_18"))
        self.addCleanup(flow_events.scope.reset,token)
        flow_events.provider(json.dumps(dict(type="item.started",item=dict(type="command_execution",command="node test.js --secret example"))))
        flow_events.provider('{"type":"item.completed","item":{"type":"reasoning","text":"secret"}}')
        flow_events.command(self.out,"teacher","post\nsecret","done")
        events=flow_events.read(self.out)
        self.assertEqual([e["label"] for e in events],["node · test.js","post"])
        self.assertNotIn("secret",json.dumps(events))

    async def test_isolated_turn(self):
        db.write(self.out,"exposure",dict(independent=True))
        with patch("shared.model_runner.run_dir",return_value=str(self.out)),patch("shared.model_runner._provider_call",return_value="ok") as call:
            await model_runner.run_model("codex","test",str(self.out),{})
            self.assertTrue(call.await_args.args[3]["codex"]["_methodologist"])
            self.assertNotEqual(str(self.out),call.await_args.args[2])
            with self.assertRaisesRegex(ValueError,"tool-free"):
                await model_runner.run_model("gemini","test",str(self.out),{})
