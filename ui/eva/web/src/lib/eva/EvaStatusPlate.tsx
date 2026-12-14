// Image 3 top-right chamfered status plate ("HARMONICS STATUS / 波形 異常 / DEVIATION")
// Adapted from EVA-UI (https://www.ff.bio/r/eva-status-plate.json)

export type EvaPlateTone = 'standby' | 'active' | 'ok' | 'warn' | 'alert';

export function statusToEvaPlate(status: string): { word: string; jp: string; tone: EvaPlateTone } {
  const s = (status || '').toLowerCase();
  if (s === 'complete' || s === 'proof verified' || s === 'proved') {
    return { word: 'SYNCHRONIZED', jp: '証明完了', tone: 'ok' };
  }
  if (s === 'waiting') {
    return { word: 'WAITING', jp: '待機中', tone: 'standby' };
  }
  if (s === 'running') {
    return { word: 'EXECUTING', jp: '演算中', tone: 'active' };
  }
  if (s === 'awaiting approval') {
    return { word: 'GATE LOCK', jp: '承認待機', tone: 'warn' };
  }
  if (s === 'paused' || s === 'waiting for quota' || s === 'usage limit') {
    return { word: 'DEVIATION', jp: '一時停止', tone: 'warn' };
  }
  if (s === 'failed') {
    return { word: 'CRITICAL', jp: '異常検知', tone: 'alert' };
  }
  return { word: 'STANDBY', jp: '待機状態', tone: 'standby' };
}

export function EvaStatusPlate({
  label = 'HARNESS STATUS',
  status,
  activeCount = 0,
}: {
  label?: string;
  status: string;
  activeCount?: number;
}) {
  const p = statusToEvaPlate(status);
  const pips = Math.max(0, Math.min(4, activeCount || (p.tone === 'active' ? 3 : p.tone === 'ok' ? 4 : 1)));
  return (
    <div className="eva-plate" data-tone={p.tone} title={`System Status: ${status}`}>
      <span className="eva-plate-bar" aria-hidden />
      <div className="eva-plate-body">
        <div className="eva-plate-top">
          <span className="eva-plate-lbl">{label}</span>
          <span className="eva-plate-jp">{p.jp}</span>
        </div>
        <div className="eva-plate-bottom">
          <span className="eva-plate-pips" aria-hidden>
            {[0, 1, 2, 3].map((i) => (
              <i key={i} className={i < pips ? 'lit' : undefined} />
            ))}
          </span>
          <span className="eva-plate-word">{p.word}</span>
        </div>
      </div>
    </div>
  );
}
