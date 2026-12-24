"""Exercise assembled model inputs without providers or live projects."""
import ast
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shared import agent_runner
from shared import assignment_directory
from shared import board
from shared import dialogue
from shared import family_chair
from modes.tight import hybrid_chair
from shared import ledger
from shared import model_runner
from shared import prompt_text


class PromptTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = str(self.root)
        (self.root / "problem.tex").write_text("Color a graph.")
        self.cfg = {"decomposition": {"strategist": {"enabled": True, "count": 3},
                                      "research": {"chair_led": True}}}

    def test_sections_and_placeholders(self):
        for path in prompt_text.ROOT.rglob("*.md"):
            body = path.read_text("utf8")
            keys = prompt_text.SECTION.findall(body)
            self.assertEqual(len(keys), len(set(keys)), path)
            for section in keys or [""]:
                key = path.relative_to(prompt_text.ROOT).with_suffix("").as_posix()
                if section:
                    key += "#" + section
                args = dict.fromkeys(prompt_text.FIELD.findall(body), "marker")
                self.assertTrue(prompt_text.load(key, **args), key)
        root = prompt_text.ROOT.parent
        for path in [*root.glob("code/**/*.py"), *root.glob("ui/*.py"), *root.glob("ui/routes/*.py")]:
            if path.name.startswith("test") or "__pycache__" in path.parts:
                continue
            for call in ast.walk(ast.parse(path.read_text("utf-8-sig"))):
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr == "load" and isinstance(call.func.value, ast.Name)
                        and call.func.value.id == "prompt_text" and isinstance(call.args[0], ast.Constant)):
                    key = call.args[0].value
                    with self.subTest(file=path.name, prompt=key):
                        prompt_text.load(key, **{kw.arg: "data" for kw in call.keywords})

    def test_standing_questions_for_every_agent(self):
        from hybrid import commands
        for role in board.ROLES:
            if role == "human":
                continue
            with self.subTest(role=role):
                questions = prompt_text.standing(role)
                self.assertIn("?", questions)
                body = commands.assemble(role, "Task", {}, "Help")
                self.assertIn(questions, body.split(commands.ANSWERS)[0])
                instructions = model_runner._standing_instructions("board_chat_"+role+"_7", {}, body, None)
                self.assertIsNone(instructions)
                self.assertIn(questions, model_runner._standing_instructions("board_chat_"+role+"_7", {}, "Task", None))

    def test_notebook_questions_before_reference(self):
        from hybrid import commands
        cases = {
            "strategist": ("our understanding of the original problem", "starting from scratch",
                           "momentum of their own", "independent checking", "what else has to wait"),
            "strategist_3": ("maximize what we learn", "never pursued our current approach"),
            "researcher": ("small experiment", "shared obstacle", "leave the question open"),
            "synthesizer": ("duplicates or already settled", "dissent is missing", "echoes a previously recorded"),
            "methodologist": ("decreasing relevance", "How horizontal", "become dormant"),
        }
        for role, phrases in cases.items():
            with self.subTest(role=role):
                text = commands.assemble(role, "Task", {}, "Help").split(commands.ANSWERS)[0]
                for phrase in phrases:
                    self.assertIn(phrase, text)

    def test_pipeline_guidance_and_independence(self):
        from hybrid import commands
        for call, role in (("strategist_1_map", "orchestrator"), ("strategist_1_map_ideate", "panel"),
                           ("loose_prover_main_r1", "key_prover"), ("private_structure_abc", "decomposer"),
                           ("easy_path_confirm_2", "detailed_verifier"), ("private_critic_abc", "adversarial"),
                           ("key_prover_subagent", "subagent"), ("methodologist_4", "methodologist")):
            with self.subTest(call=call):
                text = model_runner._standing_instructions(call, {}, "Task", "Format")
                self.assertIn(prompt_text.standing(role), text)
                self.assertTrue(text.endswith("Format"))
        for role in ("adversarial", "lemma_verifier", "structural_verifier"):
            body = commands.assemble(role, "", {"claim": "X"}, "Format", private=True)
            self.assertIn(prompt_text.standing(role), body)
            self.assertNotIn("knowledge search", body)
            self.assertNotIn("colleague", body)

    def test_role_catalog_follows_the_actual_panel(self):
        self.cfg["decomposition"]["research"]["adversarial"] = False
        roles = dialogue.specialties(self.cfg, self.out)
        self.assertEqual(set(roles), set(dialogue.eligible(self.cfg, self.out)) - {"strategist"})
        self.assertNotIn("adversarial", roles)
        self.assertNotIn("strategist_4", roles)
        self.assertNotEqual(roles["strategist_1"], roles["strategist_2"])
        guide = family_chair.mandate(self.cfg, self.root)
        self.assertIn("Detail Prover", guide)
        self.assertIn("Regulator", guide)
        self.assertIn("key_prover", guide)
        self.assertNotIn("<<", guide)

    def test_plan_identity_is_revision_specific(self):
        addresses = []
        for r, title in enumerate(("Triangle parity", "Cut parity"), 1):
            addr = f"key_prover_a8_r{r}_p1"
            addresses.append(addr)
            ledger.record(self.out, addr, "key_prover", "mock", [])
            plan = self.root / "decomposition" / "attempt_8" / f"revision_{r}"
            plan.mkdir(parents=True)
            (plan / "decomposition.yaml").write_text(json.dumps({
                "key_steps": ["STEP5"], "steps": [{"id": "STEP5", "title": title},
                                                     {"id": "STEP6", "title": "irrelevant"}]}))
        with patch("modes.tight.strategies.assignments", return_value={"8": "ST4"}):
            labels = assignment_directory.describe(self.out)
        for key, word in zip(addresses, ("Triangle", "Cut")):
            self.assertIn(word, labels[key])
            self.assertIn("ST4", labels[key])
            self.assertNotIn("irrelevant", labels[key])
        (plan / "decomposition.yaml").write_text("bad: [")
        self.assertIn("revision 2", assignment_directory.describe(self.out)[addresses[1]])

    async def test_future_mail_survives_role_cursor_and_retry(self):
        addr = "key_prover_a8_r3_p1"
        for text in ("Check triangle", "Check square"):
            board.post(self.out, "teacher", text, to=[addr])
        board.unread_for(self.out, "key_prover")
        runner = agent_runner.Scripted({".*": "OK"})
        with agent_runner.use(runner):
            for name in (addr, "key_prover_a8_r4_p1", addr):
                await agent_runner.call({}, "task", self.out, self.cfg, call_name=name)
        for i in (0, 2):
            for text in ("Check triangle", "Check square"):
                self.assertIn(text, runner.calls[i]["prompt"])
                self.assertNotIn(text, runner.calls[1]["prompt"])

    async def test_hybrid_job_number_is_an_address_not_a_reservation(self):
        addr = "key_prover_j2"
        board.post(self.out, "teacher", "For parity only", to=[addr])
        runner = agent_runner.Scripted({".*": "OK"})
        with agent_runner.use(runner):
            for role, n in (("decomposer", 2), ("key_prover", 3), ("key_prover", 2)):
                await hybrid_chair.work(self.out, self.cfg, None, role, f"{role}_j{n}", n,
                                        "New task", "Test")
        self.assertEqual(["For parity only" in c["prompt"] for c in runner.calls], [False, False, True])

    async def test_residency_controls_all_provers(self):
        runner = agent_runner.Scripted({".*": "OK"})
        with agent_runner.use(runner):
            for value in (True, False):
                self.cfg["decomposition"]["research"]["prover_residency"] = value
                for name in ("key_prover_a1_r1_p1", "detail_prover_a1_r1_p1", "single_prover_a1_r1_p1",
                             "loose_prover_main_r1", "decomposer_create"):
                    await agent_runner.call({}, "task", self.out, self.cfg, call_name=name)
                    text = runner.calls[-1]["prompt"]
                    self.assertEqual("Residency is your default" in text, value or "decomposer" in name)
                    self.assertIn("qed-python", text)
                    self.assertIn("@orchestrator", text)
                    self.assertIn("qed-ping", text)
                await hybrid_chair.work(self.out, self.cfg, None, "key_prover", "key_prover_j2_b1",
                                        2, "Find parity", "test")
                self.assertEqual("Residency is your default" in runner.calls[-1]["prompt"], value)

    def test_hybrid_does_not_duplicate_messages_under_generic_role(self):
        model_runner._ingest_board_from_call(self.out, "turn_key_prover_j2_2", "A reply")
        self.assertFalse(board.read_all(self.out))

    async def test_any_call_reads_messages_sent_to_its_address(self):
        board.post(self.out, "orchestrator", "Mine", to=["teacher_j3"])
        board.post(self.out, "orchestrator", "Another assignment", to=["teacher_j4"])
        board.post(self.out, "orchestrator", "For the extractor", to=["extractor_j5"])
        runner = agent_runner.Scripted({".*": "OK"})
        with agent_runner.use(runner):
            await agent_runner.call({}, "task", self.out, self.cfg, call_name="teacher_j3")
            with agent_runner.activity(address="extractor_j5"):
                await agent_runner.call({}, "task", self.out, self.cfg, call_name="proof_writeup_1")
        first, second = (c["prompt"] + (c.get("instructions") or "") for c in runner.calls)
        self.assertIn("Mine", first)
        self.assertNotIn("Another assignment", first)
        self.assertIn("For the extractor", second)

    def test_recipients_list_roles_and_agents_with_descriptions_below(self):
        from shared import dialogue
        from shared import assignment_directory
        short = dialogue.recipients(self.out, self.cfg)
        self.assertIn("@literature_survey, @orchestrator", short)
        self.assertNotIn("What relevant result or precedent", short)
        text = dialogue.recipients(self.out, self.cfg, full=True)
        self.assertIn("- @literature_survey\n  What relevant result or precedent", text)
        self.assertIn("- @strategy_judge\n  What survived this attempt", text)
        self.assertIn("- @orchestrator\n  The decision maker", text)
        self.assertNotIn("@strategist_4", text)
        board.post(self.out, "orchestrator", "Check STEP2", to=["key_prover_a1_r1_p1"])
        self.assertIn("- @key_prover_a1_r1_p1\n  not started", assignment_directory.render(self.out))

    def test_tight_prover_reads_briefs_sent_to_its_assignment(self):
        from modes.tight import prover as dp
        board.post(self.out, "teacher", "Check the boundary case first.", to=["key_prover_a2_r1_p1"])
        board.post(self.out, "teacher", "Not yours.", to=["key_prover_a3_r1_p1"])
        state = dp.DecompositionState(self.out)
        state.attempt = 2
        token = dp.CURRENT_STATE.set(state)
        try:
            text = dp.agent_instructions(self.out, "key_prover")
            unsent = dp.agent_instructions(self.out, "key_prover")
            board.commit_reads(board.claim_reads())  # what agent_runner.call does once the call returns
            again = dp.agent_instructions(self.out, "key_prover")
        finally:
            dp.CURRENT_STATE.reset(token)
        self.assertIn("Check the boundary case first.", text)
        self.assertNotIn("Not yours.", text)
        self.assertIn("Check the boundary case first.", unsent)
        self.assertNotIn("Check the boundary case first.", again)

    def test_loose_revision_keeps_the_brief_and_ideas(self):
        from modes.loose import prover as loose_prover
        text = loose_prover.revision_prompt(
            problem_file="p.tex", proof_file="proof.md", prev_report="r.md", work_dir="w",
            workspace_db="db", g_note="",
            context="\nHuman brief (`b.md`):\nUse parity.\n")
        self.assertIn("r.md", text)
        self.assertIn("Use parity.", text)

    def test_edit_and_substitution(self):
        with patch.object(prompt_text, "ROOT", self.root):
            path = self.root / "example.md"
            path.write_text("## [a]\n<<x>>")
            self.assertEqual(prompt_text.load("example#a", x="<<x>>"), "<<x>>")
            path.write_text("## [a]\nUpdated <<x>>")
            self.assertEqual(prompt_text.load("example#a", x="value"), "Updated value")
            with self.assertRaises(ValueError):
                prompt_text.load("example#missing")


