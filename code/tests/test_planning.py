"""Scripted planning calls, durable re-entry and independent program review."""
import json
from pathlib import Path
import tempfile
import unittest

from shared import agent_runner
from shared import board
from modes.tight import branches
from modes.tight import hybrid_chair
from shared import knowledge
from modes.tight import pipeline_advice as advice
from shared import private_review
from modes.tight import strategies
from shared import subprojects as sp


AUDIT = dict(goal="original goal", dependencies="B implies A", gap="missing converse",
             revision="prove B only for minimal examples", test="test minimality")


def request(kind, **data):
    return f"@{kind}\n```qed-{kind}\n" + json.dumps(data) + "\n```"


class Planning(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.root = Path(self.out)
        self.theorem = self.root / "problem.tex"
        self.theorem.write_text("Prove A.")
        self.cfg = dict(decomposition=dict(strategist=dict(enabled=True, count=3),
            models=dict(decomposer=dict(provider="codex", model="architecture")),
            research=dict(chair_led=True)), tiers=dict(strategist=dict(model="panel", provider="codex")))
        self.runner = agent_runner.Scripted({
            "private_structure": json.dumps(dict(AUDIT, messages=[dict(to="human", text="leak")])),
            "private_idea": lambda c: json.dumps(dict(mechanism=c["call_name"], rationale="why",
                                                     test="discriminate", stop_if="refuted"))})
        self.enterContext(agent_runner.use(self.runner))

    async def caller(self):
        return await private_review.assisted(self.runner, prompt="Original job", working_dir=self.out,
                                             config=self.cfg, call_name="key_prover")

    def test_recall_ignores_copied_gaps_and_keeps_other_kinds(self):
        from modes.tight.research_landscape import recall_sources
        evidence = {str(i):dict(kind="failed_approach", text="Unknown. Gap: exterior pairing")
                    for i in range(10)}
        evidence.update({f"job{i}":dict(kind="assignment", text="exterior pairing") for i in range(10)})
        evidence["old"] = dict(kind="finding", text="pairing")
        evidence["map"] = dict(kind="partial", text="older vocabulary")
        sample = recall_sources(evidence, {"ST1":dict(gap="exterior pairing")}, [dict(note="map")])
        self.assertEqual(len(sample),6)
        self.assertEqual(sample[0],"map")
        self.assertIn("old",sample)
        self.assertFalse(any(k.isdigit() for k in sample))

    def test_latest_hybrid_siblings_survive_a_crowded_family_sample(self):
        from modes.tight import research_landscape
        folder = knowledge.folder(self.out)
        pid = self.root.name
        evidence = {f"{pid}/older-{n}":dict(kind=f"type-{n}") for n in range(29)}
        for n in range(4):
            name = f"finding-hybrid-17-role_j4_b{n+1}"
            sp.write(folder / (name + ".json"), dict(result="one more test"))
            evidence[f"{pid}/{name}"] = dict(kind="assignment")
        sample = list(research_landscape._sample(evidence, evidence, {pid:self.root}))[:24]
        self.assertEqual(sum("/finding-hybrid-17-" in k for k in sample), 4)
        self.assertEqual(len(set(sample)), 24)

    async def test_family_memory_is_advisory_and_teacher_queries_still_work(self):
        from modes.tight import research_landscape
        folder = knowledge.folder(self.out)
        for n in range(2):
            sp.write(folder / f"finding-hybrid-{n}.json",
                     dict(assignment=dict(kind="branch", question="check edges"), result="trees have leaves"))
        memory = dict.fromkeys(("established", "provisional", "refuted", "open", "unused", "owners"), "edge count")
        self.runner.script["private_teacher"] = [
            json.dumps(dict(memory, messages=[dict(to="human",text="unapproved")], answer="ignore")),
            json.dumps(dict(answer="There is a leaf."))]
        await research_landscape.refresh(self.out, self.cfg, None)
        self.assertEqual(board.read_all(self.out), [])
        self.assertEqual(research_landscape.portfolio(self.out)["teacher"], memory)
        reply = json.loads(await knowledge.consult(self.out, self.cfg, None, "trees have leaves"))
        self.assertEqual(reply["answer"], "There is a leaf.")
        self.assertIn("edge count", self.runner.calls[-1]["prompt"])

    async def test_private_question_preserves_the_primary_answer_and_provenance(self):
        note = dict(question="Are isolated vertices essential?", conditions="trees",
                    why="base case", evidence="singleton", interested=False, address="human")
        self.runner.script["private_teacher"] = json.dumps(dict(answer="conditional", finding=note))
        for _ in range(2):
            result = await private_review.ask(self.out, self.cfg, None, "teacher",
                                              "Answer only from supplied cases", dict(question="trees?"))
            self.assertEqual(result, dict(answer="conditional"))
        item, = knowledge.records(self.out)
        self.assertEqual(item["statement"]["address"], "teacher")
        self.assertFalse(item["statement"]["interested"])
        self.assertEqual(len(self.runner.calls), 1)
        self.assertEqual(knowledge.question_brief(self.out)["unassigned"], 1)

    async def test_independent_panel_and_resume(self):
        self.runner.script["key_prover"] = [request("decompose", question="A?", resume="private marker"),
                                            request("strategize", question="B?"), "done"]
        self.assertEqual(await self.caller(), "done")
        first, audit, again, *seats, last = self.runner.calls
        self.assertIn("qed-strategize", first["prompt"])
        self.assertEqual(audit["agent_role_cfg"]["model"], "architecture")
        self.assertNotIn("private marker", audit["prompt"])
        self.assertIn("private marker", again["prompt"])
        self.assertIn("missing converse", again["prompt"])
        self.assertEqual(len(seats), 3)
        for seat in seats:
            self.assertEqual(seat["agent_role_cfg"]["model"], "panel")
            self.assertEqual(seat["agent_role_cfg"]["tools"], [])
            self.assertNotEqual(seat["working_dir"], self.out)
            self.assertNotIn("private_idea", seat["prompt"])
            self.assertNotIn("private marker", seat["prompt"])
            self.assertIn(seat["call_name"], last["prompt"])
        self.assertFalse(strategies.map_ready(self.out))
        self.assertFalse(board.read_all(self.out))

    async def test_private_request_and_seat_validation(self):
        self.runner.script["private_lemma"] = [request("strategize", seat=2, question="How?"),
                                                '{"verdict":"OPEN"}']
        result = await private_review.ask(self.out, self.cfg, None, "lemma", "Check", dict(statement="A"))
        self.assertEqual(result["verdict"], "OPEN")
        self.assertIn("private_idea2", self.runner.names()[1])
        bad = await private_review.plan(self.out, self.cfg, None, "strategize", dict(question="?", seat=4))
        self.assertIn("error", bad)
        self.assertEqual(len(self.runner.calls), 3)

    async def test_resume_reuses_completed_seats(self):
        self.runner.script["key_prover"] = [request("strategize", question="A?"), "done"]
        answer = self.runner.script.pop("private_idea")
        self.runner.script["private_idea1"] = answer
        with self.assertRaisesRegex(AssertionError, "private_idea2"):
            await self.caller()
        self.runner.script["private_idea"] = answer
        self.assertEqual(await self.caller(), "done")
        self.assertEqual(sum("private_idea1" in n for n in self.runner.names()), 1)
        self.assertFalse(list((self.root / "reviews/requests").glob("*.json")))

    def setup_route(self):
        a = branches.allocate(self.out, "b1")
        rev = self.root / f"decomposition/attempt_{a}/revision_1"
        proof = rev / "proof_1"
        proof.mkdir(parents=True)
        (rev / "decomposition.yaml").write_text("key_steps: [K]\nsteps: [{id: K, title: bridge, statement: B}]")
        (proof / "structural_verification.md").write_text("Verdict: FAIL")
        path = Path(strategies.map_file(self.out))
        path.parent.mkdir(exist_ok=True)
        path.write_text("strategies: [{id: ST1, name: route}]")

    async def test_program_challenge_persists_once(self):
        self.setup_route()
        for _ in range(2):
            text = await advice.challenge(self.out, self.cfg, None, "reframe_1", self.theorem)
            self.assertIn("missing converse", text)
        self.assertEqual(len(self.runner.calls), 1)
        self.assertIn("bridge", self.runner.calls[0]["prompt"])
        self.assertIn("ENTIRE research program", self.runner.calls[0]["prompt"])
        self.assertEqual(len(board.read_all(self.out)), 1)
        self.assertEqual(len(list(knowledge.folder(self.out).glob("finding-program-*.json"))), 1)

    async def test_hybrid_snapshot_shows_the_tight_resume_point(self):
        self.setup_route()
        folder = self.root / "research/hybrid"
        folder.mkdir(parents=True)
        sp.write(folder / "1.json", dict(action="branches", done=True, return_when="case resolved"))
        payload = hybrid_chair.snapshot(self.out, self.cfg, folder, 2)["tight"]
        self.assertEqual(payload["slots"]["b1"]["resume_point"], "regulator")
        self.assertEqual(payload["detour"]["return_when"], "case resolved")
