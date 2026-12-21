"""Offline regression tests for panel recovery without model-side file access."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from modes.tight import branches
from modes.tight import prover as dp
from shared import hitl

from shared import strategist_panel as panel
from modes.tight import strategies
from shared import settings
from shared import model_runner
from shared import safe_stop
from modes.tight.prover import load_prompt


AUDIT = '{"goal":"A","dependencies":"B implies A","gap":"missing bridge","revision":"weaken B","test":"minimal case"}'


class PanelRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Isolate this scheduler test from separate private research calls.
        self.enterContext(patch("shared.knowledge.map_event", AsyncMock(return_value="")))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = tmp.name
        self.problem = Path(tmp.name, "problem.tex")
        self.problem.write_text("original theorem", encoding="utf8")
        self.folder = Path(panel.panel_dir(self.out))
        self.folder.mkdir(parents=True)
        self.calls = []

    async def run_round(self, blocked=False, count=3):
        async def agent(call_name, prompt, **kwargs):
            self.calls.append(call_name)
            self.assertIn("original theorem", prompt)
            if call_name.endswith("_ideate"):
                return "route from " + call_name
            for i in range(1, 4):
                self.assertIn(f"route from strategist_{i}_map_ideate", prompt)
            if call_name.endswith("_critique"):
                if blocked and call_name.startswith("strategist_2_"):
                    return "**BLOCKED (see board).**\n\nPentagon observation"
                return "review from " + call_name
            for i in range(1, 4):
                self.assertIn(f"review from strategist_{i}_map_critique", prompt)
            return "```yaml\nstrategies:\n  - id: ST1\n    name: Example\n```\n# Ideas"

        return await panel.run_panel(
            out=self.out, mode="MAP", count=count, attempt=1,
            problem_file=str(self.problem), related_work_file="",
            prompts_dir=str(Path(__file__).resolve().parents[2] / "prompts"),
            config={}, claude_opts={}, role_cfg={"provider": "codex"},
            min_strategies=1, max_strategies=5, run_agent_fn=agent,
            load_prompt_fn=load_prompt, instructions_fn=lambda *_: "",
            claude_opts_for_role_fn=lambda *_: {})

    async def test_retry_only_failed_review_then_synthesize(self):
        with self.assertRaisesRegex(RuntimeError, "critique_2"):
            await self.run_round(blocked=True)
        self.assertNotIn("strategist_chair_map", self.calls)
        archived, = self.folder.glob("*.blocked")
        self.assertIn("Pentagon observation", archived.read_text())
        self.calls.clear()
        self.assertTrue(await self.run_round())
        self.assertEqual(self.calls, ["strategist_2_map_critique", "strategist_chair_map"])
        self.assertEqual(Path(panel.ideas_file(self.out)).read_text(), "# Ideas")

    async def test_live_resize_before_peer_review_preserves_ideas(self):
        with patch.dict(model_runner._HB, dir=self.out, switch_run="current"):
            original = panel._finish
            def finish(path, reply):
                if path.endswith("ideation_2.md"):
                    settings.publish(self.out, "current", 1, 3)
                return original(path, reply)
            with patch.object(panel, "_finish", side_effect=finish):
                await self.run_round(count=2)
        self.assertEqual(self.calls.count("strategist_1_map_ideate"), 1)
        self.assertEqual(self.calls.count("strategist_3_map_ideate"), 1)
        self.assertEqual(panel.load_summary(self.out)["count"], 3)

    def test_legacy_reframe_checkpoint_is_recognized_once(self):
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}]")
        strategies.assign(self.out, 1)
        strategies.record_reward(self.out, "ST1", 1, 0.1)
        strategies._update(self.out, lambda st: st.update(last_reframe_at=1, versions=1))
        (self.folder.parent / "strategies_v1.yaml").write_text("strategies: [{id: ST1}]")
        self.assertEqual(strategies.interrupted_round(self.out, 2), "REFRAME")
        strategies.snapshot(self.out, "REFRAME", 2)
        strategies.snapshot(self.out, "REFRAME", 2)
        self.assertEqual(strategies.interrupted_round(self.out, 2), "REFRAME")
        with self.assertRaises(RuntimeError):
            strategies.note_run(self.out, "REFRAME", 2, 0)
        tag = strategies.round_tag(self.out, "REFRAME", 2)
        panel.save_synthesis(self.out, "REFRAME", tag, "strategies: [{id: ST1}]",
                             panel.draft_path(self.out, tag), {})
        panel.publish_result(self.out, tag, {})
        strategies.note_run(self.out, "REFRAME", 2, 0)
        self.assertIsNone(strategies.interrupted_round(self.out, 2))

    def test_legacy_failure_is_archived(self):
        path = self.folder / "map_a1_critique_1.md"
        path.write_text("**BLOCKED (see board).** Failed to read peers.")
        self.assertFalse(panel._cached(str(path)))
        self.assertFalse(path.exists())
        self.assertEqual(len(list(self.folder.glob("*.blocked"))), 1)

    def test_missing_proposal_stops_review(self):
        with self.assertRaisesRegex(RuntimeError, "missing.md"):
            panel.critique_packet(str(self.problem), [str(self.folder / "missing.md")])

    def test_failed_synthesis_preserves_existing_map(self):
        path = Path(strategies.map_file(self.out))
        previous = "strategies: [{id: ST1}]"
        path.write_text(previous)
        for reply in ("**BLOCKED**", "strategies: []", "invalid",
                      "complete: false\nstrategies: [{id: ST2}]", "strategies: [{id: ST2}, {}]",
                      "strategies: [{id: ST2}, {id: ST2}]"):
            with self.assertRaises(RuntimeError):
                panel.save_synthesis(self.out, "MAP", "map_a1", reply, panel.draft_path(self.out, "map_a1"), {})
            self.assertEqual(path.read_text(), previous)

    def configure(self, count=1):
        self.cfg = {"decomposition": {"strategist": {"enabled": True, "count": count},
                                      "models": {"strategist": {"provider": "codex"}}}}
        self.prompts = str(Path(__file__).resolve().parents[2] / "prompts")
        self.state = dp.DecompositionState(self.out)
        self.enterContext(patch.object(dp, "route_brief", AsyncMock()))
        return self.enterContext(patch.object(model_runner, "run_model_for_agent", AsyncMock()))

    async def review(self, mode):
        return await dp.run_strategist(self.state, mode, str(self.problem), "", self.prompts, self.cfg, {})

    async def start_branches(self):
        return await dp._run_branches(str(self.problem), "", self.out, self.cfg, self.prompts, {}, None, None, 2)

    async def test_solo_failure_cannot_spend_review_or_publish_a_partial_map(self):
        agent = self.configure()
        path = Path(strategies.map_file(self.out))
        path.write_text("strategies: [{id: ST1}]")
        self.state.attempt = 3
        for a in (1, 2):
            strategies.record_reward(self.out, "ST1", a, 0.1)
        agent.side_effect = [AUDIT, "**BLOCKED**", "complete: false\nstrategies: [{id: ST2}]",
                             "strategies: [{id: ST2}]"]
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                await self.review("REFRAME")
            self.assertEqual(strategies.runs(self.out), [])
            self.assertEqual(strategies.pending_round(self.out), ("REFRAME", 3))
            self.assertTrue(strategies.stagnating(self.out, 1))
            self.assertEqual(path.read_text(), "strategies: [{id: ST1}]")
        await self.review("REFRAME")
        self.assertFalse(strategies.stagnating(self.out, 1))
        self.assertEqual(strategies._load_status(self.out)["versions"], 1)
        self.assertEqual(set(strategies.statuses(self.out)), {"ST1", "ST2"})
        self.assertEqual(strategies.runs(self.out), [dict(mode="REFRAME", attempt=3, new=1)])
        self.assertEqual(agent.await_count, 4)
        self.assertTrue(agent.await_args_list[0].kwargs["call_name"].startswith("private_structure_"))
        self.assertIn("missing bridge", agent.await_args.kwargs["prompt"])

    async def test_legacy_partial_map_never_reaches_hitl_or_branch_launch(self):
        agent = self.configure()
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        Path(strategies.map_file(self.out)).write_text("complete: false\nstrategies: [{id: ST1}]")
        agent.side_effect = ["incomplete", "complete: true\nstrategies: [{id: ST2}]"]
        with patch.object(dp, "_run_line", AsyncMock()) as launch:
            with self.assertRaises(RuntimeError):
                await self.start_branches()
            self.assertFalse(hitl.active_gate(self.out))
            self.assertEqual(strategies.pending_round(self.out), ("MAP", 1))
            await self.start_branches()
            self.assertTrue(hitl.active_gate(self.out))
            self.assertEqual(list(strategies.statuses(self.out)), ["ST2"])
            self.assertIsNone(strategies.pending_round(self.out))
            launch.assert_not_awaited()

    async def test_crash_after_chair_replays_result_without_repeating_calls(self):
        agent = self.configure(2)
        agent.side_effect = ["idea", "idea", "review", "review",
                             "```yaml\nstrategies: [{id: ST1}]\npitfalls: [trap]\n```\n# Ideas"]
        with patch.object(strategies, "note_run", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                await self.review("MAP")
        self.assertEqual(strategies.runs(self.out), [])
        self.assertEqual(strategies.pending_round(self.out), ("MAP", 1))
        self.cfg["decomposition"]["hitl"] = {"mode": "hitl"}
        await self.start_branches()
        self.assertTrue(hitl.active_gate(self.out))
        self.assertIsNone(strategies.pending_round(self.out))
        self.assertEqual(agent.await_count, 5)
        self.assertEqual(len(panel.load_summary(self.out)["rounds"]), 1)
        self.assertEqual(Path(strategies.pitfalls_file(self.out)).read_text().count("- trap"), 1)
        strategies.note_run(self.out, "MAP", 1, 1)
        self.assertEqual(len(strategies.runs(self.out)), 1)

    async def test_legacy_expand_recovers_on_own_branch_before_selection(self):
        agent = self.configure(2)
        branches.allocate(self.out, "b1")
        branches.allocate(self.out, "b2")
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}]")
        (self.folder.parent / "strategies_v1.yaml").write_text("strategies: [{id: ST1}]")
        strategies._update(self.out, lambda st: st.update(versions=1))
        for phase in ("ideation", "critique"):
            for idx in (1, 2):
                (self.folder / f"expand_a2_{phase}_{idx}.md").write_text("saved work")
        self.assertIsNone(strategies.interrupted_round(self.out, 1))
        with self.assertRaises(RuntimeError):
            strategies.snapshot(self.out, "REFRAME", 1)

        async def chair(**kwargs):
            self.assertEqual(dp.CURRENT_BRANCH.get(), "b2")
            self.assertEqual(kwargs["call_name"], "strategist_chair_expand")
            return "strategies: [{id: ST2}]"

        async def branch(*args, **kwargs):
            self.assertIsNone(strategies.pending_round(self.out))
            self.assertTrue(strategies.completed_round(self.out, "EXPAND", 2))
            return ""

        agent.side_effect = chair
        with patch.object(dp, "_run_line", side_effect=branch) as launch:
            await self.start_branches()
            self.assertEqual(launch.await_count, 2)
        agent.assert_awaited_once()
        self.assertEqual(strategies.runs(self.out)[0]["new"], 1)
        self.assertEqual(strategies._load_status(self.out)["versions"], 1)
        strategies.request_continue(self.out)
        strategies.consume_continue(self.out)
        self.assertFalse(strategies.completed_round(self.out, "EXPAND", 2))
        self.assertEqual(strategies.round_tag(self.out, "EXPAND", 2), "expand_a2_r2")

    async def test_safe_stop_after_critiques_reuses_every_seat(self):
        agent = self.configure(3)
        Path(strategies.map_file(self.out)).write_text("strategies: [{id: ST1}]")
        self.state.attempt = 5
        dp.chair_control.request_round(self.out, "REFRAME", "audit", source="hybrid/2")
        for a in range(1, 5):
            strategies.record_reward(self.out, "ST1", a, 0.1)

        async def stop_before_chair():
            if len(list(self.folder.glob("reframe_a5_critique_*.md"))) == 3:
                raise safe_stop.SafeStop()

        agent.return_value = "saved work"
        with patch.object(safe_stop, "checkpoint", side_effect=stop_before_chair):
            with self.assertRaises(safe_stop.SafeStop):
                await self.review("REFRAME")
        self.assertEqual(agent.await_count, 6)
        self.assertEqual(strategies.pending_round(self.out), ("REFRAME", 5))
        self.assertTrue(strategies.stagnating(self.out, 3))
        self.assertFalse(strategies.runs(self.out))
        agent.reset_mock()
        agent.side_effect = [AUDIT, "strategies: [{id: ST1}]"]
        await self.review("REFRAME")
        self.assertEqual(agent.await_count, 2)
        self.assertTrue(agent.await_args_list[0].kwargs["call_name"].startswith("private_structure_"))
        self.assertIn("missing bridge", agent.await_args.kwargs["prompt"])
        self.assertEqual(agent.await_args.kwargs["call_name"], "strategist_chair_reframe")
        self.assertFalse(strategies.stagnating(self.out, 3))
        self.assertEqual(strategies.runs(self.out), [dict(mode="REFRAME", attempt=5, new=0)])
        self.assertIsNone(dp.chair_control.requested_round(self.out))

    async def test_solo_incremental_file_kept_separate_until_complete(self):
        agent = self.configure()
        draft = self.folder / "map_a1.draft.yaml"

        async def writer(prompt, **kwargs):
            self.assertIn(str(draft), prompt)
            if agent.await_count == 1:
                draft.write_text("complete: false\nstrategies: [{id: ST1}]")
            else:
                self.assertIn(str(draft) + ".prior", prompt)
                draft.write_text("complete: true\nstrategies: [{id: ST1}, {id: ST2}]")
            return "Saved the draft"

        agent.side_effect = writer
        with self.assertRaises(RuntimeError):
            await self.review("MAP")
        self.assertFalse(Path(strategies.map_file(self.out)).exists())
        await self.review("MAP")
        self.assertEqual(strategies.runs(self.out), [dict(mode="MAP", attempt=1, new=2)])
