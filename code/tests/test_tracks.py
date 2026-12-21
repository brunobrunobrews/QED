"""Unit and integration tests for Track Contracts, Bridge Gates, Stall Guardrails, and Hybrid Sampling."""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import tempfile
import time
import unittest

CODE = Path(__file__).resolve().parents[1]
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from hybrid import actions, commands, initiative, wakes
from store import jobs as db
from store import map as research_map
from store import questions as question_queue
from store import tracks as track_store


def _setup_project(tmp: str) -> tuple[Path, dict]:
    out = Path(tmp)
    (out / "problem.tex").write_text("Prove every bridgeless planar cubic graph is 3-edge-colorable.\n", "utf8")
    db.write(out, "sitting", dict(number=1, serial=1, cursor=0, mode="hybrid"))
    cfg = {
        "decomposition": {
            "strategist": {"enabled": True},
            "research": {"chair_led": True, "hybrid": True, "adversarial": True},
            "parallel": {"max_concurrent_agents": 4},
        },
        "network": {
            "track_probe_budget": 3,
            "track_deepen_budget": 8,
            "track_max_stalls": 2,
        },
    }
    return out, cfg


def _fake_done_investigation(out: Path, idx: int, *, track: str = "", finished: float | None = None, sample=None):
    now = finished if finished is not None else time.time() + idx
    data = dict(question=f"Check item {idx}")
    if track:
        data["track"] = track
    if sample is not None:
        data["sample"] = sample
    row = db.enqueue(out, f"inv/{idx}", "investigation", "strategist", data, target=f"researcher_j{idx}")
    row.update(state="done", started=now - 1, finished=now, number=idx)
    db.save(out, row)
    return row


