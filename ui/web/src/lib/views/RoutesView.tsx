import { useMemo, useState } from 'react';
import { Accordion } from '../components/Accordion';
import { CopyPill } from '../components/CopyPill';
import { MathText } from '../components/MathText';
import { useSlidingPill } from '../useSlidingPill';

interface RoutesViewProps {
  routes: any;
  onSteer: (prompt: string) => void;
}

function statusTone(st: string) {
  if (st === 'succeeded') return 'ok';
  if (st === 'active' || st === 'viable') return 'accent';
  if (st === 'exhausted' || st === 'blocked') return 'warn';
  if (st === 'refuted' || st === 'failed') return 'bad';
  return '';
}

function stepFill(st: string) {
  if (st === 'verified') return 'var(--ok-bg)';
  if (st === 'failing') return 'var(--bad-bg)';
  if (st === 'blocked') return 'var(--warn-bg)';
  if (st === 'proved') return 'var(--accent-bg)';
  return 'var(--surface-2)';
}

function stepStroke(st: string, isKey: boolean) {
  if (st === 'verified') return 'var(--ok)';
  if (st === 'failing') return 'var(--bad)';
  if (st === 'blocked') return 'var(--warn)';
  if (isKey) return 'var(--accent-text)';
  return 'var(--border)';
}

