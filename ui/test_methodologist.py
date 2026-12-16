"""Offline Methodologist checks. Every model response is simulated."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import chair_branch
import method_observations as obs
import methodology
import methodologist as jobs
import model_runner
import projects
import settings
import subprojects as sp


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
        self.assertTrue(settings.research(self.cfg)["methodologist_edits"])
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
        with patch.object(chair_branch, "inspect") as inspect:
            self.start()
            await self.drain()
            inspect.assert_not_called()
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
        import private_review
        import agent_runner
        async def simulated(**kwargs):
            return json.dumps(dict(verdict="REFUTED", reason="Witness", observation="Missing context"))
        with agent_runner.use(simulated):
            result = await private_review.ask(self.out, self.cfg, None, "lemma", "Review", {"statement":"X"})
        self.assertEqual(result, {"verdict":"REFUTED","reason":"Witness"})
        self.assertEqual(obs.entries(self.out)[0]["text"], "Missing context")

    async def test_guard_rechecked_before_commit(self):
        self.policy["methodologist_edits"] = True
        async def respond(*args):
            self.live.return_value = True
            return answer(proposal={"base":"x"})
        self.ask.side_effect = respond
        with patch.object(chair_branch, "inspect", return_value={"base":"x","files":[]}), \
             patch.object(chair_branch, "propose") as propose:
            self.start()
            await self.drain()
            self.assertIn("idle", jobs.latest(self.out)["report"]["proposal_error"])
            propose.assert_not_called()

    async def test_pinned_source_and_nonexecuting_regression(self):
        repo = Path(self.temp, "repo")
        (repo/"code").mkdir(parents=True)
        self.enterContext(patch.object(chair_branch, "ROOT", repo))
        git = chair_branch.git
        git("init", "-b", "main")
        git("config", "user.name", "test")
        git("config", "user.email", "test@example.invalid")
        source = repo/"code"/"example.py"
        source.write_text("limit = 2\n")
        git("add", "code/example.py")
        git("commit", "-m", "base")
        base = git("rev-parse", "HEAD").strip()
        self.policy["methodologist_edits"] = True
        path = "code/example.py"
        proposal = dict(base=base, edits=[dict(path=path, before="2", after="3")],
                        checks=[dict(path=path, kind="contains", value="limit = 3")])
        self.ask.side_effect = [json.dumps(dict(action="inspect", paths=[path])), answer(proposal=proposal)]
        self.start()
        await self.drain()
        report = jobs.latest(self.out)["report"]
        self.assertEqual(report["commit"], chair_branch.tip(self.out))
        self.assertIn("codex/methodologist-", report["branch"])
        self.assertEqual(source.read_text(), "limit = 2\n")
        self.assertEqual(git("rev-parse", "HEAD").strip(), base)
        self.assertIn("+limit = 3", chair_branch.review(self.out)["diff"])
        proposal.update(base=report["commit"], edits=[dict(path=path,before="3",after="4")])
        with self.assertRaisesRegex(ValueError, "fail on the base"):
            chair_branch.propose(self.out, proposal, "bad-check")
        self.assertEqual(report["commit"], chair_branch.tip(self.out))
