import { useId, useRef, useState } from 'react';
import { api } from '../api';
import { MathText } from './MathText';
import './board-message.css';

interface Message {
  id: number;
  from: string;
  text: string;
  context?: { has_full_text?: boolean; auto_summary?: boolean };
}

export function BoardMessage({ projectId, message }: { projectId: string; message: Message }) {
  const bodyId = useId();
  const container = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [full, setFull] = useState<string>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const { text, context } = message;
  // Runners started before full responses were archived only saved a digest.
  const remote = context?.has_full_text || (context?.auto_summary && message.from !== 'literature_survey'
    && (text.endsWith('…') || text.includes('[structured output written]')));
  if (!remote && text.length <= 650 && text.split('\n').length <= 10) {
    return <MathText text={text} block />;
  }

  async function toggle() {
    if (expanded) {
      setExpanded(false);
      requestAnimationFrame(() => container.current?.scrollIntoView({ block: 'nearest' }));
      return;
    }
    if (remote && !full) {
      setError('');
      setLoading(true);
      try {
        const result = await api.getBoardMessage(projectId, message.id);
        if (!result.text) throw new Error('Full message unavailable. Refresh the Harness and try again.');
        setFull(result.text);
      } catch (e: any) {
        setError(e.message);
        return;
      } finally {
        setLoading(false);
      }
    }
    setExpanded(true);
  }

  // Long direct posts are already present locally. Prefer a complete paragraph or word.
  const lines = text.split('\n', 11);
  const preview = lines.slice(0, 10).join('\n').slice(0, 650);
  const stop = Math.max(preview.lastIndexOf('\n\n'), preview.lastIndexOf(' '));
  const compact = remote ? text : (stop > 450 ? preview.slice(0, stop) : preview).trimEnd() + '…';
  return <div ref={container} className="board-message">
    <div id={bodyId}>
      <MathText text={expanded ? full ?? text : compact} block />
    </div>
    <button type="button" className="board-expand" aria-controls={bodyId} aria-expanded={expanded}
      disabled={loading} onClick={toggle}>
      {loading ? 'Loading…' : expanded ? 'Collapse' : 'Expand'}
      <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
        <path d="m4 6 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.6" />
      </svg>
    </button>
    {error && <span role="status" className="dim">{error}</span>}
  </div>;
}
