import { MethodologistActivity } from '../components/MethodologistActivity';
import { OrchestratorActivity } from '../components/OrchestratorActivity';
import { currentCall } from '../activitySelection';
import { StageBar, currentStage, projectStages } from '../components/StageBar';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { CopyPill } from '../components/CopyPill';
import { FlowCanvasSkeleton } from '../components/Skeleton';
import { api } from '../api';
import { useSkin } from '../skin';
import { roleName, publicHandle } from '../roles';

// The flow canvas loads on demand: it brings its own renderer and layout library.
const loadRunFlow = () => import('../components/RunFlow');
const RunFlow = lazy(loadRunFlow);
// Fetch the flow's code once the app is idle, so Activity doesn't wait on a busy server.
if (typeof window !== 'undefined') {
  const idle = (window as any).requestIdleCallback ?? ((cb: () => void) => setTimeout(cb, 2000));
  idle(() => { loadRunFlow().catch(() => {}); });
}

/**
 * Full screen for one element: the browser's full-screen mode where allowed, else the
 * element fills the window (`is-full`). Esc leaves either.
 */
function useFullScreen(ref: React.RefObject<HTMLElement | null>) {
  const [full, setFull] = useState(false);
  const [fallback, setFallback] = useState(false);
  useEffect(() => {
    const sync = () => {
      const on = document.fullscreenElement === ref.current && !!ref.current;
      setFull(on);
      if (on) setFallback(false);
    };
    document.addEventListener('fullscreenchange', sync);
    return () => document.removeEventListener('fullscreenchange', sync);
  }, [ref]);
  useEffect(() => {
    if (!fallback) return;
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setFallback(false); };
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [fallback]);
  const toggle = async () => {
    const el = ref.current;
    if (!el) return;
    if (full) return void document.exitFullscreen().catch(() => {});
    if (fallback) return setFallback(false);
    if (!el.requestFullscreen) return setFallback(true);
    // Some embedded browsers neither grant nor refuse the request: fill the window
    // unless full screen has begun shortly after asking.
    const timer = setTimeout(() => { if (document.fullscreenElement !== el) setFallback(true); }, 500);
    try {
      await el.requestFullscreen();
    } catch {
      clearTimeout(timer);
      setFallback(true);
    }
  };
  return { on: full || fallback, fallback, toggle };
}

/** Latches true once the element enters view while enabled, so scrolling away doesn't tear down and replay the flow. */
function useOnScreen<T extends Element>(enabled: boolean) {
  const ref = useRef<T>(null);
  const [seen, setSeen] = useState(false);
  useEffect(() => {
    if (!enabled) { setSeen(false); return; }
    const el = ref.current;
    if (!el || seen) return;
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { setSeen(true); io.disconnect(); }
    }, { rootMargin: '120px' });
    io.observe(el);
    return () => io.disconnect();
  }, [enabled, seen]);
  return [ref, seen] as const;
}

interface ActivityViewProps {
  projectId: string;
  activity: any;
  /** Open the board conversation of a role (used by skins with clickable agent panels). */
  onConnect?: (role: string) => void;
  /** The project, for the stage bar shown above the flow in full screen. */
  project?: any;
}

function fmtDur(s: number): string {
  const n = Math.max(0, Math.round(s || 0));
  if (n < 60) return `${n}s`;
  if (n < 3600) return `${Math.floor(n / 60)}m ${String(n % 60).padStart(2, '0')}s`;
  return `${Math.floor(n / 3600)}h ${Math.floor((n % 3600) / 60)}m`;
}

function shortRole(name: string): string {
  const n = (name || '').toLowerCase();
  if (n.includes('literature')) return 'Lit';
  if (n.includes('strategy judge')) return 'Judge';
  if (n.includes('strategist')) return 'Strat';
  if (n.includes('decompos')) return 'Plan';
  if (n.includes('key prover')) return 'Key';
  if (n.includes('prover')) return 'Prove';
  if (n.includes('structural')) return 'Struct';
  if (n.includes('detailed')) return 'Detail';
  if (n.includes('verif')) return 'Verify';
  if (n.includes('regulat')) return 'Reg';
  if (n.includes('writeup') || n.includes('polish')) return 'Write';
  return (name || '').slice(0, 5);
}

