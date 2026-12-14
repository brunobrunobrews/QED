import { useEffect, useState } from 'react';
import { EvaCountdownDigits } from '../evangelion/seven-seg';
import { EvaConnectors, connectorsPreset, useConnectorsAutoplay } from '../evangelion/connectors';

export function NerveConnectorsAutoplay() {
  const live = useConnectorsAutoplay(connectorsPreset('critical'));
  return <EvaConnectors value={live} interactive={false} />;
}

interface EvaQuotaReestablishmentProps {
  quota: {
    waiting: boolean;
    until?: string;
    until_ts?: number;
    until_hm?: string;
    remaining_s?: number;
    remaining_text?: string;
    provider?: string;
    message?: string;
  };
  waitingUntilTs?: number;
  retry: React.ReactNode;
  onStop?: () => void;
}

function resolveTargetMs(quota: EvaQuotaReestablishmentProps['quota'], waitingUntilTs?: number): number {
  if (waitingUntilTs && waitingUntilTs > 0) return waitingUntilTs * 1000;
  if (quota.until_ts && quota.until_ts > 0) return quota.until_ts * 1000;
  if (quota.until) {
    const parsed = Date.parse(quota.until);
    if (!Number.isNaN(parsed)) return parsed;
  }
  if (quota.until_hm && /^\d{1,2}:\d{2}$/.test(quota.until_hm)) {
    const [hh, mm] = quota.until_hm.split(':').map(Number);
    const now = new Date();
    const t = new Date(now.getFullYear(), now.getMonth(), now.getDate(), hh, mm, 0, 0);
    if (t.getTime() <= now.getTime()) t.setDate(t.getDate() + 1);
    return t.getTime();
  }
  if (typeof quota.remaining_s === 'number' && quota.remaining_s > 0) {
    return Date.now() + quota.remaining_s * 1000;
  }
  return Date.now();
}

export function EvaQuotaReestablishment({ quota, waitingUntilTs, retry, onStop }: EvaQuotaReestablishmentProps) {
  const [targetMs, setTargetMs] = useState<number>(() => resolveTargetMs(quota, waitingUntilTs));
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const [compact, setCompact] = useState(false);

  useEffect(() => {
    const next = resolveTargetMs(quota, waitingUntilTs);
    if (next > 0) setTargetMs(next);
  }, [waitingUntilTs, quota.until_ts, quota.until, quota.until_hm]);

  const remMs = Math.max(0, targetMs - nowMs);
  const remSec = Math.floor(remMs / 1000);
  const underTenMin = remSec < 600;
  const isDanger = remSec <= 300;

  useEffect(() => {
    const interval = underTenMin ? 55 : 250;
    const id = window.setInterval(() => setNowMs(Date.now()), interval);
    return () => clearInterval(id);
  }, [underTenMin]);

  let d1: string;
  let d2: string;
  let d3: string;
  let unitCaption: string;

  if (underTenMin) {
    const m = Math.floor(remMs / 60000);
    const s = Math.floor((remMs % 60000) / 1000);
    const cs = Math.floor((remMs % 1000) / 10);
    d1 = String(m);
    d2 = String(s).padStart(2, '0');
    d3 = String(cs).padStart(2, '0');
    unitCaption = 'MINS : SECS : CENTIS';
  } else {
    const h = Math.floor(remSec / 3600);
    const m = Math.floor((remSec % 3600) / 60);
    const s = remSec % 60;
    d1 = String(h);
    d2 = String(m).padStart(2, '0');
    d3 = String(s).padStart(2, '0');
    unitCaption = 'HOURS : MINS : SECS';
  }

  const providerLabel = (quota.provider || 'PROVIDER').toUpperCase();

  if (compact) {
    return (
      <div className="eu-countdown-chassis" data-power={isDanger ? 'internal' : 'external'}>
        <div className="eu-cd-beam-top" />
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '0.75rem',
            padding: '0.45rem 0.75rem',
            flexWrap: 'wrap',
          }}
        >
          <div className="eu-cd-head">
            <span className="eu-cd-jp">制限解除まで</span>
            <span className="eu-cd-en">
              {providerLabel} QUOTA REESTABLISHMENT // {d1}:{d2}:{d3}
              {quota.until_hm ? ` (AUTO-RESUME ${quota.until_hm})` : ''}
            </span>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem', alignItems: 'center' }}>
            {retry}
            {onStop ? (
              <button type="button" className="eu-btn" data-variant="emergency" aria-haspopup="dialog" onClick={onStop}>
                STOP...
              </button>
            ) : null}
            <button type="button" className="eu-btn" onClick={() => setCompact(false)}>
              EXPAND CHASSIS
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <section
      className="eu-countdown-chassis"
      data-power={isDanger ? 'internal' : 'external'}
      aria-label="Quota reestablishment countdown"
    >
      <div className="eu-cd-beam-top" />
      <div className="eu-cd-grid">
        <div className="eu-cd-left">
          <div className="eu-cd-head">
            <span className="eu-cd-jp">制限解除まで</span>
            <span className="eu-cd-en">
              QUOTA REESTABLISHMENT · {unitCaption}
            </span>
          </div>

          <EvaCountdownDigits mins={d1} secs={d2} centis={d3} className="eu-cd-svg" />
        </div>

        <div className="eu-cd-right">
          <div className="eu-cd-power-box" data-lit="true">
            <span>
              <strong>{providerLabel}</strong>
              <small>AUTO-RESUME AT {quota.until_hm || '--:--'}</small>
            </span>
            <div className="eu-cd-stripes" aria-hidden />
          </div>

          <div className="eu-cd-mid-plate">
            <strong>自動再開待機 // STANDBY</strong>
            <small>
              {quota.message || 'Interrupted agent sessions are preserved and will resume automatically once quota refills.'}
            </small>
          </div>

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.45rem', flexWrap: 'wrap' }}>
            {retry}
            {onStop ? (
              <button type="button" className="eu-btn" data-variant="emergency" aria-haspopup="dialog" onClick={onStop}>
                STOP...
              </button>
            ) : null}
            <button type="button" className="eu-btn" onClick={() => setCompact(true)}>
              MINIMIZE
            </button>
          </div>
        </div>

        <div className="eu-cd-conn-col">
          <div className="eu-cd-conn-head">
            <span>NERVE CONNECTORS // 神経接続</span>
            <span>RE-SEATING</span>
          </div>
          <div className="eu-cd-conn-wrap">
            <NerveConnectorsAutoplay />
          </div>
        </div>
      </div>
    </section>
  );
}
