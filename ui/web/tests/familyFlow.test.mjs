import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

// Load the vendored bridge with the same extensionless TypeScript imports as Vite.
const require = createRequire(import.meta.url);
const previous = require.extensions['.ts'];
require.extensions['.ts'] = (mod, file) => mod._compile(ts.transpileModule(readFileSync(file, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
}).outputText, file);
const { MAIN, lanesOf, QedEventStream } = require('../src/vendor/agent-flow/qed-bridge.ts');
const {recordings, totals} = require('../src/vendor/agent-flow/qed-recording.ts');
const {createEmptyState} = require('../src/vendor/agent-flow/hooks/simulation/types.ts');
const {snapVisualState}=require('../src/vendor/agent-flow/hooks/simulation/snap-visual-state.ts');
const {processEvent, processEventsBatch} = require('../src/vendor/agent-flow/hooks/simulation/process-event.ts');
if (previous) require.extensions['.ts'] = previous;
else delete require.extensions['.ts'];

test('watcher identity survives new turns and late actions while usage stays incremental',()=>{
  const events=[1,2].map(n=>({agent:'turn_teacher_'+n+'||',role:'teacher',handle:'teacher',call:'turn_teacher_'+n,
    start:10*n,end:10*n+3,activity:{watch_level:n===1?'deep':'routine'}}));
  const snapshot={swimlane:{events},flowUsage:events.map((c,i)=>({call:c.call,id:String(i),at:c.end,
    input:20,cacheRead:500,output:30,model:'Astra'}))};
  const stream=new QedEventStream();
  const log=stream.update(snapshot,false);
  const stats=totals(log);
  assert.equal(stats.tokens,100);
  assert.equal(stats.cached,1000);
  assert.equal(stats.rows.length,1);
  assert.equal(stats.activities.length,2);
  assert.equal(stats.rows[0].calls,2);
  const late=stream.update({...snapshot,flowActions:[{id:'r',actor:'teacher',tool:'QED',at:24,label:'status',phase:'processed'}]},true);
  assert.equal(late.at(-1).type,'agent_complete');
  assert.equal(late.at(-1).payload.name,stats.rows[0].agent);
});

test('public actions appear once across polls and match the correct family project', () => {
  const action = {at:10, id:'a', actor:'strategist', tool:'QED', label:'context routes', phase:'processed'};
  const stream = new QedEventStream();
  const snapshot = {flowActions:[action], familyFlow:{projects:[{id:'child', label:'Test', actions:[action]}]}};
  const events = stream.update(snapshot,false).filter(e=>e.type==='tool_call_start');
  assert.equal(events.length,2);
  assert.notEqual(events[0].payload.agent,events[1].payload.agent);
  assert.deepEqual(stream.update(snapshot,true),[]);
});

test('Flow scopes identical agents, nested projects, and transfers without duplicate calls', () => {
  const call = {agent: 'key_prover', role: 'key_prover', handle: 'key_prover', call: 'proof',
    start: 23, active: true, mode: 'loose', task: 'Check lemma'};
  const child = {id: 'child', label: 'STEP8', mode: 'loose', ephemeral: true, active: true,
    state: 'started', events: [{...call}]};
  const nested = {...child, id:'nested', parent:'child', events:[], state:'parked', active:false};
  const familyFlow = {root: 'root', projects:[child, nested], transfers:[]};
  const activity = {swimlane:{events:[call]}, familyFlow};
  const lanes = lanesOf(activity);
  const agents = [...lanes.values()].filter(l => l.role === 'key_prover');
  assert.equal(agents.length, 2);
  assert.notEqual(agents[0].name, agents[1].name);
  assert.deepEqual(agents.map(a => a.parent), [MAIN, 'project:child']);
  assert.equal(lanes.get('project:nested').parent, 'project:child');
  const stream = new QedEventStream();
  const initial = stream.update(activity, false);
  assert.equal(initial.filter(e => e.type === 'tool_call_start').length, 2);
  assert.equal(initial.filter(e => e.payload.project).length, 2);
  assert.deepEqual(stream.update(activity, true), []);
  child.ephemeral = false;
  assert.equal(stream.update(activity, true)[0].payload.project.ephemeral, false);
  familyFlow.transfers.push({id: 'idea', source: 'nested', target: 'child'});
  const transfer = stream.update(activity, true);
  assert.equal(transfer.length, 1);
  assert.equal(transfer[0].payload.transfer, true);
  assert.equal(transfer[0].payload.parent, lanes.get('project:nested').name);
  Object.assign(child.events[0], {active:false, end:43});
  Object.assign(child, {state:'parked', active:false, returned:true});
  const ended = stream.update(activity, true);
  assert.equal(ended.filter(e => e.payload.projectReturn).length, 1);
  assert.deepEqual(stream.update(activity, true), []);
  const detached = stream.update({...activity, familyFlow: {root:'root', projects:[]}}, true);
  assert.equal(detached.filter(e => e.type === 'agent_complete').length, 2);
});

