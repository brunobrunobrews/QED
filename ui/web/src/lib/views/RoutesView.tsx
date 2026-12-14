import { useMemo, useState } from 'react';
import { Accordion } from '../components/Accordion';
import { CopyPill } from '../components/CopyPill';
import { MathText } from '../components/MathText';
import { HexHive } from '../components/HexHive';
import { SelectRoute } from '../components/SelectRoute';
import { useSlidingPill } from '../useSlidingPill';
import { useSkin } from '../skin';

interface RoutesViewProps {
  routes: any;
  onSteer: (prompt: string) => void;
  /** The project, for the Select route button (branch steering). */
  project?: any;
  refresh?: () => void;
}

function statusTone(st: string) {
  if (st === 'succeeded') return 'ok';
  if (st === 'active') return 'accent';
  if (st === 'exhausted' || st === 'blocked') return 'warn';
  if (st === 'refuted' || st === 'failed') return 'bad';
  return '';
}

export function RoutesView({ routes, onSteer, project, refresh }: RoutesViewProps) {
  const [filter, setFilter] = useState<'all' | 'active' | 'closed' | 'untried'>('all');
  const [pickedId, setPickedId] = useState<string | null>(null);
  const [pickedStep, setPickedStep] = useState<any>(null);
  const filterRef = useSlidingPill(filter);
  const skin = useSkin();
  const { Header, Map } = skin.routes;
  const { Node: DagNode } = skin.routes.dag;

  const cards: any[] = routes?.cards ?? [];
  const filtered = useMemo(
    () =>
      cards.filter((c) => {
        if (filter === 'all') return true;
        if (filter === 'active') return c.status === 'waiting for child' || c.status === 'active' || c.status === 'succeeded';
        if (filter === 'closed') return c.status === 'exhausted' || c.status === 'refuted' || c.status === 'blocked';
        return c.status === 'untried';
      }),
    [cards, filter],
  );

  // Routes in progress (on a live branch, active, or waiting for a child);
  // the view opens on the one with the smallest number. An older server sends
  // no list, so fall back to the route statuses.
  const current: string[] = useMemo(() => {
    const ids: string[] =
      routes?.current ?? cards.filter((c) => c.status === 'active' || c.status === 'waiting for child').map((c) => c.id);
    const num = (id: string) => Number(/(\d+)$/.exec(id)?.[1] ?? Infinity);
    return [...ids].sort((a, b) => num(a) - num(b));
  }, [routes?.current, cards]);
  const picked = useMemo(
    () =>
      filtered.find((c) => c.id === pickedId) ??
      filtered.find((c) => current.includes(c.id)) ??
      filtered[0] ??
      null,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [pickedId, filtered, current.join(',')],
  );
  const pick = (id: string) => {
    setPickedId(id);
    setPickedStep(null);
  };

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
    const { colW, rowH, nodeHalfW, edgePath } = skin.routes.dag;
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
        return {
          verified: p1.n.status === 'verified',
          d: edgePath(p1.x + nodeHalfW, p1.y, p2.x - nodeHalfW, p2.y),
        };
      });
    return { width, height, nodes: Object.values(pos), edges: drawnEdges };
  }, [picked, skin]);

  const pickFilter = (next: typeof filter) => {
    setFilter(next);
    setPickedStep(null);
  };

  return (
    <div className="routes-page">
      {!routes?.has_map ? (
        <div className="empty card">
          <h3>No strategy map yet</h3>
          <p>
            {skin.copy.mapEmpty} You can steer preferred or forbidden approaches in the bar below first.
          </p>
        </div>
      ) : (
        <>
          {Header ? <Header cards={cards} /> : null}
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
              <button type="button" className={filter === 'all' ? 'on' : undefined} onClick={() => pickFilter('all')}>
                All ({cards.length})
              </button>
              <button type="button" className={filter === 'active' ? 'on' : undefined} onClick={() => pickFilter('active')}>
                Active & Promising
              </button>
              <button type="button" className={filter === 'closed' ? 'on' : undefined} onClick={() => pickFilter('closed')}>
                Blocked & Refuted
              </button>
              <button type="button" className={filter === 'untried' ? 'on' : undefined} onClick={() => pickFilter('untried')}>
                Untried
              </button>
            </div>
          </div>

          {Map ? <Map routes={filtered} selected={picked} pick={pick} /> : null}
          {skin.routes.hive ? (
            <HexHive
              items={filtered}
              keyOf={(c: any) => c.id}
              cellProps={(c: any) => ({
                onClick: () => pick(c.id),
                className: `${picked?.id === c.id ? 'on' : ''}${current.includes(c.id) ? ' now' : ''}`,
                'data-state': c.status,
                title: `${c.id} · ${c.status}`,
              })}
              render={(c: any) => (
                <>
                  <span className="hx-top">
                    <span className="hx-id">
                      <i style={{ background: c.color }} />
                      {c.id}
                    </span>
                    {current.includes(c.id) ? <span className="hx-now">NOW</span> : null}
                  </span>
                  <span className="hx-name">
                    <MathText text={c.name} />
                  </span>
                  <span className={`hx-status ${statusTone(c.status)}`}>{c.status}</span>
                  {c.steps.length ? (
                    <span className="hx-dots">
                      {c.steps.slice(0, 14).map((st: any) => (
                        <span key={st.id} className={`sdot ${st.status}`} />
                      ))}
                    </span>
                  ) : (
                    <span className="hx-bar">
                      <span style={{ width: `${c.progress_pct}%` }} />
                    </span>
                  )}
                </>
              )}
            />
          ) : (
            <div className={`card-grid${picked ? ' has-pick' : ''}`}>
              {filtered.map((c) => (
                <button
                  key={c.id}
                  type="button"
                  data-state={c.status}
                  className={`rcard card${picked?.id === c.id ? ' on' : ''}`}
                  onClick={() => pick(c.id)}
                >
      <div className="rc-top">
        <span className="rc-id">
          <i style={{ background: c.color }} />
          {c.id}
        </span>
        {current.includes(c.id) ? <span className="badge accent rc-now" title="A branch is working on this route now">current</span> : null}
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
              ))}
            </div>
          )}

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
                  {project ? <SelectRoute project={project} routeId={picked.id} refresh={refresh} /> : null}
                </div>

                {dagLayout ? (
                  <div className="dag-wrap">
                    <div className="sub-cap">Proof Step Dependency Graph (click a step to inspect)</div>
                    <svg viewBox={`0 0 ${dagLayout.width} ${dagLayout.height}`} className="dag-svg">
                      {dagLayout.edges.map((e, i) => (
                        <g key={i}>
                          <path d={e.d} fill="none" stroke="var(--border)" strokeWidth="1.6" />
                          {skin.routes.dag.signal && e.verified ? (
                            <path d={e.d} fill="none" pathLength="1" className="signal-packet" />
                          ) : null}
                        </g>
                      ))}
                      {dagLayout.nodes.map((item) => (
                        <g
                          key={item.n.id}
                          className="dag-node"
                          data-status={item.n.status}
                          aria-pressed={pickedStep?.id === item.n.id}
                          transform={`translate(${item.x}, ${item.y})`}
                          role="button"
                          tabIndex={0}
                          onClick={() => setPickedStep(item.n)}
                          onKeyDown={(e) => e.key === 'Enter' && setPickedStep(item.n)}
                        >
                          <DagNode node={item.n} picked={pickedStep?.id === item.n.id} />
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
                        <CopyPill doneLabel={skin.copy.copied} value={lem.address} />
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
                  <div className="sub-cap">{skin.panelCaption(routes.panel.count || 3)}</div>
                  <ul className="pit-list">
                    {routes.panel.rounds.map((r: any, idx: number) => (
                      <li key={idx}>
                        <strong>{r.mode}</strong> ({r.ts}) —{' '}
                        {(r.panelists || []).map(skin.panelist).join(' · ')}
                      </li>
                    ))}
                  </ul>
                </>
              ) : null}
            </Accordion>
          </div>
        </>
      )}
    </div>
  );
}
