import { useEffect, useMemo, useRef, useState } from 'react';
import { handleOf, publicHandle, roleName } from '../roles';
import { AgentMapDialog, type AgentMap } from './AgentPicker';
import './recipientPicker.css';

/** A group reaches several roles, a role its active agents, an agent one exact assignment. */
export type RecipientKind = 'role' | 'agent' | 'group';

export interface Recipient {
  handle: string;
  label: string;
  desc: string;
  kind: RecipientKind;
  state?: string;
}

export interface Mention {
  name: string;
  desc: string;
  kind?: RecipientKind;
  strategy?: string | null;
}

const ADDRESS = /_(?:a\d+_r\d+_p\d+|j\d+(?:_b\d+)?)$/;
const STATES = new Set(['working now', 'earlier work', 'not started']);

export function kindOf(handle: string, kind?: RecipientKind): RecipientKind {
  if (kind) return kind;
  if (ADDRESS.test(handle)) return 'agent';
  return ['all', 'architect', 'provers', 'verifiers', 'worker'].includes(handle) ? 'group' : 'role';
}

/** Split an assignment description into its state and the part the label does not already say. */
function agentTask(desc: string, strategy?: string | null) {
  const parts = desc.split(' · ');
  const state = STATES.has(parts[0]) ? parts.shift() : undefined;
  const task = parts.filter((p) => p !== strategy && p !== 'route ' + strategy && !/^attempt \d+, revision \d+, proof \d+$/.test(p)
    && !/^Orchestrator action \d+/.test(p)).join(' · ');
  return { state, task: task || desc };
}

/** Fixed targets first, then every role, agent and group the project knows, once each. */
export function recipientOptions(base: { handle: string; label?: string; desc: string }[], mentions: Mention[] = []): Recipient[] {
  const seen = new Set<string>();
  const out: Recipient[] = [];
  const add = (handle: string, desc: string, kind?: RecipientKind, strategy?: string | null, label?: string) => {
    if (seen.has(handle) || handle === 'human') return;
    seen.add(handle);
    const k = kindOf(handle, kind);
    if (k === 'agent') {
      const { state, task } = agentTask(desc, strategy);
      out.push({ handle, label: roleName(handle, strategy ?? undefined), desc: task, kind: k, state });
    } else {
      out.push({ handle, label: label && !label.startsWith('@') ? label : roleName(handle), desc, kind: k });
    }
  };
  for (const t of base) add(t.handle, t.desc, undefined, undefined, t.label);
  for (const m of mentions) add(handleOf(m.name), m.desc, m.kind, m.strategy);
  return out;
}

const SECTIONS: { kind: RecipientKind; title: string; hint: string }[] = [
  { kind: 'role', title: 'Roles', hint: 'all active agents, or one if idle' },
  { kind: 'agent', title: 'Agents', hint: 'one exact assignment' },
  { kind: 'group', title: 'Groups', hint: 'several roles at once' },
];

interface Props {
  options: Recipient[];
  value: string;
  onChange: (handle: string) => void;
  /** Theme hook for names (e.g. EVA's display text). */
  display?: (text: string) => string;
  /** The strategy map (see useAgentMap); shows a "Map" button that picks an agent per route. */
  map?: AgentMap | null;
}

export function RecipientPicker({ options, value, onChange, display = (s) => s, map }: Props) {
  const [open, setOpen] = useState(false);
  const [mapOpen, setMapOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [sel, setSel] = useState(0);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const current = options.find((o) => o.handle === value)
    ?? { handle: value, label: roleName(value), desc: '', kind: kindOf(value) };

  const groups = useMemo(() => {
    const q = query.trim().toLowerCase().replace(/^@/, '');
    const hit = (o: Recipient) => !q || [o.handle, publicHandle(o.handle), o.label, o.desc]
      .some((s) => s.toLowerCase().includes(q));
    return SECTIONS.map((s) => ({ ...s, items: options.filter((o) => o.kind === s.kind && hit(o)) }))
      .filter((s) => s.items.length);
  }, [options, query]);
  const flat = useMemo(() => groups.flatMap((g) => g.items), [groups]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener('mousedown', close);
    return () => window.removeEventListener('mousedown', close);
  }, [open]);

  useEffect(() => {
    listRef.current?.querySelector('[data-on="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [sel, open]);

  const show = () => {
    setQuery('');
    const ordered = SECTIONS.flatMap((s) => options.filter((o) => o.kind === s.kind));
    setSel(Math.max(0, ordered.findIndex((o) => o.handle === value)));
    setOpen(true);
  };
  const pick = (o: Recipient | undefined) => {
    if (!o) return;
    onChange(o.handle);
    setOpen(false);
  };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const step = e.key === 'ArrowDown' ? 1 : -1;
      setSel((i) => (i + step + flat.length) % Math.max(1, flat.length));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      pick(flat[sel]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
    }
  };

  let index = -1;
  return (
    <div className="rpick" ref={rootRef}>
      <div className="rpick-row">
      <button
        type="button"
        className="rpick-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="Recipient"
        onClick={() => (open ? setOpen(false) : show())}
      >
        <span className={`rpick-kind k-${current.kind}`}>{current.kind}</span>
        <span className="rpick-who">
          <span className="rpick-name">{display(current.label)}</span>
          <span className="rpick-desc">{display(current.desc || '@' + publicHandle(current.handle))}</span>
        </span>
        <span className="rpick-caret" aria-hidden>▾</span>
      </button>
      {map !== undefined ? (
        <button
          type="button"
          className="btn-pill rpick-map"
          disabled={!map}
          title="Pick an agent by route on the strategy map"
          onClick={() => { setOpen(false); setMapOpen(true); }}
        >
          Select on map
        </button>
      ) : null}
      </div>
      {mapOpen && map ? (
        <AgentMapDialog
          single
          map={map}
          chosen={[value]}
          start={map.routes.find((r) => r.agents.some((a) => a.id === value))?.id}
          label={(id) => display(options.find((o) => o.handle === id)?.label ?? roleName(id))}
          setChosen={(next) => {
            const added = next.find((id) => id !== value);
            if (added) onChange(added);
            setMapOpen(false);
          }}
          close={() => setMapOpen(false)}
        />
      ) : null}
      {open ? (
        <div className="rpick-pop" onKeyDown={onKey}>
          <input
            autoFocus
            className="rpick-search"
            placeholder="Search roles, agents or tasks…"
            value={query}
            onChange={(e) => {
              setQuery(e.currentTarget.value);
              setSel(0);
            }}
          />
          <div className="rpick-list" role="listbox" ref={listRef}>
            {groups.map((g) => (
              <div key={g.kind} className="rpick-sec">
                <div className="rpick-sec-head">
                  {g.title} <span>· {g.hint}</span>
                </div>
                {g.items.map((o) => {
                  index += 1;
                  const i = index;
                  return (
                    <button
                      key={o.handle}
                      type="button"
                      role="option"
                      aria-selected={o.handle === value}
                      data-on={i === sel}
                      className="rpick-opt"
                      onMouseEnter={() => setSel(i)}
                      onClick={() => pick(o)}
                    >
                      <span className="rpick-line">
                        <span className="rpick-name">{display(o.label)}</span>
                        <span className="rpick-handle">@{publicHandle(o.handle)}</span>
                        {o.state ? <span className={`rpick-state s-${o.state.replace(' ', '-')}`}>{o.state}</span> : null}
                      </span>
                      <span className="rpick-desc">{display(o.desc)}</span>
                    </button>
                  );
                })}
              </div>
            ))}
            {!flat.length ? <div className="rpick-empty">No role or agent matches.</div> : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}