/** Who is working now in one role: each active agent with its assignment. */
function RoleAgents({ row, close }: { row: any; close: () => void }) {
  const active: any[] = row.active ?? [];
  const total = row.agents ?? 0;
  return (
    <section className="role-agents card" aria-label={`${row.name} agents`}>
      <div className="ra-head">
        <span className="rc-dot" style={{ background: row.color }} />
        <strong>{row.name}</strong>
        <span className="muted">
          {active.length ? `${active.length} working now` : 'none working now'} · {total} {total === 1 ? 'agent' : 'agents'} in total
        </span>
        <button type="button" className="btn-icon" aria-label="Close" onClick={close}>×</button>
      </div>
      {!active.length ? (
        <p className="muted ra-empty">No {row.name} agent is working right now.</p>
      ) : (
        active.map((a, i) => (
          <div key={(a.call || '') + i} className="ra-row">
            <div className="ra-line">
              <strong>{a.handle && a.handle !== row.role ? roleName(a.handle) : row.name}</strong>
              {a.handle && a.handle !== row.role ? <span className="mono muted">@{publicHandle(a.handle)}</span> : null}
              <span className="badge accent">{a.assignmentLabel || a.mode}</span>
              {a.waiting_until && <span className="badge warn">Waiting for quota</span>}
              <span className="mono muted ra-meta">
                {[a.model, a.effort].filter(Boolean).join(' ')} · {fmtDur(a.elapsed)}
              </span>
            </div>
            {a.task ? <div className="ra-task">{a.task}</div> : null}
            {a.subject ? <div className="ra-subject">{a.subject}</div> : null}
          </div>
        ))
      )}
    </section>
  );
}