function replay(events) {
  const ctx = {blockIdCounter:{current:0}, findToolSlot:()=>({x:1,y:1}), syncForceSimulation:()=>{},
    skipForceSync:true, getContextWindowSize:()=>200000};
  return events.reduce((s,e) => processEvent(e,{...s,currentTime:e.time},ctx),createEmptyState());
}

const task = {agent:'worker', handle:'worker', role:'worker', call:'Check', start:100, model:'gpt-6.3-astra'};
test('wait, resume, reconcile, and keep every retry', () => {
  const stream = new QedEventStream();
  const tick = (...events)=>stream.update({swimlane:{events}},true);
  const start = tick({...task,active:true});
  const longCall=snapVisualState(replay(start), 1800);
  assert.equal([...longCall.toolCalls.values()][0].opacity,1);
  const waiting = tick({...task,waiting:true});
  assert.deepEqual(waiting.map(e=>e.type), ['permission_requested']);
  const resume = tick({...task,active:true});
  assert.equal(resume[0].payload.state,'resumed');
  const same = {...task, start:99.9, end:120};
  const done = tick(same,same);
  const log = [...start,...waiting,...resume,...done];
  const ids = kind=>log.filter(e=>e.type===kind).map(e=>e.payload.toolUseId);
  assert.deepEqual(ids('tool_call_start'),ids('tool_call_end'));
  assert.equal(new Set(ids('tool_call_end')).size,2);
  assert.deepEqual(tick(same,same),[]);
  const sim = replay(log);
  assert.equal([...sim.toolCalls.values()].filter(t=>t.state==='running').length,0);
  assert.ok([...sim.timelineEntries.values()].some(r=>r.blocks.some(b=>b.label==='Waiting for quota')));
});

test('concurrent calls keep independent tools and stop without a receipt', () => {
  const stream = new QedEventStream();
  const tick = (...events)=>stream.update({swimlane:{events}},true);
  const one = {...task,active:true}, two = {...one,start:101};
  const start = tick(one,two);
  const remaining = tick({...task,end:140},two);
  const sim = replay([...start,...remaining]);
  assert.equal([...sim.toolCalls.values()].filter(t=>t.state==='running').length,1);
  assert.equal([...sim.agents.values()].find(a=>!a.isMain).state,'tool_calling');
  assert.equal(tick({...task,end:140}).filter(e=>e.type==='tool_call_end').length,1);
});

