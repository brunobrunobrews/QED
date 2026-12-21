"""Offline Methodologist checks. Every model response is simulated."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import method_observations as obs
from shared import methodology
import methodologist as jobs
from shared import model_runner
import projects
from shared import settings
from shared import subprojects as sp


def answer(**kw):
    return json.dumps(dict(action="report", evidence=["history"], diagnosis="Repeated planning",
                           recommendation="Cache the matching record.", tradeoffs="Needs invalidation",
                           validation="Replay the same saved assignment.", **kw))


class MethodologistTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(self.temp, "research-project")
        self.root.mkdir()
        self.out = str(self.root)
        self.cfg = {"tiers": {"architect": {"provider": "codex", "model": "test"}},
                    "decomposition": {"research": {"methodologist_auto": True}}}
        self.policy = self.cfg["decomposition"]["research"]
        self.enterContext(patch.object(projects, "config", return_value=self.cfg))
        self.enterContext(patch.object(projects, "status", return_value="Complete"))
        self.live = self.enterContext(patch.object(projects, "running", return_value=False))
        self.meter = self.enterContext(patch("quota_brakes.snapshot", return_value={}))
        self.real_ask = methodology.ask
        self.ask = self.enterContext(patch.object(methodology, "ask", AsyncMock(return_value=answer())))
        self.notify = AsyncMock()
        self.beat = dict(switch_run="launch1", ended="stopped", methodologist_auto=True)
        sp.write(self.root/"heartbeat.json", self.beat)

    async def drain(self):
        await asyncio.gather(*list(jobs._tasks.values()))

    def start(self, auto=True):
        return jobs.start(self.out, self.notify, automatic=auto)

    def test_observation_is_separate_and_idempotent(self):
        text = "PASS\n\x60\x60\x60qed-observe\nDuplicate requests.\n\x60\x60\x60"
        for _ in range(2):
            self.assertEqual(obs.collect(self.out, "teacher", "one", text), "PASS")
        self.assertEqual(len(obs.entries(self.out)), 1)
        self.assertEqual(obs.entries(self.out)[0]["text"], "Duplicate requests.")
        self.assertFalse((self.root/"research").exists())
        self.assertFalse((self.root/"board").exists())

    def test_legacy_permission_does_not_enable_calls(self):
        self.cfg["decomposition"]["research"] = {"chair_edits": True}
        self.assertFalse(settings.research(self.cfg)["methodologist_edits"])
        self.assertFalse(self.start())
        self.assertEqual(projects.quick(self.cfg)["methodologist_model_id"], "test")
        self.ask.assert_not_called()

    async def test_single_automatic_review_and_manual_repeat(self):
        self.assertTrue(self.start())
        self.assertFalse(self.start())
        with self.assertRaisesRegex(ValueError, "already running"):
            self.start(False)
        await self.drain()
        self.assertEqual(jobs.latest(self.out)["status"], "complete")
        self.assertFalse(self.start())
        self.assertTrue(self.start(False))
        await self.drain()
        self.assertEqual(len(jobs.history(self.out)["reports"]), 2)
        self.assertEqual(self.ask.await_count, 2)
        self.assertEqual(sp.read_object(self.root/"heartbeat.json"), self.beat)
        self.assertEqual(set(p.name for p in self.root.iterdir()), {"heartbeat.json", "methodology"})

    async def test_threshold_and_new_conclusion(self):
        self.start()
        await self.drain()
        for n in range(jobs.THRESHOLD):
            obs.record(self.out, "worker", f"Observation {n}")
        self.assertTrue(self.start())
        await self.drain()
        self.assertEqual(jobs.latest(self.out)["trigger"], "New observations")
        self.assertFalse(self.start())
        sp.write(self.root/"heartbeat.json", dict(self.beat, switch_run="launch2", ended="finished"))
        self.assertTrue(self.start())
        await self.drain()
        self.assertEqual(jobs.latest(self.out)["trigger"], "Project conclusion")

    async def test_no_spend_during_research_brake_or_hitl(self):
        self.live.return_value = True
        with self.assertRaisesRegex(ValueError, "idle"):
            self.start(False)
        self.live.return_value = False
        self.meter.return_value = {"hit": "Weekly reserve"}
        with self.assertRaisesRegex(ValueError, "Weekly reserve"):
            self.start()
        self.cfg["decomposition"]["hitl"] = {"mode":"hitl"}
        self.assertFalse(self.start())
        self.meter.return_value = {}
        self.assertTrue(self.start(False))
        await self.drain()
        self.ask.assert_awaited_once()

    async def test_failure_is_reported_once(self):
        self.ask.return_value = '{"action":"inspect","paths":["code/test.py"]}'
        self.start()
        await self.drain()
        self.assertEqual(jobs.latest(self.out)["status"], "failed")
        self.assertFalse(self.start())

    async def test_model_in_scratch_with_read_only_codex(self):
        self.cfg["secret"] = "secret"
        async def fake(provider, prompt, scratch, cfg, **kw):
            self.assertFalse(Path(scratch).is_relative_to(self.root))
            self.assertEqual(list(Path(scratch).iterdir()), [])
            args = model_runner.codex_command(prompt, cfg[provider], scratch)
            self.assertIn("read-only", args)
            self.assertNotIn("--search", args)
            self.assertNotIn("secret", prompt)
            return answer()
        with patch.object(model_runner, "run_model", fake):
            await self.real_ask(self.cfg, {"records":{}}, methodology.Usage(), 1)

    async def test_manual_api_works_offline_without_restarting_research(self):
        import server
        from types import SimpleNamespace
        self.policy["methodologist_auto"] = False
        self.enterContext(patch.object(server, "_resolve_project", return_value=self.out))
        self.enterContext(patch.object(server, "_review_changed", self.notify))
        request = SimpleNamespace(method="POST", json=AsyncMock(return_value={"id": self.out}))
        with patch.object(server, "_continue_project") as resume:
            result = await server.api_methodologist(request)
            self.assertEqual(result.status_code, 202)
            await self.drain()
            request = SimpleNamespace(method="GET", query_params={"id": self.out})
            history = json.loads((await server.api_methodologist(request)).body)
            self.assertEqual(history["review"]["status"], "complete")
            self.assertEqual(len(history["reports"]), 1)
            resume.assert_not_called()

    async def test_missing_quota_reading_and_invalid_citations(self):
        self.meter.return_value = {"models":[{"assigned":True, "threshold":40}]}
        with self.assertRaisesRegex(ValueError, "no current reading"):
            self.start()
        self.ask.assert_not_called()
        self.meter.return_value = {}
        self.ask.return_value = answer().replace('"history"', '"invented"')
        self.start()
        await self.drain()
        self.assertIn("evidence", jobs.latest(self.out)["error"])

    async def test_private_observations_leave_the_verdict_unchanged(self):
        from shared import private_review
        from shared import agent_runner
        async def simulated(**kwargs):
            return json.dumps(dict(verdict="REFUTED", reason="Witness", observation="Missing context"))
        with agent_runner.use(simulated):
            result = await private_review.ask(self.out, self.cfg, None, "lemma", "Review", {"statement":"X"})
        self.assertEqual(result, {"verdict":"REFUTED","reason":"Witness"})
        self.assertEqual(obs.entries(self.out)[0]["text"], "Missing context")

    async def test_ignores_unsolicited_edits(self):
        self.ask.return_value = answer(proposal={"edits": [{}]})
        self.start()
        await self.drain()
        self.assertNotIn("commit", jobs.latest(self.out)["report"])
        self.assertEqual(self.ask.call_count, 1)
