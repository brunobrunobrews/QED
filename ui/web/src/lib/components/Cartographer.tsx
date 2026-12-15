import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { type Chart, type Edge, localCharts, overlay, patterns, weights, symmetric, reading } from '../cartography';
import { MathText } from './MathText';
import './cartographer.css';

export function useCartography(project: any) {
  const id: string = project.meta.id;
  const enabled = project.meta.harness_mode !== 'loose' && !!project.graph?.clusters?.length;
  const [archive, setArchive] = useState<{ id: string; charts: Chart[] }>();
  const [choice, setChoice] = useState({ id: '', key: '' });
  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const charts = localCharts(await api.knowledge(id));
        if (!stopped) setArchive({ id, charts });
      } catch {
        // Keep the latest good map through a temporary connection loss.
      }
      if (!stopped) timer = setTimeout(load, 30000);
    }
    load();
    return () => { stopped = true; clearTimeout(timer); };
  }, [id, enabled]);
  const charts = enabled && archive && archive.id === id ? archive.charts : [];
  const key = choice.id === id ? choice.key : '';
  const chart = key === 'off' ? undefined : charts.find(c => c.id === key) || charts[0];
  const graph = useMemo(() => chart ? overlay(project.graph, chart) : project.graph, [project.graph, chart]);
  return { graph, charts, chart, choose: (key: string) => setChoice({ id, key }) };
}

function Sample({ relation, confidence = 'medium' }: Partial<Edge>) {
  const both = relation && symmetric(relation);
  return <svg width="70" height="12" aria-hidden="true" fill="currentColor">
    <path d={both ? 'M8 6H62' : 'M2 6H62'} stroke="currentColor" strokeWidth={weights[confidence]}
      strokeDasharray={relation ? patterns[relation].join(' ') || undefined : undefined} strokeLinecap="round" />
    {relation && <path d="M69 6L60 1V11Z" />}
    {both && <path d="M1 6L10 1V11Z" />}
  </svg>;
}

export function Cartographer({ maps, reset }: { maps: ReturnType<typeof useCartography>; reset: () => void }) {
  const [open, setOpen] = useState(false);
  const { charts, chart, choose } = maps;
  if (!charts.length) return null;
  return <>
    <select className="chart-choice" aria-label="Cartographer map" value={chart?.id || 'off'}
      onChange={e => { choose(e.target.value); reset(); }}>
      <option value="off">Proof only</option>
      {charts.map(c => <option key={c.id} value={c.id}>Cartographer · {c.id.replace(/^plan-/, 'A')} ({c.edges.length})</option>)}
    </select>
    {chart && <button type="button" className="btn-pill" aria-expanded={open} onClick={() => setOpen(!open)}>Line key</button>}
    {open && chart && <section className="chart-key" aria-label="Cartographer relationships"
      onKeyDown={e => { if (e.key === 'Escape') setOpen(false); }}>
      <header><strong>Relationship confidence</strong>
        <button type="button" className="btn-icon" aria-label="Close line key" onClick={() => setOpen(false)}>×</button>
      </header>
      <p>Weight shows confidence in the link. Proof status is separate.</p>
      <p>Read A → B as “A suggests B” or “A requires B”. A ↔ B works in both directions.</p>
      <div className="chart-samples">
        {(Object.keys(weights) as Edge['confidence'][]).map(c => <span key={c}><Sample confidence={c} />{c}</span>)}
      </div>
      <div className="chart-samples">
        {(Object.keys(patterns) as Edge['relation'][]).map(r => <span key={r}><Sample relation={r} />{r}</span>)}
      </div>
      <strong>Mapped links · {chart.edges.length}</strong>
      {chart.edges.map((e, i) => <details key={i}>
        <summary><Sample {...e} /> {e.relation} · {e.confidence}
          <div>{reading(e)}</div>
        </summary>
        <MathText text={e.why} block />
      </details>)}
      {chart.test && <><strong>Suggested test</strong><MathText text={chart.test} block /></>}
    </section>}
  </>;
}