test('portable replay keeps all messages, artifacts and usage by project',()=>{
  const events=[{...task,end:105,artifacts:['qed:board/5']}];
  const messages=[{id:5,at:104,from:'worker',text:'Result'}];
  const row={at:105,call:'Check',id:'1',input:100,output:20,usd:0.5};
  const log=new QedEventStream().update({swimlane:{events},messages,flowUsage:[row],
    flowHistory:Array.from({length:240},(_,i)=>({...messages[0],id:i+10})),
    familyFlow:{projects:[{id:'c',state:'parked',mode:'loose',label:'Child',title:'Test',
      projectId:'PRIVATE_PATH',messages,events,usage:[{...row,usd:null}]}]}},false);
  const text=log.map(e=>JSON.stringify(e)).join('\n');
  assert.ok(!text.includes('PRIVATE_PATH'));
  const [record]=recordings(text);
  const sim=replay(record.events);
  assert.equal([...sim.conversations.values()].flat().filter(m=>m.content==='Result' && m.speaker).length,242);
  assert.deepEqual([...sim.fileAttention.keys()].sort(),['c/qed:board/5','qed:board/5']);
  assert.equal(totals(record.events).tokens,240);
  assert.equal(totals(record.events).rows.length,2);
  assert.equal(totals(record.events).cost,0.5);
  assert.equal(totals(record.events).unknown,1);
  assert.equal(totals(record.events,record.events.findIndex(e=>e.type==='usage')).count,0);
});

test('validate log lines and group untimed events by session',()=>{
  const line=id=>JSON.stringify({sessionId:id,time:0,type:'agent_spawn',payload:{name:'main',isMain:true}});
  assert.equal(recordings(line('x')+'\n'+line('y')).length,2);
  assert.throws(()=>recordings(line('x')+'\n{'),/line 2/);
  assert.throws(()=>recordings('{"type":"__proto__","payload":{},"time":0}'),/line 1/);
  assert.equal(recordings(line('x')+'\n'+line('x'))[0].events[1].time,0.5);
});

test('processEventsBatch matches single-event replay and handles large histories linearly', () => {
  const events = [
    { time: 0, type: 'agent_spawn', payload: { name: MAIN, isMain: true, model: 'claude-opus-4-6' } },
    { time: 0.5, type: 'agent_spawn', payload: { name: 'Prover', parent: MAIN, model: 'claude-sonnet-4-6' } },
  ];
  for (let i = 0; i < 120; i++) {
    const t = 1 + i * 0.5;
    events.push({ time: t, type: 'tool_call_start', payload: { agent: 'Prover', tool: 'Write', args: `tmp/step_${i}.py`, toolUseId: `u${i}` } });
    events.push({ time: t + 0.2, type: 'tool_call_end', payload: { agent: 'Prover', tool: 'Write', toolUseId: `u${i}`, result: 'done' } });
    events.push({ time: t + 0.25, type: 'usage', payload: { agent: 'Prover', input: 100, output: 20 } });
  }
  events.push({ time: 100, type: 'tool_call_start', payload: { agent: 'Prover', tool: 'Bash', args: 'pytest', toolUseId: 'live1' } });
  events.push({ time: 101, type: 'message', payload: { agent: 'Prover', role: 'assistant', content: 'Verified case 1.' } });

  const single = snapVisualState(replay(events), 102);
  const ctx = {
    blockIdCounter: { current: 0 },
    findToolSlot: () => { throw new Error('findToolSlot must be skipped during bulkReplay'); },
    syncForceSimulation: () => {},
    skipForceSync: true,
    getContextWindowSize: () => 200000,
  };
  const { state: batched, processed } = processEventsBatch(createEmptyState(), events, ctx, 0);
  const batchSnap = snapVisualState(batched, 102);

  assert.equal(processed, events.length);
  assert.equal(batchSnap.agents.size, single.agents.size);
  assert.equal(batchSnap.agents.get('Prover').toolCalls, single.agents.get('Prover').toolCalls);
  assert.equal(batchSnap.agents.get('Prover').state, single.agents.get('Prover').state);
  assert.equal(batchSnap.toolCalls.size, single.toolCalls.size);
  assert.equal(batchSnap.fileAttention.size, single.fileAttention.size);
  assert.equal(batchSnap.conversations.get('Prover').length, single.conversations.get('Prover').length);
  assert.equal(batchSnap.timelineEntries.get('Prover').blocks.length, single.timelineEntries.get('Prover').blocks.length);

  // Seek mid-way stops at untilTime
  const mid = processEventsBatch(createEmptyState(), events, ctx, 0, 10);
  assert.ok(mid.processed > 0 && mid.processed < events.length);
  assert.ok(mid.state.currentTime <= 10);
});
