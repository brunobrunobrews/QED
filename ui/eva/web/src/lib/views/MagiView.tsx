import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { toast } from 'sonner';
import { api } from '../api';
import { MathText } from '../components/MathText';
import { getMagiUnits, strategistIndexFromCall, type MagiUnitMeta } from '../magi';

interface MagiViewProps {
  project: any;
  onRefresh: () => void;
  onOpenRoutes: () => void;
}

function hilbertPoint(order: number, d: number): [number, number] {
  const n = 1 << order;
  let x = 0;
  let y = 0;
  let t = d;
  for (let s = 1; s < n; s <<= 1) {
    const rx = 1 & (t >> 1);
    const ry = 1 & (t ^ rx);
    if (ry === 0) {
      if (rx === 1) {
        x = s - 1 - x;
        y = s - 1 - y;
      }
      const tmp = x;
      x = y;
      y = tmp;
    }
    x += s * rx;
    y += s * ry;
    t >>= 2;
  }
  return [x, y];
}

// Wrap order-two Hilbert tiles around each annulus in polar coordinates.
function ringPath(radius: number) {
  const tiles = Math.round(2*Math.PI*radius/48);
  const parts: string[] = [];
  for (let k=0;k<tiles;k++) {
    for (let i=0;i<16;i++) {
      const [x,y] = hilbertPoint(2,i);
      const angle = 2*Math.PI*(k+(x+0.5)/4)/tiles;
      const r = radius + (y-1.5)*8;
      parts.push((i ? 'L' : 'M')+(r*Math.cos(angle)).toFixed(1)+' '+(r*Math.sin(angle)).toFixed(1));
    }
  }
  return parts.join('');
}

const rings = Array.from({length: 16}, (_,i) => ringPath(314+i*46));

function CircuitField({ beat, live }: { beat: number; live: boolean }) {
  return (
    <svg className="magi-canvas" viewBox="-600 -350 1200 700" preserveAspectRatio="xMidYMid slice" aria-hidden>
      <defs>
        <linearGradient id="magi-spectrum" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="-350" y2="350">
          <stop stopColor="#295b37" />
          <stop offset=".52" stopColor="#968940" />
          <stop offset="1" stopColor="#922427" />
        </linearGradient>
        <linearGradient id="magi-trough">
          <stop stopColor="white" />
          <stop offset=".45" stopColor="black" />
          <stop offset=".55" stopColor="black" />
          <stop offset="1" stopColor="white" />
        </linearGradient>
        <mask id="magi-ripple" maskUnits="userSpaceOnUse" x="-600" y="-350" width="1200" height="700">
          <rect x="-600" y="-350" width="1200" height="700" fill="white" />
          {(!live || beat > 0) && <rect key={live ? beat : 'idle'} className={live ? 'magi-trough' : 'magi-idle-wave'} x="-960" y="-350"
            width="360" height="700" fill="url(#magi-trough)" />}
        </mask>
      </defs>
      <g className="magi-dial" fill="none" stroke="url(#magi-spectrum)" strokeWidth="7" opacity=".78">
        {Array.from({length:30},(_,i) => (
          <circle key={i} r={i<11 ? 60+i*21 : 291+(i-11)*46}
            pathLength="360" strokeDasharray="58 2" transform={'rotate('+i*0.45+')'} />
        ))}
      </g>
      <g fill="none" mask="url(#magi-ripple)" stroke="#60ffb4" strokeWidth="3.7" strokeLinejoin="round" strokeLinecap="round">
        <g className={`magi-rotor${live ? ' is-live' : ''}`}>
          {rings.map((path, i) => (
            <path key={i} d={path} style={{ animationDelay: `${(i * 0.22 - 6.8).toFixed(2)}s` }} />
          ))}
        </g>
      </g>
    </svg>
  );
}

