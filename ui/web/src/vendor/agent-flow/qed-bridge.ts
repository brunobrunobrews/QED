/**
 * QED bridge for the vendored visualizer: replaces Agent Flow's VS Code / relay
 * bridge (hooks/use-vscode-bridge.ts) with events derived from QED's Activity
 * snapshot. Added by QED; not part of upstream Agent Flow.
 *
 * Mapping:
 *  - The project's single Orchestrator is the main agent, with all of its calls on
 *    every branch; every other QED agent (one per Board address, see
 *    agents_panel.agent_key) is its subagent, named with its branch (b1, …).
 *  - A call starts → spawn (if needed) + subagent_dispatch + tool_call_start.
 *    A call ends   → tool_call_end (+ one Write per artifact) + subagent_return, and
 *    the agent completes when it has no further work for a while.
 *  - Waiting for quota → permission_requested (the lock state).
 *  - Board messages → message bubbles on the sender ("You" messages are user prompts).
 * Run time is compressed: gaps between moments are capped, so a long run replays in minutes.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { RUNTIME_NAME, type Runtime, type SimulationEvent, type ProjectOrbit } from './lib/agent-types';
import type { ConnectionStatus, SessionInfo } from './lib/bridge-types';
import { roleName } from '../../lib/roles';

export interface VisualizerBridge {
  isVSCode: boolean;
  connectionStatus: ConnectionStatus;
  pendingEvents: readonly SimulationEvent[];
  consumeEvents: () => void;
  useMockData: boolean;
  disable1MContext: boolean;
  bridgeOpenFile: (filePath: string, line?: number) => void;
  sessions: SessionInfo[];
  selectedSessionId: string | null;
  selectedSessionIdRef: React.RefObject<string | null>;
  selectSession: (id: string | null) => void;
  flushSessionEvents: (id: string, fromIndex?: number) => void;
  getSessionEventCount: (id: string) => number;
  sessionsWithActivity: Set<string>;
  removeSession: (id: string) => void;
  /** Events before mount: restored without animation. */
  history: readonly SimulationEvent[];
  recording?: boolean;
  imported?: boolean;
  hasActivity?: boolean;
}

/** Longest stretch of run time one step of the replay may take, in seconds of replay. */
const MAX_GAP = 3;
/** An agent with no further call within this much run time leaves the canvas. */
const COMPLETE_AFTER = 30 * 60;
export let MAIN = 'Orchestrator';
/** The lead's name in the open project's mode. */
export function setMain(name: string) { MAIN = name; }

type Action = {actor:string; id:string; tool:string; label:string; phase:string; at:number};
type Moment =
  | { at:number; key:string; kind:'action'; scope:string; action:Action }
  | { at: number; key: string; kind: 'start' | 'end'; node: Lane; call: Call }
  | { at: number; key: string; kind: 'message'; scope:string; message: Message }
  | { at: number; key: string; kind: 'usage'; usage: Record<string, unknown> };

interface Call {
  uid: string; receipt?: string;
  call: string; start: number; end: number; active: boolean; waiting: boolean; ok: boolean;
  reading?: string; mode: string; assignmentLabel?: string; task: string; subject: string; model: string; artifacts: string[];
}
interface Lane { project?: ProjectOrbit; id: string; name: string; parent: string | null; role: string; handle: string; branch: string; calls: Call[] }
interface Message { id: string; at: number; from: string; to: string[]; type: string; text: string }

function shortWhere(handle: string): string {
  const proof = handle.match(/_a(\d+)_r(\d+)_p(\d+)$/);
  if (proof) return `a${proof[1]} r${proof[2]} p${proof[3]}`;
  const job = handle.match(/_j(\d+)(?:_b(\d+))?$/);
  if (job) return 'j' + job[1] + (job[2] ? ' b' + job[2] : '');
  return '';
}

