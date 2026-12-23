import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from shared import board
from hybrid import actions
from hybrid import commands
from hybrid import wakes as dispatch
from hybrid import loop as engine
from hybrid import wakes as evidence
from store import jobs as db
from hybrid import mailbox as qed_mailbox


class Watchers(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out=self.enterContext(tempfile.TemporaryDirectory())
        Path(self.out,"problem.tex").write_text("Example")
        self.cfg={"decomposition":{"research":{"chair_led":True}}}
        dispatch.initialize(self.out,self.cfg)
        db.write(self.out,"sitting",dict(db.read(self.out,"sitting"),serial=1))

    def enqueue(self,role,i):
        evidence.watch(self.out,self.cfg,"M"+str(i),dict(text=str(i)),[role])
        s=db.read(self.out,"signals/"+db.key(Path(self.out).name+"/M"+str(i),role))
        row=db.enqueue(self.out,"watch/"+str(i),"turn","orchestrator",
            dict(sources=[s["source"]],evidence=[s["material"]],watch=role),target=role)
        db.write(self.out,s["id"],dict(s,issued=row["id"]))
        return row

    async def test_bare_signoff_does_not_discard_text_or_grant_control(self):
        row=self.enqueue("teacher",1)
        row.update(number=1)
        answer="UPDATE new evidence\n```qed\nend-sitting\n```"
        with patch("hybrid.loop.ask",new=AsyncMock(return_value=answer)) as ask:
            await engine.turn(self.out,self.cfg,None,row)
            self.assertNotIn("end-sitting",ask.await_args.args[5])
        self.assertEqual(row["state"],"done")
        self.assertEqual(db.read(self.out,"account")["statement"],"UPDATE new evidence")
        self.assertNotIn("end",row)
        with self.assertRaises(ValueError):
            await actions.execute(self.out,self.cfg,row,*commands.parse("end-sitting --await human"),"x")

    async def test_pass_acknowledges_what_the_synthesizer_saw(self):
        from store import questions
        def bank(*items):
            folder=Path(self.out,"lemmas")
            folder.mkdir(exist_ok=True)
            (folder/"lemmas.json").write_text(json.dumps([dict(id=i,ts="",author="researcher",statement=i,status=s,
                scope="general",kind="lemma",depends=[],source=dict(attempt=0,strategy="s"),note="") for i,s in items]))
        def delta():
            return questions.curation_delta(self.out,self.cfg)
        def turns():
            evidence.scan(self.out,self.cfg)
            evidence.batch(self.out,flush=True)
            return [j for j in db.rows(self.out) if j["target"]=="synthesizer" and j["state"]=="ready"]
        questions.write_state(self.out,"Brief")
        bank(("L1","refuted"))
        row,=turns()
        self.assertTrue(delta()["urgent"])
        bank(("L1","refuted"),("L2","refuted"))     # arrives while the Synthesizer is reading
        with patch("hybrid.loop.ask",new=AsyncMock(return_value="PASS")):
            row.update(number=1,started=row["created"])
            await engine.turn(self.out,self.cfg,None,row)
        db.save(self.out,row)
        self.assertEqual(delta()["new_refuted"],["L2"])
        statement = db.read(self.out,"account")["statement"]
        self.assertEqual(questions._strip_tracks_block(statement),"Brief")
        self.assertIn("Refuted · L1",statement)
        row,=turns()
        evidence.publish(self.out,dict(row,watch="synthesizer",started=9e9),"PASS")
        db.save(self.out,dict(row,state="done"))
        self.assertFalse(delta()["urgent"])
        bank(("L1","refuted"),("L2","refuted"),("L3","verified"))
        self.assertEqual(turns(),[])

    def test_repair_is_idempotent_and_does_not_replay_old_actions(self):
        for i in range(1,6):
            row=self.enqueue("teacher",i)
            if i>2:
                continue
            text="UPDATE report\n```qed\n"+("pause" if i==2 else "end-sitting")+"\n```"
            row.update(number=i,watch="teacher",conversation=[dict(answer=text,effects=[
                dict(error="Only the Orchestrator can issue that decision.",follow=True)])])
            db.save(self.out,row)
        self.assertEqual(evidence.repair(self.out,self.cfg),dict(recovered=[1],consolidated=3))
        self.assertEqual(evidence.repair(self.out,self.cfg),dict(recovered=[],consolidated=0))
        self.assertEqual(db.job(self.out,"I"+db.key("watch/2"))["state"],"ready")
        evidence.scan(self.out,self.cfg)
        self.assertEqual(len(db.rows(self.out,"wake")),1)
        self.assertEqual(len(db.rows(self.out,"insights")),1)
        self.assertEqual(sum(not s.get("issued") for s in db.rows(self.out,"signals")),3)
        self.assertEqual(db.read(self.out,"account")["statement"],"UPDATE report")

    def test_one_batch_and_overflow_preserve_source_alignment(self):
        for i in range(44):
            evidence.watch(self.out,self.cfg,"M"+str(i),dict(i=i),["teacher"])
            if i in (0,25,43):
                evidence.batch(self.out,flush=True)
        first,=db.rows(self.out)
        self.assertEqual(len(first["data"]["sources"]),40)
        for ref,item in zip(first["data"]["sources"],first["data"]["evidence"]):
            self.assertTrue(ref.endswith("/M"+str(item["i"])))
        db.save(self.out,dict(first,state="running"))
        evidence.batch(self.out,flush=True)
        self.assertEqual(len(db.rows(self.out)),1)
        db.save(self.out,dict(first,state="done"))
        evidence.batch(self.out,flush=True)
        self.assertEqual(len(db.rows(self.out)[1]["data"]["sources"]),4)
        self.assertTrue(all(s.get("issued") for s in db.rows(self.out,"signals")))

    def test_foreground_first_and_no_summary_cascade(self):
        watcher=self.enqueue("teacher",1)
        foreground=db.enqueue(self.out,"new","investigation","strategist",{},target="key_prover")
        self.assertEqual(next(dispatch.ready(self.out,self.cfg,[],{}))["id"],foreground["id"])
        evidence.publish(self.out,dict(watcher,watch="teacher"),"UPDATE change")
        evidence.scan(self.out,self.cfg)
        evidence.scan(self.out,self.cfg)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        self.assertEqual(len(db.rows(self.out,"wake")),1)

    async def test_mailbox_filenames_are_local_to_a_turn(self):
        row=self.enqueue("connector",1)
        row.update(number=1)
        dispatch.seat(self.out,row)
        for text in ("first","second"):
            await qed_mailbox.answer(self.out,self.cfg,row,{},"post\n"+text,"send",{})
            row.setdefault("conversation",[]).append({})
        self.assertEqual([m["text"] for m in board.read_all(self.out)[-2:]],["first","second"])

    def test_graph_report_is_machine_readable(self):
        row=self.enqueue("synthesizer",1)
        edge=dict(relation="requires",confidence="high",why="A prerequisite",to="L1")
        edge["from"]="L2"
        evidence.publish(self.out,dict(row,watch="synthesizer"),json.dumps(dict(edges=[edge])))
        from hybrid import opening as research_network
        self.assertEqual(research_network.graph(self.out)["links"][0]["to"],"L1")

    async def test_last_file_before_return_is_processed(self):
        import re
        row=self.enqueue("connector",1)
        row.update(number=1)
        dispatch.seat(self.out,row)
        async def runner(**params):
            folder=Path(re.search(r"`([^`]*qed-turn-[^`/]+)/inbox\.json`",params["prompt"])[1])
            (folder/"requests"/"last.qed").write_text("post\nSaved at the boundary",encoding="utf8")
            return "Finished"
        await qed_mailbox.call(self.out,self.cfg,row,dict(prompt="",working_dir=self.out),runner)
        self.assertEqual(board.read_all(self.out)[-1]["text"],"Saved at the boundary")

    def test_inactive_mode_does_not_block_new_sitting(self):
        previous=db.enqueue(self.out,"old","turn","teacher",{},target="strategist")
        db.save(self.out,dict(previous,mode="loose"))
        self.assertTrue(dispatch.sitting(self.out,"New evidence"))

    async def test_waiting_for_own_execution_is_rejected(self):
        row=db.enqueue(self.out,"test","turn","orchestrator",{},target="strategist")
        row.update(role="strategist")
        with self.assertRaises(ValueError):
            await actions.execute(self.out,self.cfg,row,*commands.parse("end-sitting --await "+row["id"]),"test")
