"""Tests for operational harness safeguards: per-worker workspaces, result validation + circuit breaker, and subproject depth cap."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from hybrid import commands
from hybrid import initiative
from hybrid import loop as engine
from hybrid import wakes as dispatch
from shared import agent_runner
from shared import board
from shared import provider_sessions as sessions
from shared import research_projects as projects
from shared import subprojects as sp
from store import jobs as db


class HarnessSafeguardsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.out / "problem.tex").write_text("For every integer n >= 1, P(n) holds.", encoding="utf8")
        self.cfg = {
            "prover": {"mode": "hybrid"},
            "decomposition": {
                "research": {"chair_led": True},
                "subprojects": {"enabled": True, "max_depth": 2},
                "strategist": {"count": 1},
            },
        }
        dispatch.initialize(self.out, self.cfg)
        db.write(self.out, "sitting", dict(db.read(self.out, "sitting"), serial=2, mode="hybrid", number=4))

    async def test_per_worker_scratch_workspaces_and_project_root_resolution(self):
        seen_dirs = {}

        async def fake_runner(**kwargs):
            seen_dirs[kwargs["call_name"]] = Path(kwargs["working_dir"])
            return "Checked base cases cleanly."

        row_a = db.enqueue(self.out, "w/a", "investigation", "strategist", dict(question="Case A"), target="researcher_j1")
        row_b = db.enqueue(self.out, "w/b", "investigation", "strategist", dict(question="Case B"), target="researcher_j2")
        row_c = db.enqueue(self.out, "w/c", "turn", "orchestrator", dict(question="Plan"), target="strategist")
        row_a.update(role="researcher", seat="researcher#1", number=1)
        row_b.update(role="researcher", seat="researcher#2", number=2)
        row_c.update(role="strategist", seat="strategist#1", number=3)

        with agent_runner.use(fake_runner):
            await engine.ask(self.out, self.cfg, None, "researcher", "turn_researcher_j1_1", "P1", "Case A", row=row_a)
            await engine.ask(self.out, self.cfg, None, "researcher", "turn_researcher_j2_2", "P2", "Case B", row=row_b)
            await engine.ask(self.out, self.cfg, None, "strategist", "turn_strategist_3", "P3", "Plan", row=row_c)

        dir_a = seen_dirs["turn_researcher_j1_1"]
        dir_b = seen_dirs["turn_researcher_j2_2"]
        dir_c = seen_dirs["turn_strategist_3"]

        self.assertNotEqual(dir_a, dir_b)
        self.assertNotEqual(dir_a.resolve(), self.out.resolve())
        self.assertNotEqual(dir_b.resolve(), self.out.resolve())
        self.assertTrue(dir_a.is_dir())
        self.assertTrue(dir_b.is_dir())
        # Tool-free coordinator keeps project root
        self.assertEqual(dir_c.resolve(), self.out.resolve())
        # Provider session project_root resolves worker scratch dirs back to project root
        self.assertEqual(sessions.project_root(dir_a), self.out.resolve())
        self.assertEqual(sessions.project_root(dir_b), self.out.resolve())
        with agent_runner.activity(handle="researcher", address="researcher_j1"):
            ident = sessions.identity("turn_researcher_j1_1", str(dir_a))
        self.assertEqual(ident[0], self.out.resolve())
        # Prompt reference advertises worker scratch workspace and read-only project root
        prompt_text = commands.prompt(self.out, self.cfg, row_a)
        self.assertIn(str(dir_a), prompt_text)
        self.assertIn(str(self.out), prompt_text)

    async def test_result_validation_rejects_empty_and_raw_error_outputs(self):
        msg = board.post(self.out, "strategist", "Check n=5", to=["researcher_j1"], type="question")
        ref = dispatch.receipt(msg["id"], "researcher_j1")
        db.write(self.out, ref, dict(message=msg["id"], target="researcher_j1", state="pending"))
        row = db.enqueue(
            self.out,
            "val/1",
            "turn",
            "strategist",
            dict(question="Check n=5", message=msg["id"], message_from="strategist", delivery=[ref]),
            target="researcher_j1",
        )
        row.update(number=5, state="running", role="researcher", seat="researcher#1")
        db.save(self.out, row)

        # Empty reply must NOT mark done or acknowledge delivery
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="   ")):
            await engine.turn(self.out, self.cfg, None, row)
        self.assertEqual(row["state"], "ready")
        self.assertEqual(row["errors"], 1)
        self.assertEqual(db.read(self.out, ref)["state"], "delivered")

        # Raw CLI error stub must NOT mark done either
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="[Error: CLI crashed with exit code 1]")):
            await engine.turn(self.out, self.cfg, None, row)
        self.assertEqual(row["state"], "ready")
        self.assertEqual(row["errors"], 2)

        # Third bad reply trips job failure
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Traceback (most recent call last):\nRuntimeError: boom")):
            await engine.turn(self.out, self.cfg, None, row)
        self.assertEqual(row["state"], "failed")
        self.assertIn("Repeated unreadable or empty turn", row["result"])

    async def test_seat_circuit_breaker_trips_excludes_idle_and_resets_on_success(self):
        seat = "researcher#9"
        addr = "researcher_j9"
        db.write(self.out, "roster/" + db.key(addr), dict(role="researcher", address=addr, seat=seat, created=1))

        # Two consecutive failures do not trip default limit=3
        for idx in range(2):
            row = dict(id=f"f{idx}", kind="investigation", role="researcher", target=addr, seat=seat,
                       state="failed", result=f"boom {idx}")
            engine.record_circuit_outcome(self.out, self.cfg, row)
        self.assertFalse(db.circuit_open(self.out, seat))
        self.assertTrue(any(r["address"] == addr for r in initiative.idle_people(self.out, self.cfg, [])))

        # Third consecutive failure trips breaker, excludes seat from idle_people, and wakes Orchestrator
        row3 = dict(id="f2", kind="investigation", role="researcher", target=addr, seat=seat,
                    state="failed", result="boom 2")
        engine.record_circuit_outcome(self.out, self.cfg, row3)
        self.assertTrue(db.circuit_open(self.out, seat))
        self.assertFalse(any(r["address"] == addr for r in initiative.idle_people(self.out, self.cfg, [])))
        self.assertTrue(
            any(
                (w.get("event") or {}).get("event") == "circuit_breaker"
                and (w.get("event") or {}).get("seat") == seat
                for w in db.rows(self.out, "wake")
            )
        )

        # It rests, then gets another try. Failing again rests it again.
        rested = time.time() + db.PHEROMONE_HALF_LIFE_S + 1
        with patch("store.jobs.time.time", return_value=rested):
            self.assertFalse(db.circuit_open(self.out, seat))
            self.assertTrue(any(r["address"] == addr for r in initiative.idle_people(self.out, self.cfg, [])))
        with patch("hybrid.loop.time.time", return_value=rested), patch("store.jobs.time.time", return_value=rested):
            engine.record_circuit_outcome(self.out, self.cfg, dict(row3, id="f3"))
            self.assertTrue(db.circuit_open(self.out, seat))

        # A subsequent successful turn resets the breaker
        ok_row = dict(id="ok1", kind="turn", role="researcher", target=addr, seat=seat, state="done", result="Solved!")
        engine.record_circuit_outcome(self.out, self.cfg, ok_row)
        self.assertFalse(db.circuit_open(self.out, seat))
        self.assertTrue(any(r["address"] == addr for r in initiative.idle_people(self.out, self.cfg, [])))

    def test_subproject_nesting_depth_cap(self):
        # Depth 0 (root) -> allowed
        self.assertEqual(sp.depth(self.out), 0)
        sp.check_depth(self.out, self.cfg)

        # Depth 1 (child) -> allowed when max_depth=2
        child = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (child / "problem.tex").write_text("Child lemma statement.", encoding="utf8")
        sp.write(child / "subproject_origin.json", dict(parent=str(self.out), request="0123456789abcdef", ancestors=["h0"]))
        self.assertEqual(sp.depth(child), 1)
        sp.check_depth(child, self.cfg)
        row = projects.propose(
            child,
            "researcher_j1",
            dict(question="Grandchild lemma under exact hypotheses", context="Needed for step 2", success="Verified proof", mode="tight"),
            cfg=self.cfg,
        )
        self.assertEqual(row["state"], "proposed")

        # Depth 2 (grandchild) -> blocked from opening depth 3
        grandchild = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (grandchild / "problem.tex").write_text("Grandchild lemma statement.", encoding="utf8")
        sp.write(grandchild / "subproject_origin.json", dict(parent=str(child), request="fedcba9876543210", ancestors=["h0", "h1"]))
        self.assertEqual(sp.depth(grandchild), 2)
        with self.assertRaisesRegex(ValueError, "Subproject nesting depth limit"):
            projects.propose(
                grandchild,
                "researcher_j1",
                dict(question="Great-grandchild lemma statement", context="Too deep", success="Proof", mode="tight"),
                cfg=self.cfg,
            )

        # Disabling via max_depth=0 allows arbitrary depth
        unlimited = {"decomposition": {"subprojects": {"enabled": True, "max_depth": 0}}}
        sp.check_depth(grandchild, unlimited)

    async def test_context_token_pressure_drives_session_rotation(self):
        seen = []
        with agent_runner.activity(handle="researcher", address="researcher_j1"):
            # 3 light turns (10k tokens each, threshold 100k, max_turns=2 -> effective 4) stay on same session
            for i in range(3):
                async with sessions.conversation(
                    f"turn_researcher_j1_{i}",
                    str(self.out),
                    "codex",
                    "astra",
                    {},
                    max_turns=2,
                    max_context_tokens=100_000,
                ) as turn:
                    seen.append(turn.previous)
                    turn.session = "sid-light"
                    turn.record_usage(context_tokens=10_000, total_tokens=12_000)
            self.assertEqual(seen, ["", "sid-light", "sid-light"])

            # A heavy turn hitting 110k context tokens rotates on the very next turn
            async with sessions.conversation(
                "turn_researcher_j1_3",
                str(self.out),
                "codex",
                "astra",
                {},
                max_turns=2,
                max_context_tokens=100_000,
            ) as turn:
                self.assertEqual(turn.previous, "sid-light")
                turn.session = "sid-light"
                turn.record_usage(context_tokens=110_000, total_tokens=115_000)

            async with sessions.conversation(
                "turn_researcher_j1_4",
                str(self.out),
                "codex",
                "astra",
                {},
                max_turns=2,
                max_context_tokens=100_000,
            ) as turn:
                self.assertEqual(turn.previous, "")
                self.assertEqual(turn.context_tokens, 0)

    def test_symbiotic_field_homeostasis_couples_divergence_and_consumption(self):
        from shared import lemma_bank as bank
        from store import questions as question_queue
        from store import tracks as track_store

        # Seed a fresh STATE.md so field homeostasis starts at zero reads / zero divergence
        question_queue.write_state(self.out, "Initial state of proof.")
        d0 = question_queue.curation_delta(self.out, self.cfg)
        self.assertFalse(d0["needs_curation"])
        self.assertEqual(d0["reads_since_synthesis"], 0)

        # Add 1 side claim + 1 track shift -> D = 3.0. While the colony is idle (0 reads, C=1.0), P = 3.0 < 6.0
        item = bank.add(self.out, "researcher_j1", "Key bound holds", 1, 1, 1)
        bank.independent_result(self.out, item, "VERIFIED", "Sound", "Proof", {})
        track_store.open_track(
            self.out, "researcher_j1", title="Discharging", target="A", bridge="A => B", kill_condition="No sink", cfg=self.cfg
        )
        d_idle = question_queue.curation_delta(self.out, self.cfg)
        self.assertEqual(d_idle["divergence"], 3.0)
        self.assertFalse(d_idle["needs_curation"])

        # Four workers inhale the stale STATE.md -> C = 3.0 on both, P = 9.0 >= 6.0 -> symbiotic wake triggers!
        question_queue.record_state_read(self.out, "researcher_j1")
        for n in (2, 3, 4):
            question_queue.record_state_read(self.out, f"researcher_j{n}")
        d_active = question_queue.curation_delta(self.out, self.cfg)
        self.assertEqual(d_active["reads_since_synthesis"], 4)
        self.assertTrue(d_active["needs_curation"])
        self.assertGreaterEqual(d_active["pressure"], d_active["threshold"])

        # Teacher re-synthesizes STATE.md -> resets consumption & stale flags
        question_queue.write_state(self.out, "Absorbed L1 and T1.")
        d_reset = question_queue.curation_delta(self.out, self.cfg)
        self.assertFalse(d_reset["needs_curation"])
        self.assertEqual(d_reset["reads_since_synthesis"], 0)

        # Chemical staleness flag from a reader + 2 active reads also triggers homeostasis
        question_queue.flag_state_stale(self.out, "researcher_j1", "STATE.md omits new obstruction")
        question_queue.record_state_read(self.out, "researcher_j1")
        question_queue.record_state_read(self.out, "researcher_j2")
        d_flag = question_queue.curation_delta(self.out, self.cfg)
        self.assertTrue(d_flag["needs_curation"])
        self.assertEqual(d_flag["stale_flags"], 1)

    async def test_batch_a_and_b_organic_actions_and_topology_projections(self):
        from hybrid import actions
        from shared import lemma_bank as bank
        from store import map as research_map
        from store import questions as question_queue

        # 1. Non-author researcher can resolve a question when citing a verified Bank ID
        q = question_queue.add(self.out, "researcher_j1", "Does parity bound hold?")
        item = bank.add(self.out, "researcher_j2", "Parity bound holds", 1, 1, 1)
        witness_ev = (
            "Proof text.\n\n---\n[HARNESS-EXECUTED PYTHON CHECK — PASSED IN ISOLATED SANDBOX]\n"
            "```python\nassert 2 + 2 == 4\nprint('OK')\n```\nObserved output:\nOK\n"
            "[Note to blind Referee: verify.]"
        )
        bank.independent_result(self.out, item, "VERIFIED", "Sound", witness_ev, {})
        resolved = question_queue.curate(
            self.out, "researcher_j2", "researcher", q["id"], "resolved", ref=item["id"], reason="Verified via L1"
        )
        self.assertEqual(resolved["status"], "resolved")

        # 2. Any non-referee researcher can refer a lead to an existing colleague or @adversarial
        q2 = question_queue.add(self.out, "researcher_j1", "Check boundary case n=7?")
        db.write(self.out, "roster/" + db.key("detail_prover_j1"),
                 dict(role="detail_prover", address="detail_prover_j1", seat="detail_prover#1", created=1))
        res_row = dict(id="Ir", role="researcher", target="researcher_j2", seat="researcher#2", line="l1", data={})
        verb, parsed = commands.parse(f"refer {q2['id']} @detail_prover_j1\nMatches their boundary tooling.")
        rec, _ = await actions.execute(self.out, self.cfg, res_row, verb, parsed, "ref/1")
        self.assertEqual(rec["address"], "detail_prover_j1")

        # 3. Orchestrator finishes naturally without end-sitting ceremony and sleeps cleanly
        orch = db.enqueue(self.out, "orch/end", "turn", "orchestrator", dict(question="Check"), target="strategist")
        orch.update(state="running", number=8, role="strategist", seat="strategist#1")
        db.save(self.out, orch)
        with patch("hybrid.loop.ask", new=AsyncMock(return_value="Active peer investigations are progressing cleanly; letting them run.")):
            await engine.turn(self.out, self.cfg, None, orch)
        self.assertEqual(orch["state"], "done")

        # 4. topology() surfaces field_homeostasis, state_markdown, circuits, papers, workspaces, check_witness, session_contexts
        question_queue.write_state(self.out, "Live state brief.")
        ws = db.worker_workspace(self.out, res_row)
        (ws / "check_n7.py").write_text("print(7)\n", encoding="utf8")
        papers_dir = db.folder(self.out) / "papers"
        papers_dir.mkdir(parents=True, exist_ok=True)
        (papers_dir / "arxiv_2604_24021.json").write_text(
            '{"ref": "arxiv:2604.24021", "title": "QED Paper", "url": "https://arxiv.org/abs/2604.24021", "text": "hello"}',
            encoding="utf8",
        )
        with agent_runner.activity(handle="researcher", address="researcher_j2"):
            async with sessions.conversation("turn_researcher_j2_1", str(self.out), "codex", "astra", {}) as t:
                t.session = "sid-1"
                t.record_usage(context_tokens=45_000, total_tokens=50_000)

        topo = research_map.topology(self.out)
        self.assertIn("field_homeostasis", topo)
        self.assertIn("Live state brief.", topo["state_markdown"])
        self.assertEqual(len(topo["papers"]), 1)
        self.assertEqual(topo["papers"][0]["ref"], "arxiv:2604.24021")
        self.assertIn("researcher_2", topo["workspaces"])
        self.assertEqual(topo["claims"][item["id"]]["check_witness"]["output"], "OK")
        self.assertEqual(topo["session_contexts"]["researcher_j2"]["context_tokens"], 45_000)


if __name__ == "__main__":
    unittest.main()
