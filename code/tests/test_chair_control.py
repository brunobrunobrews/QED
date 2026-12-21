"""The Orchestrator carries out operator requests: panel rounds, step jumps, settings and plans."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from modes.tight import chair_control
from modes.tight import prover as dp
from shared import settings
from modes.tight import strategies


def block(payload):
    return "Sure.\n```qed-control\n" + json.dumps(payload) + "\n```\n"


class Parse(unittest.TestCase):
    def test_valid_actions(self):
        actions, reason = chair_control.parse(block({"actions": [
            {"do": "convene", "mode": "reframe"},
            {"do": "jump", "branch": "b1", "to": "revise_plan"},
            {"do": "set", "key": "max_decompositions", "value": 20},
            {"do": "set", "key": "auto_plan_budget", "value": False},
            {"do": "grant_plans", "branch": "b1", "plans": 2}], "reason": "operator asked"}), ["b1"])
        self.assertEqual(reason, "operator asked")
        self.assertEqual(actions[0], {"do": "convene", "mode": "REFRAME"})
        self.assertEqual([a["do"] for a in actions], ["convene", "jump", "set", "set", "grant_plans"])

    def test_rejects_what_the_harness_cannot_check(self):
        bad = [
            {"actions": [{"do": "set", "key": "provider", "value": "x"}], "reason": "r"},
            {"actions": [{"do": "set", "key": "max_decompositions", "value": 500}], "reason": "r"},
            {"actions": [{"do": "set", "key": "max_decompositions", "value": "20"}], "reason": "r"},
            {"actions": [{"do": "set", "key": "hitl_mode", "value": "manual"}], "reason": "r"},
            {"actions": [{"do": "jump", "branch": "b2", "to": "prove"}], "reason": "r"},
            {"actions": [{"do": "jump", "branch": "b1", "to": "survey"}], "reason": "r"},
            {"actions": [{"do": "convene", "mode": "MAP"}], "reason": "r"},
            {"actions": [{"do": "grant_plans", "branch": "b1", "plans": 0}], "reason": "r"},
            {"actions": [{"do": "convene", "mode": "REFRAME"}]},
            {"actions": [], "reason": "r"},
            {"actions": [{"do": "delete_everything"}], "reason": "r"},
        ]
        for payload in bad:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                chair_control.parse(block(payload), ["b1"])

    def test_one_block_only(self):
        one = block({"actions": [{"do": "convene", "mode": "EXPAND"}], "reason": "r"})
        with self.assertRaises(ValueError):
            chair_control.parse(one + one, ["b1"])

    def test_instructions_are_offered_in_tight_mode_only(self):
        with tempfile.TemporaryDirectory() as out:
            tight = {"decomposition": {"strategist": {"enabled": True}}}
            self.assertIn("qed-control", chair_control.instructions(out, tight, ["b1"]))
            loose = {"prover": {"mode": "loose"}, "decomposition": {"strategist": {"enabled": True}}}
            self.assertEqual(chair_control.instructions(out, loose, ["b1"]), "")


class Requests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name

    def test_jump_is_taken_once(self):
        chair_control.request_jump(self.out, "b1", "prove", "r")
        self.assertEqual(chair_control.pending_jump(self.out, "b1")["to"], "prove")
        self.assertIsNone(chair_control.pending_jump(self.out, "b2"))
        self.assertEqual(chair_control.take_jump(self.out, "b1")["to"], "prove")
        self.assertIsNone(chair_control.take_jump(self.out, "b1"))

    def test_rounds_run_in_order(self):
        chair_control.request_round(self.out, "REFRAME", "r1")
        chair_control.request_round(self.out, "EXPAND", "r2")
        first = chair_control.requested_round(self.out)
        self.assertEqual(first["mode"], "REFRAME")
        chair_control.finish_round(self.out, first["id"])
        self.assertEqual(chair_control.requested_round(self.out)["mode"], "EXPAND")

    def test_review_settings_are_live_for_this_run(self):
        cfg = {"decomposition": {"strategist": {"max_reframes": 1, "stagnation_after": 3}}}
        with patch("shared.model_runner.run_id", return_value="run-1"):
            settings.publish(self.out, "run-1", 1, 3, review={"max_reframes": 0, "stagnation_after": 2})
            live = settings.strategist(cfg, self.out)
        self.assertEqual((live["max_reframes"], live["stagnation_after"]), (0, 2))
        self.assertEqual(settings.strategist(cfg)["max_reframes"], 1)
        with patch("shared.model_runner.run_id", return_value="another-run"):
            self.assertEqual(settings.strategist(cfg, self.out)["max_reframes"], 1)


class Jumps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = dp.DecompositionState(tmp.name, "b1")
        self.state.attempt, self.state.revision, self.state.proof = 3, 2, 1
        os.makedirs(self.state.get_proof_dir())
        self.state.decomposition = {"steps": ["STEP1"]}

    def write(self, name, text):
        Path(self.state.get_proof_dir(), name).write_text(text, encoding="utf8")

    def jump(self, to):
        return dp.apply_jump(self.state, {"to": to, "reason": "r"}, "verify_structural")

    def test_prove_writes_a_new_proof_of_the_same_plan(self):
        self.assertEqual(self.jump("prove"), "prove")
        self.assertEqual((self.state.attempt, self.state.revision, self.state.proof), (3, 2, 2))

    def test_revise_plan_starts_a_new_revision(self):
        self.assertEqual(self.jump("revise_plan"), "decompose_revise")
        self.assertEqual((self.state.revision, self.state.proof), (3, 1))

    def test_new_plan_starts_a_new_attempt(self):
        with patch("modes.tight.branches.allocate", return_value=7):
            self.assertEqual(self.jump("new_plan"), "decompose")
        self.assertEqual((self.state.attempt, self.state.revision, self.state.decomposition), (7, 1, None))

    def test_verify_rechecks_a_copy_without_old_reports(self):
        self.write("proof.md", "the proof")
        self.write("key_steps.md", "steps")
        self.write("structural_verification.md", "FAIL")
        self.assertEqual(self.jump("verify"), "verify_structural")
        self.assertEqual(self.state.proof, 2)
        files = sorted(p.name for p in Path(self.state.get_proof_dir()).iterdir())
        self.assertEqual(files, ["key_steps.md", "proof.md"])

    def test_impossible_jumps_keep_the_current_step(self):
        self.assertEqual(self.jump("verify"), "verify_structural")   # no proof yet
        self.assertEqual(self.state.proof, 1)
        self.state.decomposition = None
        for to in ("prove", "revise_plan"):
            self.assertEqual(self.jump(to), "verify_structural")
        self.assertEqual((self.state.revision, self.state.proof), (2, 1))


class RequestedRound(unittest.IsolatedAsyncioTestCase):
    async def test_panel_meets_once_per_request(self):
        with tempfile.TemporaryDirectory() as out:
            state = dp.DecompositionState(out, "b1")
            state.attempt = 4
            chair_control.request_round(out, "REFRAME", "one last time")
            args = ("problem", "related", "prompts", {}, {})
            with patch.object(dp, "run_strategist", AsyncMock(return_value=True)) as run:
                self.assertTrue(await dp.run_requested_round(state, *args))
                self.assertFalse(await dp.run_requested_round(state, *args))
            run.assert_awaited_once()
            self.assertEqual(run.await_args.args[1], "REFRAME")
            self.assertIsNone(chair_control.requested_round(out))

    async def test_a_different_unfinished_round_goes_first(self):
        with tempfile.TemporaryDirectory() as out:
            state = dp.DecompositionState(out, "b1")
            state.attempt = 4
            strategies._update(out, lambda st: st.update(pending_round=["EXPAND", 3]))
            chair_control.request_round(out, "REFRAME", "r")
            with patch.object(dp, "run_strategist", AsyncMock()) as run:
                self.assertFalse(await dp.run_requested_round(state, "p", "r", "d", {}, {}))
            run.assert_not_awaited()
            self.assertIsNotNone(chair_control.requested_round(out))


if __name__ == "__main__":
    unittest.main()
