"""No network or provider processes. Exercise persisted decisions across Continue."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from modes.tight import branches
from shared import board
from shared import seminar
from shared import ledger
from modes.tight import chair_control
from modes.tight import prover as dp
from shared import hitl
from shared import knowledge
from shared import family_chair
from modes.tight import research
from shared import safe_stop
from shared import settings
from modes.tight import strategies
from shared import subprojects as sp


YES = dict(action="continue", reason="This checks the remaining odd case",
           test="Check the odd boundary", change="Even boundaries work", stop_if="An odd cycle survives")
MISSION = dict(YES, action="experiment", question="Does parity suffice?", kind="adversarial",
               why_separate="The proof assumes parity. A fresh critic must construct a witness.",
               deliverable="An explicit odd cycle", decision="Discard the parity route if one exists")
RESULT = dict(result="An odd cycle survives", limitations="Only checked size three", next="Test size five")


class Allocation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name, "parent").resolve()
        self.root.mkdir()
        self.out = str(self.root)
        (self.root/"problem.tex").write_text("Find the cycle")
        self.policy = dict(quota_only=True)
        self.cfg = {"decomposition": {"research": self.policy, "max_decompositions": 1,
                    "strategist": {"enabled": True, "attempts_per_strategy": 1, "stagnation_after": 0}}}
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}, {id: ST2}]")
        branches.allocate(self.out, "b1")
        strategies.assign(self.out, 1, preferred="ST1")
        strategies.record_judgment(self.out, "ST1", 1, dict(verdict="VIABLE", gap="Odd cycle"))
        self.state = dp.DecompositionState(self.out, "b1")
        self.state.attempt = branches.allocate(self.out, "b1")
        self.enterContext(patch.object(dp, "route_brief", AsyncMock()))
        ledger.record(self.out, "decomposer_create", "decomposer@b1", "test", [])
        ledger.record(self.out, "strategy_judge_a1_ST1", "strategy_judge@b1", "test", [])
        self.runner = agent_runner.Scripted({"private_teacher": "{}", "private_chair": json.dumps(YES)})
        self.enterContext(agent_runner.use(self.runner))

    async def check(self):
        return await research.checkpoint(self.state, self.cfg, None, previous=1)

    async def test_revisit_past_plan_cap(self):
        self.runner.script["private_chair"] = json.dumps(dict(YES, action="rotate"))
        for n in range(2, 5):
            if n > 2:
                self.state.attempt = branches.allocate(self.out, "b1")
            await dp.strategy_for_attempt(self.state, "problem.tex", "", "", self.cfg, {})
            sid = strategies.assigned(self.out, n)
            self.assertIsNotNone(sid)
            strategies.record_judgment(self.out, sid, n, dict(verdict="VIABLE", gap="test cycle"))
        self.assertIsNone(strategies.plan_budget(self.out, self.cfg)["limit"])
        self.assertEqual(len(strategies.assignments(self.out)), 4)
        self.assertEqual(len(self.runner.calls), 6)
        self.assertIn(YES["test"], research.instructions(self.out, "b1", 4))
        self.assertFalse(research.instructions(self.out, "b1", 5))

    async def test_chair_retains_viable_route_then_rotates_on_repeated_test(self):
        await dp.strategy_for_attempt(self.state, "problem.tex", "", "", self.cfg, {})
        self.assertEqual(strategies.assigned(self.out, 2), "ST1")
        strategies.record_judgment(self.out, "ST1", 2, dict(verdict="VIABLE"))
        self.state.attempt = branches.allocate(self.out, "b1")
        await dp.strategy_for_attempt(self.state, "problem.tex", "", "", self.cfg, {})
        self.assertEqual(strategies.assigned(self.out, 3), "ST2")

    async def test_pause_interviews_then_resumes_a_concrete_test(self):
        self.runner.script.update(private_chair=[json.dumps(dict(action="pause", reason="The gap remains")),
                                                 json.dumps(YES)], exchange_interview="Try a triangle")
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        with patch.object(strategies, "statuses", return_value={}):
            self.assertTrue(await self.check())
            self.assertEqual(len(self.runner.calls), 1)
            self.assertIn("INTERVIEW", hitl.active_gate(self.out)["summary"])
            hitl.approve(self.out)
            await self.check()
        self.assertIn("Try a triangle", self.runner.calls[-1]["prompt"])
        self.assertIn(YES["test"], research.instructions(self.out, "b1", 2))
        self.assertFalse((self.root/"research"/"interim").exists())

    async def test_unclear_answer_pauses_until_operator_continue(self):
        self.runner.script["private_chair"] = "go"
        with self.assertRaises(safe_stop.SafeStop):
            await self.check()
        await self.check()
        self.assertEqual(len(self.runner.calls), 1)

    def test_seminar_old_settings_and_override(self):
        self.policy.update(conference=False, conference_chance=37)
        self.assertFalse(settings.research(self.cfg)["seminar"])
        self.assertEqual(settings.research(self.cfg)["seminar_chance"], 37)
        self.policy.update(seminar=True, seminar_chance=0)
        self.assertTrue(settings.research(self.cfg)["seminar"])
        self.assertEqual(settings.research(self.cfg)["seminar_chance"], 0)

    async def test_automatic_chair_and_opt_ins(self):
        defaults = ["adversarial", "seminar"]
        self.assertEqual(research._choices(self.state, self.cfg), defaults)
        self.policy["hybrid"] = True
        self.assertEqual(research._choices(self.state, self.cfg), defaults + ["residency"])
        self.cfg["decomposition"]["parallel"] = dict(branches=2)
        self.assertEqual(research._choices(self.state, self.cfg), defaults)
        self.policy["competing"] = True
        self.assertEqual(research._choices(self.state, self.cfg), defaults + ["competing"])
        self.policy.update(adversarial=False, seminar=False)
        self.assertEqual(research._choices(self.state, self.cfg), ["competing"])
        self.policy.clear()
        await self.check()
        self.assertTrue(any(call["call_name"].startswith("private_chair") for call in self.runner.calls))
        self.assertIsNone(strategies.plan_budget(self.out, self.cfg)["limit"])

    async def test_human_gate_then_chair_revokes(self):
        self.policy["hybrid"] = True
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        self.runner.script.update(private_chair=[json.dumps(dict(MISSION, kind="residency")), json.dumps(dict(
            action="stop", reason="The odd cycle settles it"))], private_researcher=json.dumps(RESULT))
        self.assertTrue(await self.check())
        self.assertEqual(hitl.active_gate(self.out)["kind"], "experiment")
        self.assertEqual(len(self.runner.calls), 1)
        hitl.approve(self.out)
        await self.check()
        await self.check()
        self.assertEqual(len(self.runner.calls), 3)
        self.assertIn("settles it", research.instructions(self.out, "b1", 2))
        self.assertEqual(self.runner.calls[1]["agent_role_cfg"]["tools"], [])

    async def test_concurrent_revocation_cancels_call(self):
        self.policy["hybrid"] = True
        done = asyncio.Event()
        async def wait(*args):
            try:
                self.policy["adversarial"] = False
                await asyncio.sleep(30)
            finally:
                done.set()
        with patch.object(research.private_review, "ask", wait):
            data = await research.experiment(self.state, self.cfg, None, MISSION, 1)
        self.assertTrue(done.is_set())
        self.assertIn("revoked", data["reason"])

    async def test_periodic_check_missing_usage_and_deduplication(self):
        sp.write(self.root/"token_usage.json", dict(calls=[dict(input_tokens=0, output_tokens=0)]))
        strategies.assign(self.out, 2, preferred="ST2")
        for proof in (1, 2, 2, 3, 3):
            self.state.proof = proof
            await research.checkpoint(self.state, self.cfg, None, failure="odd cycle")
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn('"missing_usage": 1', self.runner.calls[0]["prompt"])

    async def test_investigations_are_gated_before_tight_branch_execution(self):
        from modes.tight import investigations as inv
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        proposal = dict(claim="Graph has a cycle", assumptions="simple", test="find cycle",
                        why="need parity", success="reduce", failure="switch", stop_if="found")
        qid = inv.propose(self.out,"decomposer",proposal,route="ST1")
        orders=[dict(id=qid,op="authorize",scope="odd cycles",reason="needed")]
        self.runner.script.update(private_chair=json.dumps(dict(YES,orders=orders)),
                                  investigation_decomposer="triangle")
        self.assertTrue(await self.check())
        self.assertEqual(hitl.active_gate(self.out)["kind"], "investigations")
        self.assertEqual(len(self.runner.calls),1)
        hitl.approve(self.out)
        await self.check()
        await self.check()
        self.assertEqual(len(self.runner.calls),2)
        self.assertIn("triangle",inv.portfolio(self.out)[0]["latest"])
        self.assertIn("triangle",board.directed_focus(self.out,"decomposer"))

    async def test_cartographer_and_teacher(self):
        edge = dict(relation="requires", confidence="medium", why="Odd case", to="cycle")
        edge["from"] = "ST1"
        self.runner.script["private_cartographer"] = json.dumps(dict(edges=[edge, dict(edge, confidence="proved")]))
        for _ in range(2):
            advice = await knowledge.map_event(self.out, self.cfg, None, "plan-1", "parity")
            self.assertIn("medium", advice)
            self.assertNotIn("proved", advice)
        self.assertEqual(len(self.runner.calls), 1)
        result = await knowledge.consult(self.out, self.cfg, None, "cycle")
        self.assertIn("parent/graph-plan-1", result)
        self.assertIn("advisory", result)

    async def test_repair_report_reaches_family_orchestrator_once_on_replay(self):
        from modes.tight import hybrid_chair
        child, row = self.attach(self.root, "a")
        folder = child/"decomposition/attempt_1/revision_1"
        (folder/"proof_1").mkdir(parents=True)
        sp.write(folder/"decomposition.yaml", dict(steps=[dict(id="STEP5")]))
        (folder/"proof_1/regulator_decision.md").write_text("Selection gap")
        work = dict(route="ST1", revision=2, plan=dict(steps=[dict(id="STEP6")]))
        change = dict(before="STEP5", after="STEP6", assessment="reformulates", confidence="high",
                      obligation="Every graph admits a choice", remaining="Find a compatible pair",
                      reusable="One witness works", implication="No uniform construction",
                      why="Both require the same selector")
        self.runner.script["private_cartographer"] = json.dumps(dict(repairs=[
            change, dict(change, before="STEP1"), dict(change, after="STEP5"),
            dict(change, assessment="verified"), dict(change, confidence="certain")]))
        for _ in range(2):
            await knowledge.map_event(str(child), self.cfg, None, "plan-1", work)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn("Selection gap", self.runner.calls[0]["prompt"])
        chart = sp.read_object(knowledge.folder(child)/"graph-plan-1.json")
        self.assertEqual(chart["repairs"][0]["changes"], [change])
        for project in (str(child), self.out):
            reports = [m for m in board.read_all(project) if m["from"] == "cartographer"]
            self.assertEqual(len(reports), 1)
            self.assertIn("strategist", reports[0]["to"])
            self.assertIn("human", reports[0]["to"])
            self.assertIn("STEP5 → STEP6", reports[0]["text"])
        for i in range(10):
            board.post(self.out, "cartographer", f"Other advice {i}", to=["strategist"])
        snap = hybrid_chair.snapshot(self.out, self.cfg, self.root/"research/hybrid", 1)
        self.assertIn(change["why"], snap["directed"])
        self.assertNotIn(change["why"], board.directed_focus(self.out, "decomposer"))
        await self.check()
        chair = next(c for c in self.runner.calls if c["call_name"].startswith("private_chair"))
        self.assertIn(change["why"], chair["prompt"])
        sp.save(self.root, dict(row, state="released"))
        folder2 = folder.parent/"revision_2"
        folder2.mkdir()
        sp.write(folder2/"decomposition.yaml", work["plan"])
        self.runner.script["private_cartographer"] = json.dumps(dict(repairs=[
            dict(change, before="STEP6", assessment="resolves", why="Found a construction")]))
        await knowledge.map_event(str(child), self.cfg, None, "plan-1", dict(work, revision=3))
        chart = sp.read_object(knowledge.folder(child)/"graph-plan-1.json")
        self.assertEqual([r["revision"] for r in chart["repairs"]], [2, 3])
        self.assertNotIn("Found a construction", board.directed_focus(self.out, "strategist"))
        self.assertIn("Found a construction", board.directed_focus(str(child), "strategist"))
        self.assertNotIn(change["why"], board.directed_focus(str(child), "strategist"))

    def test_previous_repair_is_scoped_to_route_and_requires_prior_evidence(self):
        from modes.tight import repair_comparison
        folder = self.root/"decomposition/attempt_1/revision_2"
        (folder/"proof_1").mkdir(parents=True)
        sp.write(folder/"decomposition.yaml", dict(steps=[dict(id="STEP8")]))
        work = dict(route="ST1", revision=1, plan=dict(steps=[dict(id="STEP2")]))
        self.assertIsNone(repair_comparison.previous(self.out, "plan-2", work))
        (folder/"proof_1/regulator_decision.md").write_text("Try again")
        self.assertIsNone(repair_comparison.previous(self.out, "plan-2", dict(work, route="ST2")))
        prior = repair_comparison.previous(self.out, "plan-2", work)
        self.assertEqual((prior["attempt"], prior["revision"]), (1, 2))

    def attach(self, parent, letter):
        rid = letter * 16
        child = parent.parent/("subproject-" + rid)
        child.mkdir()
        (child/"problem.tex").write_text("Odd cycle")
        sp.write(child/"subproject_origin.json", dict(parent=str(parent), request=rid))
        row = dict(id=rid, actor="strategist", created=1, attempt=1, revision=1, direct=True,
                   state="started", theorem="Claim", digest="", strategy="ST1", step="STEP8",
                   context="context", branch="b1")
        with sp.lock(parent):
            sp.save(parent, row)
        return child, row

    def test_family_only_and_release(self):
        child, row = self.attach(self.root, "a")
        grandchild, _ = self.attach(child, "b")
        self.assertEqual(set(knowledge.family(grandchild)), {self.root, child, grandchild})
        self.assertTrue(knowledge.search(grandchild, "cycle"))
        sp.save(self.root, dict(row, state="released"))
        self.assertFalse(knowledge.search(grandchild, "cycle"))
        self.assertEqual(list(knowledge.family(self.root)), [self.root])

    async def test_unproved_child_teaches_chair_before_route_review(self):
        child, row = self.attach(self.root, "a")
        sp.write(knowledge.folder(self.root)/"teacher-1.json", dict(learned="Parent attempt"))
        sp.save(self.root, dict(row, theorem="Odd cycle", state="unproved", funding_ended=True))
        for n in range(1, 10):
            sp.write(knowledge.folder(child)/f"teacher-{n}.json", dict(learned=f"cycle {n}"))
        reply = dict(learned="Even cases survive", warning="Odd case open",
                     implications="Try ST2", next_test="Colour the rim")
        self.runner.script["private_teacher"] = json.dumps(reply)
        await family_chair.brief_children(self.out, self.cfg, None, "b2")
        self.assertFalse(self.runner.calls)
        await dp.strategy_for_attempt(self.state, "problem.tex", "", "", self.cfg, {})
        teacher, chair = self.runner.calls[:2]
        self.assertIn("private_teacher", teacher["call_name"])
        self.assertIn("private_chair", chair["call_name"])
        for n in range(1, 10):
            self.assertIn(f"cycle {n}", teacher["prompt"])
        self.assertIn("Colour the rim", chair["prompt"])
        saved = next(i for i in knowledge.records(self.out) if "teacher-child-" in i["id"])
        self.assertEqual(saved["status"], "advisory")
        self.assertEqual(saved["statement"]["outcome"], "unproved")
        await family_chair.brief_children(self.out, self.cfg, None, "b1")
        self.assertEqual(len([c for c in self.runner.names() if "private_teacher" in c]), 1)
        self.assertEqual(len([m for m in board.messages_for(self.out, "strategist") if m["from"]=="teacher"]), 1)
        sp.save(self.root, dict(row, state="released"))
        self.assertFalse(family_chair.child_briefs(self.root))
        self.assertFalse(any("teacher-child-" in i["id"] for i in knowledge.records(self.out)))

    async def test_nested_brief_retries_incomplete_response_and_partial_delivery(self):
        parent, _ = self.attach(self.root, "a")
        child, row = self.attach(parent, "b")
        sp.save(parent, dict(row, theorem="Odd cycle", state="returned"))
        self.runner.script["private_teacher"] = ["{}", json.dumps(dict(
            learned="Parity", warning="Check hypotheses", implications="Odd case", next_test="Rim"))]
        async def deliver():
            await family_chair.brief_children(str(parent), self.cfg, None, "b1")
        with self.assertRaisesRegex(ValueError, "Incomplete Teacher"):
            await deliver()
        post = board.post
        def interrupted(out, *args, **kwargs):
            if Path(out) == self.root:
                raise OSError("interrupted")
            return post(out, *args, **kwargs)
        with patch.object(board, "post", interrupted), self.assertRaises(OSError):
            await deliver()
        sp.save(parent, dict(row, theorem="Odd cycle", state="reopened"))
        await deliver()
        self.assertEqual(len(self.runner.calls), 2)
        for project in (self.root, parent):
            self.assertEqual(len(board.messages_for(str(project), "strategist")), 1)
        self.assertEqual(family_chair.child_briefs(self.root)[0]["child"], child.name)

    async def test_link_changes_during_teacher_call(self):
        child, row = self.attach(self.root, "a")
        sp.save(self.root, dict(row, theorem="Odd cycle", state="refuted"))
        def detach(_):
            sp.save(self.root, dict(row, state="released"))
            return json.dumps(dict(learned="Parity", warning="Gap", implications="Odd", next_test="Rim"))
        self.runner.script["private_teacher"] = detach
        await family_chair.brief_children(self.out, self.cfg, None, "b1")
        self.assertEqual(len(self.runner.calls), 1)
        self.assertFalse(board.messages_for(self.out, "strategist"))
        self.assertFalse(family_chair.child_briefs(self.root))

    def investment(self, hitl_mode=False):
        child, row = self.attach(self.root, "a")
        models = {"strategist": dict(provider="codex", model="root-choice", reasoning_effort="high")}
        cfg = dict(decomposition=dict(models=models, strategist=dict(enabled=True),
                                      hitl=dict(mode="hitl" if hitl_mode else "auto")))
        sp.write(self.root/"project_config.yaml", cfg)
        sp.write(knowledge.folder(self.root)/"teacher-1.json", dict(learned="Reusable parity lemma"))
        sp.write(knowledge.folder(self.root)/"graph-plan-1.json", dict(test="Test the rim"))
        out = str(child)
        Path(strategies.map_file(out)).write_text("strategies: [{id: ST1}, {id: ST2}]")
        branches.allocate(out, "b1")
        strategies.assign(out, 1, preferred="ST1")
        strategies.record_judgment(out, "ST1", 1, dict(verdict="VIABLE", gap="Odd cycle"))
        state = dp.DecompositionState(out, "b1")
        state.attempt = branches.allocate(out, "b1")
        return state, row

    async def test_family_checkpoint_uses_root_model_and_local_accounting(self):
        state, row = self.investment()
        self.cfg["decomposition"]["models"] = dict(strategist=dict(provider="codex", model="local-choice"))
        await research.checkpoint(state, self.cfg, None, previous=1)
        await research.checkpoint(state, self.cfg, None, previous=1)
        self.assertEqual(len(self.runner.calls), 1)
        call = self.runner.calls[0]
        self.assertEqual(call["agent_role_cfg"]["model"], "root-choice")
        for text in ("Find the cycle", "Odd cycle", "Reusable parity lemma", "Test the rim", row["id"]):
            self.assertIn(text, call["prompt"])
        self.assertTrue(list((self.root/"research/allocations").glob("*.json")))
        self.assertTrue(list(Path(state.output_dir, "reviews", "chair").glob("*.json")))
        self.assertIn(YES["test"], research.instructions(state.output_dir, "b1", 2))
        self.assertFalse(research.instructions(self.out, "b1", 2))
        self.assertIn("Family Orchestrator", board.read_all(self.out)[-1]["text"])

    async def test_concurrent_family_requests_see_prior_decisions(self):
        state, _ = self.investment()
        first = asyncio.Event()
        finish = asyncio.Event()
        calls = []

        async def decide(out, config, tracker, actor, task, data):
            calls.append(data["allocation"]["recent"])
            if len(calls) == 1:
                first.set()
                await finish.wait()
            return YES

        with patch.object(family_chair.private_review, "ask", decide):
            one = asyncio.create_task(family_chair.consult(
                state.output_dir, self.cfg, None, "child", "Review", {}))
            await asyncio.wait_for(first.wait(), 3)
            two = asyncio.create_task(family_chair.consult(
                self.out, self.cfg, None, "root", "Review", {}))
            await asyncio.sleep(0)
            self.assertEqual(calls, [[]])
            finish.set()
            await asyncio.wait_for(asyncio.gather(one, two), 5)
        self.assertEqual(calls[1][0]["event"], "child")

    async def test_nested_investment_cannot_self_authorize_after_detach(self):
        state, row = self.investment()
        grand, _ = self.attach(Path(state.output_dir), "b")
        answer = await family_chair.consult(str(grand), self.cfg, None, "research follow-up", "Review", {})
        self.assertEqual(answer["action"], "continue")
        self.assertIn("Find the cycle", self.runner.calls[0]["prompt"])
        self.assertEqual(self.runner.calls[0]["agent_role_cfg"]["model"], "root-choice")
        sp.save(self.root, dict(row, state="released"))
        with self.assertRaises(ValueError):
            await family_chair.consult(str(grand), self.cfg, None, "research follow-up", "Review", {})
        self.assertEqual(len(self.runner.calls), 1)

    async def test_family_cannot_switch_local_route_and_resume_requires_renewal(self):
        state, row = self.investment()
        self.runner.script["private_chair"] = [json.dumps(dict(YES, action="switch", target="ST2")),
                                                json.dumps(YES)]
        with self.assertRaises(safe_stop.SafeStop):
            await research.checkpoint(state, self.cfg, None, previous=1)
        self.assertFalse(strategies.steering(state.output_dir))
        await research.resume_investment(state.output_dir, self.cfg, None)
        await research.resume_investment(state.output_dir, self.cfg, None)
        self.assertEqual(len(self.runner.calls), 2)
        self.assertIn("resume investment", self.runner.calls[1]["prompt"])

    async def test_family_hitl_gates_child_experiment(self):
        state, _ = self.investment(True)
        self.runner.script["private_chair"] = json.dumps(MISSION)
        self.assertTrue(await research.checkpoint(state, self.cfg, None, previous=1))
        self.assertEqual(hitl.active_gate(state.output_dir)["kind"], "experiment")
        self.assertEqual(len(self.runner.calls), 1)

    async def test_family_hitl_release_only_after_approval(self):
        state, row = self.investment(True)
        self.runner.script["private_chair"] = json.dumps(dict(action="release", reason="Another route suffices"))
        await research.checkpoint(state, self.cfg, None, previous=1)
        self.assertEqual(hitl.active_gate(state.output_dir)["kind"], "family_release")
        hitl.approve(state.output_dir)
        with patch("shared.model_runner.run_id", return_value="live"), self.assertRaises(safe_stop.SafeStop):
            await research.checkpoint(state, self.cfg, None, previous=1)
        receipt = sp.read_object(Path(state.output_dir, "research", "withdrawal.json"))
        self.assertEqual(receipt["request"], row["id"])
        self.assertEqual(sp.requests(self.root)[0]["state"], "started")
        self.assertTrue(safe_stop.requested(state.output_dir, "live"))
        self.assertEqual(len(self.runner.calls), 1)

    async def test_switch_to_viable(self):
        strategies.assign(self.out, 3, preferred="ST2")
        strategies.mark(self.out, "ST2", "viable")
        self.runner.script["private_chair"] = json.dumps(dict(YES, action="switch", target="ST2"))
        await self.check()
        self.assertEqual(strategies.steering(self.out)["b1"]["strategy"], "ST2")
        self.assertTrue(strategies.apply_steering(self.out, "b1", self.cfg))
        self.assertEqual(strategies.assigned(self.out, 2), "ST2")
        self.assertEqual(strategies.statuses(self.out)["ST1"]["status"], "viable")

    async def test_hybrid_tight_returns_after_failed_check_without_running_regulator(self):
        self.policy.update(chair_led=True)
        self.cfg["decomposition"].update(economy=dict(prechecks=False), lemma_bank=dict(enabled=False))
        strategies.assign(self.out, 2, preferred="ST2")
        self.runner.script.update(private_cartographer="{}", private_monitor="{}")
        async def write(state, **kw):
            state.save_decomposition({"steps": [{"id": "A"}]})
            Path(state.get_proof_dir(), "proof.md").write_text("candidate")
            return {}
        async def fail(state, **kw):
            Path(state.get_proof_dir(), "structural_verification.md").write_text("FAIL: missing parity")
            return dict(verdict="CONTINUE", phase="structural", feedback="missing parity")
        self.enterContext(patch.object(dp, "run_decomposer", AsyncMock(return_value={"steps": [{"id": "A"}]})))
        self.enterContext(patch.object(dp, "run_proof_writers", write))
        self.enterContext(patch.object(dp, "run_verification_cascade", fail))
        regulator = self.enterContext(patch.object(dp, "run_regulator", AsyncMock(side_effect=AssertionError)))
        proof = await dp._run_line(str(self.root/"problem.tex"), "", self.out, self.cfg,
                                   str(Path(__file__).resolve().parents[2]/"prompts"), {}, branch="b1")
        self.assertEqual(proof, "")
        regulator.assert_not_awaited()
        self.assertEqual(branches.current(self.out, "b1"), 2)
        self.assertEqual(dp.detect_decomposition_resume(self.out, 2)["resume_point"], "regulator")

    async def test_no_count_budget_in_chair_prompt_or_real_repair_loop(self):
        self.cfg["decomposition"].update(max_revisions=1, max_proof_attempts=1,
            economy=dict(prechecks=False), lemma_bank=dict(enabled=False),
            models=dict(regulator=dict(provider="codex", model="test")))
        controls = chair_control.instructions(self.out, self.cfg, {})
        self.assertNotIn("grant_plans", controls)
        self.assertNotIn("max_revisions", controls)
        strategies.assign(self.out, 2, preferred="ST2")
        self.runner.script.update(private_cartographer="{}", private_monitor="{}")
        seen = []
        async def write(state, **kw):
            seen.append((state.attempt, state.revision, state.proof))
            Path(state.get_proof_dir(), "proof.md").write_text("mathematical argument")
            return {}
        failed = dict(verdict="CONTINUE", phase="structural", feedback="missing parity")
        self.enterContext(patch.object(dp, "run_decomposer", AsyncMock(return_value={"steps": [{"id": "A"}]})))
        self.enterContext(patch.object(dp, "run_proof_writers", write))
        self.enterContext(patch.object(dp, "run_verification_cascade", AsyncMock(
            side_effect=[failed, failed, failed, {"verdict": "DONE"}])))
        regulator = self.enterContext(patch.object(agent_runner, "call", AsyncMock(
            side_effect=["Decision: REVISE_PROOF", "Decision: REVISE_PLAN", "Decision: REVISE_PROOF"])))
        await dp._run_line(str(self.root/"problem.tex"), "", self.out, self.cfg,
                           str(Path(__file__).resolve().parents[2]/"prompts"), {}, branch="b1")
        self.assertEqual(seen, [(2,1,1), (2,1,2), (2,2,1), (2,2,2)])
        self.assertIn("max_proof_attempts: uncapped", regulator.call_args.kwargs["prompt"])
        self.assertTrue(any(n.startswith("private_chair") for n in self.runner.names()))

    async def test_residency_preserves_notes_without_polluting_output(self):
        note = dict(claim="Odd orbit", conditions="Cycle of length three", evidence="Orbit 123",
                    next="Try length five", status="verified", actor="forged")
        block = "```qed-finding\n" + json.dumps(note) + "\n```"
        self.runner.script.update(key_prover="A partial result\n"+block, loose_prover=block)
        from shared import agent_workspace
        self.enterContext(patch.object(agent_workspace.qed_tool, "init_db", return_value=self.root/"test.db"))
        token = dp.CURRENT_STATE.set(self.state)
        self.addCleanup(dp.CURRENT_STATE.reset, token)
        for name, config in (("key_prover", self.cfg), ("loose_prover", {"prover":{"mode":"loose"}})):
            reply = await agent_runner.call(agent_role_cfg={}, prompt="try parity", working_dir=self.out,
                                           config=config, call_name=name)
            self.assertIn("Residency", self.runner.calls[-1]["prompt"])
            self.assertNotIn("qed-finding", reply)
            self.assertTrue(reply.startswith("## Outcome" if name == "loose_prover" else "A partial"))
        knowledge.collect(self.out, "key_prover", block)
        notes = knowledge.notes(self.out, 2)
        self.assertEqual({n["actor"] for n in notes}, {"key_prover","loose_prover"})
        self.assertTrue(all(n["status"] == "provisional" for n in notes))
        self.assertEqual(len(knowledge.recent(self.out)), 2)
        self.assertEqual(len(self.runner.calls), 2)
        self.assertTrue(knowledge.search(self.out, "orbit"))

    async def test_review_can_choose_a_subset_of_seminar_seats(self):
        self.policy["seminar_chance"] = 100
        ledger.record(self.out,"key_prover_a1_r1_p1","key_prover@b1","test",[])
        self.runner.script["private_chair"] = json.dumps(dict(MISSION,kind="seminar",
            agents=["parent/decomposer","strategy_judge"]))
        with patch.object(research,"experiment",new_callable=AsyncMock,return_value={}) as run:
            await self.check()
        plan = run.await_args.kwargs["agenda"]
        self.assertCountEqual(plan["speakers"],["parent/decomposer","parent/strategy_judge"])
        self.assertEqual(run.await_args.args[3]["seminar"]["total_calls"],7)

    async def test_seminar_requires_one_approval_and_resumes_critique(self):
        self.policy["seminar_chance"] = 100
        self.cfg["decomposition"]["hitl"] = dict(mode="hitl")
        self.runner.script.update(
            private_chair=json.dumps(dict(MISSION, kind="seminar")),
            private_seminar=lambda call: json.dumps(
                {"responses": [{"talk": 2, "text": "Does the odd case survive?"}]} if "Q&A 3/7" in agent_runner.current_activity()["task"]
                else {"responses": []} if "Q&A" in agent_runner.current_activity()["task"]
                else dict(RESULT, result=agent_runner.current_activity()["task"])))
        self.assertTrue(await self.check())
        self.assertIn("7 calls", hitl.active_gate(self.out)["summary"])
        self.assertEqual(len(self.runner.calls), 1)
        hitl.approve(self.out)
        original = research._step
        async def interrupt(state, cfg, tracker, packet):
            if packet["progress"]:
                raise safe_stop.SafeStop()
            return await original(state, cfg, tracker, packet)
        with patch.object(research, "_step", interrupt):
            with self.assertRaises(safe_stop.SafeStop):
                await self.check()
        await self.check()
        await self.check()
        self.assertEqual(len(self.runner.calls), 8)
        self.assertIn("100-150 words", self.runner.calls[1]["prompt"])
        self.assertNotIn("Presentation 1/7", self.runner.calls[2]["prompt"])
        self.assertIn("Presentation 1/7", self.runner.calls[3]["prompt"])
        self.assertIn("Presentation 2/7", self.runner.calls[3]["prompt"])
        self.assertNotIn("Does the odd case survive?", self.runner.calls[4]["prompt"])
        self.assertIn("Does the odd case survive?", self.runner.calls[5]["prompt"])
        record = next(r for r in knowledge.records(self.out) if r["kind"] == "assignment")
        qa = [s for s in record["statement"]["steps"] if s["phase"] == "Q&A"]
        self.assertEqual(len(qa), 1)
        self.assertEqual(qa[0]["target"], "parent/strategy_judge")
        self.assertIn("Coffee 5/7", self.runner.calls[6]["prompt"])
        self.assertIn("Summary 7/7", research.instructions(self.out, "b1", 2))
        self.assertNotIn("Presentation 1/7", research.instructions(self.out, "b1", 2))
        self.assertFalse(seminar.agenda(self.out, self.cfg)["speakers"])

    def test_speakers_see_their_own_work_when_asked_to_connect_it(self):
        plan = dict(speakers=["p/teacher", "p/cartographer"], host="p",
                    seats={"p/teacher": dict(role="teacher", project="p", work="Teacher notes", address="teacher_j2"),
                           "p/cartographer": dict(role="cartographer", project="p", work="Map notes")})
        talks = [dict(phase="Presentation", speaker=s, result="talk") for s in plan["speakers"]]
        qa = [dict(phase="Q&A", speaker=s, responses=[]) for s in plan["speakers"]]
        phases = {}
        for steps in ([], talks, talks + qa, talks + qa + [dict(phase="Coffee", speaker="p/teacher", result="x")] * 2):
            packet = seminar.packet(plan, {}, steps, "T")
            phases[packet["turn"]["phase"]] = packet["own_work"]
        self.assertEqual(phases["Presentation"]["work"], "Teacher notes")
        self.assertEqual(seminar.packet(plan, {}, [], "T")["turn"]["address"], "teacher_j2")
        self.assertIsNone(phases["Q&A"])
        self.assertEqual(phases["Coffee"]["work"], "Teacher notes")
        self.assertIsNone(phases["Summary"])

    def test_family_talks_and_one_coffee(self):
        child, row = self.attach(self.root, "a")
        board.post(str(child), "strategist_3", "A different pentagon", context={"call": "strategist_3_map_ideate"})
        plan = seminar.agenda(self.out, self.cfg)
        participants = plan["speakers"]
        self.assertEqual(len(participants), 3)
        self.assertIn(child.name + "/strategist_3", participants)
        turns = list(seminar.turns(plan))
        self.assertEqual([phase for phase, _, _ in turns],
                         ["Presentation"] * 3 + ["Q&A"] * 3 + ["Coffee"] * 3 + ["Summary"])
        self.assertEqual(seminar.estimate(plan)["total_calls"], 10)
        turn = dict(speaker=participants[0], phase="Q&A")
        contributions = seminar.questions(plan, turn, {"responses": [
            {"talk": 0, "text": "Invalid"}, {"talk": 1, "text": "Self"},
            {"talk": 2, "text": "Pass"}, {"talk": 3, "text": "What about odd cycles?"},
            {"talk": 3, "text": "Repeat"}]})
        self.assertEqual([r["target"] for r in seminar.contributions([contributions])], [participants[2]])
        with seminar.reserve(self.out, plan) as ok:
            self.assertTrue(ok)
            with seminar.reserve(str(child), plan) as other:
                self.assertFalse(other)
        self.assertTrue(seminar.valid(self.out, self.cfg, plan))
        sp.save(self.root, dict(row, state="released"))
        self.assertFalse(seminar.valid(self.out, self.cfg, plan))

    async def test_guest_withdrawal_stops_before_next_turn(self):
        child, row = self.attach(self.root, "a")
        # The waiting parent branch cannot host its own child's seminar.
        self.assertFalse(research._assignment_available(self.state, self.cfg, "seminar"))
        self.cfg["decomposition"]["parallel"] = {"branches": 2}
        row = dict(row, slot="b2", branch="b2")
        sp.save(self.root, row)
        self.assertTrue(research._assignment_available(self.state, self.cfg, "seminar"))
        board.post(str(child), "strategist_3", "Child proposal", context={"call": "strategist_3_map_ideate"})
        plan = seminar.agenda(self.out, self.cfg)
        mission = dict(MISSION, kind="seminar", seminar=seminar.estimate(plan))
        def release(call):
            sp.save(self.root, dict(row, state="released"))
            return json.dumps(RESULT)
        self.runner.script.update(private_seminar=release)
        answer = await research.experiment(self.state, self.cfg, None, mission, 1, agenda=plan)
        self.assertIn("detached", answer["reason"])
        self.assertEqual(len(self.runner.calls), 1)

    def test_failed_provers_rejoin_with_branch_evidence(self):
        branches.set_status(self.out, "b1", "exhausted")
        folder = self.root / "decomposition/attempt_1/revision_1/proof_1"
        folder.mkdir(parents=True)
        (folder / "key_steps.md").write_text("A blocked parity reduction")
        (folder / "proof.md").write_text("The failed assembly")
        agenda = seminar.agenda(self.out, self.cfg)
        self.assertEqual(agenda["speakers"][:2], ["parent/detail_prover/b1/ST1", "parent/key_prover/b1/ST1"])
        speaker = agenda["seats"]["parent/key_prover/b1/ST1"]
        self.assertEqual(speaker["work"], "A blocked parity reduction")
        self.assertEqual(speaker["judgment"]["gap"], "Odd cycle")

    async def test_repair_can_request_a_fresh_critic(self):
        strategies.assign(self.out, 2, preferred="ST2")
        self.policy["review_every"] = 1
        self.runner.script.update(private_chair=json.dumps(dict(MISSION, kind="adversarial")),
                                  private_critic=json.dumps(dict(RESULT, next="")))
        await research.checkpoint(self.state, self.cfg, None, failure="Wrong parity on the outer face")
        self.assertEqual([n.split("_")[1] for n in self.runner.names()], ["chair", "critic"])
        self.assertIn("Wrong parity on the outer face", self.runner.calls[1]["prompt"])
        self.assertIn("Which case is most likely to falsify", self.runner.calls[1]["prompt"])

    async def test_assignment_needs_a_reason_for_a_separate_call(self):
        self.policy["seminar_chance"] = 100
        self.runner.script["private_chair"] = json.dumps(dict(MISSION, why_separate=""))
        await self.check()
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn(MISSION["test"], research.instructions(self.out, "b1", 2))

    async def test_regular_draw_persists_even_before_chair_decision(self):
        with patch.object(research.secrets, "randbelow", return_value=10) as draw:
            with patch.object(research.private_review, "ask", side_effect=safe_stop.SafeStop):
                with self.assertRaises(safe_stop.SafeStop):
                    await self.check()
            draw.return_value = 0
            self.runner.script["private_chair"] = json.dumps(dict(MISSION, kind="seminar"))
            await self.check()
            draw.assert_called_once_with(100)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn('"experiments": ["adversarial"]', self.runner.calls[0]["prompt"])

    async def test_judged_stall_bypasses_draw_but_respects_opt_out(self):
        self.cfg["decomposition"]["strategist"]["stagnation_after"] = 1
        strategies.record_reward(self.out, "ST1", 1, 0)
        self.policy.update(seminar_chance=0, adversarial=False)
        self.runner.script.update(private_chair=json.dumps(YES))
        await self.check()
        self.assertIn("stall: no improvement", self.runner.calls[0]["prompt"])
        self.assertIn('"experiments": ["seminar"]', self.runner.calls[0]["prompt"])
        self.assertEqual(len(self.runner.calls), 1)

    async def test_equal_repair_failures_invite_a_seminar(self):
        self.policy.update(seminar_chance=0, review_every=2)
        strategies.assign(self.out, 2, preferred="ST2")
        for proof in (1, 2):
            self.state.proof = proof
            await research.checkpoint(self.state, self.cfg, None, failure="Failed on boundary cycle")
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn("stall: consecutive repairs", self.runner.calls[0]["prompt"])
        self.assertIn('"experiments": ["adversarial", "seminar"]', self.runner.calls[0]["prompt"])
