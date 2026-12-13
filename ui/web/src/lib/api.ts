// Typed fetch & WebSocket bridge to ui/server.py

async function req<T = any>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data as T;
}

function jsonInit(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  };
}

export interface ProjectSummary {
  id: string;
  name: string;
  statement: string;
  status: string;
  group: string;
  running: boolean;
  ago?: string;
}

export const api = {
  listProjects: () => req<{ projects: ProjectSummary[] }>('/api/projects'),
  createProject: (theorem: string, brief: string, config?: any) =>
    req<{ id: string }>('/api/projects', jsonInit('POST', { theorem, brief, config })),
  addExternal: (path: string) =>
    req<{ id: string }>('/api/projects/external', jsonInit('POST', { path })),
  getPrefs: () => req<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off' }>('/api/prefs'),
  putPrefs: (patch: Partial<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off' }>) =>
    req<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off' }>('/api/prefs', jsonInit('PUT', patch)),
  getDefaults: () => req<{ config: any; quick: any }>('/api/defaults'),
  putDefaults: (payload: { config?: any; quick?: any }) =>
    req<{ config: any; quick: any }>('/api/defaults', jsonInit('PUT', payload)),
  getProject: (id: string) => req<any>(`/api/project?id=${encodeURIComponent(id)}`),
  getDb: (id: string, table = '', q = '', limit = 80) =>
    req<any>(
      `/api/project/db?id=${encodeURIComponent(id)}&table=${encodeURIComponent(table)}&q=${encodeURIComponent(q)}&limit=${limit}`,
    ),
  getDiff: (id: string, oldRel: string, newRel: string) =>
    req<{ sections: any[] }>(
      `/api/diff?id=${encodeURIComponent(id)}&old=${encodeURIComponent(oldRel)}&new=${encodeURIComponent(newRel)}`,
    ),
  getFile: (id: string, rel: string) =>
    req<{ rel: string; content: string }>(`/api/file?id=${encodeURIComponent(id)}&rel=${encodeURIComponent(rel)}`),
  lookupLedger: (id: string, addr: string) =>
    req<{ address: string; makers: any[]; path: string | null }>(
      `/api/ledger/lookup?id=${encodeURIComponent(id)}&addr=${encodeURIComponent(addr)}`,
    ),
  rename: (id: string, name: string) => req('/api/project/rename', jsonInit('PUT', { id, name })),
  updateTheorem: (id: string, theorem: string) => req('/api/project/theorem', jsonInit('PUT', { id, theorem })),
  updateConfig: (id: string, payload: { config?: any; quick?: any }) =>
    req('/api/project/config', jsonInit('PUT', { id, ...payload })),
  updateGuidance: (id: string, payload: { brief?: string; prove_guidance?: string; verify_rules?: string }) =>
    req<{ ok: boolean; changed: string[] }>('/api/project/guidance', jsonInit('PUT', { id, ...payload })),
  uploadAttachments: async (id: string, files: FileList | File[]) => {
    const fd = new FormData();
    fd.append('id', id);
    for (const f of Array.from(files)) fd.append('files', f);
    return req<{ ok: boolean; saved: string[]; attachments: string[] }>('/api/project/attachments', {
      method: 'POST',
      body: fd,
    });
  },
  postBoard: (id: string, text: string, opts: { to?: string[]; type?: string; reply_to?: number; force_board?: boolean } = {}) =>
    req<{ ok: boolean; mode: string; id?: number; to?: string[] }>(
      '/api/project/board',
      jsonInit('POST', { id, text, ...opts }),
    ),
  askBoard: (id: string, text: string, opts: { to?: string[]; reply_to?: number } = {}) =>
    req<{ ok: boolean; mode: string; id: number; target: string; to: string[] }>(
      '/api/project/board/ask',
      jsonInit('POST', { id, text, ...opts }),
    ),
  start: (id: string) => req('/api/project/start', jsonInit('POST', { id })),
  stop: (id: string) => req('/api/project/stop', jsonInit('POST', { id })),
  pauseAction: (id: string, action: 'continue' | 'stop', extra = 3, expand = true) =>
    req('/api/project/pause', jsonInit('POST', { id, action, extra, expand })),
  gateAction: (id: string, action: 'approve' | 'auto' | 'dismiss') =>
    req('/api/project/gate', jsonInit('POST', { id, action })),
  resume: (id: string, option: any, start = true) =>
    req('/api/project/resume', jsonInit('POST', { id, option, start })),
  fork: (id: string, option: any) =>
    req<{ ok: boolean; id: string; name: string }>('/api/project/fork', jsonInit('POST', { id, option })),
  reveal: (id: string) => req('/api/project/reveal', jsonInit('POST', { id })),
};

export function connectWs(onEvent: (msg: { type: string }) => void): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let timer = 0;

  function open() {
    if (closed) return;
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(`${proto}//${location.host}/ws`);
    ws.onmessage = (e) => {
      try {
        onEvent(JSON.parse(e.data));
      } catch {
        /* ignore */
      }
    };
    ws.onclose = () => {
      if (!closed) timer = window.setTimeout(open, 1800);
    };
    ws.onerror = () => ws?.close();
  }
  open();
  return () => {
    closed = true;
    clearTimeout(timer);
    ws?.close();
  };
}
