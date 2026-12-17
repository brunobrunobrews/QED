// Typed fetch & WebSocket bridge to ui/server.py

/** An agent that worked on a route: a Board address, or its role when the call had no assignment. */
export interface MapAgent { handle: string; role: string; calls: number; attempts: number[]; proposed?: boolean }

export interface Subagent {
  id: string;
  parent: string;
  branch: string;
  task: string;
  context: string;
  state: 'running' | 'done' | 'failed' | 'cancelled';
  provider: string;
  model: string;
  started: number;
  ended: number | null;
  result: string;
}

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
  parent?: string;
  depth?: number;
  ephemeral?: boolean;
  delegation_state?: string;
  dismiss_pending?: boolean;
  id: string;
  name: string;
  statement: string;
  status: string;
  group: string;
  running: boolean;
  ago?: string;
}

export type DecisionGuidance = {
  number: number; run?: string; open: boolean;
  messages: {id: number; kind: string; text: string; acknowledged: boolean}[];
  progress: {subject: string; at: number}[];
  tools: Record<string, number>;
};

export type BoardDelivery = {
  ok: boolean; mode: string; id?: number | null; target?: string; to?: string[];
  delivered?: number; prompted?: string[]; deferred?: string[];
};

export function deliveryNotice(res: BoardDelivery) {
  if (res.mode === 'queued') return 'Queued for the next Start or Continue';
  const notices: string[] = [];
  if (res.delivered) notices.push('Posted to ' + res.delivered + ' active inbox' + (res.delivered === 1 ? '' : 'es'));
  const asked = res.prompted?.length ?? (res.mode === 'ask' ? 1 : 0);
  if (asked) notices.push(asked + ' idle agent' + (asked === 1 ? '' : 's') + ' prompted');
  if (res.deferred?.length) notices.push('Saved on the Board for ' + res.deferred.length + ' without a live inbox');
  return notices.join(' · ') || 'Posted to the Board';
}

