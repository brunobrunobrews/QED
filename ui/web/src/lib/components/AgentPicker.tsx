import { useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { createPortal } from 'react-dom';
import { api, type MapAgent } from '../api';
import { roleName } from '../roles';
import './agentPicker.css';

/** Pick agents anywhere: chips in speaking order, an @ search field, and a
 *  "Select on map" dialog that shows the routes around the theorem. Click a route
 *  to fan out the agents that worked on it, then click the agents you want.
 *
 *    <AgentPicker options={…} map={useAgentMap(project)} chosen={ids} setChosen={…} />
 */

export type Stage = 'Plan' | 'Prove' | 'Check' | 'Judge';
const STAGES: Stage[] = ['Plan', 'Prove', 'Check', 'Judge'];
const STAGE_OF: Record<string, Stage> = {
  cartographer: 'Plan', decomposer: 'Plan', literature_survey: 'Plan',
  key_prover: 'Prove', detail_prover: 'Prove', single_prover: 'Prove', loose_prover: 'Prove', researcher: 'Prove',
  strategy_judge: 'Judge', connector: 'Judge', teacher: 'Judge', adversarial: 'Judge',
};
export const stageOf = (role: string): Stage => role.startsWith('strategist') ? 'Plan' : STAGE_OF[role] || 'Check';

/** One choosable agent on the map. `id` is what `chosen` holds. */
export type PickAgent = { id: string; role: string; label: string; meta?: string };
/** `tag` is the hub's short text (default `id`); a `child` route belongs to a child project and is drawn dashed. */
export type PickRoute = { id: string; name: string; status: string; attempts?: number[]; agents: PickAgent[]; tag?: string; child?: boolean };
export type AgentMap = { routes: PickRoute[]; family: PickAgent[] };
/** One entry of the @ search; `group` heads its section. */
export type PickOption = { id: string; label: string; desc?: string; group: string };

const TONE: Record<string, string> = { active: 'ok', succeeded: 'ok', blocked: 'warn', paused: 'warn', refuted: 'bad', failed: 'bad', abandoned: 'bad' };
const INK: Record<Stage, string> = { Plan: 'var(--accent-text)', Prove: 'var(--ok)', Check: 'var(--warn)', Judge: 'var(--text-muted)' };
const INITIALS: Record<string, string> = {
  key_prover: 'KP', detail_prover: 'DP', single_prover: 'SP', decomposer: 'De', regulator: 'Re', strategy_judge: 'Ju',
  cartographer: 'Ca', connector: 'Co', teacher: 'Te', extractor: 'Ex', lemma_verifier: 'LV', strategist: 'Or',
  structural_verifier: 'SV', detailed_verifier: 'DV', escalated_verifier: 'EV', adversarial: 'Ad',
};
const initials = (role: string) => INITIALS[role] || (/^strategist_(\d)$/.exec(role)?.[1] ? 'S' + role.slice(-1) : role.slice(0, 2));

/** A prover's assignment within its route: the route already names the attempt. */
function shortLabel(id: string) {
  const m = id.match(/^(.+)_a\d+_r(\d+)_p(\d+)$/);
  return m ? `${roleName(m[1])} · revision ${m[2]}` : roleName(id);
}

/** The routes of this project and who worked on each, for interviews and pollination. */
export function useAgentMap(project: any, exclude: (handle: string) => boolean = () => false): AgentMap | null {
  const [raw, setRaw] = useState<{ routes: Record<string, MapAgent[]>; family: MapAgent[] } | null>(null);
  const id = project?.meta?.id;
  const runs = (project?.routes?.cards || []).length;
  useEffect(() => {
    if (!id) return;
    let live = true;
    api.agentMap(id).then(r => live && setRaw(r), () => live && setRaw({ routes: {}, family: [] }));
    return () => { live = false; };
  }, [id, runs]);
  return useMemo(() => {
    if (!raw) return null;
    const pick = (a: MapAgent): PickAgent => ({ id: a.handle, role: a.role, label: shortLabel(a.handle),
      meta: a.calls ? `${a.calls} ${a.calls === 1 ? 'call' : 'calls'}` : a.proposed ? 'proposed it' : '' });
    const keep = (a: MapAgent) => !exclude(a.handle);
    return {
      routes: (project?.routes?.cards || []).map((c: any) => ({ id: c.id, name: c.name, status: c.status,
        attempts: c.attempts, agents: (raw.routes[c.id] || []).filter(keep).map(pick) })),
      family: raw.family.filter(keep).map(pick),
    };
  }, [raw, project?.routes?.cards]);
}

/** Close on Escape or a press outside `ref`. */
function useDismiss(close: () => void, ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) close(); };
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', key, true);
    return () => { document.removeEventListener('pointerdown', away); document.removeEventListener('keydown', key, true); };
  }, [close, ref]);
}