const commands = [
  ['LEMMA', 'State and prove a supporting lemma for '],
  ['REDUCTION', 'Reduce the target to a simpler claim by '],
  ['BOUND', 'Derive a sharp bound for '],
  ['OBSTRUCTION', 'Check for counterexamples or missing hypotheses in '],
];

function CommandRotor({ units, active, open, reports }: {
  reports: Record<number, any>;
  units: MagiUnitMeta[];
  active: Set<number>;
  open: (unit: MagiUnitMeta, prompt: string) => void;
}) {
  const n = Math.max(3, units.length);
  const r = 60 / Math.tan(Math.PI/n);
  const vertices = Array.from({length:n},(_,i) => {
    const a = 2*Math.PI*i/n;
    return [-60*Math.cos(a)+r*Math.sin(a),-60*Math.sin(a)-r*Math.cos(a)].join(',');
  });
  return (
    <svg className="magi-svg" viewBox="-345 -345 690 690" aria-label="MAGI strategist prompts">
      <polygon points={vertices.join(' ')} />
      <text y="-9" fontSize="24">MAGI</text>
      <text y="15" fontSize="25">01</text>
      <text y="27" fontSize="9">Q.E.D.</text>
      {units.map((unit,i) => (
        <g key={unit.index} transform={`rotate(${i*360/n}) translate(0 ${-r})`}
          className={active.has(unit.index) ? 'is-live' : ''}>
          <g transform="skewX(30)">
            <rect key={reports[unit.index]?.critique_rel || reports[unit.index]?.ideation_rel || 'idle'}
              className={reports[unit.index]?.critique_rel || reports[unit.index]?.ideation_rel ? 'unit-report' : ''}
              style={{animationDelay: i*90+'ms'}} x="-60" y="-30" width="120" height="30" />
          </g>
          <text className="magi-name" style={{ animationDelay: `-${i*.83}s` }} x="-9" y="-8" fontSize="20" textLength="103" lengthAdjust="spacingAndGlyphs">{unit.code}</text>
          {commands.map(([label,prompt],j) => (
            <g key={label} role="button" tabIndex={0} aria-label={unit.code+' '+label}
              className="magi-command" transform={`translate(${(j-1.5)*30-17.32} -30)`}
              onClick={() => open(unit,prompt)}
              onKeyDown={e => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  open(unit,prompt);
                }
              }}>
              <rect x="-15" y="-160" width="30" height="160" transform="skewX(30)" />
              <text transform="translate(-46 -80) rotate(-120)" y="7" fontSize="23"
                textLength={Math.min(148,label.length*16)} lengthAdjust="spacingAndGlyphs">{label}</text>
            </g>
          ))}
        </g>
      ))}
    </svg>
  );
}



function fmtSecPadded(sec: number, width = 6): string {
  const s = Math.max(0, Math.floor(sec));
  const raw = String(s).padStart(width, '0');
  return raw.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
}

function fmtSecPlain(sec: number): string {
  return Math.max(0, Math.floor(sec)).toLocaleString('en-US');
}

