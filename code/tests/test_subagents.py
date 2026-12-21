"""Every agent can summon subagents through the agent seam."""
import json
import os
import tempfile
import unittest

from shared import agent_runner
from shared import subagents


def ask(*tasks):
    return "Draft.\n```qed-subagents\n" + json.dumps([{"task": t} for t in tasks]) + "\n```"


class SubagentTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.config = {"subagents": {"enabled": True, "max_per_call": 2, "max_rounds": 1}}

    async def run_agent(self, script, config=None):
        runner = agent_runner.Scripted(script)
        with agent_runner.use(runner):
            answer = await agent_runner.call(agent_role_cfg={"provider": "codex", "model": "m"}, prompt="Plan it.",
                                             working_dir=self.out, config=config or self.config,
                                             call_name="decomposer_initial")
        return answer, runner

    async def test_agent_gets_results_and_its_final_answer_is_used(self):
        answer, runner = await self.run_agent({
            "decomposer_initial_subagent": lambda c: "checked: " + c["prompt"].split("## Task\n")[1].strip(),
            "decomposer_initial": [ask("case n=3", "case n=4"), "Final plan."]})
        self.assertEqual(answer, "Final plan.")
        self.assertEqual(runner.names(), ["decomposer_initial", "decomposer_initial_subagent",
                                          "decomposer_initial_subagent", "decomposer_initial"])
        self.assertIn("Subagents (optional)", runner.calls[0]["instructions"])
        final = runner.calls[-1]
        self.assertIn("checked: case n=3", final["prompt"])
        self.assertIn("Plan it.", final["prompt"])
        self.assertNotIn("Subagents (optional)", final.get("instructions") or "")
        self.assertEqual(runner.calls[1]["agent_role_cfg"]["model"], "m")
        rows = subagents.records(self.out)
        self.assertEqual({r["task"] for r in rows}, {"case n=3", "case n=4"})
        self.assertTrue(all(r["state"] == "done" and r["parent"] == "decomposer_initial" for r in rows))

    async def test_limit_failure_and_no_recursion(self):
        def helper(call):
            if "boom" in call["prompt"]:
                raise RuntimeError("provider down")
            self.assertNotIn("instructions", {k for k, v in call.items() if v})
            return ask("nested")  # a subagent's own request is ignored
        answer, runner = await self.run_agent({
            "decomposer_initial_subagent": helper,
            "decomposer_initial": [ask("boom", "ok", "third"), "Done."]})
        self.assertEqual(answer, "Done.")
        self.assertEqual(runner.names().count("decomposer_initial_subagent"), 2)
        states = sorted(r["state"] for r in subagents.records(self.out))
        self.assertEqual(states, ["done", "failed"])
        self.assertIn("subagent failed", runner.calls[-1]["prompt"])

    async def test_disabled_adds_nothing(self):
        answer, runner = await self.run_agent({"decomposer_initial": ask("x")},
                                              config={"subagents": {"enabled": False}})
        self.assertEqual(runner.names(), ["decomposer_initial"])
        self.assertIsNone(runner.calls[0].get("instructions"))
        self.assertFalse(os.path.isdir(subagents.folder(self.out)))

    async def test_stray_request_after_last_round_is_stripped(self):
        answer, _ = await self.run_agent({"decomposer_initial_subagent": "r",
                                          "decomposer_initial": [ask("a"), "Answer.\n" + ask("b")]})
        self.assertEqual(answer, "Answer.\nDraft.")
        self.assertNotIn("qed-subagents", answer)


if __name__ == "__main__":
    unittest.main()
