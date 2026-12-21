"""A complete proof from the survey goes straight to the Blind Referee, and a pass ends the run."""
import asyncio
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "code"), str(ROOT / "ui")]
from hybrid import loop, opening, wakes
from shared import agent_runner
from store import jobs as db
import utils

PROMPTS = str(ROOT / "prompts")


class SurveyProof(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("THEOREM-TEXT", encoding="utf8")
        self.cfg = {"prover": {"mode": "hybrid"}, "decomposition": {"strategist": {"enabled": True, "count": 3}}}
        self.verdict = "PASS"
        self.runner = agent_runner.Scripted({})
        self.runner.script.update(easy_path_=lambda call: "Reason.\nOverall Verdict: " + self.verdict,
                                  turn_synthesizer_closeout="Report")
        self.enterContext(agent_runner.use(self.runner))

    async def survey(self):
        (self.out / "proof.md").write_text("PROOF-TEXT", encoding="utf8")
        return dict(difficulty="hard", draft="unverified")

    async def open(self):
        """prepare_opening as supervise calls it, returning the accepted row."""
        wakes.initialize(self.out, self.cfg)

        async def judge(row):
            row.update(number=row.get("number") or loop.number(self.out), sitting=0)
            db.save(self.out, row)
            return await loop.run_one(self.out, self.cfg, None, PROMPTS, {}, AsyncMock(), row)
        return await loop.prepare_opening(self.out, self.cfg, self.survey, judge)

    async def test_an_accepted_proof_ends_the_run_before_any_research(self):
        proof = await loop.supervise(self.out, self.cfg, None, PROMPTS, {}, AsyncMock(), self.survey)
        self.assertEqual(proof, "PROOF-TEXT")
        self.assertEqual([r["kind"] for r in db.rows(self.out)], ["submit"])
        self.assertTrue(utils.proof_succeeded(str(self.out)))

    async def test_a_rejected_proof_opens_research_with_the_objection(self):
        self.verdict = "FAIL"
        self.assertIsNone(await self.open())
        packets = [r["data"]["packet"] for r in db.rows(self.out) if r["kind"] == "reading"]
        self.assertEqual(len(packets), 3)
        self.assertIn("did not accept", packets[0]["survey"]["draft"])
        self.assertFalse(utils.proof_succeeded(str(self.out)))
        # Research numbering continues, so the review receipt is not overwritten.
        self.assertEqual(loop.number(self.out), 2)

    async def test_an_interrupted_review_is_finished_on_resume(self):
        with patch("hybrid.review.verify_proof", new=AsyncMock(side_effect=KeyboardInterrupt)):
            with self.assertRaises(KeyboardInterrupt):
                await self.open()
        self.assertFalse(opening.started(self.out, db.read(self.out, "sitting")))
        self.assertTrue((await self.open())["verified"])

    def test_survey_files_are_readable_and_a_chat_reply_is_not_a_proof(self):
        import pipeline
        info = self.out / "related_info"
        info.mkdir()
        (info / "difficulty_evaluation.md").write_text("Difficulty: Easy", encoding="utf8")
        (info / "related_work.md").write_bytes("Chvátal §2".encode("cp1252"))
        with patch("pipeline.run_auxiliary_agent", new=AsyncMock(return_value="No proof was written.")):
            asyncio.run(pipeline.run_literature_survey(str(self.out), str(self.out / "problem.tex"), {}, PROMPTS, config={}))
        self.assertEqual((info / "related_work.md").read_text(encoding="utf8"), "Chvátal §2")
        self.assertFalse((self.out / "proof.md").exists())
        self.assertTrue(pipeline.literature_survey_complete(str(self.out)))
        self.assertTrue(utils.is_survey_complete(str(self.out)))

    async def test_human_review_still_decides_first(self):
        with patch("shared.family_chair.human_review", return_value=True):
            self.assertIsNone(await self.open())
        self.assertFalse([c for c in self.runner.calls if c["call_name"].startswith("easy_path")])
        self.assertEqual([r["state"] for r in db.rows(self.out) if r["kind"] == "submit"], ["approval"])


if __name__ == "__main__":
    unittest.main()