/** Lanes (the Orchestrator and its agents) and their calls from the swimlane events. */
export function lanesOf(activity: any): Map<string, Lane> {
  const lanes = new Map<string, Lane>();
  const names = new Set<string>([MAIN]);
  const unique = (name: string) => {
    let n = name, i = 2;
    while (names.has(n)) n = `${name} #${i++}`;
    names.add(n);
    return n;
  };
  lanes.set(MAIN, { id: MAIN, name: MAIN, parent: null, role: 'strategist', handle: 'strategist', branch: 'main', calls: [] });
  const family = activity?.familyFlow;
  for (const item of family?.projects ?? []) {
    const id = 'project:' + item.id;
    const {events, messages, usage, actions, projectId, ...project} = item;
    lanes.set(id, {id, name: unique(item.label + ' · ' + item.id.slice(-7)),
      parent: item.parent ? 'project:' + item.parent : MAIN, role: 'project', handle: id,
      branch: item.id, calls: [], project});
  }
  const batches = [{events: activity?.swimlane?.events ?? [], id: '', label: ''}, ...(family?.projects ?? [])];
  for (const batch of batches) for (const e of batch.events ?? []) {
    const scope = batch.id ? 'project:' + batch.id : MAIN;
    const watcher = ['teacher','cartographer','connector','extractor','methodologist'].includes(e.role)
      && (!e.handle || e.handle === e.role);
    // Old snapshots have one ID per scheduled call. Keep independent reviews
    // separate, with their own receipts and no shared provider history.
    const scheduled = watcher && /^turn_/.test(e.call);
    const branch = scheduled ? 'main' : e.branch || 'main';
    const role = e.role || 'agent';
    let id: string;
    // One Orchestrator: its calls on every branch are the main agent's.
    if (!batch.id && role === 'strategist') id = MAIN;
    else {
      id = 'agent:' + (batch.id ? batch.id + '/' : '') + (scheduled ? role : e.agent || e.call) + '@' + branch;
      if (!lanes.has(id)) {
        const handle = e.handle || role;
        const attempt = String(e.agent || '').split('|')[1] || '';
        const where = scheduled ? '' : watcher && e.call.startsWith('private_') ? 'consultation'
          : watcher && e.call.startsWith('exchange_') ? 'exchange' : shortWhere(handle) || (attempt ? 'a' + attempt : '');
        const base = roleName(handle).split(' · ')[0] || e.role_name || role;
        lanes.set(id, {
          id, name: unique([base, where, batch.id && batch.label + ' ' + batch.id.slice(-7), branch !== 'main' && branch !== handle ? branch : ''].filter(Boolean).join(' · ')),
          parent: scope, role, handle, branch, calls: [],
        });
      }
    }
    const act = e.activity || {};
    lanes.get(id)!.calls.push({
      reading:act.watch_level, uid: '', receipt:e.receipt, call: e.call, start: Number(e.start), end: Number(e.end), active: !!(e.active || e.waiting), waiting: !!e.waiting,
      ok: e.ok !== false, mode: e.mode || act.mode || '', assignmentLabel: e.assignmentLabel, task: e.task || act.task || '',
      subject: e.subject || act.subject || '', model: e.model || '', artifacts: e.artifacts || [],
    });
  }
  for (const lane of lanes.values()) lane.calls.sort((a, b) => a.start - b.start);
  return lanes;
}

