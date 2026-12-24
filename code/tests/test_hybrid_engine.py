import json
import os
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch

from shared import agent_runner
from shared import board
from hybrid import commands
from hybrid import wakes as dispatch
from hybrid import loop as engine
from store import jobs as db
from shared import safe_stop



def folder(prompt):
    import re
    return Path(re.search(r"`([^`]*qed-turn-[^`/]+)/inbox\.json`",prompt)[1])


async def requested(prompt,name,text):
    """Write a request into the turn folder, as an agent with a Write tool does, and await its answer."""
    path=folder(prompt)
    (path/"requests"/(name+".qed")).write_text(text,"utf8")
    for _ in range(80):
        if (path/"inbox.json").exists():
            answer=json.loads((path/"inbox.json").read_text("utf8"))["answers"].get(name)
            if answer:
                return answer
        await asyncio.sleep(.1)
    raise AssertionError("No answer to "+name)

class Institution(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out=d.name
        self.cfg={"network":{"opening":0},"decomposition":{"research":{"chair_led":True},"parallel":{"max_concurrent_agents":1},
                 "strategist":{"enabled":True,"count":3}}}
        Path(d.name,"problem.tex").write_text("Is 2 prime?")
        self.runner=agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))
        self.enterContext(patch("shared.safe_stop.crash_stop"))
        self.pipeline=AsyncMock(return_value="")

    async def drive(self):
        return await asyncio.wait_for(engine.run(self.out,self.cfg,None,str(Path(__file__).parents[2]/"prompts"),
                                        {},AsyncMock(),self.pipeline),40)

    async def test_upgrade_retires_an_unfinished_legacy_action(self):
        from shared import subprojects as sp
        db.folder(self.out).mkdir(parents=True)
        sp.write(db.folder(self.out)/"1.json",dict(action="summon",to="key_prover",question="Old",number=1))
        self.runner.script={"turn_strategist_":"```qed\npause\nNothing left\n```"}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertTrue(sp.read_object(db.folder(self.out)/"1.json")["done"])
        self.assertNotIn("turn_key_prover_1",self.runner.names())

    async def test_upgrade_keeps_a_proof_accepted_before_it(self):
        from shared import subprojects as sp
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
        self.runner.script={"turn_teacher_closeout":reply}
        self.assertEqual(await engine.ask(self.out,self.cfg,None,"teacher","turn_teacher_closeout",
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
        self.runner.script={"turn_strategist_":["```qed\nask @teacher --wait\nPrevious work?\n```",
                            "```qed\npause\nEvidence exhausted\n```"],"turn_synthesizer":"Parity"}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertEqual(len(self.runner.calls),3,self.runner.names())
        self.assertIn("Parity",self.runner.calls[-1]["prompt"])
        self.assertEqual(len([m for m in board.read_all(self.out) if m["reply_to"]]),1)

    async def test_close(self):
        self.runner.script={"turn_strategist_":"```qed\nsubmit\nproof: No intermediate divisor.\n```",
                            "easy_path_structural":"Overall Verdict: PASS","easy_path_verify":"Overall Verdict: PASS",
                            "turn_synthesizer_closeout":"Report"}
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
        from shared.family_capacity import ticket_order
        a=dict(id="a",rank=3,line="a",created=12)
        b=dict(id="b",rank=3,line="b",created=13)
        key=lambda r:ticket_order(r,{"a":14},25)
        self.assertLess(key(b),key(a))
        self.assertLess(key(dict(a,rank=1)),key(b))
        self.assertLess(key(a),key(dict(b,rank=4)))

    async def test_single_capacity(self):
        from shared import family_capacity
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
        from hybrid import migrate as migrate_hybrid
        board.post(self.out,"human","Earlier directive",to=["teacher"],type="question")
        board.post(self.out,"researcher","Public finding", context={"research":True})
        migrate_hybrid.migrate(self.out)
        self.assertFalse(db.read(self.out,"migration"))
        for _ in range(2):
            migrate_hybrid.migrate(self.out,apply=True,retrospective=True)
        self.assertEqual(len(db.rows(self.out,"signals")),1)
        self.assertEqual(db.rows(self.out,"signals")[0]["material"]["text"],"Public finding")
        dispatch.initialize(self.out,self.cfg)
        dispatch.route(self.out,self.cfg)
        self.assertFalse(db.rows(self.out))

    async def test_handoff(self):
        from shared import subprojects as sp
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

    async def test_opening_preserves_question_and_retrieves_older_mail(self):
        from hybrid import actions as hybrid_actions
        dispatch.initialize(self.out,self.cfg)
        first=board.post(self.out,"human","Which parity cases remain?",to=["teacher"],type="question",
                         context=dict(director=True))
        for i in range(34):
            board.post(self.out,"connector",f"Observation {i}",to=["teacher"])
        dispatch.route(self.out,self.cfg)
        row=next(r for r in db.rows(self.out) if r["data"].get("message")==first["id"])
        row.update(number=1)
        dispatch.seat(self.out,row)
        prompt=commands.prompt(self.out,self.cfg,row)
        self.assertEqual(prompt.count(first["text"]),1)
        self.assertNotIn("Observation 30",prompt)
        page=commands.mailbox(self.out,row)
        self.assertEqual((len(page["mail"]),page["earlier"]),(30,5))
        board.post(self.out,"connector","New arrival",to=["teacher"])
        board.post(self.out,"connector","Unrelated",to=["key_prover"])
        verb,parsed=commands.parse(page["older"])
        older,again=await hybrid_actions.execute(self.out,self.cfg,row,verb,parsed,"read")
        self.assertTrue(again)
        self.assertEqual(len(older["mail"]),5)
        self.assertEqual(older["mail"][0]["id"],first["id"])
        self.assertIsNone(older["older"])
        self.assertEqual(len({p["id"] for p in older["mail"]+page["mail"]}),35)
        with self.assertRaises(ValueError):
            commands.context(self.out,self.cfg,row,["directed"])

    def test_orchestrator_opens_records_on_request(self):
        dispatch.initialize(self.out,self.cfg)
        row=dict(role="strategist",target="strategist",seat="strategist#1",data=dict(question="Opening sitting"),number=1)
        with patch.object(commands,"_hybrid_programme_snapshot",return_value=dict(resources="hidden",last_result="long record",teacher=["brief"])) as snapshot:
            prompt=commands.prompt(self.out,self.cfg,row)
            snapshot.assert_not_called()
            self.assertNotIn("long record",prompt)
            self.assertIn("context last_result",prompt)
            self.assertEqual(commands.context(self.out,self.cfg,row,["last_result"]),"long record")
            self.assertEqual(commands.context(self.out,self.cfg,row,["child_briefs"]),["brief"])
            self.assertNotIn("resources",commands.context(self.out,self.cfg,row,[]))

    async def test_a_refused_file_does_not_hold_new_work_for_running_agents(self):
        self.cfg["decomposition"]["parallel"]["max_concurrent_agents"]=2
        dispatch.initialize(self.out,self.cfg)
        db.write(self.out,"sitting",dict(db.read(self.out,"sitting"),serial=1))
        start=lambda n: db.enqueue(self.out,"job/"+n,"investigation","strategist",dict(question=n),target="researcher_"+n)
        first,second,route=start("one"),asyncio.Event(),dispatch.route
        async def run_one(out,cfg,tracker,prompts,opts,pipeline,row):
            if row["id"]==first["id"]:
                await second.wait()
                return dict(row,state="done")
            second.set()
            return dict(row,state="done",verified="proof")
        calls=[]
        def refused(*args):
            calls.append(1)
            if len(calls)==2:
                start("two")
                raise PermissionError(13,"Permission denied")
            return route(*args)
        with patch.object(engine,"prepare_opening",AsyncMock()),patch.object(engine,"run_one",run_one), \
             patch.object(engine,"close",AsyncMock(return_value="proof")),patch.object(dispatch,"route",refused), \
             patch.object(engine.initiative,"schedule"):
            self.assertEqual(await asyncio.wait_for(engine.supervise(self.out,self.cfg,None,None,None,None),20),"proof")

    @unittest.skipUnless(os.name=="nt","PowerShell")
    async def test_a_codex_agent_can_ask_from_powershell_without_python(self):
        """Codex's sandbox account often cannot run the project's Python."""
        import subprocess
        from hybrid import mailbox as qed_mailbox
        async def runner(**params):
            self.assertNotIn("qed_mailbox",params["prompt"])
            script=next(Path(self.out).resolve().glob("qed-turn-*/qed.ps1")).as_posix()
            self.assertIn(script,params["prompt"])
            command=f'. ([scriptblock]::Create((Get-Content -Raw "{script}")))\nqed help planning'
            done=await asyncio.to_thread(subprocess.run,["powershell","-NoProfile","-Command",command],capture_output=True,text=True)
            return done.stdout+done.stderr
        row=dict(id="turn",target="researcher_1",role="researcher",seat="researcher#1",number=1,line="work")
        params=dict(prompt="",working_dir=self.out,agent_role_cfg=dict(provider="codex"))
        reply=await asyncio.wait_for(qed_mailbox.call(self.out,self.cfg,row,params,runner),60)
        self.assertIn("result",json.loads(reply))

    async def test_mailbox(self):
        from hybrid import mailbox as qed_mailbox
        dispatch.initialize(self.out,self.cfg)
        row=db.enqueue(self.out,"test","turn","strategist",dict(question="Example"),target="teacher")
        row.update(number=1)
        dispatch.seat(self.out,row)
        async def runner(**params):
            return json.dumps(await requested(params["prompt"],"send","ask @key_prover\nWhat survives?"))
        reply=await asyncio.wait_for(qed_mailbox.call(self.out,self.cfg,row,dict(prompt="",working_dir=self.out),runner),5)
        self.assertIn("M2",reply)
        self.assertEqual(board.read_all(self.out)[-1]["from"],"teacher")

    async def test_live_inbox_lists_every_message_of_a_burst(self):
        from hybrid import mailbox as qed_mailbox
        dispatch.initialize(self.out,self.cfg)
        board.post(self.out,"connector","Before the turn",to=["teacher"])
        row=db.enqueue(self.out,"test","turn","teacher",dict(question="Example"),target="teacher")
        row.update(number=1)
        dispatch.seat(self.out,row)
        async def runner(**params):
            self.assertIn(qed_mailbox.INBOX,params["prompt"])
            self.assertIn("The inbox is worth reading at the start of this turn",params["prompt"])
            board.post(self.out,"human","Correction: n is odd",to=["teacher"])
            for i in range(34):
                board.post(self.out,"connector",f"Observation {i}",to=["teacher"])
            inbox=folder(params["prompt"])/"inbox.json"
            for _ in range(50):
                await asyncio.sleep(.1)
                data=json.loads(inbox.read_text()) if inbox.exists() else {}
                if len(data.get("new",[]))==35:
                    return json.dumps(data)
            return "{}"
        data=json.loads(await asyncio.wait_for(qed_mailbox.call(self.out,self.cfg,row,dict(prompt="",working_dir=self.out),runner),10))
        self.assertEqual(data["new"][0]["text"],"Correction: n is odd")
        self.assertEqual([m["text"] for m in data["mail"]],["Before the turn"])

    def test_turn_names_the_asker_and_hides_delivery_records(self):
        dispatch.initialize(self.out,self.cfg)
        row=dict(id="I"+"a"*24,role="teacher",target="teacher",seat="teacher#1",number=3,
                 data=dict(question="Any examples?",message=2,message_from="strategist",
                           delivery=["receipt/x"],context=dict(chair_dispatch="d/1",claim="n odd")))
        text=commands.prompt(self.out,self.cfg,row)
        body=text.split("# The question\n",1)[1]
        self.assertTrue(body.startswith("From @orchestrator, a fellow agent and not the human director (M2): Any examples?"))
        self.assertIn("Your standing question:",body)
        self.assertNotIn("chair_dispatch",text)
        self.assertNotIn("receipt/x",text)
        self.assertIn("## Inputs",text)
        self.assertNotIn("action fences",text)

    def test_orchestrator_opens_with_what_changed(self):
        dispatch.initialize(self.out,self.cfg)
        row=dict(id="now",role="strategist",target="strategist",seat="strategist#1",data=dict(question="Sitting"),number=2)
        board.post(self.out,"human","Try parity first",to=["strategist"])
        board.post(self.out,"teacher","Can I drop planarity?",to=["strategist"],type="question")
        board.post(self.out,"key_prover","Every cut is even.",to=["human"],type="answer")
        text=commands.prompt(self.out,self.cfg,row)
        self.assertIn("\nM2 @human: Try parity first\n",text)
        self.assertIn("M3 @teacher waits on you: Can I drop planarity?",text)
        self.assertIn("M4 @key_prover reported: Every cut is even.",text)
        self.assertNotIn("## Work",text)

    def test_orchestrator_sees_teacher_changes_not_tight_state(self):
        import time
        dispatch.initialize(self.out,self.cfg)
        row=dict(id="now",role="strategist",target="strategist",seat="strategist#1",data=dict(question="Sitting"),number=2)
        earlier=db.enqueue(self.out,"test","turn","strategist",dict(question="Earlier"),target="strategist")
        db.save(self.out,dict(earlier,started=time.time()))
        def material():
            return commands.prompt(self.out,self.cfg,row)
        self.assertNotIn('"tight"',material())
        self.assertNotIn("teacher_account",material())
        db.write(db.root(self.out),"account",dict(created=time.time()-3600,statement="Old account",sources=[]))
        self.assertNotIn("teacher_account",material())
        db.write(db.root(self.out),"account",dict(created=time.time()+1,statement="Parity settled",sources=["L1"]))
        self.assertIn("Parity settled",material())
        db.write(db.root(self.out),"account",dict(created=time.time()-3600,statement="Old account",sources=[],stale=True))
        self.assertIn("refuted or changed",material())

    async def test_working_calls_have_one_inbox(self):
        from hybrid import mailbox as qed_mailbox
        from shared import live_mail
        seen=[]
        async def runner(**params):
            seen.append(params["prompt"])
            return "Done"
        with patch("shared.model_runner.run_dir",return_value=self.out),patch("shared.model_runner.run_id",return_value="r"):
            call=dict(call_name="key_prover_a1_s1",working_dir=self.out,prompt="Prove it.",config=self.cfg)
            with live_mail.listen(call,{}) as file:
                self.assertIsNotNone(file)  # delivery is still recorded for the human's sender
                await live_mail.run_turn(qed_mailbox.equip(runner),call,file,None)
        self.assertIn("inbox.json",seen[0])
        self.assertNotIn("board/live",seen[0])
        self.assertTrue(qed_mailbox.covers("key_prover_a1_s1"))
        self.assertFalse(qed_mailbox.covers("detailed_verifier_a1_s1"))
        token=qed_mailbox.ACTIVE.set(True)
        try:
            self.assertFalse(qed_mailbox.covers("key_prover_a1_s1"))
        finally:
            qed_mailbox.ACTIVE.reset(token)

    async def test_pipeline_stage_requests_are_answered_during_the_turn(self):
        from shared import agent_runner
        from hybrid import mailbox as qed_mailbox
        work=Path(self.out,"attempt_1")
        work.mkdir()
        released=asyncio.Event()
        async def consult(named,data):
            await released.wait()
            return dict(verdict="VERIFIED",statement=data["statement"])
        async def runner(**params):
            computed=await requested(params["prompt"],"calc","python\nprint(2+3)")
            help=await requested(params["prompt"],"rules","\ufeffhelp planning")  # as PowerShell writes UTF-8
            pending=await requested(params["prompt"],"check","verify\nstatement: n odd\nproof: given")
            final=await requested(params["prompt"],"pause","pause\nNothing left.")
            proposal=await requested(params["prompt"],"start","start investigation\nquestion: Why?")
            lemma=await requested(params["prompt"],"lemma","finding --kind lemma\nclaim: Every cut is even.\n"
                                  "conditions: planar\nevidence: parity\nnext: use it\nproof: Count edges.")
            released.set()
            for _ in range(50):
                answers=json.loads((folder(params["prompt"])/"inbox.json").read_text())["answers"]
                if "result" in answers["check"]:
                    return json.dumps(dict(computed=computed,help=help,pending=pending,final=final,check=answers["check"],
                                           proposal=proposal,lemma=lemma))
                await asyncio.sleep(.1)
            return "{}"
        with patch("shared.model_runner.run_dir",return_value=self.out),patch("shared.private_review.consult",consult):
            with agent_runner.activity(address="key_prover_a1_s1"):
                data=json.loads(await asyncio.wait_for(qed_mailbox.equip(runner)(
                    call_name="key_prover_a1_s1",working_dir=str(work),config=self.cfg,prompt="Prove it."),10))
        self.assertEqual(data["computed"]["result"].strip(),"5")
        self.assertIn("planning",data["help"]["result"].lower())
        self.assertEqual(data["pending"],dict(state="running"))
        self.assertIn("end of this turn",data["final"]["error"])
        self.assertIn("test:",data["proposal"]["error"])
        self.assertEqual(data["lemma"]["result"]["status"],"proposed")
        from shared import lemma_bank
        self.assertEqual(lemma_bank.get(str(work),data["lemma"]["result"]["bank"])["statement"],"Every cut is even.")
        self.assertEqual(data["check"]["result"]["verdict"],"VERIFIED")
        self.assertFalse(list(work.glob("qed-turn-*")))

    async def test_a_check_that_outlives_the_turn_reaches_the_requester(self):
        from hybrid import mailbox as qed_mailbox
        dispatch.initialize(self.out,self.cfg)
        row=db.enqueue(self.out,"test","turn","teacher",dict(question="Example"),target="teacher")
        row.update(number=1)
        dispatch.seat(self.out,row)
        async def private(*args):
            await asyncio.sleep(.3)
            return dict(verdict="VERIFIED")
        async def runner(**params):
            return json.dumps(await requested(params["prompt"],"late","verify\nstatement: s\nproof: p"))
        with patch("hybrid.loop.private",private):
            reply=await asyncio.wait_for(qed_mailbox.call(self.out,self.cfg,row,dict(prompt="",working_dir=self.out),runner),5)
        self.assertEqual(json.loads(reply),dict(state="running"))
        late=board.read_all(self.out)[-1]
        self.assertEqual(late["to"],["teacher"])
        self.assertIn("VERIFIED",late["text"])

    async def test_checkpointed_mailbox_verifications_replay_and_deliver_once(self):
        from hybrid import mailbox as qed_mailbox
        dispatch.initialize(self.out,self.cfg)
        owner=db.enqueue(self.out,"caller","investigation","human",{},target="researcher_j1")
        owner.update(number=1,state="done",role="researcher")
        db.save(self.out,owner)
        params=dict(call_name="turn_researcher_j1_1")
        with patch("hybrid.loop.private",side_effect=safe_stop.SafeStop()):
            for name in ("first","second","first"):
                slow={}
                await qed_mailbox.answer(self.out,self.cfg,owner,params,
                    f"verify --depends L1\nstatement: {name}\nproof: saved proof",name,slow)
                self.assertEqual((await slow[name])["state"],"ready")
        reviews=[j for j in db.rows(self.out) if j["kind"]=="verify"]
        self.assertEqual(len(reviews),2)
        # A second stop during the retry must leave the same job recoverable.
        db.claim(self.out,reviews[0]["id"],self.cfg)
        dispatch.initialize(self.out,self.cfg)
        with patch("hybrid.loop.private",return_value=dict(verdict="VERIFIED")) as check:
            for n,job in enumerate(reviews,2):
                retry=db.claim(self.out,job["id"],self.cfg)
                retry.update(number=n,sitting=1)
                self.assertEqual(retry["data"]["depends"],"L1")
                self.assertEqual(retry["data"]["proof"],"saved proof")
                await engine.run_one(self.out,self.cfg,None,None,{},self.pipeline,retry)
                engine.deliver_saved_review(self.out,retry)  # replay between Board post and receipt
            self.assertEqual(check.await_count,2)
        answers=[m for m in board.read_all(self.out) if m["context"].get("mailbox")]
        self.assertEqual(len(answers),2)
        self.assertTrue(all(m["to"]==["researcher_j1"] and "VERIFIED" in m["text"] for m in answers))
        self.assertEqual(db.job(self.out,owner["id"])["state"],"done")

    async def test_volunteer(self):
        from hybrid import actions as hybrid_actions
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
        self.runner.script={"turn_strategist_":["```qed\nask @teacher --wait\nAny examples?\n```",
                            "```qed\npause\nNo more evidence\n```"],
                            "turn_synthesizer":["```qed\nreply M2 --progress\nSearching\n```",
                                              "```qed\nreply M2\nExample found\n```"]}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertEqual(len(self.runner.calls),4)
        self.assertIn("Example found",self.runner.calls[-1]["prompt"])

    async def test_plain_answer_after_progress_reaches_asker_once(self):
        execute = engine.actions.execute
        states = []
        async def observe(out, cfg, row, verb, data, source):
            result = await execute(out, cfg, row, verb, data, source)
            if verb == "reply" and data.get("progress"):
                states.append(db.read(out,dispatch.receipt(2,row["target"]))["state"])
            return result
        self.enterContext(patch.object(engine.actions,"execute",observe))
        self.runner.script={"turn_strategist_":["```qed\nask @teacher --wait\nAny examples?\n```",
                                                "```qed\npause\nNo more evidence\n```"],
                            "turn_synthesizer":["```qed\nreply M2 --progress\nSearching\n```",
                                            "The witness extends with y=1."]}
        with self.assertRaises(safe_stop.SafeStop):
            await self.drive()
        self.assertEqual(len(self.runner.calls), 4)
        self.assertIn("extends with y=1", self.runner.calls[-1]["prompt"])
        self.assertEqual(states, ["acknowledged"])
        self.assertEqual(db.read(self.out,dispatch.receipt(2,"synthesizer"))["state"], "answered")
        answers = [m for m in board.read_all(self.out) if m.get("reply_to")==2]
        self.assertEqual([bool(m["context"].get("progress")) for m in answers], [True,False])

    async def test_who_and_private_verification(self):
        from hybrid import wakes as hybrid_evidence
        dispatch.initialize(self.out,self.cfg)
        directory = commands.lookup(self.out,self.cfg,"synthesizer#1","who",[])["roles"]
        self.assertIn("synthesizer",directory)
        self.assertNotIn("teacher",directory)
        self.runner.script={"private_lemma":'{"verdict":"VERIFIED","reason":"No possible divisor."}'}
        response=await hybrid_evidence.verify(self.out,self.cfg,None,dict(statement="2 is prime",
                                       proof="No integer between 1 and 2",resume="unrelated confidential note"))
        self.assertEqual(response["status"],"verified")
        self.assertNotIn("confidential",self.runner.calls[-1]["prompt"])
        self.assertEqual(len(db.rows(self.out,"verdicts")),1)

    async def test_cancel_before_route(self):
        from hybrid import actions as hybrid_actions
        dispatch.initialize(self.out,self.cfg)
        row=dict(target="teacher",role="teacher",id="turn",line="A")
        msg=board.post(self.out,"teacher","An obsolete question",to=["connector"],type="question")
        verb,d=commands.parse("cancel M"+str(msg["id"]))
        await hybrid_actions.execute(self.out,self.cfg,row,verb,d,"withdraw")
        dispatch.route(self.out,self.cfg)
        self.assertFalse(db.rows(self.out))

    def test_synthesis_preserves_provenance_without_promoting(self):
        from hybrid import wakes as hybrid_evidence
        from shared import lemma_bank
        sources=["project/M1","project/M2"]
        row=dict(watch="synthesizer",target="synthesizer",id="s1",data=dict(sources=sources))
        hybrid_evidence.publish(self.out,row,"M1 and M2 say that for even n, n squared is even.")
        item=db.read(self.out,"insights/s1")
        self.assertEqual(item["sources"],sources)
        self.assertEqual(item["status"],"advisory")
        self.assertFalse(lemma_bank.load(self.out))


class DraftReferee(unittest.IsolatedAsyncioTestCase):
    async def test_a_prover_gets_the_referee_verdict_on_its_draft(self):
        """The whole verify --draft path; only the verifier model's reply is scripted."""
        from shared import agent_runner
        from hybrid import mailbox as qed_mailbox
        with tempfile.TemporaryDirectory() as out:
            Path(out,"problem.tex").write_text("Is 2 prime?","utf8")
            work=Path(out,"loose","main")
            work.mkdir(parents=True)
            seen={}
            async def runner(**params):
                if params["call_name"].startswith("loose_self_verify_"):
                    seen["verifier"]=params["prompt"]
                    return "| Step | Verdict |\n| GOAL | PASS |\nOverall Verdict: PASS"
                (work/"draft.md").write_text("2 has no divisor strictly between 1 and 2.","utf8")
                await requested(params["prompt"],"ref","verify --draft draft.md")
                for _ in range(100):  # a check is slow: it is answered "running", then its result
                    answer=json.loads((folder(params["prompt"])/"inbox.json").read_text("utf8"))["answers"]["ref"]
                    if "result" in answer or "error" in answer:
                        return json.dumps(answer)
                    await asyncio.sleep(.1)
                return "{}"
            with patch("shared.model_runner.run_dir",return_value=out), agent_runner.use(runner):
                answer=json.loads(await asyncio.wait_for(qed_mailbox.equip(runner)(
                    call_name="loose_prover_main_r1",working_dir=str(work),config={},prompt="Prove it."),20))
        self.assertEqual(answer["result"]["verdict"],"PASS",answer)
        self.assertIn("draft.md",seen["verifier"])
