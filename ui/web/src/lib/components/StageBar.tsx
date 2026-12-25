import type { ReactNode } from 'react';
import { ProgressRing } from './ProgressRing';

export interface Stage { id?: string; key?: string; label: string; done: boolean; active: boolean }

/** The project's stages: Survey → Map Routes → Plan → Prove → Verify → Proved (Loose mode has its own three). */
export function projectStages(project: any): Stage[] {
  const stageFlow = project.stage_flow ?? { stages: [], proved: false };
  if (project.meta?.harness_mode !== 'loose') return stageFlow.stages ?? [];
  const milestones: any[] = project.loose?.milestones ?? [];
  const rows = project.loose?.db?.total_rows ?? 0;
  const hasSession = !!project.meta?.started || milestones.length > 0 || rows > 0 || stageFlow.proved;
  const hasVerify =
    stageFlow.proved || milestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verify_fail' || m.kind === 'verified');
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
      done: stageFlow.proved || milestones.some((m) => m.kind === 'verify_pass' || m.kind === 'verified'),
      active: running && hasVerify && !stageFlow.proved,
    },
    { id: 'proved', label: 'Proved', done: !!stageFlow.proved, active: false },
  ];
}

/** The stage now in progress, else the last one reached. */
export function currentStage(stages: Stage[]): Stage | undefined {
  return stages.find((s) => s.active) ?? [...stages].reverse().find((s) => s.done);
}

/** The project's progress bar: ring, stages, and the live call or a way to the proof. */
export function StageBar({
  project, onOpenProof, className = '', extra,
}: { project: any; onOpenProof?: () => void; className?: string; extra?: ReactNode }) {
  const stageFlow = project.stage_flow ?? { stages: [], percent: 0, proved: false };
  const stages = projectStages(project);
  return (
    <div className={`stage-bar card ${className}`.trim()}>
      {!stageFlow.institutional && <ProgressRing percent={stageFlow.percent} done={stageFlow.proved} size={40} />}
      <div className="stages">
        {stages.map((st, i) => (
          <div key={st.id || st.key || st.label} style={{ display: 'contents' }}>
            <div className={`st-node${st.done ? ' done' : ''}${st.active ? ' active' : ''}`}>
              <span className="st-dot">
                {st.active ? <span className="spin" style={{ width: '0.65rem', height: '0.65rem' }} /> : st.done ? '✓' : i + 1}
              </span>
              <span className="st-lbl">{st.label}</span>
            </div>
            {i < stages.length - 1 ? <span className={`st-line${st.done ? ' done' : ''}`} /> : null}
          </div>
        ))}
      </div>
      {stageFlow.live_detail ? (
        <span className="badge accent">{stageFlow.live_detail}</span>
      ) : stageFlow.proved && onOpenProof ? (
        <button type="button" className="btn-pill primary stage-cta" onClick={onOpenProof}>
          Read proof →
        </button>
      ) : null}
      {extra}
    </div>
  );
}
