import { useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { handleOf, roleName, lead } from '../roles';
import { useSlidingPill } from '../useSlidingPill';
import { AgentPicker, useAgentMap, type AgentMap, type PickAgent, type PickOption, type PickRoute } from './AgentPicker';
import './discuss.css';

type Mode = 'interview' | 'pollinate' | 'seminar';

/** Groups and the Orchestrator itself cannot be a single participant. */
const NOT_A_GUEST = new Set(['all', 'architect', 'provers', 'verifiers', 'worker', 'orchestrator', 'strategist', 'chair', 'harness']);

const MODES: { id: Mode; label: string; help: string }[] = [
  { id: 'interview', label: 'Interview', help: 'The LEAD asks each agent you name, in order. Each answers once.' },
  { id: 'pollinate', label: 'Pollinate', help: 'Agents share leads from their work and react to each other. The first speaker closes.' },
  { id: 'seminar', label: 'Seminar', help: 'The agents you choose present their work, review each other, share a Coffee, and the LEAD sums up. Only agents with new work since the last seminar can take part.' },
];

type Seat = { id: string; role: string; project: string; branch: string; strategy: string; closed: boolean };

function guests(project: any): PickOption[] {
  const seen = new Set<string>();
  const out: PickOption[] = [];
  for (const m of project?.controls?.mentions || []) {
    const handle = handleOf(m.name);
    if (NOT_A_GUEST.has(handle) || seen.has(handle)) continue;
    seen.add(handle);
    const assignment = m.desc === 'Individual assignment';
    out.push({ id: handle, label: roleName(handle, m.strategy), desc: assignment ? handle : m.desc,
      group: assignment ? 'Current assignments' : 'Roles' });
  }
  return out.filter((g, i) => g.group === 'Roles' || out.slice(0, i).filter(x => x.group === g.group).length < 12);
}

/** Seminar seats: a whole role at once, or one seat in a project of the family. */
function seatGuests(seats: Seat[], local: string): PickOption[] {
  const roles = new Map<string, number>();
  for (const s of seats) roles.set(s.role, (roles.get(s.role) || 0) + 1);
  const where = (p: string) => p === local ? 'This project' : p.startsWith('subproject-') ? 'Child project · ' + p.slice(11, 17) : p;
  return [
    ...[...roles].filter(([, n]) => n > 1).map(([role, n]) => ({
      id: role, label: roleName(role) + ' · all ' + n, desc: 'Every seat of this role', group: 'By role' })),
    ...seats.map(s => ({ id: s.id, group: where(s.project),
      // Only a prover's seat belongs to a branch and route; other roles have one seat per project.
      label: roleName(s.role) + (s.id.split('/').length > 2 ? [s.strategy, s.branch].filter(Boolean).map(x => ' · ' + x).join('') : ''),
      desc: s.closed ? 'Closed route' : '' })),
  ];
}

/** The seminar's map: seats on the routes they worked, child projects' routes dashed. */
function seatMap(seats: Seat[], local: string, cards: any[]): AgentMap {
  const routes = new Map<string, PickRoute>();
  const family: PickAgent[] = [];
  for (const card of cards) routes.set(card.id, { id: card.id, name: card.name, status: card.status, attempts: card.attempts, agents: [] });
  for (const s of seats) {
    const agent = { id: s.id, role: s.role, label: roleName(s.role) + (s.branch ? ' · ' + s.branch : ''),
      meta: s.project === local ? (s.closed ? 'closed route' : '') : 'child ' + s.project.slice(11, 17) };
    if (!s.strategy) { family.push(agent); continue; }
    const key = s.project === local ? s.strategy : s.project + '/' + s.strategy;
    if (!routes.has(key)) routes.set(key, { id: key, tag: s.strategy, child: true, status: s.closed ? 'closed' : '',
      name: 'Child project ' + s.project.slice(11, 17) + ' · ' + s.strategy, agents: [] });
    routes.get(key)!.agents.push(agent);
  }
  return { routes: [...routes.values()].filter(r => r.agents.length), family };
}

function Stepper({ value, set, min, max, label }: { value: number; set: (n: number) => void; min: number; max: number; label: string }) {
  return <span className="dx-step" role="group" aria-label={label}>
    <button type="button" className="btn-pill" aria-label={'Fewer ' + label} disabled={value <= min} onClick={() => set(value - 1)}>−</button>
    <b className="mono">{value}</b>
    <button type="button" className="btn-pill" aria-label={'More ' + label} disabled={value >= max} onClick={() => set(value + 1)}>+</button>
  </span>;
}

/** Interview, Pollinate and Seminar: discussions the Orchestrator runs on request. */
export function Discuss({ project, route }: { project: any; route?: { id: string; title?: string } }) {
  const [mode, setMode] = useState<Mode>('interview');
  const [interviewees, setInterviewees] = useState<string[]>(['teacher']);
  const [group, setGroup] = useState<string[]>([]);
  const [random, setRandom] = useState(true);
  const [size, setSize] = useState(3);
  const [panel, setPanel] = useState<string[]>([]);
  const [roster, setRoster] = useState<{ local: string; seats: Seat[] } | null | 'error'>(null);
  const [question, setQuestion] = useState('');
  const [about, setAbout] = useState(false);
  const [busy, setBusy] = useState(false);
  const pill = useSlidingPill(mode);
  const all = useMemo(() => guests(project), [project]);
  const map = useAgentMap(project, h => NOT_A_GUEST.has(h));
  const help = MODES.find(m => m.id === mode)!.help.replace('LEAD', lead());
  // Who could speak changes as work lands; read it when the seminar tab opens.
  useEffect(() => {
    if (mode !== 'seminar') return;
    let live = true;
    setRoster(null);
    api.seminarRoster(project.meta.id).then(r => live && setRoster(r), () => live && setRoster('error'));
    return () => { live = false; };
  }, [mode, project.meta.id]);
  const seats: Seat[] = roster && roster !== 'error' ? roster.seats : [];
  const seatList = useMemo(() => seatGuests(seats, roster && roster !== 'error' ? roster.local : ''), [roster]);
  const seatAtlas = useMemo(() => roster && roster !== 'error' ? seatMap(seats, roster.local, project?.routes?.cards || []) : null, [roster, project?.routes?.cards]);
  const speakers = new Set(seats.filter(s => panel.includes(s.id) || panel.includes(s.role)).map(s => s.id)).size;

  const at = (hs: string[]) => hs.map(h => '@' + h).join(' ');
  const plan = (() => {
    if (mode === 'interview') return { ok: interviewees.length > 0, calls: interviewees.length,
      head: '/interview ' + at(interviewees) };
    if (mode === 'pollinate') return random
      ? { ok: true, calls: size + 1, head: '/pollinate ' + size }
      : { ok: group.length >= 2, calls: group.length + 1, head: '/pollinate ' + at(group) };
    return { ok: speakers >= 2, calls: 3 * speakers + 1, head: '/seminar ' + at(panel) };
  })();
  const text = question.trim();
  const ready = plan.ok && (mode === 'pollinate' || !!text) && !busy;
  const cost = !plan.ok ? '' : mode === 'seminar'
    ? (speakers ? `${speakers} ${speakers === 1 ? 'speaker' : 'speakers'} · up to ${plan.calls} calls` : 'Three calls per speaker, plus one summary')
    : `${plan.calls} ${plan.calls === 1 ? 'call' : 'calls'}`;

  const start = async () => {
    if (!ready) return;
    const topic = about && route ? `About ${route.id}${route.title ? ' (' + route.title + ')' : ''}` + (text ? ': ' + text : '') : text;
    setBusy(true);
    try {
      const res: any = await api.askBoard(project.meta.id, [plan.head, topic].filter(Boolean).join(' '), { to: ['strategist'] });
      setQuestion('');
      toast.success(MODES.find(m => m.id === mode)!.label + (res?.mode === 'queued' ? ' queued' : ' started'), {
        description: res?.mode === 'queued' ? 'It runs when you start or continue this project.' : 'Replies appear on the Board.' });
    } catch (e: any) {
      toast.error('Could not start the ' + mode, { description: e.message });
    } finally {
      setBusy(false);
    }
  };

  return <details className="card dx" style={{ padding: 16, marginBottom: 12 }}>
    <summary style={{ cursor: 'pointer' }}><strong>Discuss</strong> <span className="muted"> / Interview, pollinate or hold a seminar</span></summary>
    <div className="dx-body">
      <div className="seg-track" ref={pill}>
        {MODES.map(m => <button key={m.id} type="button" className={mode === m.id ? 'on' : undefined}
          onClick={() => setMode(m.id)}>{m.label}</button>)}
      </div>
      <p className="muted dx-help">{help}</p>

      {mode === 'interview' && <div className="dx-row"><span className="sub-cap">Who</span>
        <AgentPicker options={all} map={map} chosen={interviewees} setChosen={setInterviewees} start={route?.id}
          need={interviewees.length ? undefined : 'Choose at least one agent.'} /></div>}

      {mode === 'pollinate' && <div className="dx-row"><span className="sub-cap">Who with whom</span>
        <div className="dx-col">
          <div className="seg-track dx-small">
            <button type="button" className={random ? 'on' : undefined} onClick={() => setRandom(true)}>Random group</button>
            <button type="button" className={!random ? 'on' : undefined} onClick={() => setRandom(false)}>Chosen agents</button>
          </div>
          {random
            ? <span className="dx-inline"><Stepper value={size} set={setSize} min={2} max={8} label="participants" />
                <span className="muted">agents drawn from the roles and current assignments</span></span>
            : <AgentPicker options={all} map={map} chosen={group} setChosen={setGroup} start={route?.id}
                need={group.length < 2 ? 'Choose at least two agents.' : undefined} />}
        </div></div>}

      {mode === 'seminar' && <div className="dx-row"><span className="sub-cap">Who</span>
        {roster === null ? <span className="muted">Reading who has work to present…</span>
          : roster === 'error' ? <span className="muted">Could not read the seminar roster.</span>
          : seats.length < 2 ? <span className="muted">Fewer than two agents have new work to present.</span>
          : <AgentPicker options={seatList} map={seatAtlas} chosen={panel} setChosen={setPanel} start={route?.id}
              need={speakers < 2 ? `Choose at least two of the ${seats.length} agents with work to present.` : undefined} />}
      </div>}

      <label className="dx-row dx-q"><span className="sub-cap">{mode === 'pollinate' ? 'Topic (optional)' : mode === 'seminar' ? 'Topic' : 'Question'}</span>
        <textarea rows={2} value={question} onChange={e => setQuestion(e.currentTarget.value)}
          placeholder={mode === 'pollinate' ? 'Leave blank to let the agents choose what to share.' : mode === 'seminar' ? 'What should the family examine together?' : 'What should they answer?'}
          onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void start(); }} />
      </label>

      <div className="dx-foot">
        {route && <button type="button" className={'btn-pill' + (about ? ' accent' : '')} aria-pressed={about}
          onClick={() => setAbout(!about)} title="Include this route in the discussion">About {route.id}</button>}
        <span className="muted">{cost}</span>
        <button type="button" className="btn-pill primary" disabled={!ready} onClick={() => void start()}>
          {busy ? 'Starting…' : 'Start ' + mode}</button>
      </div>
    </div>
  </details>;
}