const toggle = (chosen: string[], id: string) => chosen.includes(id) ? chosen.filter(x => x !== id) : [...chosen, id];
const press = (fn: () => void) => (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fn(); } };

const W = 640, H = 460, CX = W / 2, CY = H / 2 + 6;

/** The strategy map as a dialog. Routes ring the theorem; the focused one fans out its agents. */
export function AgentMapDialog({ map, chosen, setChosen, start, close, label, single = false }: {
  map: AgentMap; chosen: string[]; setChosen: (next: string[]) => void; start?: string; close: () => void; label: (id: string) => string;
  /** One recipient (the Board): picking an agent chooses it and closes the map. */
  single?: boolean;
}) {
  const first = map.routes.find(r => r.id === start) || map.routes.find(r => r.status === 'active' && r.agents.length)
    || map.routes.find(r => r.agents.length);
  const [focus, setFocus] = useState<string>(first?.id || 'family');
  const [hover, setHover] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useDismiss(close, box);
  useEffect(() => { box.current?.focus(); }, []);

  const route = map.routes.find(r => r.id === focus);
  const agents = route ? route.agents : map.family;
  const n = Math.max(map.routes.length, 1);
  const grow = Math.min(1.3, 1 + Math.max(0, n - 10) * 0.025);
  const hubs = map.routes.map((r, i) => {
    const t = (i / n) * Math.PI * 2 - Math.PI / 2;
    return { r, t, x: CX + Math.cos(t) * 185 * grow, y: CY + Math.sin(t) * 122 * grow };
  });
  const FAM = { x: 70, y: H - 46, t: -Math.PI / 4 };
  const hub = hubs.find(h => h.r.id === focus) || FAM;
  // Fan the agents outward from the theorem, around their route.
  const spread = Math.min(Math.PI * 1.45, 0.4 * agents.length);
  const dots = agents.map((a, i) => {
    const t = hub.t + (agents.length > 1 ? (i / (agents.length - 1) - 0.5) * spread : 0);
    const r = 62 + (i % 2) * 28;
    return { a, x: hub.x + Math.cos(t) * r, y: hub.y + Math.sin(t) * r };
  });
  // A single recipient shows no per-route tallies: a role like the Orchestrator sits on every route.
  const picked = (list: PickAgent[]) => single ? 0 : list.filter(a => chosen.includes(a.id)).length;

  return createPortal(<div className="amap-layer">
    <div className="amap-scrim" />
    <div className="amap" role="dialog" aria-modal="true" aria-label="Choose agents on the strategy map" ref={box} tabIndex={-1}>
      <header className="amap-head">
        <strong>{single ? 'Choose a recipient' : 'Choose agents'}</strong>
        <span className="muted">{single ? 'Click a route, then the agent to message.' : 'Click a route, then the agents you want. Click again to remove.'}</span>
        <button type="button" className="btn-icon" aria-label="Close" onClick={close}>×</button>
      </header>
      <div className="amap-body">
        <svg viewBox={`0 0 ${W} ${H}`} className="amap-map" role="group" aria-label="Strategy map">
          {hubs.map(h => <line key={h.r.id} x1={CX} y1={CY} x2={h.x} y2={h.y} className="amap-spoke" />)}
          <circle cx={CX} cy={CY} r={9} className="amap-theorem" />
          <text x={CX} y={CY + 24} className="amap-label">Theorem</text>
          {hubs.map(h => {
            const on = h.r.id === focus;
            const count = picked(h.r.agents);
            return <g key={h.r.id} className={'amap-hub ' + (TONE[h.r.status] || '') + (h.r.child ? ' child' : '') + (on ? ' on' : '')} tabIndex={0} role="button"
              aria-pressed={on} aria-label={`${h.r.id}: ${h.r.name}`} onClick={() => setFocus(h.r.id)} onKeyDown={press(() => setFocus(h.r.id))}>
              <circle cx={h.x} cy={h.y} r={on ? 17 : 13} />
              <text x={h.x} y={h.y + 4} className="amap-label strong">{h.r.tag || h.r.id}</text>
              {count > 0 && <text x={h.x + 16} y={h.y - 13} className="amap-count">{count}</text>}
              <title>{h.r.name.startsWith('Child') ? h.r.name : h.r.id + ' · ' + h.r.name}</title>
            </g>;
          })}
          {map.family.length > 0 && <g className={'amap-hub' + (focus === 'family' ? ' on' : '')} tabIndex={0} role="button"
            aria-pressed={focus === 'family'} aria-label="Agents that serve every route" onClick={() => setFocus('family')} onKeyDown={press(() => setFocus('family'))}>
            <rect x={FAM.x - 36} y={FAM.y - 12} width={72} height={24} rx={12} />
            <text x={FAM.x} y={FAM.y + 4} className="amap-label strong">Family</text>
            {picked(map.family) > 0 && <text x={FAM.x + 38} y={FAM.y - 10} className="amap-count">{picked(map.family)}</text>}
          </g>}
          {dots.map(({ a, x, y }, i) => {
            const on = chosen.includes(a.id);
            return <g key={focus + a.id} className={'amap-dot' + (on ? ' on' : '') + (hover === a.id ? ' hot' : '')}
              style={{ ['--fx' as string]: `${hub.x - x}px`, ['--fy' as string]: `${hub.y - y}px`, animationDelay: i * 14 + 'ms' }}
              tabIndex={0} role="checkbox" aria-checked={on} aria-label={a.label}
              onClick={() => setChosen(toggle(chosen, a.id))} onKeyDown={press(() => setChosen(toggle(chosen, a.id)))}
              onMouseEnter={() => setHover(a.id)} onMouseLeave={() => setHover(null)}>
              <line x1={hub.x} y1={hub.y} x2={x} y2={y} />
              <circle cx={x} cy={y} r={13} style={{ stroke: INK[stageOf(a.role)] }} />
              <text x={x} y={y + 3.5} className="amap-initial">{on ? chosen.indexOf(a.id) + 1 : initials(a.role)}</text>
              <title>{a.label} · {stageOf(a.role)}</title>
            </g>;
          })}
        </svg>
        <aside className="amap-side">
          {route ? <>
            <div className="amap-route">{route.status && <span className={'badge ' + (TONE[route.status] || '')}>{route.status}</span>}
              <b>{route.tag || route.id}</b>{route.attempts?.length ? <span className="muted"> · attempt {route.attempts.join(', ')}</span> : null}</div>
            <p className="amap-name">{route.name}</p>
          </> : <><div className="amap-route"><b>Family-wide</b></div><p className="amap-name">Agents whose work served no single route.</p></>}
          {!agents.length && <p className="muted">No agent has worked on this route yet.</p>}
          {STAGES.map(s => {
            const rows = agents.filter(a => stageOf(a.role) === s);
            if (!rows.length) return null;
            return <div key={s} className="amap-stage">
              <div className="sub-cap" style={{ color: INK[s] }}>{s}</div>
              {rows.map(a => <label key={a.id} className={'amap-row' + (hover === a.id ? ' hot' : '')}
                onMouseEnter={() => setHover(a.id)} onMouseLeave={() => setHover(null)}>
                <input type="checkbox" checked={chosen.includes(a.id)} onChange={() => setChosen(toggle(chosen, a.id))} />
                <span>{a.label}</span><span className="muted">{a.meta}</span>
              </label>)}
            </div>;
          })}
        </aside>
      </div>
      <footer className="amap-foot">
        <span className="apick">{single ? null : <Chips chosen={chosen} setChosen={setChosen} label={label} />}</span>
        <button type="button" className="btn-pill primary" onClick={close}>{single ? 'Cancel' : 'Done'}</button>
      </footer>
    </div>
  </div>, document.body);
}