export function RoutesView({ routes, onSteer }: RoutesViewProps) {
  const [filter, setFilter] = useState<'all' | 'active' | 'closed' | 'untried'>('all');
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [pickedStep, setPickedStep] = useState<any>(null);
  const filterRef = useSlidingPill(filter);

  const cards: any[] = routes?.cards ?? [];
  const filtered = useMemo(
    () =>
      cards.filter((c) => {
        if (filter === 'all') return true;
        if (filter === 'active') return c.status === 'waiting for child' || c.status === 'active' || c.status === 'viable' || c.status === 'succeeded';
        if (filter === 'closed') return c.status === 'exhausted' || c.status === 'refuted' || c.status === 'blocked';
        return c.status === 'untried';
      }),
    [cards, filter],
  );

  const picked = useMemo(() => cards.find((c) => c.id === pickedId) ?? filtered[0] ?? null, [cards, pickedId, filtered]);

  const dagLayout = useMemo(() => {
    const dag = picked?.dag;
    if (!dag?.nodes?.length) return null;
    const nodes: any[] = dag.nodes;
    const edges: [string, string][] = dag.edges || [];
    const byId: Record<string, any> = {};
    nodes.forEach((n) => (byId[n.id] = n));
    const depth: Record<string, number> = {};
    const calc = (id: string, seen = new Set<string>()): number => {
      if (depth[id] !== undefined) return depth[id];
      if (seen.has(id)) return 0;
      seen.add(id);
      const parents = edges.filter(([, to]) => to === id).map(([fr]) => fr);
      const d = parents.length ? Math.max(...parents.map((p) => calc(p, seen) + 1)) : 0;
      depth[id] = d;
      return d;
    };
    nodes.forEach((n) => calc(n.id));
    const cols: Record<number, any[]> = {};
    nodes.forEach((n) => (cols[depth[n.id]] ||= []).push(n));
    const colKeys = Object.keys(cols)
      .map(Number)
      .sort((a, b) => a - b);
    const pos: Record<string, { x: number; y: number; n: any }> = {};
    const colW = 152;
    const rowH = 62;
    let maxRows = 1;
    colKeys.forEach((ck, ci) => {
      const list = cols[ck];
      maxRows = Math.max(maxRows, list.length);
      list.forEach((n, ri) => {
        pos[n.id] = { x: 84 + ci * colW, y: 42 + ri * rowH, n };
      });
    });
    const width = Math.max(360, 168 + (colKeys.length - 1) * colW);
    const height = Math.max(120, 84 + (maxRows - 1) * rowH);
    const drawnEdges = edges
      .filter(([a, b]) => pos[a] && pos[b])
      .map(([a, b]) => {
        const p1 = pos[a];
        const p2 = pos[b];
        const mx = (p1.x + p2.x) / 2;
        return { d: `M ${p1.x + 52} ${p1.y} C ${mx} ${p1.y}, ${mx} ${p2.y}, ${p2.x - 52} ${p2.y}` };
      });
    return { width, height, nodes: Object.values(pos), edges: drawnEdges };
  }, [picked]);

  return (
    <div className="routes-page">
      {!routes?.has_map ? (
        <div className="empty card">
          <h3>No strategy map yet</h3>
          <p>
            Start the run to let the strategist survey literature and map candidate proof routes. You can steer preferred or
            forbidden approaches in the bar below first.
          </p>
        </div>
      ) : (
        <>
          <div className="top-strip">
            <div className="meter">
              <span>Routes tried</span>
              <span className="mbar">
                <span className="mfill" style={{ width: `${Math.round(100 * (routes.tried / Math.max(1, routes.total)))}%` }} />
              </span>
              <span className="mono">
                {routes.tried}/{routes.total}
              </span>
            </div>

            <div className="seg-track" ref={filterRef}>
              <button type="button" className={filter === 'all' ? 'on' : undefined} onClick={() => setFilter('all')}>
                All ({cards.length})
              </button>
              <button type="button" className={filter === 'active' ? 'on' : undefined} onClick={() => setFilter('active')}>
                Active & Promising
              </button>
              <button type="button" className={filter === 'closed' ? 'on' : undefined} onClick={() => setFilter('closed')}>
                Blocked & Refuted
              </button>
              <button type="button" className={filter === 'untried' ? 'on' : undefined} onClick={() => setFilter('untried')}>
                Untried
              </button>
            </div>
          </div>

          <div className={`card-grid${picked ? ' has-pick' : ''}`}>
            {filtered.map((c) => {
              const on = picked?.id === c.id;
              return (
                <button
                  key={c.id}
                  type="button"
                  className={`rcard card${on ? ' on' : ''}`}
                  onClick={() => {
                    setPickedId(c.id);
                    setPickedStep(null);
                  }}
                >
                  <div className="rc-top">
                    <span className="rc-id">
                      <i style={{ background: c.color }} />
                      {c.id}
                    </span>
                    {c.family ? <span className="rc-fam">{c.family}</span> : null}
                    {c.endorsements ? (
                      <span className="badge accent" title={c.proposed_by || 'Panel consensus'}>
                        {c.endorsements}✓
                      </span>
                    ) : null}
                    <span className={`badge ${statusTone(c.status)}`}>
                      <i />
                      {c.status}
                    </span>
                  </div>
                  <div className="rc-name">
                    <MathText text={c.name} />
                  </div>
                  {c.core_idea ? (
                    <div className="rc-idea">
                      <MathText text={c.core_idea} />
                    </div>
                  ) : null}
                  {c.steps.length ? (
                    <div className="step-dots" title="Latest plan steps">
                      {c.steps.map((st: any) => (
                        <span key={st.id} className={`sdot ${st.status}`} title={`${st.id}: ${st.status}`} />
                      ))}
                      <span className="sdot-txt">{c.progress_pct}%</span>
                    </div>
                  ) : (
                    <div className="pbar">
                      <div className="pfill" style={{ width: `${c.progress_pct}%` }} />
                    </div>
                  )}
                  {c.blocker ? (
                    <div className="rc-block">
                      <MathText text={c.blocker} />
                    </div>
                  ) : null}
                </button>
              );
            })}
          </div>

          {picked ? (
            <div className="detail-grid">
              <div className="detail-main card">
                <div className="dm-head">
                  <div>
                    <div className="dm-k">
                      {picked.id}
                      {picked.family ? ` · ${picked.family}` : ''}
                      {picked.gap_level ? ` · ${picked.gap_level}` : ''}
                    </div>
                    <h3>
                      <MathText text={picked.name} />
                    </h3>
                  </div>
                  <button
                    type="button"
                    className="btn-pill accent"
                    onClick={() => onSteer(`@decomposer Regarding strategy ${picked.id} (${picked.name}): `)}
                  >
                    Steer this route →
                  </button>
                </div>

                {dagLayout ? (
                  <div className="dag-wrap">
                    <div className="sub-cap">Proof Step Dependency Graph (click a step to inspect)</div>
                    <svg viewBox={`0 0 ${dagLayout.width} ${dagLayout.height}`} className="dag-svg">
                      {dagLayout.edges.map((e, i) => (
                        <path key={i} d={e.d} fill="none" stroke="var(--border)" strokeWidth="1.6" />
                      ))}
                      {dagLayout.nodes.map((item) => (
                        <g
                          key={item.n.id}
                          className="dag-node"
                          transform={`translate(${item.x}, ${item.y})`}
                          role="button"
                          tabIndex={0}
                          onClick={() => setPickedStep(item.n)}
                          onKeyDown={(e) => e.key === 'Enter' && setPickedStep(item.n)}
                        >
                          <rect
                            x="-52"
                            y="-20"
                            width="104"
                            height="40"
                            rx="10"
                            fill={stepFill(item.n.status)}
                            stroke={stepStroke(item.n.status, item.n.is_key)}
                            strokeWidth={pickedStep?.id === item.n.id ? 2.4 : item.n.is_key ? 2 : 1.3}
                          />
                          <text y="-2" textAnchor="middle" fill="var(--text)" fontSize="11.5" fontWeight="600">
                            {item.n.id}
                          </text>
                          <text y="12" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
                            {item.n.is_key ? 'key · ' : ''}
                            {item.n.status}
                          </text>
                        </g>
                      ))}
                    </svg>
                    {pickedStep ? (
                      <div className="step-preview">
                        <div className="sp-head">
                          <strong>{pickedStep.id}</strong>
                          <span
                            className={`badge ${
                              pickedStep.status === 'verified' ? 'ok' : pickedStep.status === 'failing' ? 'bad' : ''
                            }`}
                          >
                            <i />
                            {pickedStep.status}
                          </span>
                        </div>
                        <MathText text={pickedStep.statement || 'No statement.'} />
                      </div>
                    ) : null}
                  </div>
                ) : null}

                <div className="kv-list">
                  {picked.core_idea ? (
                    <div className="kv">
                      <b>Core idea</b>
                      <div>
                        <MathText text={picked.core_idea} />
                      </div>
                    </div>
                  ) : null}
                  {picked.main_obstacle ? (
                    <div className="kv">
                      <b>Main obstacle</b>
                      <div>
                        <MathText text={picked.main_obstacle} />
                      </div>
                    </div>
                  ) : null}
                  {picked.kill_criteria ? (
                    <div className="kv">
                      <b>Kill criteria</b>
                      <div>
                        <MathText text={picked.kill_criteria} />
                      </div>
                    </div>
                  ) : null}
                  {picked.strongest ? (
                    <div className="kv">
                      <b>Strongest established</b>
                      <div>
                        <MathText text={picked.strongest} />
                      </div>
                    </div>
                  ) : null}
                </div>
              </div>

              <div className="lemma-col card">
                <div className="sub-cap">Discovered Lemmas & Partial Results ({routes.lemmas.length})</div>
                {!routes.lemmas.length ? (
                  <p className="muted">Verified lemmas, partial results, and counterexamples discovered during search appear here.</p>
                ) : (
                  <div className="lemma-list">
                    {routes.lemmas.map((lem: any) => (
                      <div key={lem.id} className="lcard">
                        <div className="ltop">
                          <span className="mono">
                            {lem.id} · {lem.kind}
                          </span>
                          <span
                            className={`badge ${
                              lem.status === 'verified' ? 'ok' : lem.status === 'refuted' ? 'bad' : 'accent'
                            }`}
                          >
                            <i />
                            {lem.status}
                          </span>
                        </div>
                        <div className="lstmt">
                          <MathText text={lem.statement} />
                        </div>
                        <CopyPill value={lem.address} />
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ) : null}

          <div className="hood">
            <Accordion title="Under the hood — Selection model, families & verifier pitfalls" badge={`${routes.pitfalls.length} pitfalls`}>
              {routes.pitfalls.length ? (
                <>
                  <div className="sub-cap">Verifier Pitfalls Checklist</div>
                  <ul className="pit-list">
                    {routes.pitfalls.map((p: string, i: number) => (
                      <li key={i}>
                        <MathText text={p} />
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {routes.families.length ? (
                <>
                  <div className="sub-cap">Approach Families Considered ({routes.families.length})</div>
                  <ul className="pit-list">
                    {routes.families.map((f: any, i: number) => (
                      <li key={i}>
                        <strong>{f.name}</strong> ({f.verdict}): <MathText text={f.reason} />
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {routes.panel?.rounds?.length ? (
                <>
                  <div className="sub-cap">Brainstorming Panel ({routes.panel.count || 3} Strategists)</div>
                  <ul className="pit-list">
                    {routes.panel.rounds.map((r: any, idx: number) => (
                      <li key={idx}>
                        <strong>{r.mode}</strong> ({r.ts}) —{' '}
                        {(r.panelists || []).map((p: any) => `#${p.index} ${p.lens}`).join(' · ')}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
              {routes.selection?.weights?.length ? (
                <>
                  <div className="sub-cap">Learned Selection Model ({routes.selection.n} attempts)</div>
                  <div className="wt-grid">
                    {routes.selection.weights.map((w: any, i: number) => (
                      <div key={i} className="wt-chip">
                        <span className="wt-f">{w.feature}</span>
                        <span className="mono">
                          {w.weight} ± {w.unc}
                        </span>
                      </div>
                    ))}
                  </div>
                </>
              ) : null}
            </Accordion>
          </div>
        </>
      )}
    </div>
  );
}
