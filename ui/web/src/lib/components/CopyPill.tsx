import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

interface CopyPillProps {
  value: string;
  label?: string;
  copyText?: string;
  /** Feedback shown after copying. */
  doneLabel?: string;
}

export function CopyPill({ value, label = '', copyText, doneLabel = 'Copied' }: CopyPillProps) {
  const [done, setDone] = useState(false);
  const timerRef = useRef<number>(0);

  useEffect(() => () => window.clearTimeout(timerRef.current), []);

  const doCopy = async () => {
    const txt = copyText ?? value;
    try {
      await navigator.clipboard.writeText(txt);
    } catch {
      const ta = document.createElement('textarea');
      ta.value = txt;
      ta.style.cssText = 'position:fixed;opacity:0';
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand('copy');
      } catch {
        /* ignore */
      }
      ta.remove();
    }
    setDone(true);
    const rawMsg = label ? `${label} copied` : value.toLowerCase().startsWith('copy ') ? `${value.slice(5)} copied` : 'Copied to clipboard';
    toast.success(rawMsg.charAt(0).toUpperCase() + rawMsg.slice(1));
    window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => setDone(false), 1500);
  };

  return (
    <div className="qcp-wrap">
      {label ? <div className="qcp-lbl">{label}</div> : null}
      <div className="qcp">
        <span className="qcp-val selectable" title={value}>
          {value}
        </span>
        <button type="button" className={`qcp-btn${done ? ' done' : ''}`} aria-label="Copy" onClick={doCopy}>
          {done ? (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M5 12.5l4.5 4.5L19 7.5" />
            </svg>
          ) : (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="9" y="9" width="13" height="13" rx="2.5" />
              <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
            </svg>
          )}
          <span className="qcp-pop">{doneLabel}</span>
        </button>
      </div>
    </div>
  );
}