export const api = {
  steerDecision: (id: string, number: number, run: string, kind: string, text: string) =>
    req<{ok: boolean}>('/api/project/orchestrator/request', jsonInit('POST', {id, number, run, kind, text})),
  promoteAssignment: (id: string, number: number, from_assignment: string, question: string, mode: string) =>
    req<{child:string}>('/api/project/subproject', jsonInit('POST', {id, number, from_assignment, question, mode, action:'promote_assignment'})),
  orchestrator: (id: string, number: number) => req<{
    numbers: number[]; files?: string[]; current?: DecisionGuidance; guidance?: DecisionGuidance;
    steps?: { number: number; action: string; done: boolean; reason: string; received?: number; expected?: number }[];
    action: null | { number: number; action: string; done: boolean; reason?: string; memo?: string; question?: string; result?: string; assignment?: unknown; reports?: unknown; assignments?: {address:string; question:string}[] };
  }>('/api/project/orchestrator?id=' + encodeURIComponent(id) + '&number=' + number),
  methodology: (id: string, review: string) => req<{
    observations: { id: string; author: string; call: string; text: string }[];
    reports: { id: string; started: number; trigger: string; status: string }[];
    review: { status?: string; started?: number; model?: string; trigger?: string; error?: string;
      usage?: { input: number; output: number }[];
      report?: { diagnosis: string; evidence: Record<string, string>; recommendation: string;
        tradeoffs: string; validation: string; commit?: string; proposal_error?: string;
        checks?: { path: string; kind: string; value: string }[] } };
  }>('/api/project/methodologist?id=' + encodeURIComponent(id) + '&review=' + encodeURIComponent(review)),
  startMethodologist: (id: string) => req('/api/project/methodologist', jsonInit('POST', { id })),
  chairBranch: (id: string) => req<{branch: string; commit?: string; proposals?: string[]; diff?: string; command?: string}>(
    `/api/project/chair-branch?id=${encodeURIComponent(id)}`),
  listProjects: () => req<{ projects: ProjectSummary[] }>('/api/projects'),
  createProject: (theorem: string, brief: string, config?: any) =>
    req<{ id: string }>('/api/projects', jsonInit('POST', { theorem, brief, config })),
  addExternal: (path: string) =>
    req<{ id: string }>('/api/projects/external', jsonInit('POST', { path })),
  getPrefs: () => req<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off'; sounds?: 'on' | 'off'; notify?: 'on' | 'off' }>('/api/prefs'),
  putPrefs: (patch: Partial<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off'; sounds: 'on' | 'off'; notify: 'on' | 'off' }>) =>
    req<{ ui_scale: number; theme: 'dark' | 'light'; motion: 'on' | 'off' }>('/api/prefs', jsonInit('PUT', patch)),
  getDefaults: () => req<{ config: any; quick: any }>('/api/defaults'),
  putDefaults: (payload: { config?: any; quick?: any }) =>
    req<{ config: any; quick: any }>('/api/defaults', jsonInit('PUT', payload)),
  getProject: (id: string) => req<any>(`/api/project?id=${encodeURIComponent(id)}`, { signal: AbortSignal.timeout(20000) }),
  getBoardMessage: (id: string, message: number) =>
    req<{ text: string }>(`/api/project/board/message?id=${encodeURIComponent(id)}&message=${message}`),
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
  knowledge: (id: string, links = false) => req<{ local: string; entries: any[]; graph?: {claims: Record<string, any>; edges: any[]} }>(`/api/project/knowledge?id=${encodeURIComponent(id)}&links=${Number(links)}`),
  seminarRoster: (id: string) => req<{ local: string; seats: { id: string; role: string; project: string; branch: string; strategy: string; closed: boolean }[] }>(
    `/api/project/seminar/roster?id=${encodeURIComponent(id)}`),
  agentMap: (id: string) => req<{ routes: Record<string, MapAgent[]>; family: MapAgent[] }>(
    `/api/project/agent-map?id=${encodeURIComponent(id)}`),
  subagents: (id: string) => req<{ subagents: Subagent[] }>(`/api/project/subagents?id=${encodeURIComponent(id)}`),
  lookupLedger: (id: string, addr: string) =>
    req<{ address: string; makers: any[]; path: string | null; rel?: string; note?: string }>(
      `/api/ledger/lookup?id=${encodeURIComponent(id)}&addr=${encodeURIComponent(addr)}`,
    ),
  rename: (id: string, name: string) => req('/api/project/rename', jsonInit('PUT', { id, name })),
  deleteProject: ({ id, name, external }: { id: string; name: string; external: boolean }) =>
    req('/api/project', jsonInit('DELETE', { id, name, external, confirmed: true })),
  updateTheorem: (id: string, theorem: string) => req('/api/project/theorem', jsonInit('PUT', { id, theorem })),
  switchModel: (change: { id: string; role: string; target: string; fromModel: string; pid: number | null; skip: boolean; timing: 'next' | 'immediate' }) =>
    req<{ saved?: boolean; needsConfirmation?: boolean }>('/api/project/switch-role-model',
      jsonInit('POST', { ...change, confirmed: true })),
  updateConfig: (id: string, payload: { config?: any; quick?: any; deferModel?: boolean }) =>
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
    req<BoardDelivery>(
      '/api/project/board',
      jsonInit('POST', { id, text, ...opts }),
    ),
  cancelAsk: (id: string, key: string) =>
    req('/api/project/board/cancel', jsonInit('POST', { id, key })),
  askBoard: (id: string, text: string, opts: { to?: string[]; reply_to?: number } = {}) =>
    req<BoardDelivery>(
      '/api/project/board/ask',
      jsonInit('POST', { id, text, ...opts }),
    ),
  start: (id: string, prioritize?: string) => req('/api/project/start', jsonInit('POST', { id, prioritize })),
  chairDecision: (id: string, branch: string, decision: string, approve: boolean) =>
    req('/api/project/chair-decision', jsonInit('POST', { id, branch, decision, approve })),
  steer: (id: string, branch: string, attempt: number, strategy: string, extra: number, request?: string) =>
    req('/api/project/steer', jsonInit('POST', { id, branch, attempt, strategy, extra, request })),
  proposeProject: (id: string, fields: Record<string,string>) =>
    req('/api/project/subproject', jsonInit('POST', { ...fields, id, action:'propose' })),
  subproject: (id: string, request: string, action: 'approve' | 'decline' | 'reopen' | 'release' | 'restore' | 'park' | 'promote' | 'dismiss' | 'keep', mode?: string, review_source?: string, confirmed = false) =>
    req('/api/project/subproject', jsonInit('POST', { id, request, action, mode, review_source, confirmed })),
  retryQuota: (id: string, pid: number | null, tokens: string[], at?: string) =>
    req('/api/project/retry-quota', jsonInit('POST', { id, pid, tokens, at })),
  abortSafeStop: (id: string, pid: number | null, run: string | null, token: string) =>
    req('/api/project/abort-safe-stop', jsonInit('POST', { id, pid, run, token })),
  stop: (id: string, mode: 'immediate' | 'safe' | 'safe_now', pid: number | null, run: string | null) =>
    req<{ pending: boolean }>(mode === 'safe' ? '/api/project/safe-stop' : '/api/project/stop', jsonInit('POST', { id, mode, pid, run })),
  pauseAction: (id: string, action: 'continue' | 'stop', extra = 3, expand = true) =>
    req('/api/project/pause', jsonInit('POST', { id, action, extra, expand })),
  overrideGiveUp: (id: string, extra = 3) =>
    req<{ ok: boolean; next_attempt: number; max_decompositions: number | null }>(
      '/api/project/override-give-up',
      jsonInit('POST', { id, extra }),
    ),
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
    ws.onopen = () => { if (!closed) onEvent({ type: 'connected' }); };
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