function momentsOf(activity: any, lanes: Map<string, Lane>): Moment[] {
  const out: Moment[] = [];
  const receipts = new Map<string, {node: Lane; call: Call}[]>();
  for (const node of lanes.values()) {
    for (const call of node.calls) {
      if (!call.active) {
        const key = (node.parent || MAIN) + '|' + call.call;
        if (!receipts.has(key)) receipts.set(key, []);
        receipts.get(key)!.push({node,call});
      }
      out.push({ at: call.start, key: "s|" + call.uid, kind: 'start', node, call });
      if (!call.active) out.push({ at: call.end, key: "e|" + call.uid, kind: 'end', node, call });
    }
  }
  for (const group of [{id:'', messages:[...(activity?.flowHistory ?? []), ...(activity?.messages ?? [])],
                        actions:activity?.flowActions,usage:activity?.flowUsage}, ...(activity?.familyFlow?.projects || [])]) {
    const scope = group.id ? 'project:' + group.id : MAIN;
    for (const action of group.actions ?? []) {
      out.push({kind:'action', at:action.at, key:'a|'+scope+'|'+action.id, scope, action});
    }
    for (const row of group.usage ?? []) {
      const list = receipts.get(scope + '|' + row.call) ?? [];
      const match = list.filter(({call}) => Math.abs(call.end-row.at) <= 5)
        .sort((a,b) => Math.abs(a.call.end-row.at) - Math.abs(b.call.end-row.at))[0];
      if (match) list.splice(list.indexOf(match), 1);
      const role = match?.node.role ?? '';
      const name = String(row.call || '');
      const reading = match?.call.reading;
      const category = reading ? 'Watcher · ' + reading :
        /^(private_|verify_|proof_verify_)/.test(name) ? 'Review & consultation' :
        /^(exchange_|seminar_|interview_|pollinate_)/.test(name) ? 'Discussion' :
        /^turn_(teacher|connector|cartographer|extractor|methodologist(?:_j\d+)?)_\d+$/.test(name) ? 'Watcher · unclassified' :
        role==='strategist' || /^turn_strategist_\d+$/.test(name) ? 'Orchestration' :
        /verif|judge|adversar|regulator/.test(role) ? 'Review & consultation' :
        match ? 'Research' : 'Other calls';
      const fallback = name.match(/^turn_(.+)_\d+$/)?.[1];
      out.push({kind:'usage', at:row.at || 0, key:'usage|' + scope + '|' + row.id,
        usage:{...row, category, agent:match?.node.name || (fallback && roleName(fallback)) || group.label || 'Other calls', scope:group.id}});
    }
    for (const m of group.messages ?? []) {
    const at = Number(m.at);
    if (!(at > 0)) continue;
    out.push({
      at, key: 'm|' + scope + '|' + m.id, kind: 'message', scope,
      message: { id: String(m.id), at, from: String(m.from || ''), to: (m.to || []).map(String), type: String(m.type || 'info'), text: String(m.text || '') },
    });
  }
  }
  const rank = { start: 0, action: 1, end: 2, usage: 3, message: 4 } as const;
  return out.sort((a, b) => a.at - b.at || rank[a.kind] - rank[b.kind]);
}

/** Which brand mark the visualizer draws: QED runs Claude and Codex (GPT) models. */
const runtimeOf = (model = ''): Runtime =>
  /claude|opus|sonnet|haiku|fable/i.test(model) ? 'claude' : /gemini/i.test(model) ? 'agy' : 'codex';
/** A call's mode as text: "Hybrid", "Interview"… */
const modeName = (mode = '') => (mode ? mode[0].toUpperCase() + mode.slice(1).toLowerCase() : '');

const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + '…' : s);

/**
 * Turns moments into visualizer events. Stateful: it remembers which agents are on
 * the canvas and which moments were already sent, so later snapshots only add news.
 */
export class QedEventStream {
  private projects = new Map<string, string>();
  private childNames = new Map<string, string>();
  private sent = new Set<string>();
  private open = new Map<string, {base:string; uid:string; at:number; waiting:boolean; agent:string; tool:string; lane:string}>();
  private closed = new Map<string,string>();
  private names = new Map<string,string>();
  private serial = 0;
  private onCanvas = new Set<string>();
  private simAt = 0;
  private lastAt = 0;
  /** The run's last known liveness, from the heartbeat; null before the first snapshot. */
  private stopped: boolean | null = null;

