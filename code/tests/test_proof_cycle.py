"""The proof cycle tested through its agent seam (agent_runner.Scripted), with no model."""
import os
import tempfile
import unittest
from pathlib import Path

from shared import agent_runner
from modes.tight import prover as dp
from modes.tight import prechecks
from shared import proof_writeup

PROMPTS = str(Path(__file__).resolve().parents[2] / "prompts")
PASS = "## Summary\n| Step | Verdict |\n|---|---|\n| S1 | PASS |\n\nOverall Verdict: PASS\n"
FAIL = "## Summary\n| Step | Verdict |\n|---|---|\n| S1 | FAIL |\n\nOverall Verdict: FAIL\n"


class AcceptanceGateTest(unittest.TestCase):
    def test_pass_needs_overall_and_every_row(self):
        self.assertEqual(dp.parse_report_verdict(PASS), "PASS")
        self.assertEqual(dp.parse_report_verdict(PASS.replace("| S1 | PASS |", "| S1 | UNCERTAIN |")), "FAIL")
        self.assertEqual(dp.parse_report_verdict(FAIL), "FAIL")

    def test_missing_or_template_verdict_never_passes(self):
        self.assertEqual(dp.parse_report_verdict(""), "FAIL")
        self.assertIsNone(dp.parse_report_verdict("Overall Verdict: [PASS/FAIL]"))
        self.assertIsNone(dp.parse_report_verdict("Looks fine to me."))


class ReviewVerdictTest(unittest.TestCase):
    def test_a_mathematical_word_is_not_a_finding(self):
        def verdict(cell):
            return proof_writeup.parse_verdict(f"| Step | Verdict |\n|---|---|\n| S1 | {cell} |\n\nOverall Verdict: PASS")
        for fine in ("PASS", "Definition of 4-critical", "Critical graphs have minimum degree 3", "Else the colouring would fail"):
            self.assertTrue(verdict(fine), fine)
        for found in ("FAIL", "**Fail**", "UNCERTAIN", "Critical", "**Critical Error**", "PASS, but S2 is UNCERTAIN"):
            self.assertFalse(verdict(found), found)


class KeyStepIntegrityTest(unittest.TestCase):
    KEY = "<key-original-step id=\"S2\">Let $x = 1$.  Then $x^2 = 1$.</key-original-step>"

    def test_verbatim_block_passes_whitespace_aside(self):
        self.assertEqual(dp.check_key_step_integrity(self.KEY, "Proof.\nLet $x = 1$.\nThen $x^2 = 1$. QED"), [])

    def test_edited_block_is_reported(self):
        missing = dp.check_key_step_integrity(self.KEY, "Let $x = 2$. Then $x^2 = 4$.")
        self.assertEqual(len(missing), 1)
        self.assertIn("x = 1", missing[0])


class PrecheckTest(unittest.TestCase):
    def test_missing_key_step_and_empty_proof_are_flagged(self):
        plan = {"steps": [{"id": "S1"}, {"id": "S2", "is_key_step": True}]}
        self.assertFalse(prechecks.run("", "P", plan)["passed"])
        result = prechecks.run("## Problem Statement\nP\n\nS1 holds.", "P", plan)
        self.assertFalse(result["passed"])
        self.assertIn("S2", result["report"])


class CascadeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.problem = os.path.join(self.out, "problem.tex")
        Path(self.problem).write_text("Prove that 1 = 1.", "utf8")
        self.state = dp.DecompositionState(self.out)
        os.makedirs(self.state.get_proof_dir())
        self.proof = os.path.join(self.state.get_proof_dir(), "proof.md")
        Path(self.proof).write_text("## Proof\nS1: 1 = 1 by reflexivity.", "utf8")
        self.config = {"decomposition": {"lemma_bank": {"enabled": False}}}

    async def cascade(self, script, **cascade_cfg):
        self.config["decomposition"]["verification_cascade"] = cascade_cfg
        runner = agent_runner.Scripted(script)
        with agent_runner.use(runner):
            result = await dp.run_verification_cascade(self.state, self.problem, self.proof, PROMPTS,
                                                       self.config, {})
        return result, runner.names()

    async def test_both_full_passes_accept(self):
        result, calls = await self.cascade({"proof_verify_": PASS})
        self.assertEqual(result["verdict"], "DONE")
        self.assertEqual(calls, ["proof_verify_structural", "proof_verify_detailed"])

    async def test_structural_fail_skips_detailed(self):
        result, calls = await self.cascade({"proof_verify_structural": FAIL})
        self.assertEqual((result["verdict"], result["phase"]), ("CONTINUE", "structural"))
        self.assertEqual(calls, ["proof_verify_structural"])

    async def test_screen_can_reject_but_never_accept(self):
        result, calls = await self.cascade({"proof_verify_structural_screen": FAIL}, enabled=True)
        self.assertEqual(result["verdict"], "CONTINUE")
        self.assertEqual(calls, ["proof_verify_structural_screen"])
        self.assertIn("Screening pass", Path(self.state.get_proof_dir(), "structural_verification.md").read_text("utf8"))

    async def test_screens_passing_still_need_full_confirmation(self):
        result, calls = await self.cascade({"proof_verify_": PASS}, enabled=True)
        self.assertEqual(result["verdict"], "DONE")
        self.assertEqual(calls, ["proof_verify_structural_screen", "proof_verify_detailed_screen",
                                 "proof_verify_structural", "proof_verify_detailed"])

    async def test_a_later_confirmation_pass_can_reject(self):
        result, calls = await self.cascade(
            {"proof_verify_structural": PASS, "proof_verify_detailed": [PASS, FAIL]}, confirm_passes=2)
        self.assertEqual((result["verdict"], result["phase"]), ("CONTINUE", "detailed"))
        self.assertTrue(Path(self.state.get_proof_dir(), "detailed_verification_pass1.md").is_file())


if __name__ == "__main__":
    unittest.main()