function RoleGrid({ agents }: { agents: any[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const hasActive = agents.some((a) => a.active?.length && !a.waiting);
  return (
    <>
      <div className={`role-grid${hasActive ? ' has-active' : ''}`}>
        {agents.map((a) => {
          const waiting = !!a.waiting;
          const on = a.active?.length > 0 && !waiting;
          const total = a.agents ?? 0;
          return [
            <button
              type="button"
              key={a.name}
              aria-expanded={open === a.role}
              onClick={() => setOpen(open === a.role ? null : a.role)}
              className={`role-card card${on ? ' on' : ''}${open === a.role ? ' picked' : ''}${!on && !waiting && a.calls === 0 ? ' unused' : ''}`}
            >
              <div className="rc-h">
                <span className="rc-dot" style={{ background: waiting ? 'var(--warn)' : a.color }} />
                <span className="rc-name-act">{a.name}</span>
                <span className="mono rc-cnt" title={`${total} ${total === 1 ? 'agent' : 'agents'} with this role · ${a.calls} calls`}>
                  {total}
                </span>
              </div>
              <div className="rc-now">
                {on ? (
                  <>
                    <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} />
                    <span className="live-txt">
                      {a.active.length > 1 ? `${a.active.length} working · ` : ''}{a.now_text} · <b>{a.now_elapsed}</b>
                    </span>
                  </>
                ) : waiting ? (
                  <span className="badge warn">
                    <i />
                    {a.now_text || `Quota wait until ${a.waiting_until}`}
                  </span>
                ) : a.disabled ? (
                  <span className="muted" title={a.now_text || undefined}>Off in settings</span>
                ) : a.now_text ? (
                  <span className="muted">
                    {a.now_text} · {a.now_elapsed}
                  </span>
                ) : (
                  <span className="dim">idle</span>
                )}
              </div>
              <div className="rc-foot mono">
                <span>{a.model || '—'}</span>
                <span>{a.elapsed_text}</span>
              </div>
            </button>,
            open === a.role ? <RoleAgents key={'agents-' + a.role} row={a} close={() => setOpen(null)} /> : null,
          ];
        })}
      </div>
    </>
  );
}

export function ActivityView({ projectId, activity, onConnect = () => {}, project }: ActivityViewProps) {
  const [selection, setSelection] = useState<{
    projectId: string; branch: string; call: string; start: number;
  } | null>(null);
  const [lookupQuery, setLookupQuery] = useState('');
  // Minimized stays minimized across visits and projects.
  const [traceOpen, setTraceOpen] = useState(() => localStorage.getItem('qed.activity.trace') !== 'closed');
  const [flowOpen, setFlowOpen] = useState(() => localStorage.getItem('qed.activity.flow') !== 'closed');
  const [deckOpen, setDeckOpen] = useState(() => localStorage.getItem('qed.activity.deck') !== 'closed');
  const [deckTab, setDeckTab] = useState<'swimlane' | 'roles' | 'trace' | 'direction'>('swimlane');
  const toggleDeck = () => setDeckOpen((open) => {
    localStorage.setItem('qed.activity.deck', open ? 'closed' : 'open');
    return !open;
  });
  const [flowRef, flowSeen] = useOnScreen<HTMLDivElement>(flowOpen || Boolean(useSkin().activity.pulseDeck));
  const flowFull = useFullScreen(flowRef);
  // The stage bar above the full-screen flow; minimized stays minimized.
  const [stagesOpen, setStagesOpen] = useState(() => localStorage.getItem('qed.activity.flow.stages') !== 'closed');
  const toggleStages = () => setStagesOpen((open) => {
    localStorage.setItem('qed.activity.flow.stages', open ? 'closed' : 'open');
    return !open;
  });
  const stages = project?.stage_flow ? projectStages(project) : [];
  const stageNow = currentStage(stages);
  const toggleFlow = () => setFlowOpen((open) => {
    localStorage.setItem('qed.activity.flow', open ? 'closed' : 'open');
    return !open;
  });
  const toggleTrace = () => setTraceOpen((open) => {
    localStorage.setItem('qed.activity.trace', open ? 'closed' : 'open');
    return !open;
  });
  const [lookupResult, setLookupResult] = useState<any>(null);

  const skin = useSkin();
  const { SwimFrame, Agents, TraceHeader, pulseDeck } = skin.activity;
  const roleText = skin.text;

  const swim = activity?.swimlane ?? { lanes: [], events: [], span: 0 };
  const selectedCall = currentCall<any>(swim.lanes, selection?.projectId === projectId ? selection : null);
  const agents: any[] = activity?.agents ?? [];
  const calls: any[] = activity?.calls ?? [];
  const liveAgentCount = agents.reduce((sum, a) => sum + (!a.waiting ? (a.active?.length ?? 0) : 0), 0);
  const orchestrator = agents.find((a) => a.role === 'strategist');
  const deciding = orchestrator?.active?.[0]
    ? { task: orchestrator.active[0].task || orchestrator.now_text, elapsed: orchestrator.now_elapsed, waiting: orchestrator.waiting }
    : null;
  const showOrchestrator = Boolean(activity?.orchestrator || deciding);
  const rail = showOrchestrator || Boolean(activity?.methodologist);

  const doLookup = async () => {
    const q = lookupQuery.trim();
    if (!q) {
      setLookupResult(null);
      return;
    }
    try {
      setLookupResult(await api.lookupLedger(projectId, q));
    } catch {
      setLookupResult({ address: q, makers: [], path: null });
    }
  };

  const flowCanvasBlock = (
    <div className={`act-flow${pulseDeck ? ' act-pulse-flow-box' : ' card'}${flowFull.fallback ? ' is-full' : ''}`} id="act-flow" ref={flowRef}>
      {flowFull.on ? (
        <div className="act-flow-top">
          {stages.length && stagesOpen ? (
            <StageBar
              project={project}
              className="act-flow-stages"
              extra={
                <button type="button" className="btn-icon act-flow-min" aria-label="Minimize stages" title="Minimize stages" onClick={toggleStages}>
                  –
                </button>
              }
            />
          ) : stages.length ? (
            <button type="button" className="btn-pill act-flow-full act-flow-stages-pill" aria-label="Show stages" onClick={toggleStages}>
              <span className="act-flow-pct">{project.stage_flow.percent ?? 0}%</span>
              {stageNow ? stageNow.label : 'Stages'}
              <span aria-hidden>▾</span>
            </button>
          ) : null}
          <button type="button" className="btn-pill act-flow-full" onClick={flowFull.toggle}>Exit full screen</button>
        </div>
      ) : null}
      {flowSeen && activity?.flowActions ? (
        <Suspense fallback={<FlowCanvasSkeleton />}>
          <RunFlow key={projectId} projectId={projectId} activity={activity} />
        </Suspense>
      ) : (
        <FlowCanvasSkeleton />
      )}
    </div>
  );

  const swimlaneBlock = (
    <SwimFrame calls={swim.events.length} span={fmtDur(swim.span)}>
      {!swim.lanes.length ? (
        <p className="muted" style={{ margin: '0.4rem 0 0' }}>
          Execution bars appear live per branch once agents start running.
        </p>
      ) : (
        <div className="lanes">
          {swim.lanes.map((lane: any) => (
            <div key={lane.branch} className="lane">
              <span className="lane-lbl">{lane.branch}</span>
              <div className="track">
                {lane.events.map((ev: any, idx: number) => {
                  const left = Math.max(0, Math.min(98.2, Number(ev.left_pct) || 0));
                  const rawW = Math.max(1.4, Number(ev.width_pct) || 1.4);
                  const width = Math.min(rawW, 100 - left);
                  const lbl = width >= 18 ? ev.role_name : width >= 8 ? (skin.shortRole(ev.role_name) ?? shortRole(ev.role_name)) : '';
                  return (
                    <button
                      key={[ev.call, ev.start, idx].join('-')}
                      type="button"
                      className={`bar${ev.active ? ' live' : ''}${!ev.ok ? ' bad' : ''}${selectedCall === ev ? ' picked' : ''}${!lbl ? ' micro' : ''}`}
                      style={{ left: `${left}%`, width: `${width}%`, background: ev.color }}
                      title={[roleText(ev.role_name), ev.assignmentLabel || ev.mode, ev.task, ev.model || 'default', fmtDur(ev.seconds)].filter(Boolean).join(' · ')}
                      onClick={() => setSelection(selectedCall === ev ? null :
                        { projectId, branch: lane.branch, call: ev.call, start: ev.start })}
                    >
                      {lbl ? <span className="bar-lbl">{roleText(lbl)}</span> : null}
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}

      {selectedCall ? (
        <div className="call-pop">
          <div className="cp-top">
            <div className="cp-left">
              <strong>{roleText(selectedCall.role_name)}</strong>
              <span className="badge accent">{selectedCall.assignmentLabel || selectedCall.mode}</span>
              <span>{selectedCall.task}</span>
              <span className={`badge ${selectedCall.active ? 'accent' : selectedCall.ok ? 'ok' : 'bad'}`}>
                <i />
                {selectedCall.waiting ? 'waiting for quota' : selectedCall.active ? 'running' : selectedCall.ok ? 'ok' : 'failed'}
              </span>
            </div>
            <div className="cp-right">
              <span className="mono muted">
                {selectedCall.model || 'default'} · {fmtDur(selectedCall.seconds)}
              </span>
              <button
                type="button"
                className="btn-icon"
                style={{ width: '1.65rem', height: '1.65rem', flex: 'none' }}
                aria-label="Close call details"
                onClick={() => setSelection(null)}
              >
                ×
              </button>
            </div>
          </div>
          {selectedCall.artifacts?.length ? (
            <div className="cp-arts">
              {selectedCall.artifacts.slice(0, 6).map((addr: string) => (
                <CopyPill doneLabel={skin.copy.copied} key={addr} value={addr} />
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </SwimFrame>
  );

  const rolesBlock = Agents ? <Agents agents={agents} calls={calls} onConnect={onConnect} /> : <RoleGrid agents={agents} />;

  const traceBoxBlock = (
    <div className="trace-box card" id="act-trace">
      {TraceHeader ? <TraceHeader calls={calls} /> : null}
      <div className="lookup-row">
        <input
          className="act-search-pill"
          value={lookupQuery}
          onChange={(e) => setLookupQuery(e.currentTarget.value)}
          placeholder="Who made this? e.g. qed:a2/r1/p1/proof.md or qed:bank/L3…"
          onKeyDown={(e) => e.key === 'Enter' && doLookup()}
        />
        <button type="button" className="btn-pill accent" onClick={doLookup}>
          Lookup
        </button>
      </div>
      {lookupResult ? (
        <div className="lookup-res">
          {lookupResult.makers?.length ? (
            <div className="badge ok">
              <i />
              {lookupResult.makers.map((m: any) => `@${publicHandle(m.author)} (${m.call}, ${m.ts})`).join(' · ')}
            </div>
          ) : (
            <span className="muted">
              No recorded call produced <code>{lookupResult.address}</code>.
            </span>
          )}
          {lookupResult.path ? <CopyPill doneLabel={skin.copy.copied} value={lookupResult.path} label="Resolved file" /> : null}
        </div>
      ) : null}

      <div className="trace-list">
        {calls.map((c, idx) => (
          <div key={c.call + idx} className="trow">
            <span className="mono dim">{c.ts}</span>
            <span className="trole" title={'@' + publicHandle(c.author.slice(1))}>
              <i style={{ background: c.color }} />
              {'@' + roleText(publicHandle(c.author.slice(1)))}
            </span>
            <span className="mono tcall" title={c.call}>{c.assignmentLabel ? [c.assignmentLabel, c.task].filter(Boolean).join(' · ') : c.call}</span>
            <span className="mono muted tmodel" title={c.model || '—'}>{c.model || '—'}</span>
            <span className="mono muted tdur">{c.seconds}s</span>
            <span className={`badge ${c.ok ? 'ok' : 'bad'}`}>
              <i />
              {c.ok ? 'ok' : 'failed'}
            </span>
            <span className="mono dim tart" title={c.artifacts.join(', ')}>
              {c.artifacts.join(', ') || '—'}
            </span>
          </div>
        ))}
      </div>
    </div>
  );

  const directionBlock = rail ? (
    <div className="act-direction-stack">
      {showOrchestrator && <OrchestratorActivity key={'orchestrator-' + projectId} projectId={projectId}
        running={Boolean(project?.meta?.running)} version={activity?.orchestrator ?? ''} calls={calls} now={deciding} formatDuration={fmtDur} />}
      {activity?.methodologist && <MethodologistActivity key={'methodologist-' + projectId} projectId={projectId}
        info={activity.methodologist}
        task={agents.find(a=>a.role==='methodologist')?.active?.[0]?.task}
        posts={[...(activity.messages??[]),...(activity.flowHistory??[]).slice().reverse()].filter(m=>/^methodologist(?:_j\d+)?$/.test(m.from))} />}
    </div>
  ) : null;

  if (pulseDeck) {
    const activeDeckTab = deckTab === 'direction' && !rail ? 'swimlane' : deckTab;
    return (
      <div className="act-pulse">
        <div className="act-pulse-head">
          <div className="act-pulse-title">
            {liveAgentCount > 0 ? <span className="lens-live-dot" aria-hidden /> : null}
            <strong>Flow</strong>
            <span className="act-flow-credit">Based on Agent Flow by Simon Patole</span>
          </div>
          <button type="button" className="btn-pill act-flow-full" aria-pressed={flowFull.on} onClick={flowFull.toggle}>
            {flowFull.on ? 'Exit full screen' : 'Full screen'}
          </button>
        </div>

        <div className="act-pulse-flow">{flowCanvasBlock}</div>

        <section className="act-pulse-deck" aria-label="Activity telemetry deck">
          <div className="act-deck-bar">
            <div className="act-deck-tabs" role="tablist" aria-label="Telemetry tabs">
              <button
                type="button"
                role="tab"
                aria-selected={deckOpen && activeDeckTab === 'swimlane'}
                className={deckOpen && activeDeckTab === 'swimlane' ? 'on' : undefined}
                onClick={() => { setDeckTab('swimlane'); setDeckOpen(true); }}
              >
                Execution Swimlane <span className="mono dim">{swim.events.length}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={deckOpen && activeDeckTab === 'roles'}
                className={deckOpen && activeDeckTab === 'roles' ? 'on' : undefined}
                onClick={() => { setDeckTab('roles'); setDeckOpen(true); }}
              >
                Active Roles {liveAgentCount > 0 ? <span className="mono" style={{ color: 'var(--ok)' }}>({liveAgentCount} live)</span> : null}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={deckOpen && activeDeckTab === 'trace'}
                className={deckOpen && activeDeckTab === 'trace' ? 'on' : undefined}
                onClick={() => { setDeckTab('trace'); setDeckOpen(true); }}
              >
                Call Trace &amp; Provenance <span className="mono dim">{calls.length}</span>
              </button>
              {rail ? (
                <button
                  type="button"
                  role="tab"
                  aria-selected={deckOpen && activeDeckTab === 'direction'}
                  className={deckOpen && activeDeckTab === 'direction' ? 'on' : undefined}
                  onClick={() => { setDeckTab('direction'); setDeckOpen(true); }}
                >
                  Direction
                </button>
              ) : null}
            </div>
            <button type="button" className="act-deck-toggle mono" aria-expanded={deckOpen} onClick={toggleDeck}>
              {deckOpen ? 'Collapse deck ▾' : 'Expand deck ▴'}
            </button>
          </div>
          {deckOpen ? (
            <div className="act-deck-body">
              {activeDeckTab === 'swimlane' ? swimlaneBlock
                : activeDeckTab === 'roles' ? rolesBlock
                : activeDeckTab === 'trace' ? traceBoxBlock
                : directionBlock}
            </div>
          ) : null}
        </section>
      </div>
    );
  }

  return (
    <div className="act-shell">
    <div className={`act-cols${rail ? ' has-rail' : ''}`}>
    <div className="act-page">
      <h3 className="sub-cap act-trace-cap act-flow-cap">
        <button type="button" className="act-trace-toggle" aria-expanded={flowOpen} aria-controls="act-flow" onClick={toggleFlow}>
          <span className="act-trace-chev" aria-hidden>▸</span>
          Flow
        </button>
        <span className="act-flow-credit">Based on Agent Flow by Simon Patole</span>
        {flowOpen ? (
          <button type="button" className="btn-pill act-flow-full" aria-pressed={flowFull.on} onClick={flowFull.toggle}>
            {flowFull.on ? 'Exit full screen' : 'Full screen'}
          </button>
        ) : null}
      </h3>
      {flowOpen ? flowCanvasBlock : null}
      {swimlaneBlock}
      {rolesBlock}

      <h3 className="sub-cap act-trace-cap">
        <button type="button" className="act-trace-toggle" aria-expanded={traceOpen} aria-controls="act-trace" onClick={toggleTrace}>
          <span className="act-trace-chev" aria-hidden>▸</span>
          Call Trace &amp; Provenance ({calls.length})
        </button>
      </h3>
      {traceOpen ? traceBoxBlock : null}
    </div>
      {rail ? (
        <aside className="act-rail" aria-label="Direction">
          {directionBlock}
        </aside>
      ) : null}
    </div>
    </div>
  );
}
