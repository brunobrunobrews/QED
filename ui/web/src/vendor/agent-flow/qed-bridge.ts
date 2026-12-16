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
import { RUNTIME_NAME, type Runtime, type SimulationEvent } from './lib/agent-types';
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
}

/** Longest stretch of run time one step of the replay may take, in seconds of replay. */
const MAX_GAP = 3;
/** An agent with no further call within this much run time leaves the canvas. */
const COMPLETE_AFTER = 30 * 60;
export const MAIN = 'Orchestrator';

type Moment =
  | { at: number; key: string; kind: 'start' | 'end'; node: Lane; call: Call }
  | { at: number; key: string; kind: 'message'; message: Message };

interface Call {
  call: string; start: number; end: number; active: boolean; waiting: boolean; ok: boolean;
  mode: string; assignmentLabel?: string; task: string; subject: string; model: string; artifacts: string[];
}
interface Lane { id: string; name: string; parent: string | null; role: string; handle: string; branch: string; calls: Call[] }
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
  for (const e of activity?.swimlane?.events ?? []) {
    const branch = e.branch || 'main';
    const role = e.role || 'agent';
    let id: string;
    // One Orchestrator: its calls on every branch are the main agent's.
    if (role === 'strategist') id = MAIN;
    else {
      id = 'agent:' + (e.agent || e.call) + '@' + branch;
      if (!lanes.has(id)) {
        const handle = e.handle || role;
        const attempt = String(e.agent || '').split('|')[1] || '';
        const where = shortWhere(handle) || (attempt ? 'a' + attempt : '');
        const base = roleName(handle).split(' · ')[0] || e.role_name || role;
        lanes.set(id, {
          id, name: unique([base, where, branch !== 'main' && branch !== handle ? branch : ''].filter(Boolean).join(' · ')),
          parent: MAIN, role, handle, branch, calls: [],
        });
      }
    }
    const act = e.activity || {};
    lanes.get(id)!.calls.push({
      call: e.call, start: Number(e.start), end: Number(e.end), active: !!e.active, waiting: !!e.waiting,
      ok: e.ok !== false, mode: e.mode || act.mode || '', assignmentLabel: e.assignmentLabel, task: e.task || act.task || '',
      subject: e.subject || act.subject || '', model: e.model || '', artifacts: e.artifacts || [],
    });
  }
  for (const lane of lanes.values()) lane.calls.sort((a, b) => a.start - b.start);
  return lanes;
}