class TrackContractTests(unittest.TestCase):
    def test_open_probe_promote_bridge_gate_and_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            t1 = track_store.open_track(
                out,
                "strategist",
                title="Six-label model",
                target="All <=2 odd-face assignments have triples",
                bridge="Face refinement drops degree-5 triangulation to <=2 odd faces",
                kill_condition="No reduction drops below 4 odd faces",
                cfg=cfg,
            )
            self.assertEqual(t1["id"], "T1")
            self.assertEqual(t1["phase"], "probe")
            self.assertEqual(t1["bridge_status"], "untested")

            # Cannot promote while bridge is untested
            with self.assertRaisesRegex(ValueError, "bridge_status is untested"):
                track_store.verdict(out, "strategist", "strategist", "T1", "promote", reason="Looks good", cfg=cfg)

            # Teacher marks bridge plausible -> Orchestrator can promote
            t1 = track_store.update_bridge(
                out, "teacher", "teacher", "T1", status="plausible", refs=["L10"], reason="Survived Euler check."
            )
            self.assertEqual(t1["bridge_status"], "plausible")
            t1 = track_store.verdict(
                out, "strategist", "strategist", "T1", "promote", reason="Bridge survived probe.", cfg=cfg
            )
            self.assertEqual(t1["phase"], "deepen")

            # Teacher marks bridge refuted -> auto-freezes and wakes Orchestrator
            t1 = track_store.update_bridge(
                out, "teacher", "teacher", "T1", status="refuted", refs=["M589"], reason="Euler forces >=4 odd faces."
            )
            self.assertEqual(t1["phase"], "frozen")
            wakes_rows = db.rows(out, "wake")
            self.assertTrue(any(w["event"].get("event") == "track_frozen" and w["event"].get("track") == "T1" for w in wakes_rows))

            # Orchestrator repairing the bridge unfreezes back to probe with untested status
            t1 = track_store.update_bridge(
                out,
                "strategist",
                "strategist",
                "T1",
                bridge_text="Directly target 4-odd-face assignments without face refinement.",
                reason="Repairing bridge around M589.",
            )
            self.assertEqual(t1["phase"], "probe")
            self.assertEqual(t1["bridge_status"], "untested")

    def test_stall_count_blocks_infinite_refine_and_resets_on_bridge_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            t1 = track_store.open_track(
                out, "strategist", title="Nine-label", target="A", bridge="A => 4CT", kill_condition="Counterexample", cfg=cfg
            )
            track_store.update_bridge(out, "teacher", "teacher", "T1", status="plausible", refs=["L1"], reason="Initial check.")
            track_store.verdict(out, "strategist", "strategist", "T1", "promote", reason="Promote.", cfg=cfg)

            # 1st refine without bridge update -> stall_count becomes 1 (allowed grace cycle)
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="Need one more cycle.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 1)

            # 2nd consecutive refine without bridge update -> rejected at max_stalls=2
            with self.assertRaisesRegex(ValueError, "2 consecutive deepen cycles"):
                track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="One more please.", cfg=cfg)

            # Teacher records genuine bridge progress -> stall_count resets to 0
            t1 = track_store.update_bridge(
                out, "teacher", "teacher", "T1", status="verified", refs=["L99"], reason="Bridge verified via L99."
            )
            self.assertEqual(t1["stall_count"], 0)
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="Bridge verified.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 0)

    def test_pivot_retires_old_track_and_opens_replacement_in_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            track_store.open_track(
                out, "strategist", title="Local Kempe", target="A", bridge="A => 4CT", kill_condition="Counterexample", cfg=cfg
            )
            res = track_store.verdict(
                out,
                "strategist",
                "strategist",
                "T1",
                "pivot",
                reason="Hit 90-vertex barrier.",
                refs=["L207"],
                cfg=cfg,
                new_title="Discharging scheme",
                new_target="Unavoidable set",
                new_bridge="Euler discharging + reducibility => 4CT",
                new_kill="No positive charge sink",
            )
            self.assertEqual(res["retired"]["phase"], "retired")
            self.assertEqual(res["retired"]["superseded_by"], "T2")
            self.assertEqual(res["opened"]["id"], "T2")
            self.assertEqual(res["opened"]["phase"], "probe")

            md = track_store.render_markdown(out, cfg=cfg)
            self.assertIn("T2 · Discharging scheme", md)
            self.assertIn("Retired Tracks (Graveyard", md)
            self.assertIn("T1 · Local Kempe", md)

    def test_budget_checkpoint_blocks_peer_sampling_and_wakes_orchestrator_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            cfg["network"]["track_probe_budget"] = 2
            t1 = track_store.open_track(
                out, "strategist", title="Track 1", target="A", bridge="A => B", kill_condition="Fail", cfg=cfg
            )
            q_track = question_queue.add(out, "researcher", "Question inside T1?", track="T1")
            q_fresh = question_queue.add(out, "researcher", "Untagged horizontal question?")

            # 2 completed investigations hit probe budget (2/2)
            base_ts = t1["cycle_start"] + 10
            _fake_done_investigation(out, 1, track="T1", finished=base_ts)
            _fake_done_investigation(out, 2, track="T1", finished=base_ts + 1)

            views = track_store.views(out, cfg=cfg)
            self.assertEqual(views[0]["used_cycle"], 2)
            self.assertTrue(views[0]["over_budget"])
            self.assertTrue(views[0]["sampling_blocked"])

            # Checkpoints emit exactly one wake across repeated scans
            first = track_store.check_checkpoints(out, cfg=cfg)
            second = track_store.check_checkpoints(out, cfg=cfg)
            self.assertEqual(len(first), 1)
            self.assertEqual(len(second), 0)
            wakes_rows = [w for w in db.rows(out, "wake") if w["event"].get("event") == "track_checkpoint"]
            self.assertEqual(len(wakes_rows), 1)

            # initiative.offer skips T1's question, but still allows untagged exploratory question
            jobs = db.current_jobs(out, cfg)
            offered = initiative.offer(out, cfg, [], jobs, [], free=2)
            self.assertIsNotNone(offered)
            offered_qids = [item.get("qid") for item in offered["data"]["sample"]]
            self.assertIn(q_fresh["id"], offered_qids)
            self.assertNotIn(q_track["id"], offered_qids)

    def test_command_parsing_execution_and_auto_inheritance(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            orch_row = dict(id="I_orch", role="strategist", target="strategist", seat="strategist#1", line="l0", data={})
            teacher_row = dict(id="I_teach", role="teacher", target="teacher", seat="teacher#1", line="l1", watch="teacher", data={})

            # Orchestrator opens track via qed command
            verb, parsed = commands.parse(
                "track open\ntitle: Cyclic 5-conn\ntarget: Double cover\nbridge: Birkhoff reduction\nkill: 5-conn obstruction"
            )
            res, again = asyncio.run(actions.execute(out, cfg, orch_row, verb, parsed, "s/1"))
            self.assertFalse(again)
            self.assertEqual(res["id"], "T1")

            # Researcher inside T1 investigation proposes follow-up -> auto-inherits T1
            res_row = dict(id="I_r1", role="researcher", target="researcher_j1", seat="researcher#1", line="l2", data={"track": "T1"})
            verb, parsed = commands.parse("propose\nquestion: Does dispersed intersection fail?\nwhy: Core T1 bottleneck")
            q1, _ = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/2"))
            self.assertEqual(q1["track"], "T1")

            # Researcher explicitly marking track: fresh creates untagged lead
            verb, parsed = commands.parse("propose\nquestion: Could discharging work?\ntrack: fresh")
            q2, _ = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/3"))
            self.assertEqual(q2["track"], "")

            # Teacher assigns q2 to T1 and updates bridge status
            verb, parsed = commands.parse(f"track assign {q2['id']} T1")
            assigned, again = asyncio.run(actions.execute(out, cfg, teacher_row, verb, parsed, "s/4"))
            self.assertFalse(again)
            self.assertEqual(assigned["track"], "T1")

            verb, parsed = commands.parse("track bridge T1 plausible L206\nMinimal counterexamples are cyclically 5-connected.")
            bridged, again = asyncio.run(actions.execute(out, cfg, teacher_row, verb, parsed, "s/5"))
            self.assertFalse(again)
            self.assertEqual(bridged["bridge_status"], "plausible")

            # STATE.md, Research Map topology, and Methodologist telemetry all reflect T1
            question_queue.write_state(out, "Core brief text.")
            state_md = question_queue.read_state(out)
            self.assertIn("## Track Contracts", state_md)
            self.assertIn("T1 · Cyclic 5-conn", state_md)
            self.assertIn("Core brief text.", state_md)

            topo = research_map.topology(out)
            self.assertEqual(len(topo["tracks"]), 1)
            self.assertEqual(topo["tracks"][0]["id"], "T1")

            telem = question_queue.process_telemetry(out, cfg)
            self.assertEqual(len(telem["tracks"]), 1)
            self.assertEqual(telem["tracks"][0]["bridge_status"], "plausible")

            # Help lookup for track works
            help_text = commands.guide("track")
            self.assertIn("track verdict", help_text)


if __name__ == "__main__":
    unittest.main()
