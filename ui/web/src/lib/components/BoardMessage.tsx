import { useEffect, useId, useRef, useState } from 'react';
import { api } from '../api';
import { MathText } from './MathText';
import './board-message.css';

interface Message {
  id: number;
  from: string;
  text: string;
  context?: { has_full_text?: boolean; auto_summary?: boolean; work_update?: string; current_work?: boolean };
}

export function BoardMessage({ projectId, message }: { projectId: string; message: Message }) {
  const bodyId = useId();
  const container = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(true);
  const [full, setFull] = useState<string>();
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState('');
  const { text, context, id } = message;
  const remote = Boolean(context?.has_full_text || (context?.auto_summary && message.from !== 'literature_survey'
    && (text.endsWith('\u2026') || text.includes('[structured output written]'))));

  // Keep full proofs off the polling payload. Fetch visible archives without
  // requiring an extra click or loading the entire history on every refresh.
  useEffect(() => {
    if (!remote || !container.current) return;
    let active = true;
    let observer: IntersectionObserver | undefined;
    const load = async () => {
      observer?.disconnect();
      try {
        const result = await api.getBoardMessage(projectId, id);
        if (!result.text) throw new Error('Full message unavailable.');
        if (active) setFull(result.text);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Full message unavailable.');
      }
    };
    if (typeof IntersectionObserver === 'undefined') void load();
    else {
      observer = new IntersectionObserver(entries => {
        if (entries.some(entry => entry.isIntersecting)) void load();
      }, { rootMargin: '400px' });
      observer.observe(container.current);
    }
    return () => { active = false; observer?.disconnect(); };
  }, [remote, projectId, id, retry]);

  const body = full ?? text;
  const collapsible = remote || body.length > 650 || body.split('\n', 11).length > 10;
  return <div ref={container} className="board-message">
    {context?.work_update && <div className="board-work" data-current={!!context.current_work}>
      {context.work_update==='clear' ? 'Update withdrawn' :
       (context.current_work ? 'In progress' : 'Earlier update')+' · '+context.work_update+' · provisional'}
    </div>}
    <div id={bodyId} hidden={!expanded}>
      <MathText text={body} block />
      {remote && !full && !error && <span role="status">Loading full message&hellip;</span>}
    </div>
    {collapsible && <button type="button" className="board-expand" aria-controls={bodyId}
      aria-expanded={expanded} onClick={() => {
        setExpanded(!expanded);
        if (expanded) requestAnimationFrame(() => container.current?.scrollIntoView({ block: 'nearest' }));
      }}>
      {expanded ? 'Collapse' : 'Expand'}
      <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
        <path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" />
      </svg>
    </button>}
    {error && <span role="status" className="dim">{error}{' '}
      <button type="button" className="board-expand" onClick={() => {
        setError('');
        setRetry(n => n + 1);
      }}>Retry</button>
    </span>}
  </div>;
}