function momentsOf(activity: any, lanes: Map<string, Lane>): Moment[] {
  const out: Moment[] = [];
  for (const node of lanes.values()) {
    for (const call of node.calls) {
      out.push({ at: call.start, key: `s|${node.id}|${call.call}|${Math.round(call.start)}`, kind: 'start', node, call });
      if (!call.active) out.push({ at: call.end, key: `e|${node.id}|${call.call}|${Math.round(call.end)}`, kind: 'end', node, call });
    }
  }
  for (const m of activity?.messages ?? []) {
    const at = Number(m.at);
    if (!(at > 0)) continue;
    out.push({
      at, key: 'm|' + m.id, kind: 'message',
      message: { id: String(m.id), at, from: String(m.from || ''), to: (m.to || []).map(String), type: String(m.type || 'info'), text: String(m.text || '') },
    });
  }
  const rank = { end: 0, start: 1, message: 2 } as const;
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
  private sent = new Set<string>();
  private started = new Map<string, number[]>();
  private onCanvas = new Set<string>();
  private simAt = 0;
  private lastAt = 0;
  /** The run's last known liveness, from the heartbeat; null before the first snapshot. */
  private stopped: boolean | null = null;

  /** Events for moments not sent before. `live` events get time 0: shown as they arrive. */
  update(activity: any, live: boolean): SimulationEvent[] {
    const lanes = lanesOf(activity);
    const events: SimulationEvent[] = [];
    const push = (type: SimulationEvent['type'], payload: Record<string, unknown>) =>
      events.push({ time: live ? 0 : this.simAt, type, payload });

    if (!this.onCanvas.has(MAIN)) {
      this.onCanvas.add(MAIN);
      const model = lanes.get(MAIN)!.calls[0]?.model;
      push('agent_spawn', { name: MAIN, isMain: true, task: 'Leads the run', model, runtime: runtimeOf(model) });
    }
    const ensure = (lane: Lane, task: string, model: string) => {
      if (this.onCanvas.has(lane.id)) return false;
      this.onCanvas.add(lane.id);
      push('agent_spawn', { name: lane.name, parent: lanes.get(lane.parent ?? MAIN)?.name ?? MAIN, task, model, runtime: runtimeOf(model) });
      return true;
    };
    const resolve = (handle: string): Lane | null => {
      const h = handle.replace(/^@/, '');
      if (h === 'orchestrator' || h === 'strategist') return lanes.get(MAIN)!;
      let best: Lane | null = null;
      for (const lane of lanes.values()) {
        if (!this.onCanvas.has(lane.id)) continue;
        if (lane.handle === h && lane.handle !== lane.role) return lane;
        if (lane.role === h && (!best || (lane.calls.at(-1)?.start ?? 0) > (best.calls.at(-1)?.start ?? 0))) best = lane;
      }
      return best;
    };

    for (const m of momentsOf(activity, lanes)) {
      if (this.sent.has(m.key)) continue;
      if (m.kind === 'start') {
        // A running call reappears from the ledger once it ends, with a slightly different start.
        const base = `${m.node.id}|${m.call.call}`;
        const seen = this.started.get(base) ?? [];
        if (seen.some((t) => Math.abs(t - m.call.start) < 30)) { this.sent.add(m.key); continue; }
        seen.push(m.call.start);
        this.started.set(base, seen);
      }
      this.sent.add(m.key);
      if (!live) {
        this.simAt += this.lastAt ? Math.min(MAX_GAP, Math.max(0.15, m.at - this.lastAt)) : 0.5;
        this.lastAt = m.at;
      }

      if (m.kind === 'message') {
        const msg = m.message;
        if (msg.from === 'human') {
          push('message', { agent: MAIN, role: 'user', content: (msg.to.length ? msg.to.map((t) => '@' + t).join(' ') + ' ' : '') + msg.text });
          continue;
        }
        const lane = resolve(msg.from);
        const harness = msg.from === 'orchestrator';
        const speaker = lane ?? lanes.get(MAIN)!;
        const prefix = harness ? 'Harness: ' : !lane ? roleName(msg.from) + ': ' : '';
        const to = msg.to.filter((t) => t !== 'board' && t !== 'all');
        push('message', {
          agent: speaker.name,
          role: msg.type === 'event' ? 'thinking' : 'assistant',
          content: prefix + (to.length ? '→ ' + to.map((t) => '@' + t).join(' ') + ' ' : '') + msg.text,
        });
        continue;
      }

      const { node, call } = m;
      // The card names who runs the call (Claude Code, Codex or Agy); the mode leads its text.
      const tool = RUNTIME_NAME[runtimeOf(call.model)];
      const what = call.task.replace(new RegExp('^' + call.mode + '\\s*[/·]\\s*', 'i'), '') || call.call;
      const args = clip([call.assignmentLabel || modeName(call.mode), what].filter(Boolean).join(' · '), 80);
      const toolUseId = `${node.id}|${call.call}|${Math.round(call.start)}`;
      const parent = node.parent ? lanes.get(node.parent)! : null;
      if (m.kind === 'start') {
        if (parent) {
          ensure(node, call.task || call.call, call.model);
          push('subagent_dispatch', { parent: parent.name, child: node.name, task: clip(call.task || call.call, 60) });
        }
        if (call.model) push('model_detected', { agent: node.name, model: call.model });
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
          push('tool_call_start', { agent: node.name, tool: 'Write', args: path, toolUseId: id, inputData: { file_path: path } });
          push('tool_call_end', { agent: node.name, tool: 'Write', toolUseId: id, result: 'Recorded' });
        }
        // The Orchestrator rests between its calls instead of looking busy.
        if (!parent && !node.calls.some((c) => c !== call && c.start <= call.end && (c.active || c.end > call.end))) {
          push('agent_idle', { name: node.name, state: 'idle' });
        }
        if (parent) {
          push('subagent_return', { parent: parent.name, child: node.name, summary: clip(result, 60) });
          const next = node.calls.find((c) => c.start >= call.end - 1 && c !== call);
          if (node.id.startsWith('agent:') && (!next || next.start - call.end > COMPLETE_AFTER) && !node.calls.some((c) => c.active)) {
            push('agent_complete', { name: node.name });
            this.onCanvas.delete(node.id);
          }
        }
      }
    }
    // A run that is not running shows as stopped: agents leave, the Orchestrator dims.
    const beat = String(activity?.heartbeat?.state ?? '');
    const stopped = beat === 'ended' || beat === 'none';
    if (beat && stopped !== this.stopped) {
      this.stopped = stopped;
      if (stopped && this.onCanvas.has(MAIN)) {
        for (const id of [...this.onCanvas]) {
          if (id === MAIN) continue;
          const lane = lanes.get(id);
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
export function useQedBridge(projectId: string, label: string, activity: any): VisualizerBridge {
  const stream = useRef<QedEventStream | null>(null);
  const log = useRef<SimulationEvent[]>([]);
  const pending = useRef<SimulationEvent[]>([]);
  const [, bump] = useState(0);
  const history = useRef<SimulationEvent[]>([]);
  const selectedRef = useRef<string | null>(projectId);

  if (!stream.current) {
    stream.current = new QedEventStream();
    log.current = stream.current.update(activity, false);
    history.current = log.current;
  }

  useEffect(() => {
    const news = stream.current!.update(activity, true);
    if (!news.length) return;
    log.current = log.current.concat(news);
    pending.current = pending.current.concat(news);
    bump((n) => n + 1);
  }, [activity]);

  const consumeEvents = useCallback(() => { pending.current = []; }, []);
  const flushSessionEvents = useCallback((_id: string, fromIndex = 0) => {
    pending.current = log.current.slice(fromIndex);
    if (pending.current.length) bump((n) => n + 1);
  }, []);
  const getSessionEventCount = useCallback(() => log.current.length, []);
  const t0 = Number(activity?.swimlane?.t0) || 0;
  const t1 = Number(activity?.swimlane?.t1) || t0;
  const running = (activity?.agents ?? []).some((a: any) => a.active?.length);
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
  };
}
