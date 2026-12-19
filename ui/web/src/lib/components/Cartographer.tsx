import { useEffect, useMemo, useState } from 'react';
import { api } from '../api';
import { type Chart, type Note, type RepairNote, localCharts, overlay, symmetric } from '../cartography';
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

const verbs: Record<string, string> = {
  requires: 'requires', sufficient: 'is enough for', equivalent: 'is equivalent to',
  generalizes: 'generalizes', weakens: 'is weaker than', contradicts: 'contradicts',
  alternative: 'is an alternative to', suggests: 'suggests',
};

/** A proof node's id as the reader knows it: a8:STEP5 is "STEP5". */
const short = (id?: string) => id?.replace(/^a\d+:/, '').replace(/^S:/, '');

function NoteRow({ note, mark }: { note: Note; mark: (ids: string[]) => void }) {
  const { edge } = note;
  const on = () => mark(note.near);
  const off = () => mark([]);
  const side = (text: string, id?: string) => id
    ? <b className="carto-step">{short(id)}</b>
    : <MathText text={text} />;
  return <li className="carto-note" onMouseEnter={on} onMouseLeave={off} onFocus={on} onBlur={off}>
    <details>
      <summary>
        <span className="carto-claim">{side(edge.from, note.from)}</span>
        {' '}<span className={'carto-rel' + (edge.relation === 'contradicts' ? ' bad' : '')}>
          {symmetric(edge.relation) ? '↔ ' : '→ '}{verbs[edge.relation] || edge.relation}</span>{' '}
        <span className="carto-claim">{side(edge.to, note.to)}</span>
        <span className="carto-conf">{edge.confidence} confidence</span>
      </summary>
      <div className="carto-why"><MathText text={edge.why} block /></div>
    </details>
  </li>;
}

function RepairRow({ note, mark }: { note: RepairNote; mark: (ids: string[]) => void }) {
  const { repair: r, change: c } = note;
  const on = () => mark(note.near);
  const off = () => mark([]);
  return <li className="carto-note" onMouseEnter={on} onMouseLeave={off} onFocus={on} onBlur={off}>
    <details>
      <summary>
        <b className="carto-step">{r.route}</b> · attempt {r.previous_attempt} r{r.previous_revision} {c.before}
        {' → '}attempt {r.attempt} r{r.revision} {c.after}
        <span className="carto-rel"> · {c.assessment === 'resolves' ? 'appears resolved' : c.assessment}</span>
        <span className="carto-conf">{c.confidence} confidence</span>
      </summary>
      <div className="carto-why">
        {[['Prior obligation', c.obligation], ['Still required', c.remaining], ['Reusable result', c.reusable],
          ['New implication', c.implication], ['Reason', c.why]].map(([label, value]) =>
            <div key={label}><b>{label}</b><MathText text={value} block /></div>)}
      </div>
    </details>
  </li>;
}

/** Links drawn on the map first, then notes about a step, then the rest. */
const order = (notes: Note[]) => notes
  .map((n, i) => ({ n, i, k: n.from && n.to ? 0 : n.near.length ? 1 : 2 }))
  .sort((a, b) => a.k - b.k || a.i - b.i)
  .map(x => x.n);

/** The map's chart picker and the button for its notes; lives in the map bar. */
export function Cartographer({ maps, reset, open, setOpen }: {
  maps: ReturnType<typeof useCartography>; reset: () => void; open: boolean; setOpen: (open: boolean) => void;
}) {
  const { charts, chart, choose, graph } = maps;
  if (!charts.length) return null;
  const count = (graph.notes?.length || 0) + (graph.repairNotes?.length || 0);
  return <>
    <select className="chart-choice" aria-label="Cartographer map" value={chart?.id || 'off'}
      onChange={e => { choose(e.target.value); reset(); }}>
      <option value="off">Proof only</option>
      {charts.map(c => <option key={c.id} value={c.id}>Cartographer · {c.id.replace(/^plan-/, 'attempt ')}</option>)}
    </select>
    {chart && count > 0 && <button type="button" className={'btn-pill' + (open ? ' accent' : '')} aria-expanded={open}
      onClick={() => setOpen(!open)}>Notes · {count}</button>}
  </>;
}

/** The Cartographer's notes, docked on the right of the map like the inspector.
 *  Hovering a note lights the steps it is about. */
export function CartographerNotes({ maps, top, mark, close }: {
  maps: ReturnType<typeof useCartography>; top: number; mark: (ids: string[]) => void; close: () => void;
}) {
  const { chart, graph } = maps;
  const notes: Note[] = (graph as any).notes || [];
  const repairs: RepairNote[] = graph.repairNotes || [];
  if (!chart || !(notes.length || repairs.length)) return null;
  const attempt = chart.id.match(/^plan-(\d+)$/)?.[1];
  const drawn = notes.filter(n => n.from && n.to).length;
  return <section className="chart-key" aria-label="Cartographer notes" style={{ top }}
    onKeyDown={e => { if (e.key === 'Escape') close(); }} onMouseLeave={() => mark([])}>
    <header>
      <strong>{attempt ? 'Cartographer · attempt ' + attempt : 'Cartographer · ' + chart.id}</strong>
      <button type="button" className="btn-icon" aria-label="Close notes" onClick={close}>×</button>
    </header>
    {repairs.length > 0 && <>
      <p><strong>Plan repairs</strong> · Advisory only. A verifier must still check the proof.</p>
      <ul className="carto-notes">{repairs.map((note, i) =>
        <RepairRow key={chart.id + '-' + note.repair.revision + '-' + i} note={note} mark={mark} />)}</ul>
    </>}
    {notes.length > 0 && <p>
      {drawn ? drawn + (drawn === 1 ? ' link joins' : ' links join') + ' two proof steps and is drawn on the map. ' : ''}
      Dotted rings mark the steps the other notes are about. Hover a note to find its steps.
    </p>}
    {notes.length > 0 && <ul className="carto-notes">{order(notes).map((n, i) => <NoteRow key={i} note={n} mark={mark} />)}</ul>}
    {chart.test && <details className="carto-test"><summary className="sub-cap">Suggested test</summary>
      <MathText text={chart.test} block /></details>}
  </section>;
}
