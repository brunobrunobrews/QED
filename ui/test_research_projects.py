"""Exercise the real file handoff without starting a provider or live project."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

import server
import projects
from shared import research_projects as rp
import subproject_manager as manager
from shared import subprojects as sp
from shared import dialogue
from shared import board
from shared import roles
from modes.loose import research as loose_research
from modes.tight import research_landscape as landscape


class Portfolio(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(projects, "ROOT", tmp))
        self.enterContext(patch.dict("os.environ", QED_HARNESS="1"))
        self.cfg = {"prover":{"mode":"tight"},"decomposition":{"strategist":{"enabled":True},
            "parallel":{"branches":1},"research":{"chair_led":True}}}
        self.root = projects.create("Parent theorem", cfg=self.cfg)
        self.enterContext(patch.object(projects,"running",side_effect=lambda d:str(d)==self.root))
        self.enterContext(patch.object(projects,"pid",return_value=123))
        self.data = dict(question="Every tree of order two has a leaf.",context="Used in induction.",
                         success="Proof or counterexample.",mode="loose",reason="Settle base case.")
        self.launched = []
        self.enterContext(patch("shared.research_projects.wait",AsyncMock(return_value={})))

    def receipts(self):
        folder = Path(self.root, "research", "hybrid")
        folder.mkdir(parents=True, exist_ok=True)
        addr = "key_prover_j1_b1"
        for n in range(1, 9):
            sp.write(folder / f"{n}.json", dict(number=n, action="branches", done=True, result=[
                dict(address=addr, question="Check leaf order", result=f"case {n}", done=True)]))
        return dict(from_assignment=addr, number=4, mode="loose", question="Extend the leaf argument")

    async def test_assignment_preserves_selected_history_and_never_starts_on_promotion(self):
        order = self.receipts()
        self.assertEqual(landscape.concentration(self.root)["consecutive_same_team"], 8)
        src = Path(self.root, "tmp", order["from_assignment"], "leaf.md")
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text("lemma")
        for wrong in (dict(number=9), dict(from_assignment="../bad"), dict(from_assignment="key_prover_j2_b3")):
            with self.assertRaises(ValueError):
                manager.promote_assignment(self.root, {**order, **wrong})
        child = manager.promote_assignment(self.root, order)
        self.assertEqual(manager.promote_assignment(self.root, order), child)
        row, = sp.requests(self.root)
        self.assertEqual(row["state"], "parked")
        meta = sp.read_object(Path(child, "human_help", "brief_files", "assignment-history.json"))
        self.assertEqual([x["report"] for x in meta["reports"]], [f"case {n}" for n in range(1, 5)])
        src.write_text("replacement")
        self.assertEqual((Path(child) / src.relative_to(self.root)).read_text(), "lemma")
        orbit, = server._flow_family(self.root)["projects"]
        self.assertEqual(orbit["id"], Path(child).name)
        self.assertFalse(orbit["active"])
        self.assertFalse(self.launched)
        await rp.commission(self.root, self.cfg, None, dict(op="activate", id=row["id"], reason="check"),
                            "hybrid/9", family_decision=True)
        manager.sync(self.root, self.launched.append)
        self.assertEqual(self.launched, [child])
        self.assertFalse(Path(child, "research", "renewal.json").exists())

    async def test_assignment_commission_and_family_transfer(self):
        order = self.receipts()
        await rp.commission(self.root, self.cfg, None, dict(order, reason="test"),
                            "hybrid/9", family_decision=True)
        manager.sync(self.root, self.launched.append)
        child, = self.launched
        row = rp.propose(self.root, "teacher", self.data)
        manager.sync(self.root, self.launched.append, request_id=row["id"], action="park")
        src = Path(child, "research", "note-1.json")
        src.parent.mkdir(parents=True, exist_ok=True)
        sp.write(src, dict(claim="A leaf", actor="key_prover"))
        lead = dict(source=Path(child).name + "/note-1", target=Path(self.root).name + "/" + row["id"],
                    test="count edges", conditions="finite tree")
        memory = dict.fromkeys(("established", "provisional", "refuted", "open", "unused", "owners"), "see note")
        with patch("shared.private_review.ask", AsyncMock(side_effect=[memory, dict(leads=[
                dict(lead, source="forged"), lead, lead])])) as ask:
            await asyncio.gather(*(rp.reconnect(self.root,self.cfg,None) for _ in range(2)))
            self.assertEqual(ask.await_count, 2)
        self.assertEqual(landscape.portfolio(self.root)["teacher"], memory)
        transfer, = server._flow_family(self.root)["transfers"]
        self.assertEqual(transfer["source"], Path(child).name)
        self.assertEqual(self.launched, [child])

    async def test_question_visibility_follows_reciprocal_links(self):
        from shared import knowledge
        from modes.tight import investigations
        child = manager.promote_assignment(self.root, self.receipts())
        knowledge.save_note(child, "key_prover", dict(question="Can an isolated point occur?",
            conditions="finite trees", evidence="single vertex", why="base case"))
        item, = knowledge.question_brief(self.root)["recent"]
        self.assertTrue(item["id"].startswith(Path(child).name + "/"))
        order = dict(from_question=item["id"], op="authorize", reason="base case", owner="key_prover",
            scope="trees", claim="every tree has a leaf", assumptions="finite", test="count",
            why="induction", success="keep", failure="revise", stop_if="example")
        investigations.decide(self.root, self.cfg, "approved", [order])
        self.assertEqual(knowledge.question_brief(child)["unassigned"], 0)
        with patch.object(knowledge, "family", side_effect=lambda out: iter([Path(out).resolve()])):
            self.assertEqual(knowledge.question_brief(child)["unassigned"], 1)
            self.assertFalse(knowledge.question_brief(self.root)["recent"])
            with self.assertRaisesRegex(ValueError, "attached"):
                investigations.decide(self.root, self.cfg, "stale", [dict(order, test="enumerate")])

    async def test_dormant_then_activate_once(self):
        row = rp.propose(self.root,"teacher",self.data,"ST2")
        other = rp.propose(self.root,"human",self.data,"ST3")
        self.assertEqual(row["id"],other["id"])
        self.assertEqual(other["consumers"],["ST2","ST3"])
        self.assertFalse(manager.child_path(row).exists())
        self.assertNotIn(row["state"],sp.WAITING)
        for _ in range(2):
            self.assertEqual(await rp.commission(self.root,self.cfg,None,self.data,"hybrid/1",family_decision=True),{})
            manager.sync(self.root,self.launched.append)
        self.assertEqual(len(self.launched),1)
        child = self.launched[0]
        self.assertEqual(projects.quick(projects.config(child))["harness_mode"],"loose")
        self.assertTrue(manager.parent_chain(child))
        sp.write(Path(child,"subproject_result.json"),dict(request=row["id"],theorem=row["theorem"],proof="proof"))
        manager.sync(self.root,self.launched.append)
        self.assertEqual(sp.requests(self.root)[0]["state"],"returned")

    async def test_child_is_visible_and_promotion_never_launches(self):
        await rp.commission(self.root, self.cfg, None, self.data, "action", family_decision=True)
        manager.sync(self.root, self.launched.append)
        child, = self.launched
        rid = sp.requests(self.root)[0]["id"]
        for ephemeral in (True, False):
            rows = json.loads((await server.api_projects(None)).body)["projects"]
            entry = next(x for x in rows if x["id"] == child)
            self.assertEqual(entry["parent"], self.root)
            self.assertEqual(entry["depth"], 1)
            self.assertIs(entry["ephemeral"], ephemeral)
            self.assertIs(manager.snapshot(self.root, self.cfg)["items"][0]["ephemeral"], ephemeral)
            self.assertIs(manager.snapshot(child, projects.config(child))["origin"]["ephemeral"], ephemeral)
            if ephemeral:
                manager.sync(self.root, self.launched.append, request_id=rid, action="promote")
        self.assertEqual(self.launched, [child])
        self.assertTrue(manager.parent_chain(child))
        self.assertFalse(rp.portfolio(self.root)[0]["ephemeral"])
        with self.assertRaises(ValueError):
            manager.sync(self.root, self.launched.append, request_id=rid, action="dismiss", confirmed=True)
        manager.manual_stop(self.root, sp.requests(self.root)[0])
        manager.sync(self.root, self.launched.append, request_id=rid, action="park")
        self.assertFalse(manager.snapshot(child, projects.config(child))["origin"]["ephemeral"])
        await rp.commission(self.root, self.cfg, None, dict(op="dismiss", id=rid, reason="ruled out"),
                            "auto", family_decision=True)
        saved = sp.requests(self.root)[0]
        self.assertEqual(saved["state"], "declined")
        self.assertTrue(manager.linked(saved, self.root))
        self.assertTrue(Path(child, "problem.tex").is_file())

    async def test_dismissal_live_hitl_and_operator_confirmation(self):
        row = rp.propose(self.root, "teacher", self.data)
        def decide(action, **kwargs):
            manager.sync(self.root, self.launched.append, request_id=row["id"], action=action, **kwargs)
        with self.assertRaisesRegex(ValueError, "Confirm"):
            decide("dismiss")
        order = dict(id=row["id"], op="dismiss", reason="superseded")
        self.cfg["decomposition"]["hitl"] = {"mode":"hitl"}
        await rp.commission(self.root, self.cfg, None, order, "decision/1", family_decision=True)
        pending = sp.requests(self.root)[0]
        self.assertEqual(pending["state"], "proposed")
        self.assertEqual(pending["dismiss_request"]["reason"], "superseded")
        self.assertNotIn(pending["state"], sp.WAITING)
        decide("keep", review_source="decision/1")
        await rp.commission(self.root, self.cfg, None, order, "decision/2", family_decision=True)
        with self.assertRaises(ValueError):
            decide("dismiss", confirmed=True, review_source="decision/1")
        decide("dismiss", confirmed=True, review_source="decision/2")
        self.assertFalse(rp.portfolio(self.root))
        self.assertFalse(self.launched)

    async def test_hitl_override_and_reuse(self):
        self.cfg["decomposition"]["hitl"] = {"mode":"hitl"}
        projects.save_config(self.root,self.cfg)
        await rp.commission(self.root,self.cfg,None,self.data,"decision",family_decision=True)
        row = sp.requests(self.root)[0]
        self.assertEqual(row["state"],"pending")
        manager.sync(self.root,self.launched.append,request_id=row["id"],action="approve",mode="hybrid")
        child = self.launched[0]
        self.assertEqual(projects.quick(projects.config(child))["harness_mode"],"hybrid")
        marker = Path(child,"saved.md")
        marker.write_text("counterexample")
        manager.manual_stop(self.root,sp.requests(self.root)[0])
        manager.sync(self.root,self.launched.append,request_id=row["id"],action="park")
        await rp.commission(self.root,self.cfg,None,dict(self.data,mode="tight"),"again",family_decision=True)
        manager.sync(self.root,self.launched.append,request_id=row["id"],action="approve")
        self.assertEqual(self.launched,[child,child])
        self.assertEqual(marker.read_text(),"counterexample")
        self.assertEqual(projects.quick(projects.config(child))["harness_mode"],"tight")
        self.assertEqual(sp.read_object(Path(child,"research","handoff.json"))["previous"],"hybrid")

    async def test_role_and_custom_assignment(self):
        self.assertEqual(board.resolve_handles(["@loose_prover"]),["key_prover"])
        self.assertNotIn("loose_prover",dialogue.specialties(self.cfg,self.root))
        self.cfg.update(prover={"mode":"loose"},loose={"prover":{"model":"old","provider":"codex"}})
        projects.with_orchestrator(self.cfg)
        self.assertEqual(roles.agent(self.cfg,"key_prover")["model"],"old")

    async def test_revival_is_advisory_and_handoff_runs_once(self):
        row = rp.propose(self.root,"key_prover",self.data)
        manager.sync(self.root,self.launched.append,request_id=row["id"],action="park")
        source = Path(self.root).name + "/note-1"
        Path(self.root, "research").mkdir(exist_ok=True)
        sp.write(Path(self.root, "research", "note-1.json"), dict(claim="Found a leaf."))
        reply = dict(leads=[dict(target=Path(self.root).name + "/" + row["id"], source=source,
                                 conditions="finite tree", test="Remove the leaf.")])
        with patch("shared.private_review.ask", AsyncMock(side_effect=[{}, reply])) as ask:
            await rp.reconnect(self.root,self.cfg,None)
            await rp.reconnect(self.root,self.cfg,None)
            self.assertEqual(ask.await_count, 2)
        saved = rp.portfolio(self.root)[0]
        self.assertEqual(saved["state"],"parked")
        self.assertEqual(saved["connection"]["source"],source)
        self.assertFalse(self.launched)
        rp.record_transition(self.root,"loose","hybrid","Review existing calculations.")
        with patch("shared.private_review.ask",AsyncMock(return_value={"brief":"Check the failed base case."})) as ask:
            await rp.teach_transition(self.root,self.cfg,None)
            await rp.teach_transition(self.root,self.cfg,None)
            self.assertEqual(ask.await_count,1)

    async def test_denied_funding_and_ancestor_guards(self):
        with patch("shared.family_chair.consult",AsyncMock(return_value={"action":"decline","reason":"Already done."})):
            result = await rp.commission(self.root,self.cfg,None,self.data,"loose/1")
        self.assertIn("withheld",result["error"])
        self.assertEqual(sp.requests(self.root)[0]["state"],"proposed")
        self.assertFalse(self.launched)

    def test_optional_checkpoint_and_loose_request(self):
        record = dict(established="No proof.",obstruction="Parity mismatch.",next="Reverse the edge.")
        msg = "answer\n```qed-checkpoint\n"+json.dumps(record)+"\n```"
        self.assertEqual(rp.collect(self.root,"key_prover",msg).strip(),"answer")
        self.assertEqual(rp.checkpoints(self.root)[0]["next"],record["next"])
        req = dict(stage="subproject",project=self.data)
        self.assertEqual(loose_research.parse("```qed-tight\n"+json.dumps(req)+"\n```"),req)
        with self.assertRaises(ValueError):
            rp.propose(self.root,"teacher",dict(self.data,question="Parent theorem"))
