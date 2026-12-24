import { useCartography } from '../../../../../web/src/lib/components/Cartographer';
﻿import { HexProgress, RouteRails } from '../eva/ProofInstruments';
import { ConstellationGraph } from '../../../../../web/src/lib/components/ConstellationGraph';
import { EvaHexField } from '../evangelion/hex-field';
import { useState } from 'react';
import { Gauge } from '../eva/Atmosphere';
import { AnimatePresence, motion } from 'motion/react';

import { MathText } from '../components/MathText';
import { SubagentsPanel } from '../../../../../web/src/lib/components/SubagentsPanel';
import { LooseDbPanel } from '../../../../../web/src/lib/components/LooseDbPanel';
import { EvaLevelBars } from '../eva/EvaLevelBars';
import { EvaWaveformStrip } from '../eva/EvaWaveformStrip';
import { getMagiUnits, magiDisplayText, strategistIndexFromCall } from '../magi';

interface OverviewViewProps {
  project: any;
  onOpenProof: () => void;
  onOpenMagi?: () => void;
  onSteer: (prompt: string) => void;
}

export function OverviewView({ project, onOpenProof, onOpenMagi, onSteer }: OverviewViewProps) {
  const [instrument,setInstrument] = useState<'Circuit'|'Compare'>('Circuit');
  const [search,setSearch] = useState('');
  const [selectedId,setSelectedId] = useState<string|null>(null);
  const [copiedSteer,setCopiedSteer] = useState(false);

  const stageFlow = project.stage_flow;
  const maps = useCartography(project);
  const graph = maps.graph;
  const isLoose = project.meta?.harness_mode === 'loose';
  const looseMilestones: any[] = project.loose?.milestones ?? [];
  const looseIdeas: string = project.loose?.ideas ?? '';
  const looseDb: { exists?: boolean; tables?: { name: string; rows: number }[]; total_rows?: number } =
    project.loose?.db ?? { exists: false, tables: [], total_rows: 0 };

  const selected = graph.nodes?.find((node:any)=>node.id===selectedId);

  const displayStages = isLoose
    ? (() => {
        const hasSession =
          !!project.meta?.started || looseMilestones.length > 0 || (looseDb.total_rows ?? 0) > 0 || stageFlow.proved;
        const hasVerify =
          stageFlow.proved ||
          looseMilestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verify_fail' || m.kind === 'verified');
        const running = !!project.meta?.running;
        return [
          {
            id: 'session',
            label: 'Unhobbled Session',
            done: hasSession && (!running || hasVerify || stageFlow.proved),
            active: running && !hasVerify && !stageFlow.proved,
          },
          {
            id: 'referee',
            label: 'Referee Verify',
            done: stageFlow.proved || looseMilestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verified'),
            active: running && hasVerify && !stageFlow.proved,
          },
          {
            id: 'proved',
            label: 'Proved',
            done: !!stageFlow.proved,
            active: false,
          },
        ];
      })()
    : stageFlow.stages;

  return (
    <div className="ov">
      <div className="stage-bar card">
        {!stageFlow.institutional && <><HexProgress key={project.meta.id} percent={stageFlow.percent} />
        <Gauge percent={stageFlow.percent} heartbeat={project.activity?.heartbeat} running={project.meta.running}/></>}
        <div className="stages">
          {displayStages.map((st: any, i: number) => (
            <div key={st.id || st.label} style={{ display: 'contents' }}>
              <div className={`st-node${st.done ? ' done' : ''}${st.active ? ' active' : ''}`}>
                <span className="st-dot">
                  {st.active ? <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} /> : st.done ? '✓' : i + 1}
                </span>
                <span className="st-lbl">{st.label}</span>
              </div>
              {i < displayStages.length - 1 ? <span className={`st-line${st.done ? ' done' : ''}`} /> : null}
            </div>
          ))}
        </div>
        {stageFlow.live_detail ? (
          <span className="badge accent">{magiDisplayText(stageFlow.live_detail)}</span>
        ) : stageFlow.proved ? (
          <button type="button" className="btn-pill accent stage-cta" onClick={onOpenProof}>
            Read proof →
          </button>
        ) : null}
      </div>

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
                  <strong className="lm-title">{magiDisplayText(m.title)}</strong>
                  {m.detail ? <span className="lm-det">{magiDisplayText(m.detail)}</span> : null}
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
                <>Press <strong>Start</strong> in the prompt dock — session milestones, self-verifications, and referee checks will stream here live.</>
              )}
            </div>
          )}
          {looseIdeas ? (
            <div className="loose-ideas">
              <div className="sub-cap">MAGI-01 Brainstorming Inspiration (strategies/IDEAS.md)</div>
              <MathText text={looseIdeas} block />
            </div>
          ) : null}
        </div>
      ) : (
      <div className="ov-hud-grid">
      <div className="canvas-shell card">
        <div className="eva-tab-bar">
          <span className="eva-tab-head">
            PROOF ANALYSER <span className="jp">証明空間解析</span>
          </span>
          <div className="instrument-switch">
            {(['Circuit','Compare'] as const).map(mode=>
              <button key={mode} aria-pressed={mode===instrument} onClick={()=>{
                setInstrument(mode); setSelectedId(null);
              }}>{mode}</button>)}
          </div>
          <span className="eva-tab-meta">
            {(graph.nodes || []).length} NODES // {(graph.clusters || []).length} ROUTES // {stageFlow.institutional?'HYBRID':stageFlow.percent+'% SYNC'}
          </span>
        </div>
      <div className="canvas-card eva-hex-bg">
        {instrument==='Circuit' && !graph.clusters?.length ? (
          <div className="eva-canvas-hex-bg">
            <EvaHexField
              mode={project.telemetry?.quota?.waiting ? 'spread' : project.meta?.status === 'Failed' ? 'breach' : 'operation'}
              intensity={project.meta?.running ? 68 : 42}
              label={false}
              bands={false}
              frame={false}
              interactive={false}
              spreadLoop
            />
          </div>
        ) : null}
        {instrument==='Circuit' && graph.clusters?.length > 0 && (
          <ConstellationGraph
            look="eva"
            projectId={project.meta.id}
            graph={graph}
            maps={maps}
            search={search}
            onSearchChange={setSearch}
            selectedId={selectedId}
            onSelect={setSelectedId}
          />
        )}
        {instrument==='Compare' && (() => {
          const running = !!project.meta?.running;
          const started = !!project.meta?.started;
          const quota = project.telemetry?.quota;
          const quotaWaiting = !!quota?.waiting;
          const stt = project.meta?.status || '';
          const liveDet = stageFlow?.live_detail || '';
          const empty = quotaWaiting
            ? {
                tone: 'warn' as const,
                title: `QUOTA WAIT // RESUMES ${quota.until_hm || 'SOON'}`,
                sub: `Strategists are paused until ${quota.until_hm || 'quota refills'} and will resume automatically to populate candidate routes.`,
              }
            : running && project.meta?.harness_mode === 'hybrid'
              ? {tone:'active' as const,title:'RESEARCH IN PROGRESS',sub:'See Research for current questions. Tight routes appear here when mapped.'}
            : running
              ? {
                  tone: 'active' as const,
                  title: 'MAPPING PROOF SPACE // 戦略解析中',
                  sub: `${liveDet ? liveDet + ' — ' : ''}Candidate routes will appear side-by-side here as soon as the strategy map completes.`,
                }
              : stt === 'Failed'
                ? {
                    tone: 'bad' as const,
                    title: 'PIPELINE HALTED // 異常停止',
                    sub: 'Inspect the crash banner above or the Activity tab, then click Continue in the prompt dock.',
                  }
                : started
                  ? {
                      tone: 'standby' as const,
                      title: 'NO ROUTES MAPPED YET // 経路未生成',
                      sub: 'Click Continue in the prompt dock to resume proof search and generate candidate routes.',
                    }
                  : {
                      tone: 'standby' as const,
                      title: 'AWAITING START // 起動待機',
                      sub: 'Press Start in the prompt dock — candidate routes will line up side-by-side here as the run develops.',
                    };
          return (
            <RouteRails
              cards={project.routes?.cards ?? []}
              pick={id=>setSelectedId('S:'+id)}
              emptyTitle={empty.title}
              emptySub={empty.sub}
              emptyTone={empty.tone}
            />
          );
        })()}

        {instrument!=='Compare' && !graph.clusters?.length ? (() => {
          const running = !!project.meta?.running;
          const started = !!project.meta?.started;
          const quota = project.telemetry?.quota;
          const quotaWaiting = !!quota?.waiting;
          const stt = project.meta?.status || '';
          const liveDet = stageFlow?.live_detail || '';
          return (
            <div className="empty-hint" style={{ zIndex: 2 }}>
              <div className="empty-hint-card">
                <div className="eh-title">
                  {quotaWaiting
                    ? `Quota wait — resumes ${quota.until_hm || 'at reset'}`
                    : running
                      ? project.meta?.harness_mode === 'hybrid' ? 'Research in progress' : 'Mapping proof space…'
                      : stt === 'Failed'
                        ? 'Pipeline halted'
                        : started
                          ? 'No routes mapped yet'
                          : 'Awaiting Start'}
                </div>
                <div className="eh-sub">
                  {project.meta?.harness_mode === 'hybrid' && !quotaWaiting && stt!=='Failed' ? (
                    <>Open Research for current questions, colleagues and the Field Synthesizer’s account. A strategy map is optional in Hybrid.</>
                  ) : quotaWaiting ? (
                    <>
                      Strategists are paused until <strong>{quota.until_hm || 'quota refills'}</strong> and will resume
                      automatically to populate candidate routes.
                    </>
                  ) : running ? (
                    <>
                      {liveDet ? <>{liveDet} — </> : null}
                      Agents are running. Candidate routes and proof steps will appear here as soon as the strategy map completes.
                    </>
                  ) : stt === 'Failed' ? (
                    <>Inspect the crash banner above or the Activity tab, then click <strong>Continue</strong> in the prompt dock.</>
                  ) : started ? (
                    <>Click <strong>Continue</strong> in the prompt dock to resume proof search and populate the map.</>
                  ) : (
                    <>Press <strong>Start</strong> in the prompt dock — candidate routes and proof steps appear here as the run develops.</>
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
                <span className="leg-name">{c.label}</span>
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
              failing
            </span>
            <span>
              <i className="leg-sq" />
              lemma
            </span>
          </div>
        </div>
      ) : null}
      </div>

      {/* Image 3 Right-Hand Telemetry Rail (MAGI Status, Band Levels, Sync Harmonics) */}
      <aside className="ov-side-rail">
        <div className="eva-widget card">
          <div className="eva-tab-bar">
            <span className="eva-tab-head">
              MAGI-01 <span className="jp">合議演算</span>
            </span>
            <span className="eva-tab-meta">{project.controls?.quick?.strategist_count ?? 3} UNITS</span>
          </div>
          <div className="eva-widget-body">
            {getMagiUnits(project.controls?.quick?.strategist_count ?? 3).map((u) => {
              const activeList: any[] = project.activity?.heartbeat?.active ?? [];
              const activeNow = activeList.some((c: any) => {
                if (c.waiting_until) return false;
                const idx = strategistIndexFromCall(c.call || '');
                return idx === u.index || idx === 'chair';
              });
              const waitingNow = !activeNow && activeList.some((c: any) => {
                if (!c.waiting_until) return false;
                const idx = strategistIndexFromCall(c.call || '');
                return idx === u.index || idx === 'chair';
              });
              return (
                <div key={u.index} className="eva-mini-kv">
                  <span>{u.code}</span>
                  <b style={{ color: activeNow ? 'var(--ok)' : waitingNow ? 'var(--warn)' : 'var(--accent-text)' }}>
                    {activeNow ? 'ACTIVE' : waitingNow ? 'QUOTA WAIT' : project.routes?.has_map ? 'LOCKED' : 'STANDBY'}
                  </b>
                </div>
              );
            })}
            {onOpenMagi ? (
              <button
                type="button"
                className="btn-pill accent"
                style={{ width: '100%', height: '1.85rem', marginTop: '0.2rem', fontSize: '0.76rem' }}
                onClick={onOpenMagi}
              >
                Open MAGI Screen →
              </button>
            ) : null}
          </div>
        </div>

        <div className="eva-widget card">
          <div className="eva-tab-bar">
            <span className="eva-tab-head">
              BAND LEVELS <span className="jp">帯域進捗</span>
            </span>
          </div>
          <div className="eva-widget-body">
            <EvaLevelBars
              segments={9}
              columns={
                (project.routes?.cards?.length
                  ? project.routes.cards.slice(0, 6).map((c: any) => ({
                      key: c.id,
                      label: c.id,
                      value: c.status === 'succeeded' ? 100 : Math.max(8, Number(c.progress_pct || 0)),
                      tone:
                        c.status === 'succeeded'
                          ? ('mint' as const)
                          : c.status === 'refuted' || c.status === 'failed'
                            ? ('red' as const)
                            : ('amber' as const),
                    }))
                  : displayStages.slice(0, 6).map((st: any) => ({
                      key: st.id || st.label,
                      label: (st.label || '').slice(0, 4),
                      value: st.done ? 100 : st.active ? 64 : 12,
                      tone: st.done ? ('mint' as const) : ('amber' as const),
                    })))
              }
            />
          </div>
        </div>

        <div className="eva-widget card">
          <div className="eva-tab-bar">
            <span className="eva-tab-head">
              SYNC HARMONICS <span className="jp">同期波形</span>
            </span>
          </div>
          <div className="eva-widget-body">
            <EvaWaveformStrip
              active={!!project.meta?.running && !project.telemetry?.quota?.waiting}
              intensity={Math.min(1, ((project.activity?.heartbeat?.active ?? []).filter((a: any) => !a.waiting_until).length) * 0.25 + 0.2)}
              height={144}
              pulseKey={project.telemetry?.usage?.calls ?? 0}
            />
            <div className="eva-mini-kv">
              <span>CALLS</span>
              <b>{project.telemetry?.usage?.calls ?? 0}</b>
            </div>
            <div className="eva-mini-kv">
              <span>CACHE HIT</span>
              <b>{project.telemetry?.usage?.cache_hit_pct ?? 0}%</b>
            </div>
            <div className="eva-mini-kv">
              <span>LEMMAS</span>
              <b>{project.routes?.lemmas?.length ?? 0}</b>
            </div>
          </div>
        </div>
      </aside>
      </div>
      )}
    </div>
  );
}