export function MagiView({ project, onRefresh, onOpenRoutes }: MagiViewProps) {

  const dialog = useRef<HTMLDialogElement>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [draftKey, setDraftKey] = useState('');

  const quick = project?.controls?.quick;
  const routes = project?.routes;
  const hb = project?.activity?.heartbeat;
  const messages: any[] = project?.activity?.messages ?? [];
  const running = !!project?.meta?.running;
  const gate = project?.controls?.gate;

  const strategistCount = Math.max(
    1,
    Math.min(5, Number(quick?.strategist_count ?? routes?.panel?.count ?? 3)),
  );
  const units = useMemo(() => getMagiUnits(strategistCount), [strategistCount]);

  // Per-unit prompt drafts & sending states
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [sendingIdx, setSendingIdx] = useState<number | null>(null);
  const [drawerFile, setDrawerFile] = useState<{ title: string; subtitle: string; content: string } | null>(null);
  const [drawerLoading, setDrawerLoading] = useState(false);

  // Heartbeat tracking & sweep wave trigger (Image 2)
  const [sweepCount, setSweepCount] = useState(0);
  const [lastBeatMs, setLastBeatMs] = useState<number>(() => Date.now());
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [updatingCount, setUpdatingCount] = useState(false);

  const lastSample = useRef({ signature: '', written: 0 });

  // Identify active vs quota-waiting strategist calls right now
  const activeStratCalls = useMemo(() => {
    const active: any[] = hb?.state === 'quiet' ? [] : hb?.active ?? [];
    return active.filter((c) => !c.waiting_until && strategistIndexFromCall(c.call || '') !== null);
  }, [hb?.active, hb?.state]);

  const waitingStratCalls = useMemo(() => {
    const active: any[] = hb?.state === 'quiet' ? [] : hb?.active ?? [];
    return active.filter((c) => !!c.waiting_until && strategistIndexFromCall(c.call || '') !== null);
  }, [hb?.active, hb?.state]);

  const activeIndices = useMemo(() => {
    const set = new Set<number>();
    for (const c of activeStratCalls) {
      const idx = strategistIndexFromCall(c.call || '');
      if (idx === 'chair') {
        units.forEach((u) => set.add(u.index));
      } else if (typeof idx === 'number') {
        set.add(idx);
      }
    }
    return set;
  }, [activeStratCalls, units]);

  const triggerSweep = useCallback(() => {
    setSweepCount((c) => c + 1);
    setLastBeatMs(Date.now());
  }, []);

  // The project API sends age in seconds. Reconstruct the write time and
  // tolerate polling jitter between the runner's five-second heartbeats.
  useEffect(() => {
    const signature = activeStratCalls.map(c => c.call + '/' + c.started).sort().join('|');
    const written = hb?.age == null ? 0 : Date.now() - hb.age * 1000;
    const previous = lastSample.current;
    if (signature !== previous.signature || written > previous.written + 1500) {
      lastSample.current = { signature, written };
      if (signature) triggerSweep();
    }
  }, [hb?.age, activeStratCalls, triggerSweep]);

  // Live 1s clock for the corner counters
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  // Latest panel round metadata (ideation & critique files per strategist)
  const latestRound = useMemo(() => {
    const rounds: any[] = routes?.panel?.rounds ?? [];
    return rounds.length ? rounds[rounds.length - 1] : null;
  }, [routes?.panel?.rounds]);

  const panelistByIdx = useMemo(() => {
    const map: Record<number, any> = {};
    for (const p of latestRound?.panelists ?? []) {
      map[Number(p.index)] = p;
    }
    return map;
  }, [latestRound]);

  // Role config (model + effort) per MAGI unit
  const roleByHandle = useMemo(() => {
    const map: Record<string, any> = {};
    for (const r of quick?.roles ?? []) {
      map[r.id] = r;
    }
    return map;
  }, [quick?.roles]);

  // Phase detection for Top-Left corner box
  const magiPhase = useMemo(() => {
    const calls = activeStratCalls.map((c) => String(c.call || '').toLowerCase());
    if (calls.some((c) => c.includes('chair') || c.includes('synth'))) {
      return { code: 'PHASE C // CHAIR SYNTHESIS', jp: '統合演算中', tone: 'active' as const };
    }
    if (calls.some((c) => c.includes('critique'))) {
      return { code: 'PHASE B // PEER CRITIQUE', jp: '相互検証中', tone: 'active' as const };
    }
    if (calls.some((c) => c.includes('ideate') || c.includes('strategist'))) {
      return { code: 'PHASE A // PARALLEL IDEATION', jp: '並列発想中', tone: 'active' as const };
    }
    if (waitingStratCalls.length) {
      const untilHm = project?.telemetry?.quota?.until_hm || '';
      return {
        code: `QUOTA WAIT // AUTO-RESUME${untilHm ? ' ' + untilHm : ''}`,
        jp: '制限待機',
        tone: 'warn' as const,
      };
    }
    if (gate?.kind === 'map') {
      return { code: 'GATE LOCK // MAP APPROVAL', jp: '戦略承認待機', tone: 'warn' as const };
    }
    if (routes?.has_map) {
      return { code: 'CONSENSUS LOCKED // MAP READY', jp: '合議完了', tone: 'ok' as const };
    }
    return { code: 'STANDBY // MAGI-01 ORIGINAL', jp: '待機状態', tone: 'standby' as const };
  }, [activeStratCalls, waitingStratCalls.length, project?.telemetry?.quota?.until_hm, gate?.kind, routes?.has_map]);

  // Corner 2: Call timeout / remaining budget seconds
  const callTimeoutSec = Number(project?.controls?.config?.call_timeout_seconds ?? 1800) || 1800;
  const activeLongestSec = useMemo(() => {
    if (!activeStratCalls.length) return 0;
    const nowSec = nowMs / 1000;
    return Math.max(...activeStratCalls.map((c) => Math.max(0, nowSec - Number(c.started || nowSec))));
  }, [activeStratCalls, nowMs]);
  const remainingBudgetSec = Math.max(0, callTimeoutSec - activeLongestSec);

  // Corner 3: Consensus & route stats
  const routeCards: any[] = routes?.cards ?? [];
  const unanimousCount = useMemo(
    () =>
      routeCards.filter((c) => {
        const e = Number(c.endorsements || 0);
        return e >= strategistCount || (strategistCount === 1 && e >= 1);
      }).length,
    [routeCards, strategistCount],
  );

  // Corner 4: Time since last heartbeat / strategist runtime
  const secSinceBeat = Math.max(0, Math.floor((nowMs - lastBeatMs) / 1000));
  const stratAgentRow = useMemo(
    () => (project?.activity?.agents ?? []).find((a: any) => a.role === 'strategist'),
    [project?.activity?.agents],
  );

  // -------------------------------------------------------------------------
  // Actions
  // -------------------------------------------------------------------------
  const sendToUnit = async (unit: MagiUnitMeta) => {
    const text = (drafts[draftKey] || '').trim();
    if (!project || !text || sendingIdx !== null) return;
    setSendingIdx(unit.index);
    try {
      await api.postBoard(project.meta.id, text, {
        to: [unit.handle],
        type: 'info',
        force_board: true,
      });
      setDrafts((prev) => ({ ...prev, [draftKey]: '' }));

      if (dialog.current?.dataset.draft === draftKey) dialog.current.close();
      triggerSweep();
      toast.success(`Transmitted to ${unit.code}`, {
        description: `Queued for @${unit.handle} (${unit.lens}).`,
      });
      onRefresh();
    } catch (e: any) {
      toast.error(`Transmission to ${unit.code} failed`, { description: e.message });
    } finally {
      setSendingIdx(null);
    }
  };

  const changeMagiCount = async (nextCount: number) => {
    if (!project || running || updatingCount || nextCount === strategistCount) return;
    setUpdatingCount(true);
    try {
      await api.updateConfig(project.meta.id, { quick: { strategist_count: nextCount } });
      triggerSweep();
      toast.success(`MAGI topology reconfigured`, {
        description: `${nextCount} active unit${nextCount > 1 ? 's' : ''} (${nextCount}-sided core).`,
      });
      onRefresh();
    } catch (e: any) {
      toast.error('Could not update MAGI unit count', { description: e.message });
    } finally {
      setUpdatingCount(false);
    }
  };

  const openTranscript = async (rel: string, title: string, subtitle: string) => {
    dialog.current?.close();
    if (!project || !rel) return;
    setDrawerLoading(true);
    setDrawerFile({ title, subtitle, content: 'Loading transcript…' });
    try {
      const res = await api.getFile(project.meta.id, rel);
      setDrawerFile({ title, subtitle, content: res.content || '(empty file)' });
    } catch {
      setDrawerFile({ title, subtitle, content: '(transcript not yet written)' });
    } finally {
      setDrawerLoading(false);
    }
  };

  const approveMapGate = async () => {
    if (!project) return;
    try {
      await api.gateAction(project.meta.id, 'approve');
      triggerSweep();
      toast.success('MAGI strategy map approved', { description: 'Pipeline resuming.' });
      onRefresh();
    } catch (e: any) {
      toast.error('Approval failed', { description: e.message });
    }
  };

  // Messages specifically involving each MAGI unit
  const unitMessages = useMemo(() => {
    const map: Record<number, any[]> = {};
    for (const u of units) {
      map[u.index] = messages
        .filter(
          (m) =>
            m.type !== 'event' &&
            (m.from === u.handle ||
              (m.to || []).includes(u.handle) ||
              (strategistCount === 1 && (m.from === 'strategist' || (m.to || []).includes('strategist')))),
        )
        .slice(0, 3);
    }
    return map;
  }, [messages, units, strategistCount]);

  return (
    <div className="magi-root">

      <div className="magi-stage">
        <div className="magi-instrument">
          <CircuitField beat={sweepCount} live={activeStratCalls.length > 0} />
          <CommandRotor reports={panelistByIdx} units={units} active={activeIndices} open={(unit,prompt) => {
            setSelected(unit.index);
            const key = unit.handle + prompt;
            setDraftKey(key);
            setDrafts(prev => ({...prev,[key]:prev[key] || prompt}));
            dialog.current?.showModal();
          }} />
        </div>
        {/* Layer 2: Four Corner Telemetry & Action Boxes (Image 1 corners) */}
        <div className="magi-corner magi-tl" data-tone={magiPhase.tone}>
          <span className="magi-pillar" aria-hidden />
          <div className="magi-cbox">
            <div className="magi-chead">
              <span className="magi-ctitle">MAGI-01 DEFENSE SCREEN</span>
              <span className="magi-cjp">{magiPhase.jp}</span>
            </div>
            <div className="magi-csub">{magiPhase.code}</div>
            <div className="magi-topo-row">
              <span className="magi-topo-lbl">UNITS</span>
              <div className="magi-topo-btns" role="group" aria-label="MAGI unit count">
                {[1, 2, 3, 4, 5].map((n) => (
                  <button
                    key={n}
                    type="button"
                    disabled={running || updatingCount}
                    className={strategistCount === n ? 'on' : undefined}
                    onClick={() => changeMagiCount(n)}
                    title={`Configure ${n} MAGI unit${n > 1 ? 's' : ''} (${n}-sided polygon)`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            </div>
          </div>
          <span className="magi-pillar" aria-hidden />
        </div>

        <div className="magi-corner magi-tr" data-tone={activeStratCalls.length ? 'active' : 'standby'}>
          <span className="magi-pillar" aria-hidden />
          <div className="magi-cbox">
            <div className="magi-chead">
              <span className="magi-ctitle">CALL BUDGET REMAINING</span>
              <span className="magi-cjp">制限時間</span>
            </div>
            <div className="magi-cnum">
              <span>{fmtSecPlain(remainingBudgetSec)}</span>
              <small>sec.</small>
            </div>
            <div className="magi-cfoot">
              <span>
                {activeStratCalls.length
                  ? `${activeStratCalls.length} UNIT${activeStratCalls.length > 1 ? 'S' : ''} ACTIVE`
                  : `TIMEOUT CAP ${fmtSecPlain(callTimeoutSec)}s`}
              </span>
              {latestRound?.ideas_rel ? (
                <button
                  type="button"
                  className="magi-mini-btn"
                  onClick={() => openTranscript(latestRound.ideas_rel, 'MAGI-01 CORE // IDEAS.md', 'Chair Synthesis')}
                >
                  IDEAS.md
                </button>
              ) : null}
            </div>
          </div>
          <span className="magi-pillar" aria-hidden />
        </div>

        <div className="magi-corner magi-bl" data-tone={gate?.kind === 'map' ? 'warn' : routes?.has_map ? 'ok' : 'standby'}>
          <span className="magi-pillar" aria-hidden />
          <div className="magi-cbox">
            <div className="magi-chead">
              <span className="magi-ctitle">CONSENSUS // VOTE MATRIX</span>
              <span className="magi-cjp">合議判定</span>
            </div>
            <div className="magi-cnum compact">
              <span>
                {routes?.has_map
                  ? `${String(routeCards.length).padStart(2, '0')} ROUTES`
                  : 'NO MAP'}
              </span>
              {routes?.has_map ? <small>{unanimousCount} UNAN.</small> : null}
            </div>
            <div className="magi-cfoot">
              {gate?.kind === 'map' ? (
                <button type="button" className="magi-mini-btn hot" onClick={approveMapGate}>
                  APPROVE MAP ▶
                </button>
              ) : (
                <button type="button" className="magi-mini-btn" onClick={onOpenRoutes}>
                  ROUTES TAB →
                </button>
              )}
              <button
                type="button"
                className="magi-mini-btn"
                onClick={triggerSweep}
                title="Trigger MAGI heartbeat sweep scan"
              >
                PING SWEEP
              </button>
            </div>
          </div>
          <span className="magi-pillar" aria-hidden />
        </div>

        <div className="magi-corner magi-br" data-tone={activeStratCalls.length ? 'ok' : 'standby'}>
          <span className="magi-pillar" aria-hidden />
          <div className="magi-cbox">
            <div className="magi-chead">
              <span className="magi-ctitle">TIME SINCE HEARTBEAT</span>
              <span className="magi-cjp">同期鼓動</span>
            </div>
            <div className="magi-cnum">
              <span>{fmtSecPadded(activeStratCalls.length ? secSinceBeat : Math.round(stratAgentRow?.seconds || 0))}</span>
              <small>sec.</small>
            </div>
            <div className="magi-cfoot">
              <span>
                {activeStratCalls.length
                  ? `HEARTBEAT LIVE · #${sweepCount}`
                  : stratAgentRow?.calls
                    ? `${stratAgentRow.calls} MAGI CALLS LOGGED`
                    : 'AWAITING STRATEGIST PULSE'}
              </span>
            </div>
          </div>
          <span className="magi-pillar" aria-hidden />
        </div>


        <dialog ref={dialog} data-draft={draftKey} className="magi-terminal" onClose={() => setSelected(null)}>
          {units.filter(u => u.index === selected).map(u => {
            const isAct = activeIndices.has(u.index);
            const pInfo = panelistByIdx[u.index];
            const roleInfo = roleByHandle[u.handle] || roleByHandle['strategist'];
            const thread = unitMessages[u.index] || [];
            const activeCall = activeStratCalls.find((c) => {
              const idx = strategistIndexFromCall(c.call || '');
              return idx === u.index || idx === 'chair';
            });
            const callElapsed = activeCall
              ? Math.max(0, Math.floor(nowMs / 1000 - Number(activeCall.started || nowMs / 1000)))
              : 0;

            return (
              <section
                key={u.index}
                className={`magi-wing${isAct ? " active" : ""}`}
                aria-label={`${u.code} prompt terminal`}
              >

                <button type="button" className="magi-mini-btn" onClick={() => dialog.current?.close()}>CLOSE &times;</button>
                <div className="magi-wing-head">
                  <div className="magi-wing-id">
                    <span className="magi-wing-code">{u.code}</span>
                    <span className="magi-wing-aspect">{u.aspect}</span>
                  </div>
                  <span className={`magi-wing-state${isAct ? ' live' : pInfo ? ' ok' : ''}`}>
                    <i />
                    {isAct ? `LIVE ${callElapsed}s` : pInfo ? 'READY' : 'STANDBY'}
                  </span>
                </div>

                <div className="magi-wing-meta">
                  <span className="magi-wing-lens" title={u.lens}>
                    {pInfo?.lens || u.lens}
                  </span>
                  <span className="magi-wing-model">{pInfo?.model || roleInfo?.model || 'default'}</span>
                </div>

                <div className="magi-wing-compose">
                  <textarea
                    rows={5}
                    autoFocus
                    aria-label={u.code+' prompt'}
                    disabled={sendingIdx === u.index}
                    value={drafts[draftKey] || ''}
                    placeholder={`Direct prompt to ${u.code}… (Ctrl+Enter)`}
                    onChange={(e) => {
                      const val = e.currentTarget.value;
                      setDrafts((prev) => ({ ...prev, [draftKey]: val }));
                    }}
                    onKeyDown={(e) => {
                      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                        e.preventDefault();
                        sendToUnit(u);
                      }
                    }}
                  />
                  <button
                    type="button"
                    className="magi-tx-btn"
                    disabled={sendingIdx !== null || !(drafts[draftKey] || '').trim()}
                    onClick={() => sendToUnit(u)}
                    title={`Send message to ${u.code} (@${u.handle})`}
                  >
                    TX ▶
                  </button>
                </div>

                {(thread.length > 0 || pInfo?.ideation_rel || pInfo?.critique_rel) ? (
                  <div className="magi-wing-foot">
                    {thread.length > 0 ? (
                      <div className="magi-wing-last" title={thread[0].text}>
                        <span className="mono">#{thread[0].id}</span>
                        <span>{thread[0].text.replace(/\s+/g, ' ').slice(0, 62)}</span>
                      </div>
                    ) : (
                      <span className="magi-wing-hint">No direct messages yet</span>
                    )}
                    <div className="magi-wing-docs">
                      {pInfo?.ideation_rel ? (
                        <button
                          type="button"
                          className="magi-mini-btn"
                          onClick={() =>
                            openTranscript(pInfo.ideation_rel, `${u.code} // IDEATION`, pInfo.lens || u.lens)
                          }
                        >
                          IDEATION
                        </button>
                      ) : null}
                      {pInfo?.critique_rel ? (
                        <button
                          type="button"
                          className="magi-mini-btn"
                          onClick={() =>
                            openTranscript(pInfo.critique_rel, `${u.code} // CRITIQUE`, pInfo.lens || u.lens)
                          }
                        >
                          CRITIQUE
                        </button>
                      ) : null}
                    </div>
                  </div>
                ) : null}
              </section>
            );

          })}
        </dialog>

        {/* Transcript Inspector Slide-Over */}
        <AnimatePresence>
          {drawerFile ? (
            <motion.aside
              key="magi-drawer"
              className="magi-drawer"
              initial={{ x: 28, opacity: 0 }}
              animate={{ x: 0, opacity: 1 }}
              exit={{ x: 28, opacity: 0 }}
              transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            >
              <div className="magi-drawer-head">
                <div>
                  <div className="magi-drawer-title">{drawerFile.title}</div>
                  <div className="magi-drawer-sub">{drawerFile.subtitle}</div>
                </div>
                <button
                  type="button"
                  className="btn-icon"
                  aria-label="Close transcript"
                  onClick={() => setDrawerFile(null)}
                >
                  ×
                </button>
              </div>
              <div className="magi-drawer-body selectable">
                {drawerLoading ? (
                  <span className="muted">Loading transcript…</span>
                ) : (
                  <MathText text={drawerFile.content} block />
                )}
              </div>
            </motion.aside>
          ) : null}
        </AnimatePresence>
      </div>
    </div>
  );
}
