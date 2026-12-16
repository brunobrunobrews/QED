import { publicHandle } from '../roles';
import { useEffect, useState } from 'react';
import { api, type Subagent } from '../api';
import { MathText } from './MathText';

const STATE_BADGE: Record<string, string> = { running: 'accent', done: 'ok', failed: 'bad', cancelled: '' };

function duration(s: Subagent): string {
  const end = s.ended ?? Date.now() / 1000;
  const secs = Math.max(0, Math.round(end - s.started));
  return secs < 60 ? `${secs}s` : `${Math.floor(secs / 60)}m ${secs % 60}s`;
}

/** Helpers that agents summoned with a qed-subagents block (newest first). */
export function SubagentsPanel({ projectId, running }: { projectId: string; running: boolean }) {
  const [rows, setRows] = useState<Subagent[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    const load = () => api.subagents(projectId).then((d) => alive && setRows(d.subagents)).catch(() => {});
    load();
    const timer = running ? window.setInterval(load, 4000) : undefined;
    return () => { alive = false; if (timer) window.clearInterval(timer); };
  }, [projectId, running]);

  if (!rows.length) return null;
  const live = rows.filter((r) => r.state === 'running').length;
  return (
    <div className="card subagents-panel">
      <div className="loose-head">
        <span className="badge accent"><i />Subagents</span>
        <span className="set-muted">{rows.length} summoned{live ? ` · ${live} running` : ''}</span>
      </div>
      <div className="loose-feed">
        {rows.map((r) => (
          <div key={r.id} className={`lm-row ${r.state === 'done' ? 'verified' : r.state === 'failed' ? 'verify_fail' : 'proving'}`}
               style={{ cursor: r.result ? 'pointer' : 'default' }}
               onClick={() => setOpen(open === r.id ? null : r.id)}>
            <span className={`badge ${STATE_BADGE[r.state] ?? ''}`}>{r.state}</span>
            <span className="badge">@{publicHandle(r.parent)}</span>
            {r.branch ? <span className="badge">{r.branch}</span> : null}
            <span style={{ flex: 1, minWidth: '12rem' }}><MathText text={r.task} /></span>
            <span className="mono dim">{[r.model, duration(r)].filter(Boolean).join(' · ')}</span>
            {open === r.id && r.result ? (
              <div style={{ flexBasis: '100%', whiteSpace: 'pre-wrap' }}><MathText text={r.result} block /></div>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
