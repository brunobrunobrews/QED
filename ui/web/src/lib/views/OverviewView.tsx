import { ResearchMap } from '../components/ResearchMap';
import { useCartography } from '../components/Cartographer';
import { useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { StageBar } from '../components/StageBar';
import { MathText } from '../components/MathText';
import { SubagentsPanel } from '../components/SubagentsPanel';
import { LooseDbPanel } from '../components/LooseDbPanel';
import { ConstellationGraph } from '../components/ConstellationGraph';

interface OverviewViewProps {
  project: any;
  onOpenProof: () => void;
  onSteer: (prompt: string) => void;
}

export function OverviewView({ project, onOpenProof, onSteer }: OverviewViewProps) {
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [copiedSteer, setCopiedSteer] = useState(false);

  const stageFlow = project.stage_flow;
  const maps = useCartography(project);
  const graph = maps.graph;
  const isLoose = project.meta?.harness_mode === 'loose';
  const looseMilestones: any[] = project.loose?.milestones ?? [];
  const looseIdeas: string = project.loose?.ideas ?? '';
  const looseDb: { exists?: boolean; tables?: { name: string; rows: number }[]; total_rows?: number } =
    project.loose?.db ?? { exists: false, tables: [], total_rows: 0 };

  // Hybrid's drawn proof sits inside the Research Map, under its readiness brief.
  const drawn = !!graph.clusters?.some((c: any) => c.track);

  const selected = selectedId ? (graph.nodes || []).find((n: any) => n.id === selectedId) ?? null : null;

  const canvas = project.meta?.harness_mode === 'hybrid' && !graph.clusters?.length ? null : (
      <div className="canvas-shell card">
      <div className="canvas-card" style={drawn ? { minHeight: '36rem' } : undefined}>
        {graph.clusters?.length ? (
          <ConstellationGraph
            projectId={project.meta.id}
            graph={graph}
            maps={maps}
            search={search}
            onSearchChange={setSearch}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        ) : null}

        {!graph.clusters?.length ? (() => {
          const running = !!project.meta?.running;
          const started = !!project.meta?.started;
          const quota = project.telemetry?.quota;
          const quotaWaiting = !!quota?.waiting;
          const stt = project.meta?.status || '';
          const liveDet = stageFlow?.live_detail || '';
          return (
            <div className="empty-hint">
              <div className="empty-hint-card">
                <div className="eh-title">
                  {quotaWaiting
                    ? `Waiting for quota reset${quota.until_hm ? ` (${quota.until_hm})` : ''}`
                    : running
                      ? project.meta?.harness_mode === 'hybrid' ? 'Research in progress' : 'Mapping proof space…'
                      : stt === 'Failed'
                        ? 'Run halted with an error'
                        : started
                          ? 'No routes mapped yet'
                          : project.meta?.harness_mode === 'hybrid' ? 'Ready for research' : 'Ready to map'}
                </div>
                <div className="eh-sub">
                  {project.meta?.harness_mode === 'hybrid' && !quotaWaiting && stt!=='Failed' ? (
                    <>Open Research for current questions, colleagues and the Field Synthesizer’s account. A strategy map is optional in Hybrid.</>
                  ) : quotaWaiting ? (
                    <>
                      Agents are paused until <strong>{quota.until_hm || 'quota refills'}</strong> and will resume
                      automatically to populate candidate routes.
                    </>
                  ) : running ? (
                    <>
                      {liveDet ? <>{liveDet} — </> : null}
                      Candidate routes and proof steps will appear live as soon as the strategy map completes.
                    </>
                  ) : stt === 'Failed' ? (
                    <>Check the crash banner above or the Activity tab, then click <strong>Continue</strong> below.</>
                  ) : started ? (
                    <>Click <strong>Continue</strong> below to resume proof search and populate the map.</>
                  ) : (
                    <>Press <strong>Start</strong> below — candidate routes and proof steps appear live as clusters orbiting the theorem.</>
                  )}
                </div>
              </div>
            </div>
          );
        })() : null}

        <AnimatePresence>
          {selected ? (
            <motion.aside
              key={selected.id}
              className="inspector"
              initial={{ x: 24, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 24, opacity: 0 }}
              transition={{ duration: 0.2, ease: [0.32, 0.72, 0, 1] }}
            >
              <div className="ins-head">
                <div>
                  <div className="ins-k">
                    {selected.kind}
                    {selected.status ? ` · ${selected.status}` : ''}
                  </div>
                  <div className="ins-t">
                    <MathText text={selected.tlabel || selected.label} />
                  </div>
                </div>
                <button type="button" className="btn-icon" aria-label="Close inspector" onClick={() => setSelectedId(null)}>
                  ×
                </button>
              </div>
              <div className="ins-body">
                <MathText text={selected.full || selected.text || 'No statement recorded.'} block />
                {selected.meta?.length ? (
                  <div className="ins-meta">
                    {selected.meta.map(([k, v]: [string, string], idx: number) => (
                      <div key={idx} className="mrow">
                        <div className="mk">{k}</div>
                        <div className="mv">
                          <MathText text={v} />
                        </div>
                      </div>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="ins-foot">
                <button
                  type="button"
                  className="btn-pill accent"
                  style={{ width: '100%', justifyContent: 'center' }}
                  onClick={() => {
                    onSteer(selected.steer || '');
                    setCopiedSteer(true);
                    setTimeout(() => setCopiedSteer(false), 1400);
                  }}
                >
                  {copiedSteer ? '✓ Inserted in Guidance bar' : 'Steer agents about this →'}
                </button>
              </div>
            </motion.aside>
          ) : null}
        </AnimatePresence>
      </div>

      {drawn ? (
        <div className="still-missing">
          <strong>Still missing</strong>
          {(graph.nodes || []).filter((n: any) => n.brief).map((n: any) => (
            <button key={n.id} type="button" onClick={() => setSelectedId(n.id)}>
              <span className="mono">{n.id.slice(2)}</span>
              <MathText text={n.brief} />
            </button>
          ))}
          <p>Each arrow into the theorem is a route of its own. Lines that meet in a point are needed together.
            {(graph as any).unused ? ` ${(graph as any).unused} more results are saved that no plan uses yet.` : ''}</p>
        </div>
      ) : null}

      {graph.clusters?.length ? (
        <div className="legend-bar">
          <div className="legend-chips">
            {graph.clusters.map((c: any) => (
              <button
                key={c.id}
                type="button"
                className={`leg-chip${selectedId && selectedId === (c.track ? c.select : `S:${c.id}`) ? ' on' : ''}`}
                onClick={() => setSelectedId(c.track ? c.select : `S:${c.id}`)}
                title={`${c.label} (${c.status}) — click to inspect`}
              >
                <i style={{ background: c.color }} />
                <span className="leg-name">{c.track ? `${c.id} · ${c.label}` : c.label}</span>
                <span className="leg-n">{c.status}</span>
              </button>
            ))}
          </div>
          <div className="leg-key">
            <span>
              <i className="leg-ring ok" />
              verified
            </span>
            <span>
              <i className="leg-ring bad" />
              {drawn ? 'refuted' : 'failing'}
            </span>
            <span>
              <i className="leg-sq" />
              lemma
            </span>
            {drawn && <>
              <span title="Read upwards: each line goes from what is used to what uses it. A solid line starts at something proved.">
                <i className="leg-dash" />
                not proved yet
              </span>
              <span title="Nobody has verified that this track's target gives the theorem">
                <i className="leg-dash warn" />
                bridge not verified
              </span>
            </>}
          </div>
        </div>
      ) : null}
      </div>
  );

  return (
    <div className="ov">
      <StageBar project={project} onOpenProof={onOpenProof} />

      <ResearchMap key={project.meta.id} project={project}>{drawn ? canvas : null}</ResearchMap>
      <SubagentsPanel projectId={project.meta.id} running={!!project.meta.running} />

      {!isLoose && looseDb.exists ? (
        <div className="loose-panel card ldb-dock">
          <LooseDbPanel projectId={project.meta.id} running={!!project.meta.running} dbSummary={looseDb} />
        </div>
      ) : null}

      {isLoose ? (
        <div className="loose-panel card">
          <div className="loose-head">
            <div>
              <span className="badge accent">
                <i />
                Loose Mode — Unhobbled Session
              </span>
              <p className="set-muted" style={{ marginTop: '0.3rem' }}>
                Direct proving tools (Bash/Python, WebSearch, SQLite workspace.db, qed_tool.py verify / ask-human / checkpoint) + independent referee gate.
              </p>
            </div>
          </div>
          <LooseDbPanel projectId={project.meta.id} running={!!project.meta.running} dbSummary={looseDb} />
          {looseMilestones.length ? (
            <div className="loose-feed">
              {looseMilestones.map((m, idx) => (
                <div key={idx} className={`lm-row ${m.kind || ''}`}>
                  <span className="mono dim">{m.ts}</span>
                  <span className="badge">{m.branch || 'main'}</span>
                  <strong className="lm-title">{m.title}</strong>
                  {m.detail ? <span className="lm-det">{m.detail}</span> : null}
                </div>
              ))}
            </div>
          ) : (
            <div className="loose-empty">
              {project.telemetry?.quota?.waiting ? (
                <>Waiting for quota reset ({project.telemetry.quota.until_hm || 'auto-resume'}) — session will resume automatically.</>
              ) : project.meta?.running ? (
                <>Session running — milestones, self-verifications, and referee checks will stream here live.</>
              ) : (
                <>Press <strong>Start</strong> below — session milestones, self-verifications, and referee checks will stream here live.</>
              )}
            </div>
          )}
          {looseIdeas ? (
            <div className="loose-ideas">
              <div className="sub-cap">Brainstorming Inspiration (strategies/IDEAS.md)</div>
              <MathText text={looseIdeas} block />
            </div>
          ) : null}
        </div>
      ) : drawn ? null : canvas}
    </div>
  );
}
