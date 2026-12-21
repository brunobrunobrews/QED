"""Offline verification of the research tools, with real Python and SQLite."""
import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from shared import agent_workspace
from modes.loose import prover as loose_prover
from shared import model_runner
from shared import qed_tool
from shared import subagents

# The Board chat lives in the UI server; make it importable from code/.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ui"))


def request(kind, code):
    return f"```qed-{kind}\n{code}\n```"


class ResearchTools(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name

    async def test_tight_every_role_and_provider(self):
        agents = ["Literature Survey", "strategist_1_map_ideate", "strategist_chair_reframe",
                  "decomposer_initial", "key_prover", "detail_prover", "proof_verify_structural",
                  "proof_verify_detailed", "regulator", "strategy_judge", "writeup", "summary"]
        runner = agent_runner.Scripted({".*": "ok"})
        with agent_runner.use(runner):
            await asyncio.gather(*(agent_runner.call(
                {"provider": ("claude", "codex", "gemini")[i % 3]}, "Solve", self.root, {}, call_name=name)
                for i, name in enumerate(agents)))
        self.assertCountEqual(agents, runner.names())
        for call in runner.calls:
            self.assertIn("qed-python", call["prompt"])
            self.assertIn("qed-sql", call["prompt"])
            self.assertIn("qed-subagents", call["instructions"])
            self.assertIn("workspace/workspace.db", call["prompt"])
        self.assertFalse(Path(self.root, "loose").exists())
        self.assertTrue(qed_tool.db_summary(self.root)["exists"])

    async def test_full_rules_arrive_on_request(self):
        runner = agent_runner.Scripted({"key": [request("help", "records"), request("help", "nonsense"), "done"]})
        with agent_runner.use(runner):
            answer = await agent_runner.call({"provider": "claude"}, "Solve", self.root, {}, call_name="key")
        self.assertEqual(answer, "done")
        first = runner.calls[0]["prompt"]
        self.assertIn("qed-help", first)
        self.assertIn("qed-checkpoint", first)
        self.assertNotIn("When an example or calculation can advance your work", first)
        self.assertNotIn("Evidence is reproducible and cited", first)
        self.assertIn("Evidence is reproducible and cited", runner.calls[1]["prompt"])
        self.assertIn("Unknown topic", runner.calls[2]["prompt"])

    async def test_python_and_sql_work_when_delegation_is_off(self):
        script = agent_runner.Scripted({"key": [
            request("python", "import math\nprint(math.factorial(7))"),
            request("sql", "INSERT INTO notes(ts,content) VALUES(datetime('now'),'5040')"),
            request("sql", "SELECT content FROM notes"), "done"]})
        with agent_runner.use(script):
            answer = await agent_runner.call({"provider": "claude"}, "Solve", self.root,
                                             {"subagents": {"enabled": False}}, call_name="key")
        self.assertEqual(answer, "done")
        self.assertIn("5040", script.calls[1]["prompt"])
        self.assertIn('"content": "5040"', script.calls[-1]["prompt"])
        self.assertNotIn("qed-subagents", script.calls[0]["prompt"])
        self.assertEqual(qed_tool.db_inspect(self.root)["total_rows"], 1)

    async def test_loose_warm_delegation_and_helper_share_workspace(self):
        ask = request("subagents", '[{"task":"check the count"}]')
        runner = agent_runner.Scripted({
            "loose_prover_main_r2_subagent": [
                request("sql", "INSERT INTO notes(ts,content) VALUES('now','count 7')"), "checked"],
            "loose_prover_main_r2": [ask, request("sql", "SELECT content FROM notes"), "final"]})
        session = {"session_started": True, "session_id": "saved"}
        with agent_runner.use(runner):
            result = await loose_prover._run_logged(
                self.root, "prover", agent_role_cfg={"provider": "claude"}, prompt="Revise",
                working_dir=self.root, config={"prover": {"mode": "loose"}},
                call_name="loose_prover_main_r2", loose_session=session)
        self.assertEqual(result, "final")
        self.assertIn("qed-subagents", runner.calls[0]["prompt"])
        self.assertNotIn("qed-subagents", runner.calls[1]["prompt"])
        self.assertNotIn("loose_session", runner.calls[1])
        self.assertIn("loose/workspace.db", runner.calls[1]["prompt"])
        self.assertIn("count 7", runner.calls[-1]["prompt"])
        self.assertIn("Revise", runner.calls[-1]["prompt"])
        self.assertEqual(subagents.records(self.root)[0]["state"], "done")

    async def test_board_sql_is_read_only(self):
        import server
        qed_tool.init_db(self.root)
        model = AsyncMock(side_effect=[request("sql", "INSERT INTO notes(ts,content) VALUES('now','test')"),
                                       "no edits"])
        with patch.object(model_runner, "run_model", model):
            result = await server._board_agent(self.root, {}, {"provider": "codex"}, "Check", "board_chat")
        self.assertEqual(result, "no edits")
        self.assertIn("not authorized", model.await_args.args[1])
        self.assertEqual(qed_tool.db_summary(self.root)["total_rows"], 0)

    def test_sql_is_project_scoped_and_python_has_no_files(self):
        qed_tool.init_db(self.root)
        with self.assertRaises(Exception):
            agent_workspace._python("open('problem.tex').read()")
        for sql in ["ATTACH DATABASE ':memory:' AS other", "PRAGMA writable_schema=1",
                    "DROP TABLE notes", "DELETE FROM notes", "SELECT load_extension('anything')"]:
            self.assertIn("authoriz", agent_workspace.compute(self.root, "sql", sql))
        self.assertEqual(qed_tool.db_summary(self.root)["total_rows"], 0)

    async def test_explanations_do_not_execute_and_tools_can_repeat(self):
        sample = "Example\n" + request("sql", "INSERT INTO notes(ts,content) VALUES('now','test')")
        turns = [request("sql", "SELECT 1"), request("python", "print(2)"),
                 request("teacher", "What failed?")] * 4
        runner = agent_runner.Scripted({"explain": sample, "loop": turns + ["complete"]})
        with agent_runner.use(runner), patch("shared.knowledge.consult", return_value="Parity failed") as consult:
            self.assertEqual(await agent_runner.call({}, "Explain", self.root, {}, call_name="explain"), sample)
            self.assertEqual(await agent_runner.call({}, "Test", self.root, {}, call_name="loop"), "complete")
        self.assertEqual(runner.names().count("loop"), len(turns) + 1)
        self.assertEqual(consult.await_count, 4)
        self.assertIn("Parity failed", runner.calls[-1]["prompt"])
        self.assertEqual(qed_tool.db_summary(self.root)["total_rows"], 0)