  /** Events for moments not sent before. `live` events get time 0: shown as they arrive. */
  update(activity: any, live: boolean): SimulationEvent[] {
    if (!activity || (!this.onCanvas.size && !activity.swimlane?.events?.length &&
        !activity.familyFlow?.projects?.length && !activity.messages?.length && !activity.flowUsage?.length)) return [];
    const lanes = lanesOf(activity);
    const events: SimulationEvent[] = [];
    const names = new Set(this.names.values());
    const waits = new Map<string, boolean>();
    const current = new Set<string>();
    for (const node of lanes.values()) {
      // Snapshot order can change when an older receipt appears. Identity must not.
      const label = node.name;
      if (!this.names.has(node.id)) {
        for (let i=2; names.has(node.name); i++) node.name = label + ' #' + i;
        this.names.set(node.id, node.name);
        names.add(node.name);
      }
      node.name = this.names.get(node.id)!;
      const repeats = new Map<string,number>();
      for (const call of node.calls) {
        const base = node.id + '|' + call.call;
        const key = base + '|' + (call.receipt || [call.start,call.end].join('/'));
        const occurrence = repeats.get(key) ?? 0;
        repeats.set(key, occurrence+1);
        const receipt = key + '|' + occurrence;

        if (!call.active && this.closed.has(receipt)) {
          call.uid = this.closed.get(receipt)!;
          continue;
        }
        // Only reconcile a heartbeat with a ledger receipt. Never merge two finished retries.
        const running = [...this.open.values()].filter(r => r.base === base && !current.has(r.uid) &&
          (call.active ? r.at === call.start : Math.abs(r.at-call.start)<30 && call.end >= r.at-1))
          .sort((a,b) => Math.abs(a.at-call.start)-Math.abs(b.at-call.start))[0];
        call.uid = running?.uid ?? base + '|' + ++this.serial;
        if (call.active) {
          if (running && running.waiting !== call.waiting) waits.set(node.name, call.waiting);
          current.add(call.uid);
          this.open.set(call.uid, {base, uid:call.uid, at:call.start, waiting:call.waiting,
            agent:node.name, tool:RUNTIME_NAME[runtimeOf(call.model)], lane:node.id});
        } else {
          this.closed.set(receipt,call.uid);
          if (running) this.open.delete(running.uid);
        }
      }
    }
    const push = (type: SimulationEvent['type'], payload: Record<string, unknown>) =>
      events.push({ time: live ? 0 : this.simAt, type, payload });

    // A crash or stop may leave no receipt. Retire the animation without inventing usage.
    for (const [uid,r] of this.open) {
      if (current.has(uid)) continue;
      this.open.delete(uid);
      push('tool_call_end',{agent:r.agent, tool:r.tool, toolUseId:uid, result:'No longer active · no receipt'});
      if (lanes.has(r.lane) && !lanes.get(r.lane)?.calls.some(c=>c.active)) {
        if (r.lane === MAIN) push('agent_idle',{name:MAIN,state:'idle'});
        else if (this.onCanvas.delete(r.lane)) push('agent_complete',{name:r.agent});
      }
    }
    if (!this.onCanvas.has(MAIN)) {
      this.onCanvas.add(MAIN);
      const model = lanes.get(MAIN)!.calls[0]?.model;
      push('agent_spawn', { name: MAIN, isMain: true, task: 'Leads the run', model, runtime: runtimeOf(model) });
    }
    // Family links are real workspace boundaries. They never create billable calls.
    for (const [id, previous] of this.projects) {
      if (!lanes.has(id)) {
        push('agent_complete', { name: JSON.parse(previous).name });
        this.projects.delete(id);
        this.onCanvas.delete(id);
        for (const [key, name] of this.childNames) {
          if (!key.startsWith('agent:' + id.slice(8) + '/')) continue;
          if (this.onCanvas.delete(key)) push('agent_complete', {name});
          this.childNames.delete(key);
        }
      }
    }
    for (const lane of lanes.values()) {
      const project = lane.project;
      if (!project) continue;
      const parent = lanes.get(lane.parent!)?.name ?? MAIN;
      const stamp = JSON.stringify({name: lane.name, project});
      const previous = this.projects.get(lane.id);
      if (stamp === previous) continue;
      const prior = previous ? JSON.parse(previous).project : undefined;
      this.onCanvas.add(lane.id);
      this.projects.set(lane.id, stamp);
      push('agent_spawn', {name: lane.name, parent, project,
        task: [project.ephemeral ? 'Ephemeral' : 'Permanent', project.mode, project.state, project.title].join(' · ')});
      if (project.active && !prior?.active)
        push('subagent_dispatch', {parent, child: lane.name, task: project.label});
      if (project.returned && (!prior?.returned || prior.active && !project.active))
        push('subagent_return', {parent, child: lane.name, summary: project.state === 'returned' ? 'Proof' : 'Report', projectReturn: true});
    }
    const family = activity?.familyFlow;
    for (const t of family?.transfers ?? []) {
      const agent = (id: string) => id === family.root ? MAIN : lanes.get('project:' + id)?.name;
      const from = agent(t.source), to = agent(t.target);
      if (!from || !to || from === to || this.sent.has('transfer:' + t.id)) continue;
      this.sent.add('transfer:' + t.id);
      push('subagent_dispatch', {parent: from, child: to, task: 'Connector', transfer: true});
    }
    const ensure = (lane: Lane, task: string, model: string) => {
      if (this.onCanvas.has(lane.id)) return false;
      this.onCanvas.add(lane.id);
      if (lane.parent?.startsWith('project:')) this.childNames.set(lane.id, lane.name);
      push('agent_spawn', { name: lane.name, parent: lanes.get(lane.parent ?? MAIN)?.name ?? MAIN, task, model, runtime: runtimeOf(model) });
      return true;
    };
    const lanesByHandle = new Map<string, Lane[]>();
    const lanesByRole = new Map<string, Lane[]>();
    const callIndexes = new Map<Lane, Map<Call, number>>();
    for (const lane of lanes.values()) {
      const idxMap = new Map<Call, number>();
      lane.calls.forEach((c, i) => idxMap.set(c, i));
      callIndexes.set(lane, idxMap);
      if (lane.project || !lane.parent || !lane.calls.length) continue;
      if (lane.handle !== lane.role) {
        const hk = lane.parent + '\0' + lane.handle;
        let list = lanesByHandle.get(hk);
        if (!list) { list = []; lanesByHandle.set(hk, list); }
        list.push(lane);
      }
      const rk = lane.parent + '\0' + lane.role;
      let rlist = lanesByRole.get(rk);
      if (!rlist) { rlist = []; lanesByRole.set(rk, rlist); }
      rlist.push(lane);
    }
    const resolve = (handle: string, scope: string, at: number): Lane | null => {
      const h = handle.replace(/^@/, '');
      if (h === 'orchestrator' || (h === 'strategist' && scope === MAIN)) return lanes.get(scope)!;
      const exact = lanesByHandle.get(scope + '\0' + h);
      if (exact) {
        for (const lane of exact) {
          if (lane.calls[0].start <= at) return lane;
        }
      }
      const byRole = lanesByRole.get(scope + '\0' + h);
      if (!byRole) return null;
      let best: Lane | null = null;
      let bestStart = -Infinity;
      for (const lane of byRole) {
        if (lane.calls[0].start > at) continue;
        const lastStart = lane.calls[lane.calls.length - 1].start;
        if (!best || lastStart > bestStart) {
          best = lane;
          bestStart = lastStart;
        }
      }
      return best;
    };

    for (const m of momentsOf(activity, lanes)) {
      if (this.sent.has(m.key)) continue;
      this.sent.add(m.key);
      if (!live) {
        this.simAt += this.lastAt ? Math.min(MAX_GAP, Math.max(0.15, m.at - this.lastAt)) : 0.5;
        this.lastAt = m.at;
      }

      if (m.kind === 'action') {
        const a=m.action;
        const lane=resolve(a.actor,m.scope,m.at);
        const agent=lane?.name ?? lanes.get(m.scope)?.name ?? MAIN;
        // A delayed shell/file event can arrive after its provider call ended.
        // Keep the event without leaving an old agent permanently on the canvas.
        const transient = lane && !this.onCanvas.has(lane.id) && !lane.calls.some(c=>c.active || (c.start<=m.at && c.end>=m.at));
        if(lane) ensure(lane,a.label,'');
        const toolUseId=m.key;
        const tool=a.tool;
        const args=(lane?'':a.actor+' / ')+a.label+' / '+a.phase;
        push('tool_call_start',{agent,tool,toolUseId,args});
        push('tool_call_end',{agent,tool,toolUseId,result:a.phase,isError:a.phase==='failed'});
        if(transient && lane?.parent && this.onCanvas.delete(lane.id)) push('agent_complete',{name:agent});
        continue;
      }
      if (m.kind === 'usage') {
        push('usage',m.usage);
        continue;
      }
      if (m.kind === 'message') {
        const msg = m.message;
        const home = lanes.get(m.scope)!;
        if (msg.from === 'human') {
          push('message', { agent: home.name, qed:true, role: 'user', content: (msg.to.length ? msg.to.map((t) => '@' + t).join(' ') + ' ' : '') + msg.text });
          continue;
        }
        const lane = resolve(msg.from, m.scope, m.at);
        const harness = msg.from === 'orchestrator';
        const speaker = lane ?? home;
        const prefix = harness ? 'Harness: ' : !lane ? roleName(msg.from) + ': ' : '';
        const to = msg.to.filter((t) => t !== 'board' && t !== 'all');
        push('message', {
          agent: speaker.name, qed:true,
          role: msg.type === 'event' ? 'thinking' : 'assistant',
          content: prefix + (to.length ? '→ ' + to.map((t) => '@' + t).join(' ') + ' ' : '') + msg.text,
        });
        continue;
      }

      const { node, call } = m;
      // The card names who runs the call (Claude Code, Codex or Agy) and leads with this
      // call's own task, so sibling agents' cards don't all read "Research Branch · …".
      const tool = RUNTIME_NAME[runtimeOf(call.model)];
      const what = call.task.replace(/^([^/·]+)\s*[/·]\s*/, (prefix, mode) =>
        mode.trim().toLowerCase() === call.mode.toLowerCase() ? '' : prefix) || call.call;
      const args = clip([call.reading && ('Watcher · '+call.reading),what, call.assignmentLabel || modeName(call.mode)].filter(Boolean).join(' · '), 80);
      const toolUseId = call.uid;
      const parent = node.parent ? lanes.get(node.parent)! : null;
      if (m.kind === 'start') {
        if (parent) {
          ensure(node, call.task || call.call, call.model);
          push('subagent_dispatch', { parent: parent.name, child: node.name, task: clip(call.task || call.call, 60) });
        }
        if (call.model) push('model_detected', { agent: node.name, model: call.model, runtime: runtimeOf(call.model) });
        push('tool_call_start', {
          agent: node.name, tool, args, toolUseId,
          inputData: { call: call.call, task: call.task, subject: call.subject, model: call.model },
        });
        if (call.waiting) push('permission_requested', { agent: node.name, message: 'Waiting for quota' });
      } else {
        if (!this.onCanvas.has(node.id)) continue;
        const result = call.ok ? (call.artifacts.length ? call.artifacts.join(', ') : 'Done') : 'Failed';
        push('tool_call_end', {
          agent: node.name, tool, toolUseId, result: clip(result, 120), isError: !call.ok,
          ...(call.ok ? {} : { errorMessage: 'The call failed; see Call Trace.' }),
        });
        for (const [i, path] of call.artifacts.entries()) {
          const id = `${toolUseId}|w${i}`;
          push('tool_call_start', { agent: node.name, tool: 'Write', args: path, toolUseId: id, inputData: { file_path: parent?.project ? parent.project.id + '/' + path : path } });
          push('tool_call_end', { agent: node.name, tool: 'Write', toolUseId: id, result: 'Recorded' });
        }
        const hasOverlap = () => {
          for (const c of node.calls) {
            if (c.start > call.end) break;
            if (c !== call && (c.active || c.end > call.end)) return true;
          }
          return false;
        };
        // The Orchestrator rests between its calls instead of looking busy.
        if (!parent && !hasOverlap()) {
          push('agent_idle', { name: node.name, state: 'idle' });
        }
        if (parent) {
          push('subagent_return', { parent: parent.name, child: node.name, summary: clip(result, 60) });
          const next = node.calls[(callIndexes.get(node)?.get(call) ?? -2) + 1];
          const busy = hasOverlap();
          if (node.id.startsWith('agent:') && (!next || next.start - call.end > COMPLETE_AFTER) && !busy) {
            push('agent_complete', { name: node.name });
            this.onCanvas.delete(node.id);
          }
        }
      }
    }
    for (const [agent, waiting] of waits) {
      if (waiting) push('permission_requested',{agent,message:'Waiting for quota'});
      else push('agent_idle',{name:agent,state:'resumed'});
    }
    // A run that is not running shows as stopped: agents leave, the Orchestrator dims.
    const beat = String(activity?.heartbeat?.state ?? '');
    const stopped = beat === 'ended' || beat === 'none' || Boolean(activity?.heartbeat?.ended);
    if (beat && stopped !== this.stopped) {
      this.stopped = stopped;
      if (stopped && this.onCanvas.has(MAIN)) {
        for (const id of [...this.onCanvas]) {
          if (id === MAIN || id.startsWith('project:')) continue;
          const lane = lanes.get(id);
          if (lane?.parent?.startsWith('project:') && lane.calls.some(c => c.active)) continue;
          if (lane) push('agent_complete', { name: lane.name });
          this.onCanvas.delete(id);
        }
        push('agent_idle', { name: MAIN, state: 'paused' });
      }
    }
    return events;
  }
}

