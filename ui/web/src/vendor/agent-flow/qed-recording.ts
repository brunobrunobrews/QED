import type { SimulationEvent } from './lib/agent-types';

const required: Record<SimulationEvent['type'],string[]> = {
  agent_spawn:['name'], agent_complete:['name'], agent_idle:['name'], message:['agent','content'],
  subagent_dispatch:['parent','child'], subagent_return:['parent','child'],
  permission_requested:['agent'], model_detected:['agent','model'], context_update:['agent'],
  tool_call_start:['agent','tool'], tool_call_end:['agent','tool'], usage:['agent'],
};

export interface Recording { id:string; events:SimulationEvent[] }

/** Only public visualization events. Never interpret model output as commands or file paths. */
export function recordings(text:string): Recording[] {
  const groups = new Map<string,SimulationEvent[]>();
  for (const [i,line] of text.replace(/^\uFEFF/,'').split(/\r?\n/).entries()) {
    if (!line.trim()) continue;
    const bad = () => new Error('Invalid Flow event on line ' + (i+1) + '. Choose a Flow JSONL event log.');
    let row: SimulationEvent;
    try { row = JSON.parse(line) } catch { throw bad() }
    if (!row || typeof row.type !== 'string' || !Object.hasOwn(required,row.type) ||
        !Number.isFinite(row.time) || row.time < 0 || !row.payload || typeof row.payload !== 'object' ||
        required[row.type].some(k => typeof row.payload[k] !== 'string')) throw bad();
    const p = row.payload;
    if (Array.isArray(p) || (p.breakdown != null && (typeof p.breakdown !== 'object' ||
      Object.values(p.breakdown).some(n=>typeof n!=='number' || !Number.isFinite(n) || n<0)))) throw bad();
    for (const field of ['agent','name','task','model','tool','parent','child','content','result','args']) {
      if (p[field] != null && typeof p[field] !== 'string') throw bad();
    }
    if (p.project != null && (typeof p.project !== 'object' ||
        ['id','label','state','title','mode'].some(k => typeof (p.project as Record<string,unknown>)[k] !== 'string'))) throw bad();
    const id = typeof row.sessionId === 'string' && row.sessionId ? row.sessionId : 'Recording';
    if (!groups.has(id)) groups.set(id,[]);
    groups.get(id)!.push({type:row.type,time:row.time,payload:p});
  }
  if (!groups.size) throw new Error('The recording contains no events.');
  return [...groups].map(([id,events]) => {
    if (!events.some(e => e.type==='agent_spawn')) throw new Error('Missing agent_spawn in '+id);
    const origin = events[0].time;
    let at = 0;
    const untimed = events.every(e=>e.time===origin);
    for (const e of events) {
      at = untimed ? at+0.25 : Math.max(at, e.time-origin);
      e.time = at;
    }
    return {id, events};
  });
}

interface ReceiptGroup {
  agent:string; model:string; input:number; output:number; cached:number;
  usd:number; unknown:number; calls:number;
}

export function totals(events:readonly SimulationEvent[], index=events.length) {
  const agents = new Map<string,ReceiptGroup>(), activities = new Map<string,ReceiptGroup>();
  let tokens=0, cost=0, unknown=0, count=0, cached=0, uncertain=0, output=0;
  const positive = (v:unknown) => typeof v==='number' && Number.isFinite(v) && v>0 ? v : 0;
  for(let i=0; i<index; i++){
    const e=events[i];
    if(e?.type!=='usage') continue;
    const p=e.payload;
    const input=positive(p.input), out=positive(p.output), usd=positive(p.usd);
    const read=positive(p.cacheRead), write=positive(p.cacheWrite);
    tokens+=input+write+out; cost+=usd; count++; cached+=read; output+=out;
    if(!usd) unknown++;
    if(p.uncertain) uncertain++;
    const add = (groups:Map<string,ReceiptGroup>, agent:string, model:string) => {
      const key=JSON.stringify([agent,model]);
      const row=groups.get(key) ?? {agent,model,input:0,output:0,usd:0,unknown:0,calls:0,cached:0};
      row.input+=input+write; row.output+=out; row.usd+=usd; row.calls++; row.cached+=read;
      if (!usd) row.unknown++;
      groups.set(key,row);
    };
    add(agents,String(p.agent),String(p.model || p.provider || 'Unknown'));
    add(activities,String(p.category || 'Unclassified'),'');
  }
  const ranked=(groups:Map<string,ReceiptGroup>)=>[...groups.values()].sort((a,b)=>b.input+b.output-a.input-a.output);
  return {tokens,cost,count,unknown,cached,output,uncertain,rows:ranked(agents),activities:ranked(activities)};
}
