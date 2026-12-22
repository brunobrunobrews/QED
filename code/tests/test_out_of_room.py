"""Any agent whose response ran out of room is asked again, and never stops the project."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from hybrid import loop, wakes
from shared import model_runner as mr
from store import jobs as db

NOTE = "used up its whole output allowance"


class OutOfRoom(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("Goal", encoding="utf8")
        self.enterContext(patch.dict(mr._HB, dir=str(self.out), switch_run=None))
        self.enterContext(patch.object(mr, "run_codex_cli", side_effect=self.codex))
        self.enterContext(patch.object(mr, "run_gemini_cli", side_effect=self.gemini))
        self.enterContext(patch.object(mr, "_spawn_cli", side_effect=self.claude))
        self.calls, self.failures = [], 1

    def fails(self, resume, prompt):
        self.calls.append((resume, prompt))
        return len(self.calls) <= self.failures

    def codex(self, prompt, cfg, cwd, timeout, resume, on_id):
        failed = self.fails(resume, prompt)
        on_id(resume or "s1")
        event = ({"type": "turn.failed", "error": {"message": "Incomplete response returned, reason: max_output_tokens"}}
                 if failed else {"type": "item.completed", "item": {"type": "agent_message", "text": "Done"}})
        return subprocess.CompletedProcess([], int(failed), json.dumps(event), "")

    def gemini(self, prompt, cfg, cwd, timeout, resume, on_id):
        data = {"error": "Finish reason: MAX_TOKENS"} if self.fails(resume, prompt) else {"response": "Done"}
        return subprocess.CompletedProcess([], 0, json.dumps(data), "")

    def claude(self, cmd, **kw):
        proc = Mock(returncode=0)

        def communicate(input, timeout):
            failed = self.fails(cmd[cmd.index("--resume") + 1] if "--resume" in cmd else "", input)
            proc.returncode = int(failed)
            text = "API Error: response exceeded the 32000 output token maximum" if failed else "Done"
            return json.dumps({"result": text, "is_error": failed}), ""
        proc.communicate.side_effect = communicate
        return proc

    async def call(self, provider="codex", name="turn_researcher_j1_2"):
        cfg = {provider: dict(cli_path=provider, model="m")}
        return await mr.run_model_for_agent({"provider": provider}, "Question", str(self.out), cfg, call_name=name)

    async def test_every_provider_and_kind_of_agent_is_asked_again_with_the_reason(self):
        for provider in ("codex", "gemini", "claude"):
            for name in ("turn_strategist_4", "turn_researcher_j1_2", "private_lemma_x", "Literature Survey"):
                with self.subTest(provider=provider, name=name):
                    self.calls.clear()
                    self.assertEqual(await self.call(provider, name), "Done")
                    self.assertEqual(len(self.calls), 2)
                    self.assertNotIn(NOTE, self.calls[0][1])
                    self.assertIn(NOTE, self.calls[1][1])
                    if provider != "gemini":
                        self.assertTrue(self.calls[1][0], "the same session continues")

    async def test_it_gives_up_after_two_more_tries_and_a_restart_still_knows_why(self):
        self.failures = 3
        with self.assertRaises(mr.OutOfRoomError):
            await self.call()
        self.assertEqual(len(self.calls), 3)
        await self.call()
        self.assertIn(NOTE, self.calls[3][1])

    async def test_only_that_agents_turn_fails(self):
        cfg = {"decomposition": {"research": {"chair_led": True}}}
        wakes.initialize(self.out, cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=1, mode="hybrid", number=4))
        error = mr.OutOfRoomError("codex", "turn_failed", "max_output_tokens")
        for kind, target in (("investigation", "researcher_j1"), ("turn", "strategist"), ("verify", ""), ("submit", "")):
            with self.subTest(kind=kind):
                row = db.enqueue(self.out, kind, kind, "strategist", dict(question="Q"), target=target)
                row.update(number=9, state="running", role=target.split("_")[0], seat=target)
                db.save(self.out, row)
                with patch("hybrid.loop.perform", new=AsyncMock(side_effect=error)):
                    row = await loop.run_one(self.out, cfg, None, "", {}, AsyncMock(), row)
                self.assertEqual((row["state"], row.get("pause")), ("failed", None))
        self.assertTrue(any(w["event"].get("failed_turn") for w in db.rows(self.out, "wake")))


if __name__ == "__main__":
    unittest.main()
