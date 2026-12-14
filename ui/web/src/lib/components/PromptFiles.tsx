import { useRef, useState, type DragEvent } from 'react';
import { useNewDraft } from '../../ThemeSwitch';
import { api } from '../api';
import { toast } from 'sonner';
import './prompt-files.css';

export function usePromptFiles(key: string, busy: boolean) {
  const { filesByDraft, setFilesByDraft } = useNewDraft();
  const files = filesByDraft[key] ?? [];
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);

  function add(list: FileList | null) {
    if (!list?.length || busy) return;
    const incoming = Array.from(list);
    setFilesByDraft(prev => {
      const next = [...(prev[key] ?? [])];
      for (const f of incoming) {
        if (!next.some(x => x.name === f.name && x.size === f.size && x.lastModified === f.lastModified)) next.push(f);
      }
      return { ...prev, [key]: next };
    });
  }

  function clear() {
    setFilesByDraft(prev => ({ ...prev, [key]: [] }));
  }

  async function attachNew(id: string) {
    if (!files.length) return;
    try {
      await api.uploadAttachments(id, files);
      clear();
    } catch (error: any) {
      setFilesByDraft(prev => ({ ...prev, [key]: [], [id]: files }));
      toast.error('Project created. Files still pending.', { description: error.message + ' Retry with Send.' });
    }
  }

  async function upload(id: string) {
    if (!files.length) return '';
    const { saved } = await api.uploadAttachments(id, files);
    return 'Attached project files (reference material):\n' +
      saved.map(name => '- human_help/brief_files/' + name).join('\n');
  }

  return {
    files, clear, attachNew, upload,
    drop: {
      className: 'input-pill' + (dragging ? ' file-hover' : ''),
      onDragOver(e: DragEvent) {
        if (!e.dataTransfer.types.includes('Files')) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = busy ? 'none' : 'copy';
        setDragging(!busy);
      },
      onDragLeave(e: DragEvent) {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
      },
      onDrop(e: DragEvent) {
        if (!e.dataTransfer.types.includes('Files')) return;
        e.preventDefault();
        setDragging(false);
        add(e.dataTransfer.files);
      },
    },
    chips: files.length > 0 && (
      <div className="prompt-files" aria-live="polite">
        {files.map((f, i) => (
          <button type="button" key={i} disabled={busy} title={f.name}
            aria-label={'Remove ' + f.name}
            onClick={() => setFilesByDraft(prev => ({ ...prev, [key]: files.filter((_, n) => n !== i) }))}>
            <span>{f.name}</span> &times;
          </button>
        ))}
      </div>
    ),
    button: <>
      <input ref={input} hidden type="file" multiple onChange={e => {
        add(e.currentTarget.files);
        e.currentTarget.value = '';
      }} />
      <button type="button" className="btn-pill prompt-attach" disabled={busy}
        onClick={() => input.current?.click()} aria-label="Attach files" title="Attach files or drop them on the prompt">
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
          <path d="M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />
        </svg>
        <span>Attach</span>
      </button>
    </>,
  };
}