/** Bridge hook: one session (this project), history on mount, news as snapshots arrive. */
export function useQedBridge(projectId: string, label: string, activity: any, imported?: SimulationEvent[]): VisualizerBridge {
  const stream = useRef<QedEventStream | null>(null);
  const log = useRef<SimulationEvent[]>([]);
  const pending = useRef<SimulationEvent[]>([]);
  const [, bump] = useState(0);
  const history = useRef<SimulationEvent[]>([]);
  const selectedRef = useRef<string | null>(projectId);

  if (!stream.current) {
    stream.current = new QedEventStream();
    log.current = imported ?? stream.current.update(activity, false);
    history.current = log.current;
  }

  useEffect(() => {
    const news = imported ? imported.slice(log.current.length).map(e => ({...e,time:0})) :
      stream.current!.update(activity, true);
    if (!news.length) return;
    log.current = log.current.concat(news);
    pending.current = pending.current.concat(news);
    bump((n) => n + 1);
  }, [activity,imported]);

  const batch = pending.current;
  const consumeEvents = useCallback(() => {
    if (!batch.length || pending.current[0] !== batch[0]) return;
    pending.current = pending.current.slice(batch.length);
    bump(n => n + 1);
  }, [batch]);
  const flushSessionEvents = useCallback((_id: string, fromIndex = 0) => {
    pending.current = log.current.slice(fromIndex);
    if (pending.current.length) bump((n) => n + 1);
  }, []);
  const getSessionEventCount = useCallback(() => log.current.length, []);
  const t0 = Number(activity?.swimlane?.t0) || 0;
  const t1 = Number(activity?.swimlane?.t1) || t0;
  const running = (activity?.agents ?? []).some((a: any) => a.active?.length)
    || (activity?.familyFlow?.projects ?? []).some((p: ProjectOrbit) => p.active);
  const sessions = useMemo<SessionInfo[]>(() => [{
    id: projectId, label, status: running ? 'active' : 'completed', startTime: t0 * 1000, lastActivityTime: t1 * 1000,
  }], [projectId, label, running, t0, t1]);

  return {
    isVSCode: false,
    connectionStatus: 'watching',
    pendingEvents: pending.current,
    consumeEvents,
    useMockData: false,
    disable1MContext: false,
    bridgeOpenFile: () => {},
    sessions,
    selectedSessionId: projectId,
    selectedSessionIdRef: selectedRef,
    selectSession: () => {},
    flushSessionEvents,
    getSessionEventCount,
    sessionsWithActivity: new Set(),
    removeSession: () => {},
    history: history.current,
    hasActivity: Boolean(activity?.swimlane?.events?.length || activity?.familyFlow?.projects?.length || activity?.messages?.length),
  };
}
