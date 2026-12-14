// Image 3 bottom status strip: beveled 7-segment elapsed timer + NERV telemetry ticker.

import { useEffect, useState } from 'react';
import { EvaSevenSeg } from './SevenSeg';

function fmtClock(totalSec: number): string {
  const s = Math.max(0, Math.floor(totalSec));
  const hh = Math.floor(s / 3600);
  const mm = Math.floor((s % 3600) / 60);
  const ss = s % 60;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
}

export function EvaTicker({
  project,
  running,
}: {
  project: any;
  running: boolean;
}) {
  const [nowSec, setNowSec] = useState(() => Math.floor(Date.now() / 1000));

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNowSec(Math.floor(Date.now() / 1000)), 1000);
    return () => clearInterval(id);
  }, [running]);

  const quotaWaiting = !!project?.telemetry?.quota?.waiting;
  const swimSpan = Math.round(project?.activity?.swimlane?.span || 0);
  const active = (project?.activity?.heartbeat?.active ?? []).filter((a: any) => !a?.waiting_until);
  const liveExtra =
    running && !quotaWaiting && active.length
      ? Math.max(0, nowSec - Math.floor(Number(active[0]?.started || nowSec)))
      : 0;
  const elapsed = Math.max(swimSpan, liveExtra);

  const pct = project?.stage_flow?.percent ?? 0;
  const magiCount = project?.controls?.quick?.strategist_count ?? 3;
  const mode = (project?.meta?.harness_mode || 'tight').toUpperCase();
  const status = (project?.meta?.status || 'STANDBY').toUpperCase();
  const liveDetail = project?.stage_flow?.live_detail || '';
  const routesTried = project?.routes?.tried ?? 0;
  const routesTotal = project?.routes?.total ?? 0;

  const segments = [
    quotaWaiting ? `QUOTA WAIT // 制限待機` : status === 'WAITING' ? 'WAITING FOR SUBPROJECT' : running ? `ACTIVE LINK // 演算中` : `STAND BY // 待機`,
    `MAGI-01 CORE [${magiCount} UNITS]`,
    `MODE // ${mode}`,
    `STATUS // ${status}`,
    routesTotal > 0 ? `ROUTES // ${routesTried}/${routesTotal}` : null,
    !quotaWaiting && liveDetail ? `EXEC // ${liveDetail.toUpperCase()}` : null,
    quotaWaiting && project?.telemetry?.quota?.until_hm ? `AUTO-RESUME // ${project.telemetry.quota.until_hm}` : null,
    project?.controls?.gate ? `WARNING // APPROVAL GATE ACTIVE // 承認待機` : null,
    project?.controls?.pause ? `CAUTION // STRATEGY BUDGET EXHAUSTED // 戦略上限` : null,
  ].filter(Boolean);

  const line = segments.join('   //   ');

  return (
    <div className="eva-ticker-bar">
      <div className="eva-ticker-clocks">
        <div className="eva-ticker-readout">
          <EvaSevenSeg value={`${String(pct).padStart(2, '0')}.0`} className="eva-7seg-sm" ariaLabel={`${pct} percent`} />
          <span className="eva-ticker-sub">SYNC.%</span>
        </div>
        <div className="eva-ticker-readout">
          <EvaSevenSeg value={fmtClock(elapsed)} className="eva-7seg-md" ariaLabel={`Elapsed ${fmtClock(elapsed)}`} />
          <span className="eva-ticker-sub">T+ ELAPSED</span>
        </div>
      </div>
      <div className="eva-ticker-rail" aria-label="System telemetry ticker">
        <div className={`eva-ticker-track${running && !quotaWaiting ? ' moving' : ''}`}>
          <span>{line}</span>
          <span aria-hidden>{line}</span>
        </div>
      </div>
    </div>
  );
}