function Chips({ chosen, setChosen, label }: { chosen: string[]; setChosen: (next: string[]) => void; label: (id: string) => string }) {
  return <>{chosen.map((id, i) => <span key={id} className="apick-chip">
    <span className="apick-order">{i + 1}</span>{label(id)}
    <button type="button" aria-label={'Remove ' + label(id)} onClick={() => setChosen(chosen.filter(x => x !== id))}>×</button>
  </span>)}</>;
}

const words = (q: string) => q.toLowerCase().replace(/^@/, '').split(/\s+/).filter(Boolean);

/** Chips, an @ search, and the map. `options` feed the search; `map` the dialog (null while loading). */
export function AgentPicker({ options, map, chosen, setChosen, need, start }: {
  options: PickOption[]; map: AgentMap | null; chosen: string[]; setChosen: (next: string[]) => void; need?: string; start?: string;
}) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [active, setActive] = useState(0);
  const [typing, setTyping] = useState(false);
  const button = useRef<HTMLButtonElement>(null);

  // The search knows every option plus every agent on the map, under its route.
  const all = useMemo(() => {
    const seen = new Set(options.map(o => o.id));
    const extra: PickOption[] = [];
    for (const r of map?.routes || []) for (const a of r.agents) {
      if (!seen.has(a.id)) { seen.add(a.id); extra.push({ id: a.id, label: roleName(a.id, r.id), desc: r.id, group: 'On the map' }); }
    }
    for (const a of map?.family || []) if (!seen.has(a.id)) { seen.add(a.id); extra.push({ id: a.id, label: a.label, group: 'On the map' }); }
    return [...options, ...extra];
  }, [options, map]);
  const label = (id: string) => all.find(o => o.id === id)?.label || roleName(id);
  const routesOf = (id: string) => (map?.routes || []).filter(r => r.agents.some(a => a.id === id)).map(r => r.id);
  const hits = typing ? all.filter(o => !chosen.includes(o.id)
    && words(text).every(w => [o.id, o.label, o.desc || '', o.group, ...routesOf(o.id)].join(' ').toLowerCase().includes(w))).slice(0, 8) : [];
  const at = Math.min(active, hits.length - 1);
  const add = (id: string) => { setChosen([...chosen, id]); setText(''); setActive(0); };

  return <div className="apick">
    <Chips chosen={chosen} setChosen={setChosen} label={label} />
    <span className="apick-search">
      <input value={text} placeholder="@ name or route" aria-label="Add an agent by name or route" role="combobox"
        aria-expanded={hits.length > 0} aria-autocomplete="list"
        onFocus={() => setTyping(true)} onBlur={() => setTyping(false)}
        onChange={e => { setText(e.currentTarget.value); setActive(0); setTyping(true); }}
        onKeyDown={e => {
          if (e.key === 'Backspace' && !text && chosen.length) setChosen(chosen.slice(0, -1));
          if (e.key === 'Escape') { setText(''); setTyping(false); }
          if (!hits.length) return;
          if (e.key === 'ArrowDown') { e.preventDefault(); setActive((at + 1) % hits.length); }
          else if (e.key === 'ArrowUp') { e.preventDefault(); setActive((at - 1 + hits.length) % hits.length); }
          else if (e.key === 'Enter' || e.key === 'Tab') { if (text || e.key === 'Enter') { e.preventDefault(); add(hits[at].id); } }
        }} />
      {hits.length > 0 && <div className="apick-list" role="listbox">
        {hits.map((o, i) => <button key={o.id} type="button" role="option" aria-selected={i === at} className={i === at ? 'on' : undefined}
          onMouseDown={e => e.preventDefault()} onMouseEnter={() => setActive(i)} onClick={() => add(o.id)}>
          <b>{o.label}</b><span className="muted">{[o.desc, o.group].filter(Boolean).join(' · ')}</span>
        </button>)}
      </div>}
    </span>
    <button type="button" className="btn-pill" ref={button} aria-haspopup="dialog" disabled={!map || (!map.routes.length && !map.family.length)}
      onClick={() => setOpen(true)} title={map ? undefined : 'Reading who worked on each route…'}>Select on map</button>
    {need && <span className="muted">{need}</span>}
    {open && map && <AgentMapDialog map={map} chosen={chosen} setChosen={setChosen} start={start} label={label}
      close={() => { setOpen(false); button.current?.focus(); }} />}
  </div>;
}
