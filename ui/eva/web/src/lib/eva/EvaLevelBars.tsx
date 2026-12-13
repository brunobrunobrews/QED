// Adapted from EVA-UI (https://www.ff.bio/r/eva-level-bars.json)
// Segmented vertical amber/red LED bar columns modeled after Image 3's BAND LEVELS.

import type { CSSProperties, ReactNode } from 'react';

export interface EvaLevelBarColumn {
  key: string;
  label?: ReactNode;
  value: number;
  max?: number;
  tone?: 'amber' | 'red' | 'mint' | 'grey';
}

export function EvaLevelBars({
  columns,
  segments = 10,
  max = 100,
  alertAbove = 82,
  className,
  style,
}: {
  columns: EvaLevelBarColumn[];
  segments?: number;
  max?: number;
  alertAbove?: number;
  className?: string;
  style?: CSSProperties;
}) {
  const n = Math.max(4, Math.round(segments));
  return (
    <div className={['eva-lb', className].filter(Boolean).join(' ')} style={style}>
      <div className="eva-lb-plot">
        {columns.map((c) => {
          const colMax = c.max ?? max;
          const frac = Math.min(1, Math.max(0, c.value / (colMax || 1)));
          const lit = c.value <= 0 ? 0 : Math.max(1, Math.round(frac * n));
          const pct = Math.round(frac * 100);
          return (
            <div key={c.key} className="eva-lb-col" title={`${c.label || c.key}: ${pct}%`}>
              <span className="eva-lb-num">{String(pct).padStart(2, '0')}</span>
              <div className="eva-lb-segs">
                {Array.from({ length: n }, (_, i) => {
                  const segIdxFromBottom = n - i;
                  const isLit = segIdxFromBottom <= lit;
                  const segPct = (segIdxFromBottom / n) * 100;
                  const isPeak = isLit && (c.tone === 'red' || segPct >= alertAbove);
                  const tone = isPeak ? 'red' : c.tone || 'amber';
                  return (
                    <span
                      key={i}
                      className="eva-lb-seg"
                      data-lit={isLit ? 'true' : 'false'}
                      data-tone={tone}
                    />
                  );
                })}
              </div>
              {c.label ? <span className="eva-lb-lbl">{c.label}</span> : null}
            </div>
          );
        })}
      </div>
    </div>
  );
}
