"""A proof the survey finds is a finding like any other. No path treats early proofs specially."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "code"), str(ROOT / "ui")]
from hybrid import loop, wakes
import pipeline
from store import jobs as db
import utils

PROMPTS = str(ROOT / "prompts")


class SurveyProof(unittest.TestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("THEOREM-TEXT", encoding="utf8")
        self.info = self.out / "related_info"
        self.info.mkdir()
        (self.info / "difficulty_evaluation.md").write_text("Difficulty: Easy", encoding="utf8")

    def survey(self, reply):
        with patch("pipeline.run_auxiliary_agent", new=AsyncMock(return_value=reply)):
            asyncio.run(pipeline.run_literature_survey(
                str(self.out), str(self.out / "problem.tex"), {}, PROMPTS, config={}))

    def test_a_found_proof_reaches_every_opening_reader_and_nothing_submits_it(self):
        (self.info / "related_work.md").write_text("Full argument in the finding.", encoding="utf8")
        finding = dict(claim="The theorem holds.", conditions="None", evidence="PROOF-ARGUMENT", next="Check it")
        self.survey("Done.\n```qed-finding\n" + json.dumps(finding) + "\n```")
        cfg = {"prover": {"mode": "hybrid"}, "decomposition": {"strategist": {"enabled": True, "count": 3}}}
        wakes.initialize(self.out, cfg)
        asyncio.run(loop.prepare_opening(self.out, cfg, AsyncMock(return_value={"difficulty": "easy"})))
        jobs = db.rows(self.out)
        self.assertEqual([r["kind"] for r in jobs], ["reading"] * 3)
        for row in jobs:
            self.assertIn("PROOF-ARGUMENT", json.dumps(row["data"]["packet"]))

    def test_survey_files_are_readable_and_a_chat_reply_is_not_a_proof(self):
        (self.info / "related_work.md").write_bytes("Chvátal §2".encode("cp1252"))
        self.survey("No proof was written.")
        self.assertEqual((self.info / "related_work.md").read_text(encoding="utf8"), "Chvátal §2")
        self.assertFalse((self.out / "proof.md").exists())
        self.assertTrue(pipeline.literature_survey_complete(str(self.out)))
        self.assertTrue(utils.is_survey_complete(str(self.out)))


if __name__ == "__main__":
    unittest.main()
