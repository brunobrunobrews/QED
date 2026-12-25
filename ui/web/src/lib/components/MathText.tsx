import { memo, useMemo } from 'react';
import katex from 'katex';

interface MathTextProps {
  text?: string;
  block?: boolean;
  /** Extra class on the block container (a skin's typesetting class). */
  className?: string;
}

const ESC_MAP: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' };

function esc(s: string): string {
  return s.replace(/[&<>"]/g, (c) => ESC_MAP[c]);
}

function renderMath(src: string, displayMode: boolean): string {
  const cleaned = src.trim();
  if (!cleaned) return '';
  try {
    return katex.renderToString(cleaned, { displayMode, throwOnError: true, strict: 'ignore' });
  } catch {
    return `<code>${esc(cleaned)}</code>`;
  }
}

function renderInline(line: string): string {
  const parts = line.split(
    /(`[^`\n]+`|\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$(?!\s)[^$\n]+?(?<!\s)\$)/g,
  );
  const rendered: string[] = [];
  for (let i = 0; i < parts.length; i++) {
    const p = parts[i];
    if (!p) continue;
    if (p.startsWith('`') && p.endsWith('`')) {
      rendered.push(`<code>${esc(p.slice(1, -1))}</code>`);
      continue;
    }
    if ((p.startsWith('$$') && p.endsWith('$$')) || (p.startsWith('\\[') && p.endsWith('\\]'))) {
      rendered.push(renderMath(p.slice(2, -2), true));
      continue;
    }
    const isInlineMath =
      (p.startsWith('\\(') && p.endsWith('\\)')) || (p.startsWith('$') && p.endsWith('$') && p.length > 2);
    if (isInlineMath) {
      const inner = p.startsWith('$') ? p.slice(1, -1) : p.slice(2, -2);
      const html = renderMath(inner, false);
      // Glue immediate trailing punctuation (e.g. '.', ',', ';', ':') to inline math so it never orphans onto a new line
      const next = parts[i + 1];
      if (next && /^[.,;:!?)]/.test(next)) {
        const punct = next[0];
        parts[i + 1] = next.slice(1);
        rendered.push(`<span class="mt-nowrap">${html}${esc(punct)}</span>`);
      } else {
        rendered.push(html);
      }
      continue;
    }
    let h = esc(p);
    // Web links open; a link to a file in the run keeps its label and shows the path on hover.
    h = h.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s()*]+|[^\s()*]+\.[A-Za-z0-9]{1,5}(?:#[^\s()*]*)?)\)/g, (_, label, href) =>
      /^https?:/.test(href) ? `<a href="${href}" target="_blank" rel="noreferrer">${label}</a>` : `<span title="${href}">${label}</span>`);
    h = h.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    h = h.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    rendered.push(h);
  }
  return rendered.join('');
}

function compileHtml(raw: string, block: boolean): string {
  if (!raw.trim()) return '';
  if (!block) return renderInline(raw);
  const out: string[] = [];
  const chunks = raw.split(/(```[\s\S]*?```|\$\$[\s\S]*?\$\$)/g);
  for (const chunk of chunks) {
    if (!chunk) continue;
    if (chunk.startsWith('```') && chunk.endsWith('```')) {
      const inner = chunk.replace(/^```[^\n]*\n?/, '').replace(/```$/, '');
      out.push(`<pre class="mt-pre"><code>${esc(inner)}</code></pre>`);
      continue;
    }
    if (chunk.startsWith('$$') && chunk.endsWith('$$')) {
      out.push(`<div class="mt-disp">${renderMath(chunk.slice(2, -2), true)}</div>`);
      continue;
    }
    for (const para of chunk.split(/\n{2,}/)) {
      const trimmed = para.trim();
      if (!trimmed) continue;
      const lines = trimmed.split('\n');
      if (/^#{1,4}\s/.test(lines[0])) {
        const lvl = Math.min(4, lines[0].match(/^#+/)![0].length);
        out.push(`<h${lvl} class="mt-h">${renderInline(lines[0].replace(/^#+\s*/, ''))}</h${lvl}>`);
        const rest = lines.slice(1).join('\n').trim();
        if (rest) {
          out.push(`<p class="mt-p">${rest.split('\n').map(renderInline).join('<br/>')}</p>`);
        }
      } else if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
        const lis = lines.map((l) => `<li>${renderInline(l.replace(/^\s*[-*]\s+/, ''))}</li>`).join('');
        out.push(`<ul class="mt-ul">${lis}</ul>`);
      } else if (trimmed === '---') {
        out.push('<hr class="mt-hr" />');
      } else {
        out.push(`<p class="mt-p">${lines.map(renderInline).join('<br/>')}</p>`);
      }
    }
  }
  return out.join('');
}

export const MathText = memo(function MathText({ text = '', block = false, className }: MathTextProps) {
  const html = useMemo(() => compileHtml(String(text || ''), block), [text, block]);
  if (block) {
    const cls = className ? `math-block ${className} selectable` : 'math-block selectable';
    return <div className={cls} dangerouslySetInnerHTML={{ __html: html }} />;
  }
  return <span className="math-inline selectable" dangerouslySetInnerHTML={{ __html: html }} />;
});
