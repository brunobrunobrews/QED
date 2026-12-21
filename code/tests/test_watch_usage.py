import json
import os
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from kernel import codex_usage
from shared import model_runner
import pipeline
from hybrid import wakes as watcher_effort


class WatchUsage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, CODEX_HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def test_levels(self):
        row = dict(watch="teacher", origin="watch/abc", data=dict(evidence=[dict(text="Urgent! Refuted!")]))
        self.assertEqual(watcher_effort.reading(row), "routine")
        for item in [dict(changed_prerequisite=True),dict(status="refuted"),dict(signal="New blocker"),dict(context=dict(urgent=True))]:
            row["data"]["evidence"] = [{},item]
            self.assertEqual(watcher_effort.reading(row), "deep")
        self.assertEqual(watcher_effort.reading(dict(row,origin="direct")), "")
        self.assertEqual(watcher_effort.choose({}, "teacher", "routine"), "medium")
        self.assertEqual(watcher_effort.choose({}, "teacher", "deep"), "high")
        cfg = dict(watcher_efforts=dict(teacher=dict(routine="low", deep="xhigh")))
        self.assertEqual(watcher_effort.choose(cfg, "teacher", "deep"), "xhigh")
        self.assertEqual(watcher_effort.choose(cfg, "teacher", "deep", ("low","medium")), "")
        cfg["watcher_efforts"]["teacher"]["dynamic"]=False
        self.assertFalse(watcher_effort.choose(cfg, "teacher", "routine"))

    def test_cli_counts_only_new_work_after_reload(self):
        from subprocess import CompletedProcess
        def add(thread, counts):
            tracker = pipeline.TokenTracker(str(self.root), "model")
            events = [dict(type="thread.started",thread_id=thread),
                      dict(type="item.completed",item=dict(type="agent_message", text="OK"))]
            events.extend(dict(type="turn.completed",usage=dict(zip(codex_usage.FIELDS,c))) for c in counts)
            result=CompletedProcess([],0,"\n".join(map(json.dumps, events)),"")
            model_runner.parse_codex_result(result,tracker,"turn_teacher_6","model")
            return tracker.snapshot()
        add("one", [(120,80,5),(200,125,10)])
        add("two", [(200,125,10)])
        result=add("one", [(320,210,22)])
        self.assertEqual(result["total_input_tokens"],185)
        self.assertEqual(result["total_cache_read_tokens"],335)
        self.assertEqual(result["total_output_tokens"],32)
        self.assertEqual(result["per_agent"]["teacher"]["calls"],3)
        self.assertEqual(result["calls"][-1]["input_tokens"],35)
        self.assertNotIn('"one"',json.dumps(result))

    def test_context_size_is_the_last_call_not_the_thread_total(self):
        from subprocess import CompletedProcess
        from unittest.mock import patch
        from shared import provider_sessions as sessions
        dest = self.root/"sessions"/"2026"/"12"/"20"
        dest.mkdir(parents=True)
        def receipt(last):
            info = dict(total_token_usage=dict(input_tokens=37_000_000,output_tokens=9),
                        last_token_usage=dict(input_tokens=last,output_tokens=500))
            return json.dumps(dict(type="event_msg",payload=dict(type="token_count",info=info)))
        log = dest/"rollout-2026-12-20T05-55-18-abc-1.jsonl"
        log.write_text("\n".join([receipt(9_000),receipt(60_000),'{"type":"other"}']))
        def finish(thread, total):
            events = [dict(type="thread.started",thread_id=thread),
                      dict(type="item.completed",item=dict(type="agent_message",text="OK")),
                      dict(type="turn.completed",usage=dict(input_tokens=total,cached_input_tokens=0,output_tokens=0))]
            turn = sessions.Turn(self.root/"s.json",{},"f")
            token = sessions.CURRENT.set(turn)
            try:
                for _ in range(2):
                    model_runner.parse_codex_result(CompletedProcess([],0,"\n".join(map(json.dumps,events)),""),None,"turn","m")
            finally:
                sessions.CURRENT.reset(token)
            return turn
        with patch.dict("os.environ",{"CODEX_HOME":str(self.root)}):
            turn = finish("abc-1",37_000_000)
            self.assertEqual((turn.context_tokens,turn.cumulative_tokens),(60_500,37_000_000))
            self.assertEqual(finish("missing",37_000_000).context_tokens,0)
            self.assertEqual(codex_usage.occupancy("../*"),0)

    def test_reconcile_only_exact_history_in_this_project(self):
        dest = self.root/"sessions"/"2026"/"12"/"20"
        dest.mkdir(parents=True)
        now = datetime.now().isoformat()
        def log(name, cwd):
            with (dest/(name+".jsonl")).open("w") as file:
                print(json.dumps(dict(payload=dict(id=name,cwd=str(cwd)))),file=file)
                for v in [(500,400,10),(850,670,40)]:
                    event=dict(type="token_count",info=dict(total_token_usage=dict(zip(codex_usage.FIELDS,v))))
                    print(json.dumps(dict(type="event_msg",payload=event,timestamp=now)),file=file)
        rows = [dict(timestamp=now,provider="codex",input_tokens=i,output_tokens=o) for i,o in [(500,10),(850,40),(900,60)]]
        log("other",self.root/"other")
        self.assertEqual(codex_usage.restore(self.root,rows),rows)
        log("current",self.root)
        fixed=codex_usage.restore(self.root,rows)
        self.assertEqual(fixed[0]["input_tokens"],100)
        self.assertEqual(fixed[1]["input_tokens"],80)
        self.assertEqual(fixed[1]["output_tokens"],30)
        self.assertEqual(fixed[2],rows[2])
        self.assertEqual(fixed,codex_usage.restore(self.root,fixed))
        log("ambiguous",self.root)
        self.assertEqual(codex_usage.restore(self.root,rows),rows)
