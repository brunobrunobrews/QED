"""Unit and integration tests for Track Contracts, Bridge Gates, Stall Guardrails, and Hybrid Sampling."""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import json
import tempfile
import time
import unittest
from unittest.mock import patch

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

            # Promoting while bridge is untested is allowed (no hard handcuff) but raises sensory advisory + tension signal
            t_adv = track_store.verdict(out, "strategist", "strategist", "T1", "promote", reason="Looks promising", cfg=cfg)
            self.assertEqual(t_adv["phase"], "deepen")
            self.assertTrue(t_adv.get("untested_bridge_promotion"))
            self.assertIn("Sensory advisory", t_adv.get("advisory", ""))
            self.assertTrue(any(w["event"].get("event") == "track_tension" for w in db.rows(out, "wake")))
            self.assertTrue(any(s.get("target") == "methodologist" for s in db.rows(out, "signals")))

            # Any colleague (e.g., researcher) can update bridge status -> clears untested promotion tension
            t1 = track_store.update_bridge(
                out, "researcher_j1", "researcher", "T1", status="plausible", refs=["L10"], reason="Survived Euler check."
            )
            self.assertEqual(t1["bridge_status"], "plausible")

            # Marking bridge refuted marks frozen and wakes Orchestrator
            t1 = track_store.update_bridge(
                out, "teacher", "teacher", "T1", status="refuted", refs=["M589"], reason="Euler forces >=4 odd faces."
            )
            self.assertEqual(t1["phase"], "frozen")
            wakes_rows = db.rows(out, "wake")
            self.assertTrue(any(w["event"].get("event") == "track_frozen" and w["event"].get("track") == "T1" for w in wakes_rows))

            # Any colleague repairing the bridge returns it to probe with untested status
            t1 = track_store.update_bridge(
                out,
                "researcher_j2",
                "researcher",
                "T1",
                bridge_text="Directly target 4-odd-face assignments without face refinement.",
                reason="Repairing bridge around M589.",
            )
            self.assertEqual(t1["phase"], "probe")
            self.assertEqual(t1["bridge_status"], "untested")

    def test_stall_count_raises_sensory_tension_without_hard_refusal_and_resets_on_bridge_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            t1 = track_store.open_track(
                out, "strategist", title="Nine-label", target="A", bridge="A => 4CT", kill_condition="Counterexample", cfg=cfg
            )
            track_store.update_bridge(out, "teacher", "teacher", "T1", status="plausible", refs=["L1"], reason="Initial check.")
            track_store.verdict(out, "strategist", "strategist", "T1", "promote", reason="Promote.", cfg=cfg)

            # A busy file is there. Reading it as empty would let the next track take its number.
            busy = PermissionError("busy")
            busy.winerror = 32
            with patch.object(Path, "read_text", side_effect=busy), patch("shared.locks.time.sleep"):
                for look in (lambda: track_store.all_tracks(out), lambda: db.read(out, "tracks/T1"),
                             lambda: track_store.open_track(out, "strategist", title="N", target="N", bridge="N", kill_condition="N")):
                    with self.assertRaises(PermissionError):
                        look()
            self.assertEqual([t["title"] for t in track_store.all_tracks(out)], ["Nine-label"])

            # 1st refine without bridge update -> stall_count becomes 1 (quiet grace cycle)
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="Need one more cycle.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 1)
            self.assertFalse(t1.get("advisory"))

            # 2nd consecutive refine without bridge update -> allowed, raises sensory advisory + peer-immunity signal
            t2 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="One more try.", cfg=cfg)
            self.assertEqual(t2["stall_count"], 2)
            self.assertIn("Sensory advisory", t2.get("advisory", ""))
            self.assertTrue(
                any(
                    w["event"].get("event") == "track_tension" and w["event"].get("kind") == "stalled_deepen"
                    for w in db.rows(out, "wake")
                )
            )
            self.assertTrue(any(s.get("target") == "methodologist" for s in db.rows(out, "signals")))

            # Recording genuine bridge progress -> stall_count resets to 0
            t1 = track_store.update_bridge(
                out, "researcher_j1", "researcher", "T1", status="verified", refs=["L99"], reason="Bridge verified via L99."
            )
            self.assertEqual(t1["stall_count"], 0)
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="Bridge verified.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 0)

            # With the bridge done, a step that really moved is progress too, and only that.
            time.sleep(0.02)
            track_store.confirm_move(out, "immune", "T1", "Only one case is left")
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="It moves.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 0)
            t1 = track_store.verdict(out, "strategist", "strategist", "T1", "refine", reason="Nothing new.", cfg=cfg)
            self.assertEqual(t1["stall_count"], 1)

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

    def test_a_hard_track_has_no_allowance_and_only_retired_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, cfg = _setup_project(tmp)
            t1 = track_store.open_track(
                out, "strategist", title="Track 1", target="A", bridge="A => B", kill_condition="Fail", cfg=cfg
            )
            t2 = track_store.open_track(
                out, "researcher_j1", title="Retired Track", target="X", bridge="X => Y", kill_condition="Dead", cfg=cfg
            )
            track_store.verdict(out, "strategist", "strategist", t2["id"], "retire", reason="Counterexample found.", cfg=cfg)
            q_track = question_queue.add(out, "researcher", "Question inside T1?", track="T1")
            q_retired = question_queue.add(out, "researcher", "Question inside retired T2?", track=t2["id"])
            q_fresh = question_queue.add(out, "researcher", "Untagged horizontal question?")

            # A run saved before this change still carries its allowance. Nobody is shown it.
            db.write(out, "tracks/T1", dict(t1, probe_budget=3, deepen_budget=8))
            for n in range(12):
                _fake_done_investigation(out, n, track="T1", finished=t1["cycle_start"] + 10 + n)

            views = {v["id"]: v for v in track_store.views(out, cfg=cfg)}
            self.assertEqual(views["T1"]["used_total"], 12)
            self.assertFalse(views["T1"]["sampling_blocked"])
            self.assertEqual(views["T1"]["sampling_weight"], 1.0)     # hard is no reason to look away
            self.assertEqual(views["T1"]["tension"], "")
            health = {t["id"]: t for t in track_store.telemetry(out, cfg=cfg)}
            self.assertEqual(health["T1"]["missing_step"], "missing step; 12 other investigations of T1 finished since anyone worked on it")
            shown = json.dumps([views["T1"], health]) + track_store.render_markdown(out, cfg=cfg)
            self.assertNotRegex(shown.lower(), r"budget|checkpoint|12/")
            self.assertTrue(views[t2["id"]]["sampling_blocked"])

            # Retired T2 is never on offer. T1 and the fresh Q still are.
            jobs = db.current_jobs(out, cfg)
            on_offer = {q.get("qid") for q in initiative.offer_pool(out, cfg, [], jobs)}
            self.assertEqual(on_offer, {q_track["id"], q_fresh["id"], None})     # None is the missing step and the theorem
            self.assertNotIn(q_retired["id"], on_offer)
            with patch.object(initiative, "one_track", lambda pool, rng: [q for q in pool if q.get("qid") and q.get("track") == "T1"]):
                offered = initiative.offer(out, cfg, [], jobs, [], free=1)
            self.assertEqual([q["qid"] for q in offered["data"]["sample"]], [q_track["id"]])
            self.assertIn("[T1]", offered["data"]["question"])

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

            # Any non-referee researcher can also open a track, assign questions, and update bridge status
            res_row = dict(id="I_r1", role="researcher", target="researcher_j1", seat="researcher#1", line="l2", data={"track": "T1"})
            verb, parsed = commands.parse(
                "track open\ntitle: Discharging\ntarget: Unavoidable set\nbridge: Charge sum => 4CT\nkill: Positive sink absent"
            )
            t_res, again = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/1b"))
            self.assertFalse(again)
            self.assertEqual(t_res["id"], "T2")
            self.assertEqual(t_res["author"], "researcher_j1")

            # Researcher inside T1 investigation proposes follow-up -> auto-inherits T1
            verb, parsed = commands.parse("propose\nquestion: Does dispersed intersection fail?\nwhy: Core T1 bottleneck")
            q1, _ = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/2"))
            self.assertEqual(q1["track"], "T1")

            # Researcher explicitly marking track: fresh creates untagged lead
            verb, parsed = commands.parse("propose\nquestion: Could discharging work?\ntrack: fresh")
            q2, _ = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/3"))
            self.assertEqual(q2["track"], "")

            # Researcher assigns q2 to T1 directly and Teacher/researcher updates bridge status
            verb, parsed = commands.parse(f"track assign {q2['id']} T1")
            assigned, again = asyncio.run(actions.execute(out, cfg, res_row, verb, parsed, "s/4"))
            self.assertFalse(again)
            self.assertEqual(assigned["track"], "T1")

            verb, parsed = commands.parse("track bridge T1 plausible L206\nMinimal counterexamples are cyclically 5-connected.")
            bridged, again = asyncio.run(actions.execute(out, cfg, teacher_row, verb, parsed, "s/5"))
            self.assertFalse(again)
            self.assertEqual(bridged["bridge_status"], "plausible")

            # STATE.md, Research Map topology, and Methodologist telemetry all reflect T1 & T2
            question_queue.write_state(out, "Core brief text.")
            state_md = question_queue.read_state(out)
            self.assertIn("## Track Contracts", state_md)
            self.assertIn("T1 · Cyclic 5-conn", state_md)
            self.assertIn("Core brief text.", state_md)

            topo = research_map.topology(out)
            self.assertEqual(len(topo["tracks"]), 2)
            self.assertEqual(topo["tracks"][0]["id"], "T1")

            telem = question_queue.process_telemetry(out, cfg)
            self.assertEqual(len(telem["tracks"]), 2)
            self.assertEqual(telem["tracks"][0]["bridge_status"], "plausible")

            # Help lookup for track works
            help_text = commands.guide("track")
            self.assertIn("track verdict", help_text)


if __name__ == "__main__":
    unittest.main()
