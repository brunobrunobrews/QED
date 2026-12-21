"""Independent reviewers have no tools, so the texts they judge must be in the prompt."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hybrid import review
from kernel.invoke import profile_for
from modes.tight import prover
from shared import lemma_bank as bank

PROMPTS = str(Path(__file__).resolve().parents[2] / "prompts")
PASS = "Overall Verdict: PASS"


class ReviewersSeeTheProof(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("THEOREM-TEXT", encoding="utf8")
        self.call = self.enterContext(patch("shared.agent_runner.call", new=AsyncMock(return_value=PASS)))

    def sees(self, *texts):
        for c in self.call.await_args_list:
            self.assertTrue(profile_for(c.kwargs["call_name"]).tool_free)
            for text in texts:
                self.assertIn(text, c.kwargs["prompt"], c.kwargs["call_name"])

    async def test_hybrid_submission(self):
        folder = self.out / "review"
        folder.mkdir()
        passed, _ = await review.verify_proof(str(self.out), {}, None, PROMPTS, {}, "PROOF-TEXT", folder, 1)
        self.assertTrue(passed)
        self.assertEqual(self.call.await_count, 2)
        self.sees("THEOREM-TEXT", "PROOF-TEXT")

    async def test_tight_reviewers(self):
        work = self.out / "revision_1" / "proof_1"
        work.mkdir(parents=True)
        lid = bank.add(str(self.out), "x", "LEMMA-TEXT", 1, 1, 1)
        (work.parent / "decomposition.yaml").write_text("PLAN-TEXT", encoding="utf8")
        (work / "proof.md").write_text(f"PROOF-TEXT [[bank:{lid}]]", encoding="utf8")
        state = SimpleNamespace(output_dir=str(self.out), get_proof_dir=lambda: str(work), get_revision_dir=lambda: str(work.parent))
        args = (state, str(self.out / "problem.tex"), str(work / "proof.md"))
        report = await prover.run_structural_verification(*args, PROMPTS, {}, {})
        await prover.run_detailed_verification(*args, report, PROMPTS, {}, {})
        self.assertEqual(self.call.await_count, 2)
        self.sees("THEOREM-TEXT", "PROOF-TEXT", "PLAN-TEXT", "LEMMA-TEXT")


if __name__ == "__main__":
    unittest.main()
