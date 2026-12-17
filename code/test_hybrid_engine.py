import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch

import agent_runner
import board
import hybrid_commands as commands
import hybrid_dispatch as dispatch
import hybrid_engine as engine
import hybrid_store as db
import safe_stop


class Institution(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out=d.name
        self.cfg={"decomposition":{"research":{"chair_led":True},"parallel":{"max_concurrent_agents":1},
                 "strategist":{"enabled":True,"count":3}}}
        Path(d.name,"problem.tex").write_text("Is 2 prime?")
        self.runner=agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))
        self.enterContext(patch("safe_stop.crash_stop"))
        self.pipeline=AsyncMock(return_value="")

    async def drive(self):
        return await asyncio.wait_for(engine.run(self.out,self.cfg,None,str(Path(__file__).parents[1]/"prompts"),
                                        {},AsyncMock(),self.pipeline),40)

    async def test_upgrade_retires_an_unfinished_legacy_action(self):
        import subprojects as sp
        db.folder(self.out).mkdir(parents=True)
        sp.write(db.folder(self.out)/"1.json",dict(action="summon",to="key_prover",question="Old",number=1))
        self.runner.script={"hybrid_strategist_":"```qed\npause\nNothing left\n```"}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertTrue(sp.read_object(db.folder(self.out)/"1.json")["done"])
        self.assertNotIn("hybrid_key_prover_1",self.runner.names())

    async def test_upgrade_keeps_a_proof_accepted_before_it(self):
        import subprojects as sp
        Path(self.out,"proof.md").write_text("Tight proof")
        db.folder(self.out).mkdir(parents=True)
        sp.write(db.folder(self.out)/"1.json",dict(action="pipeline",done=True,verified="Tight proof"))
        self.assertEqual(await self.drive(),"Tight proof")
        self.assertFalse(self.runner.calls)

    async def test_one_shot_calls_share_the_engine_call(self):
        seen=[]
        def reply(call):
            seen.append(agent_runner.current_activity())
            return "report"
        self.runner.script={"hybrid_teacher_closeout":reply}
        self.assertEqual(await engine.ask(self.out,self.cfg,None,"teacher","hybrid_teacher_closeout",
                                          "Question","Closing"),"report")
        call,=self.runner.calls
        self.assertEqual((call["prompt"],call["working_dir"],call["instructions"]),("Question",self.out,None))
        self.assertEqual(seen,[dict(handle="teacher",mode="hybrid",task="Closing")])

    def test_delivery_receipt_states(self):
        ref=dispatch.receipt(7,"teacher")
        db.write(self.out,ref,dict(message=7,target="teacher",state="pending"))
        dispatch.advance(self.out,ref,"delivered")
        dispatch.advance(self.out,ref,"answered",reply=9)
        dispatch.advance(self.out,ref,"delivered")
        dispatch.advance(self.out,ref,"cancelled")
        self.assertEqual(db.read(self.out,ref),dict(message=7,target="teacher",state="answered",reply=9))
        dispatch.advance(self.out,dispatch.receipt(8,"teacher"),"answered")
        self.assertEqual(db.read(self.out,dispatch.receipt(8,"teacher")),{})

    async def test_one_slot_question(self):
        self.runner.script={"hybrid_strategist_":["```qed\nask @teacher --wait\nPrevious work?\n```",
                            "```qed\npause\nEvidence exhausted\n```"],"hybrid_teacher":"Parity"}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertEqual(len(self.runner.calls),3,self.runner.names())
        self.assertIn("Parity",self.runner.calls[-1]["prompt"])
        self.assertEqual(len([m for m in board.read_all(self.out) if m["reply_to"]]),1)

    async def test_close(self):
        self.runner.script={"hybrid_strategist_":"```qed\nsubmit\nproof: No intermediate divisor.\n```",
                            "easy_path_structural":"Overall Verdict: PASS","easy_path_verify":"Overall Verdict: PASS",
                            "hybrid_teacher":"Report"}
        self.assertEqual(await self.drive(),"No intermediate divisor.")
        self.assertEqual(await self.drive(),"No intermediate divisor.")
        self.assertEqual(len(self.runner.calls),4)

    def test_inbox(self):
        self.cfg["decomposition"]["hitl"]={"mode":"hitl"}
        a,b=[db.enqueue(self.out,s,"investigation","teacher",dict(question=s),gated=True) for s in "ab"]
        db.decisions(self.out,[dict(id=a["id"],action="edit",text="new",revision=1)])
        with self.assertRaises(ValueError):
            db.decisions(self.out,[dict(id=a["id"],action="approve",revision=1)])
        db.decisions(self.out,[dict(id=b["id"],action="reject",revision=1)])
        self.cfg["decomposition"]["hitl"]["mode"]="auto"
        db.reconcile_gates(self.out,self.cfg)
        self.assertEqual(db.job(self.out,b["id"])["state"],"rejected")
        self.assertEqual(db.job(self.out,a["id"])["state"],"ready")

    def test_parser(self):
        verb,data=commands.parse("verify --depends L3,L4\nstatement: test\nproof:\n1: first\n2: then\nresume: private")
        self.assertEqual(data["proof"],"1: first\n2: then")
        self.assertEqual(data["resume"],"private")
        self.assertEqual(commands.parse("thread close #T12")[1]["args"][-1],"#T12")
        with self.assertRaises(ValueError):
            commands.parse("submit --verified true")

    def test_retry(self):
        for _ in range(2):
            dispatch.initialize(self.out,self.cfg)
            db.enqueue(self.out,"same","turn","strategist",{},target="teacher")
        self.assertEqual(len(board.read_all(self.out)),1)
        self.assertEqual(len(db.rows(self.out)),1)

    def test_family_slot_order(self):
        from family_capacity import ticket_order
        a=dict(id="a",rank=3,line="a",created=12)
        b=dict(id="b",rank=3,line="b",created=13)
        key=lambda r:ticket_order(r,{"a":14},25)
        self.assertLess(key(b),key(a))
        self.assertLess(key(dict(a,rank=1)),key(b))
        self.assertLess(key(a),key(dict(b,rank=4)))

    async def test_single_capacity(self):
        import family_capacity
        folder=Path(self.out,"tickets")
        first=await family_capacity.acquire(folder,1,self.out)
        try:
            second=asyncio.create_task(family_capacity.acquire(folder,1,self.out))
            await asyncio.sleep(.25)
            self.assertFalse(second.done())
        finally:
            first.close()
        (await asyncio.wait_for(second,3)).close()
        self.assertFalse(list(folder.glob("*.ticket")))

    def test_migration_does_not_resend_or_repeat(self):
        import migrate_hybrid
        board.post(self.out,"human","Earlier directive",to=["teacher"],type="question")
        migrate_hybrid.migrate(self.out)
        self.assertFalse(db.read(self.out,"migration"))
        for _ in range(2):
            migrate_hybrid.migrate(self.out,apply=True,retrospective=True)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        dispatch.initialize(self.out,self.cfg)
        dispatch.route(self.out,self.cfg)
        self.assertFalse(db.rows(self.out))

    async def test_handoff(self):
        import subprojects as sp
        dispatch.initialize(self.out,self.cfg)
        row=db.enqueue(self.out,"create","project","teacher",
                  dict(question="Is 3 prime?",mode="loose",success="Proof",context="Odd cases"))
        row=db.claim(self.out,row["id"],self.cfg)
        row.update(number=1)
        for _ in range(2):
            row.update(child=engine.launch_child(self.out,self.cfg,row),state="child")
            db.save(self.out,row)
        child,=sp.requests(self.out)
        sp.validate_launch(self.out,child)
        self.assertEqual(child["mode"],"loose")
        child["state"]="stopped"
        sp.save(self.out,child)
        dispatch.resume(self.out,self.cfg,[row],[])
        self.assertTrue(db.read(self.out,"1")["done"])
        with self.assertRaises(ValueError):
            sp.validate_launch(self.out,child)

    async def test_mailbox(self):
        import hybrid_tool
        import json
        import re
        dispatch.initialize(self.out,self.cfg)
        row=db.enqueue(self.out,"test","turn","strategist",dict(question="Example"),target="teacher")
        row.update(number=1)
        dispatch.seat(self.out,row)
        async def runner(**params):
            directory=Path(self.out,re.search("qed-turn-[a-z0-9_]+",params["prompt"])[0])
            file=directory/("a"*32+".request")
            file.write_text("ask @key_prover\nWhat survives?")
            while not file.with_suffix(".result").exists():
                await asyncio.sleep(.1)
            return json.loads(file.with_suffix(".result").read_text())["result"]
        reply=await asyncio.wait_for(hybrid_tool.call(self.out,self.cfg,row,dict(prompt=""),runner),5)
        self.assertIn("M2",reply)
        self.assertEqual(board.read_all(self.out)[-1]["from"],"teacher")

    async def test_volunteer(self):
        import hybrid_actions
        dispatch.initialize(self.out,self.cfg)
        msg=board.post(self.out,"teacher","Parity is established")
        row=db.enqueue(self.out,"interest","turn","teacher",{},target="key_prover")
        row.update(number=1,state="done")
        dispatch.seat(self.out,row)
        db.save(self.out,row)
        verb,d=commands.parse(f"volunteer --thread M{msg['id']}\nquestion: Can we extend?\nwhy: Parity")
        result,_=await hybrid_actions.execute(self.out,self.cfg,row,verb,d,"lead")
        self.assertEqual(db.job(self.out,result["id"])["rank"],4)
        self.assertEqual(next(dispatch.ready(self.out,self.cfg,[],{}))["target"],"strategist")

    async def test_missing_evidence_cannot_close(self):
        with self.assertRaises(ValueError):
            await engine.close(self.out,self.cfg,None,dict(kind="submit",number=12,verified="Incorrect"))
        self.assertFalse(Path(self.out,"proof.md").exists())

    async def test_progress_is_not_an_answer(self):
        self.runner.script={"hybrid_strategist_":["```qed\nask @teacher --wait\nAny examples?\n```",
                            "```qed\npause\nNo more evidence\n```"],
                            "hybrid_teacher":["```qed\nreply M2 --progress\nSearching\n```",
                                              "```qed\nreply M2\nExample found\n```"]}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertEqual(len(self.runner.calls),4)
        self.assertIn("Example found",self.runner.calls[-1]["prompt"])

    async def test_who_and_private_verification(self):
        import hybrid_evidence
        dispatch.initialize(self.out,self.cfg)
        self.assertIn("teacher",commands.lookup(self.out,self.cfg,"teacher#1","who",[])["roles"])
        self.runner.script={"private_lemma":'{"verdict":"VERIFIED","reason":"No possible divisor."}'}
        response=await hybrid_evidence.verify(self.out,self.cfg,None,dict(statement="2 is prime",
                                       proof="No integer between 1 and 2",resume="unrelated confidential note"))
        self.assertEqual(response["status"],"verified")
        self.assertNotIn("confidential",self.runner.calls[-1]["prompt"])
        self.assertEqual(len(db.rows(self.out,"verdicts")),1)

    async def test_cancel_before_route(self):
        import hybrid_actions
        dispatch.initialize(self.out,self.cfg)
        row=dict(target="teacher",role="teacher",id="turn",line="A")
        msg=board.post(self.out,"teacher","An obsolete question",to=["connector"],type="question")
        verb,d=commands.parse("cancel M"+str(msg["id"]))
        await hybrid_actions.execute(self.out,self.cfg,row,verb,d,"withdraw")
        dispatch.route(self.out,self.cfg)
        self.assertFalse(db.rows(self.out))

    def test_extractor_merges_provenance_without_promoting(self):
        import hybrid_evidence
        import json
        import knowledge
        for i in (1,2):
            ref="project/M"+str(i)
            row=dict(watch="extractor",target="extractor",id=str(i),data=dict(sources=[ref]))
            hybrid_evidence.publish(self.out,row,json.dumps([dict(source=ref,conditions="n even",
                   evidence="n=2k",claim="n squared is even",status="verified")]))
        item,=[r for r in knowledge.records(self.out) if "note-extracted" in r["id"]]
        self.assertEqual(item["statement"]["sources"],["project/M1","project/M2"])
        self.assertEqual(item["status"],"provisional")
