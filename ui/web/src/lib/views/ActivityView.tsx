import { useMemo, useState } from 'react';
import { CopyPill } from '../components/CopyPill';
import { BoardMessage } from '../components/BoardMessage';
import { Switch } from '../components/Switch';
import { useSlidingPill } from '../useSlidingPill';
import { api } from '../api';
import { useSkin } from '../skin';
import { roleName } from '../roles';

interface ActivityViewProps {
  projectId: string;
  activity: any;
  /** Open the board conversation of a role (used by skins with clickable agent panels). */
  onConnect?: (role: string) => void;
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

function RoleGrid({ agents }: { agents: any[] }) {
  const hasActive = agents.some((a) => a.active?.length && !a.waiting);
  return (
    <div className={`role-grid${hasActive ? ' has-active' : ''}`}>
      {agents.map((a) => {
        const waiting = !!a.waiting;
        const on = a.active?.length > 0 && !waiting;
        return (
          <div key={a.name} className={`role-card card${on ? ' on' : ''}${!on && !waiting && a.calls === 0 ? ' unused' : ''}`}>
            <div className="rc-h">
              <span className="rc-dot" style={{ background: waiting ? 'var(--warn)' : a.color }} />
              <span className="rc-name-act">{a.name}</span>
              <span className="mono rc-cnt">{a.calls}×</span>
            </div>
            <div className="rc-now">
              {on ? (
                <>
                  <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} />
                  <span className="live-txt">
                    {a.now_text} · <b>{a.now_elapsed}</b>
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
          </div>
        );
      })}
    </div>
  );
}

export function ActivityView({ projectId, activity, onConnect = () => {} }: ActivityViewProps) {
  const [sub, setSub] = useState<'messages' | 'trace'>('messages');
  const [showEvents, setShowEvents] = useState(false);
  const [selectedCall, setSelectedCall] = useState<any>(null);
  const [lookupQuery, setLookupQuery] = useState('');
  const [lookupResult, setLookupResult] = useState<any>(null);

  const subRef = useSlidingPill(sub);
  const skin = useSkin();
  const { SwimFrame, Agents, MessagesHeader, TraceHeader } = skin.activity;
  const roleText = skin.text;

  const swim = activity?.swimlane ?? { lanes: [], events: [], span: 0 };
  const agents: any[] = activity?.agents ?? [];
  const messages = useMemo(
    () => (activity?.messages ?? []).filter((m: any) => showEvents || m.type !== 'event'),
    [activity?.messages, showEvents],
  );
  const escalationCount = messages.filter((m: any) => m.type === 'escalation').length;
  const calls: any[] = activity?.calls ?? [];

  const commSvg = useMemo(() => {
    const nodes: any[] = activity?.comm?.nodes ?? [];
    const edges: any[] = activity?.comm?.edges ?? [];
    if (!nodes.length) return null;
    const W = 340;
    const H = 240;
    const cx = W / 2;
    const cy = H / 2 - 4;
    const rx = nodes.length === 1 ? 0 : 108;
    const ry = nodes.length === 1 ? 0 : 72;
    const pos: Record<string, { x: number; y: number; color: string; id: string }> = {};
    nodes.forEach((n, i) => {
      const a = -Math.PI / 2 + (2 * Math.PI * i) / nodes.length;
      pos[n.id] = { x: cx + rx * Math.cos(a), y: cy + ry * Math.sin(a), color: n.color, id: n.id };
    });
    const drawn = edges
      .filter((e) => pos[e.from] && pos[e.to])
      .map((e) => ({
        from: e.from,
        to: e.to,
        x1: pos[e.from].x,
        y1: pos[e.from].y,
        x2: pos[e.to].x,
        y2: pos[e.to].y,
        count: e.count,
        severity: e.severity,
        w: Math.min(3.5, 1 + Math.log2(e.count + 1)),
      }));
    return { W, H, nodes: Object.values(pos), edges: drawn };
  }, [activity?.comm]);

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

  return (
    <div className="act-page">
      {activity?.work?.length > 0 && <section className="card" style={{ padding: '1rem', marginBottom: '1rem' }}>
        <div className="sub-cap">Current assignments</div>
        {activity.work.map((job: any, i: number) => (
          <div key={i} style={{ paddingBlock: 8, overflowWrap: 'anywhere' }}>
            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', alignItems: 'center' }}>
              <strong>{roleText(job.name)}</strong>
              <span className={job.waiting ? 'badge warn' : 'badge accent'}>{job.mode}</span>
              {job.waiting && <span className="badge warn">Waiting for quota</span>}
              <span>{job.task}</span>
              <span className="mono muted" style={{ marginLeft: 'auto' }}>{job.model} {job.elapsed}</span>
            </div>
            {job.subject && <div style={{ marginTop: 4, whiteSpace: 'pre-wrap' }}>{job.subject}</div>}
          </div>
        ))}
      </section>}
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
                        key={ev.call || idx}
                        type="button"
                        className={`bar${ev.active ? ' live' : ''}${!ev.ok ? ' bad' : ''}${selectedCall === ev ? ' picked' : ''}${!lbl ? ' micro' : ''}`}
                        style={{ left: `${left}%`, width: `${width}%`, background: ev.color }}
                        title={`${roleText(ev.role_name)} (${ev.call}) · ${ev.model || 'default'} · ${fmtDur(ev.seconds)}`}
                        onClick={() => setSelectedCall((cur: any) => (cur === ev ? null : ev))}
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
                <span>{selectedCall.mode} / {selectedCall.task}</span>
                <span className={`badge ${selectedCall.active ? 'accent' : selectedCall.ok ? 'ok' : 'bad'}`}>
                  <i />
                  {selectedCall.active ? 'running' : selectedCall.ok ? 'ok' : 'failed'}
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
                  onClick={() => setSelectedCall(null)}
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

      {Agents ? <Agents agents={agents} calls={calls} onConnect={onConnect} /> : <RoleGrid agents={agents} />}

      <div className="sub-bar">
        <div className="seg-track" ref={subRef}>
          <button type="button" className={sub === 'messages' ? 'on' : undefined} onClick={() => setSub('messages')}>
            Messages & Escalations ({messages.length})
          </button>
          <button type="button" className={sub === 'trace' ? 'on' : undefined} onClick={() => setSub('trace')}>
            Call Trace & Provenance ({calls.length})
          </button>
        </div>
        {sub === 'messages' ? (
          <label className="ev-tog">
            <span>System events</span>
            <Switch checked={showEvents} label="Show orchestrator events" onChange={setShowEvents} />
          </label>
        ) : null}
      </div>

      {sub === 'messages' ? (
        <div className="msg-layout">
          <div className="msg-feed">
            {MessagesHeader ? <MessagesHeader count={messages.length} escalations={escalationCount} /> : null}
            {!messages.length ? (
              <div className="card" style={{ padding: '1.6rem', textAlign: 'center' }}>
                <span className="muted">
                  No agent dialogue or escalations yet. Use the Guidance bar below with <code>@mentions</code> to address any
                  agent.
                </span>
              </div>
            ) : (
              messages.map((m: any) => (
                <div
                  key={m.id}
                  data-type={m.type}
                  className={m === messages[0] ? 'mcard card received' : 'mcard card'}
                  style={{ borderLeftColor: m.color }}
                >
                  <div className="mhead">
                    <strong>
                      #{m.id} {roleText(roleName(m.from))}
                    </strong>
                    <span className="dim">→</span>
                    <span className="mono acc">
                      {m.to.length ? m.to.map((x: string) => roleText(roleName(x))).join(', ') : 'board'}
                    </span>
                    <span
                      className={`badge ${
                        m.type === 'escalation'
                          ? 'bad'
                          : m.type === 'cannot_follow'
                            ? 'warn'
                            : m.type === 'question'
                              ? 'accent'
                              : m.type === 'answer'
                                ? 'ok'
                                : ''
                      }`}
                    >
                      <i />
                      {m.type.replace('_', ' ')}
                    </span>
                    <span className="mono dim" style={{ marginLeft: 'auto' }}>
                      {m.ts}
                    </span>
                  </div>
                  {m.text ? <BoardMessage key={[projectId, m.id, m.ts].join(':')} projectId={projectId} message={m} /> : null}
                </div>
              ))
            )}
          </div>

          {commSvg ? (
            <div className="comm-card card">
              <div className="sub-cap">{skin.copy.commCaption}</div>
              <svg viewBox={`0 0 ${commSvg.W} ${commSvg.H}`} className="comm-svg">
                {commSvg.edges.map((e, i) => (
                  <line
                    key={`${e.from}-${e.to}-${e.count}-${i}`}
                    className="comm-link"
                    x1={e.x1}
                    y1={e.y1}
                    x2={e.x2}
                    y2={e.y2}
                    stroke={
                      e.severity === 'bad'
                        ? 'var(--bad)'
                        : e.severity === 'warn'
                          ? 'var(--warn)'
                          : e.severity === 'accent'
                            ? 'var(--accent-text)'
                            : 'var(--border)'
                    }
                    strokeWidth={e.w}
                    strokeOpacity="0.7"
                  />
                ))}
                {commSvg.nodes.map((n) => (
                  <g key={n.id} transform={`translate(${n.x}, ${n.y})`}>
                    <circle
                      key={commSvg.edges.reduce((sum, e) => sum + (e.from === n.id || e.to === n.id ? e.count : 0), 0)}
                      className="comm-hit"
                      r="17"
                      fill="var(--surface-2)"
                      stroke={n.color}
                      strokeWidth="2.2"
                    />
                    <text y="4" textAnchor="middle" fill="var(--text)" fontSize="11" fontWeight="700">
                      {n.id.slice(0, 3)}
                    </text>
                    <text
                      y="31"
                      textAnchor="middle"
                      fill="var(--text-secondary)"
                      stroke="var(--surface)"
                      strokeWidth="3.2"
                      paintOrder="stroke"
                      fontSize="11.5"
                      fontWeight="600"
                    >
                      @{n.id}
                    </text>
                  </g>
                ))}
              </svg>
            </div>
          ) : null}
        </div>
      ) : (
        <div className="trace-box card">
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
                  {lookupResult.makers.map((m: any) => `@${m.author} (${m.call}, ${m.ts})`).join(' · ')}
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
                <span className="trole" title={c.author}>
                  <i style={{ background: c.color }} />
                  {roleText(c.author)}
                </span>
                <span className="mono tcall" title={c.call}>{c.call}</span>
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
      )}
    </div>
  );
}