class OrchestratorReview(unittest.IsolatedAsyncioTestCase):
    async def test_rules_follow_the_situation_and_arrive_on_request(self):
        from modes.tight import research
        from shared import private_review
        self.assertNotIn("Only commission an experiment", research.review_task(None))
        self.assertIn("Only commission an experiment", research.review_task(None, ["adversarial"]))
        with tempfile.TemporaryDirectory() as out:
            self.assertIn("qed-help", research.orders(out))
            prompts = []
            async def runner(**kw):
                prompts.append(kw["prompt"])
                return "```qed-help\ninvestigate\n```" if len(prompts) == 1 else '{"action":"continue"}'
            reply = await private_review.assisted(runner, prompt="Decide.", working_dir=out, config={},
                                                  call_name="private_chair_x", _planning_root=out)
        self.assertEqual(reply, '{"action":"continue"}')
        self.assertIn(prompt_text.load("shared/investigations#orders")[:60], prompts[1])


class CallNames(unittest.TestCase):
    def test_renamed_calls_keep_the_mailbox_of_their_old_names(self):
        from hybrid import mailbox as qed_mailbox
        for role in ("key_prover_j1_b1_1", "detail_prover_j2_1", "strategist_3", "teacher_4"):
            self.assertEqual(qed_mailbox.covers("turn_" + role), qed_mailbox.covers("hybrid_" + role), role)
        self.assertTrue(qed_mailbox.covers("investigation_key_prover_Q" + "a" * 20 + "_0"))

    def test_hybrid_reads_shared_texts_with_its_organ_names_and_tight_does_not(self):
        import contextvars
        import re
        from shared import board, prompt_text
        former = re.compile(r"\b(Orchestrator|Strategist|Researcher|Teacher|Cartographer|Connector|Extractor|Adversarial Reviewer)s?\b")
        keys = [(f"{folder}/{path.stem}", path) for folder in ("shared", "roles") for path in (prompt_text.ROOT / folder).glob("*.md")]
        tight = {key: prompt_text.load(key, **dict.fromkeys(prompt_text.FIELD.findall(path.read_text("utf8")), "a Teacher")) for key, path in keys}

        def hybrid():
            prompt_text.organ_names.set(True)
            return {key: prompt_text.load(key, **dict.fromkeys(prompt_text.FIELD.findall(path.read_text("utf8")), "inserted")) for key, path in keys}
        for key, text in contextvars.copy_context().run(hybrid).items():
            self.assertIsNone(former.search(text), key)
            self.assertNotRegex(text, r"\ba (Attention|Opening|Explorer|Immune)")
        self.assertIn("the Orchestrator (@orchestrator)", tight["shared/messages"])
        self.assertEqual(prompt_text._named_after_organs("A Strategist asks a Researcher, @teacher and the Family Orchestrator (@orchestrator)."),
                         "An Opening Reader asks an Explorer, @teacher and the Family Attention Allocator (@allocator).")
        self.assertEqual(board.public_handle("strategist"), "orchestrator")
        for path in (prompt_text.ROOT / "hybrid").glob("*.md"):
            self.assertIsNone(former.search(path.read_text("utf8")), path.name)
        self.assertEqual(board.resolve_handles(["@allocator", "@explorer_j3", "@explorer", "@field_synthesizer", "@immune_system"]),
                         ["strategist", "researcher_j3", "researcher", "synthesizer", "immune"])
