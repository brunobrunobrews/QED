interface ProgressRingProps {
  percent: number;
  done?: boolean;
  size?: number;
}

const RADIUS = 18;
const CIRC = 2 * Math.PI * RADIUS;

export function ProgressRing({ percent = 0, done = false, size = 42 }: ProgressRingProps) {
  const pct = Math.max(0, Math.min(100, Math.round(percent)));
  const offset = CIRC * (1 - pct / 100);

  return (
    <div className={`pring${done ? ' done' : ''}`} style={{ width: `${size}px`, height: `${size}px` }}>
      <svg viewBox="0 0 44 44">
        <circle className="pring-bg" cx="22" cy="22" r={RADIUS} />
        <circle className="pring-fg" cx="22" cy="22" r={RADIUS} strokeDasharray={CIRC} strokeDashoffset={offset} />
      </svg>
      <span className="pring-val">{done ? '✓' : `${pct}%`}</span>
    </div>
  );
}
