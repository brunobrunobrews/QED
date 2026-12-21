import { useEffect, useMemo, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import { institutionalAction } from './Institution';
import { MathText } from './MathText';
import { OrganismCanvas } from './OrganismCanvas';
import { ResearchMapSkeleton } from './Skeleton';
import { publicHandle, roleName } from '../roles';
import './researchMap.css';

interface Claim {
  id: string;
  text: string;
  status: string;
  revision?: string;
  depends: string[];
  check_witness?: { code: string; output: string };
}

interface AdvisoryLink {
  from: string;
  to: string;
  relation: string;
  confidence?: string;
  why?: string;
}

interface TrackContract {
  id: string;
  title: string;
  target: string;
  leverage?: string;
  bridge: string;
  bridge_status: string;
  bridge_refs?: string[];
  bridge_note?: string;
  freeze_reason?: string;
  kill_condition: string;
  kill_reason?: string;
  kill_refs?: string[];
  superseded_by?: string;
  author?: string;
  phase: string;
  used_cycle: number;
  used_total: number;
  budget: number;
  stall_count: number;
  max_stalls: number;
  over_budget: boolean;
  stalled?: boolean;
  sampling_blocked: boolean;
  sampling_weight?: number;
  tension?: string;
  tension_note?: string;
  block_reason?: string;
  open_questions: number;
}

interface FieldHomeostasis {
  urgent: boolean;
  needs_curation: boolean;
  divergence: number;
  reads_since_synthesis: number;
  consumption_factor: number;
  pressure: number;
  threshold: number;
  stale_flags: number;
  track_shifts?: string[];
}

function fmtTokens(n: number): string {
  if (!n) return '0';
  if (n >= 1000) return `${Math.round(n / 1000)}k`;
  return String(n);
}

function safeWorkspaceName(raw: string): string {
  return (raw || '').replace(/[^A-Za-z0-9_.-]+/g, '_').replace(/^[._]+|[._]+$/g, '') || 'worker';
}

function trackPhaseClass(phase: string, overBudget: boolean): string {
  if (phase === 'frozen') return 'bad';
  if (phase === 'retired') return '';
  if (overBudget) return 'warn';
  if (phase === 'deepen') return 'ok';
  return 'accent';
}

function bridgeStatusClass(status: string): string {
  if (status === 'verified') return 'ok';
  if (status === 'plausible') return 'accent';
  if (status === 'refuted') return 'bad';
  return 'warn';
}

/** Extract a concise plain-English headline from a mathematical claim statement so lemma IDs are never opaque. */
function headlineOf(text: string): string {
  const cleaned = (text || '')
    .replace(/^M\d+(?:\s+main results)?\.\s*/i, '')
    .replace(/^Resubmission of L\d+ with the entire proof inline\.\s*/i, '')
    .replace(/\s+/g, ' ')
    .trim();
  if (!cleaned) return 'Unlabelled claim';
  const sentenceEnd = cleaned.search(/(?<=[a-z0-9)\]])\.\s+[A-Z]/);
  const first = sentenceEnd > 24 && sentenceEnd < 125 ? cleaned.slice(0, sentenceEnd + 1) : cleaned;
  return first.length > 112 ? first.slice(0, 109).trimEnd() + '…' : first;
}

function collectPrereqs(claimId: string, byId: Map<string, Claim>, limit = 6): Claim[] {
  const seen = new Set<string>();
  const out: Claim[] = [];
  const visit = (id: string) => {
    const c = byId.get(id);
    if (!c) return;
    for (const dep of c.depends || []) {
      if (seen.has(dep) || dep === claimId) continue;
      seen.add(dep);
      visit(dep);
      const dc = byId.get(dep);
      if (dc) out.push(dc);
    }
  };
  visit(claimId);
  return out.reverse().slice(0, limit);
}

function statusClass(status: string): string {
  if (status === 'verified' || status === 'checked') return 'ok';
  if (status === 'refuted' || status === 'failed') return 'bad';
  if (status === 'proposed' || status === 'open') return 'warn';
  return 'accent';
}

function dotClass(status: string): string {
  if (status === 'verified' || status === 'checked') return 'verified';
  if (status === 'refuted' || status === 'failed') return 'refuted';
  if (status === 'proposed' || status === 'open') return 'proposed';
  return 'other';
}

export function ResearchMap({ project }: { project: any }) {
  const id = project.meta.id;
  const isHybrid = project.meta?.harness_mode === 'hybrid';
  const theoremTitle = project.meta?.name || 'Target Theorem';

  // Open by default in Hybrid mode (where Research Map supersedes Strategy Map); collapsible anywhere.
  const [open, setOpen] = useState(isHybrid);
  const [live, setLive] = useState<any>();
  const [loading, setLoading] = useState(false);
  const [frame, setFrame] = useState('');
  const [past, setPast] = useState<any>();
  const [compare, setCompare] = useState(false);

  const [search, setSearch] = useState('');
  const [backboneTab, setBackboneTab] = useState<'foundations' | 'recent' | 'refuted'>('foundations');
  const [backboneLimit, setBackboneLimit] = useState(12);
  const [expandedSpine, setExpandedSpine] = useState<string | null>(null);
  const [inspectedId, setInspectedId] = useState<string | null>(null);
  const spotlightRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (inspectedId) {
      requestAnimationFrame(() => spotlightRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
    }
  }, [inspectedId]);
  const [simulated, setSimulated] = useState<Set<string>>(() => new Set());
  const [simResult, setSimResult] = useState<any>(null);

  const [query, setQuery] = useState('gaps');
  const [queryResult, setQueryResult] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [historyIdx, setHistoryIdx] = useState(0);
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showStateMd, setShowStateMd] = useState(false);
  const [showNewTrack, setShowNewTrack] = useState(false);
  const [newTrack, setNewTrack] = useState({ title: '', target: '', leverage: '', bridge: '', kill: '' });
  const [wsPreview, setWsPreview] = useState<{ workspace: string; path: string; content: string; truncated?: boolean } | null>(null);

  const map = frame ? past : live;
  const timeline: any[] = live?.timeline ?? [];

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const load = async (initial: boolean) => {
      if (initial && !live) setLoading(true);
      try {
        const data = await institutionalAction(id, 'network', {});
        if (alive) {
          setLive(data);
          setError('');
        }
      } catch (e: any) {
        if (alive) setError(e.message || 'Could not load Research Map.');
      } finally {
        if (alive) setLoading(false);
      }
    };
    void load(true);
    const timer = project.meta.running ? window.setInterval(() => void load(false), 15000) : undefined;
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [open, id, project.meta.running]);

  useEffect(() => {
    if (!frame) return;
    let ok = true;
    setPast(undefined);
    institutionalAction(id, 'network', { frame }).then(
      (v) => { if (ok) setPast(v); },
      (e) => { if (ok) setError(e.message); },
    );
    return () => { ok = false; };
  }, [id, frame]);

  const claims: Claim[] = useMemo(() => {
    return Object.values(map?.claims ?? {}).map((c: any) => ({
      id: String(c.id),
      text: String(c.text ?? ''),
      status: String(c.status ?? 'proposed'),
      revision: c.revision,
      depends: Array.isArray(c.depends) ? c.depends : [],
      check_witness: c.check_witness && typeof c.check_witness === 'object' ? c.check_witness : undefined,
    }));
  }, [map?.claims]);

  const byId = useMemo(() => new Map(claims.map((c) => [c.id, c])), [claims]);
  const links: AdvisoryLink[] = map?.links ?? [];
  const roster: any[] = map?.roster ?? [];
  const work: any[] = map?.work ?? [];
  const tracks: TrackContract[] = Array.isArray(map?.tracks) ? map.tracks : [];
  const activeTracks = useMemo(() => tracks.filter((t) => t.phase !== 'retired'), [tracks]);
  const retiredTracks = useMemo(() => tracks.filter((t) => t.phase === 'retired'), [tracks]);
  const fieldHomeostasis: FieldHomeostasis | null = map?.field_homeostasis ?? null;
  const stateMarkdown: string = typeof map?.state_markdown === 'string' ? map.state_markdown : '';
  const circuits: Record<string, { failures: number; open: boolean; last_error?: string }> = map?.circuits ?? {};
  const trippedCircuits = useMemo(
    () => Object.entries(circuits).filter(([, entry]) => entry?.open),
    [circuits],
  );
  const papers: any[] = Array.isArray(map?.papers) ? map.papers : [];
  const workspaces: Record<string, { path: string; size: number; mtime: number }[]> = map?.workspaces ?? {};
  const sessionContexts: Record<string, { turns: number; context_tokens: number; max_context_tokens: number; cumulative_tokens: number }> =
    map?.session_contexts ?? {};
  const immune: any = map?.immune ?? null;
  const immuneByTarget = useMemo(() => {
    const m = new Map<string, any>();
    for (const a of (immune?.assessments ?? []) as any[]) {
      if (a?.target) m.set(a.target, a);
    }
    return m;
  }, [immune]);
  const antibodies: any[] = Array.isArray(immune?.antibodies) ? immune.antibodies : [];
  const activeOpsonizations: any[] = Array.isArray(immune?.opsonizations) ? immune.opsonizations : [];

  // Count how many claims / advisory links rely on each claim (measures centrality / bottleneck weight)
  const dependentCount = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of claims) {
      for (const d of c.depends) counts.set(d, (counts.get(d) ?? 0) + 1);
    }
    for (const l of links) {
      const target = l.relation === 'requires' ? l.to : l.from;
      counts.set(target, (counts.get(target) ?? 0) + 1);
    }
    return counts;
  }, [claims, links]);

  const counts = useMemo(() => {
    let verified = 0, proposed = 0, refuted = 0;
    for (const c of claims) {
      if (c.status === 'verified') verified++;
      else if (c.status === 'refuted') refuted++;
      else proposed++;
    }
    return { total: claims.length, verified, proposed, refuted };
  }, [claims]);

  const q = search.trim().toLowerCase();
  const matchesSearch = (c: Claim) =>
    !q || `${c.id} ${c.text} ${c.status}`.toLowerCase().includes(q);

  const openBottlenecks = useMemo(() => {
    return claims
      .filter((c) => c.status !== 'verified' && c.status !== 'refuted' && matchesSearch(c))
      .sort((a, b) => (dependentCount.get(b.id) ?? 0) - (dependentCount.get(a.id) ?? 0) || b.id.localeCompare(a.id));
  }, [claims, dependentCount, q]);

  const backboneClaims = useMemo(() => {
    let list = claims.filter((c) => {
      if (backboneTab === 'refuted') return c.status === 'refuted';
      return c.status === 'verified';
    });
    list = list.filter(matchesSearch);
    if (backboneTab === 'foundations') {
      return [...list].sort(
        (a, b) => (dependentCount.get(b.id) ?? 0) - (dependentCount.get(a.id) ?? 0) || a.id.localeCompare(b.id),
      );
    }
    const numOf = (cid: string) => Number(/(\d+)$/.exec(cid)?.[1] ?? 0);
    return [...list].sort((a, b) => numOf(b.id) - numOf(a.id));
  }, [claims, backboneTab, dependentCount, q]);

  const activeWorkByTarget = useMemo(() => {
    const m = new Map<string, any>();
    for (const w of work) {
      if (w.state === 'running' && w.target) m.set(w.target, w);
    }
    return m;
  }, [work]);

  const activeTeam = useMemo(() => {
    const seen = new Set<string>();
    const seatByAddr = new Map<string, string>();
    for (const r of roster) {
      if (r.address && r.seat) seatByAddr.set(r.address, r.seat);
    }
    const out: { address: string; seat: string; label: string; question: string; live: boolean }[] = [];
    for (const w of work) {
      if (w.state === 'running' && w.target && !seen.has(w.target)) {
        seen.add(w.target);
        out.push({
          address: w.target,
          seat: seatByAddr.get(w.target) || w.target,
          label: roleName(w.target),
          question: w.question || w.objective || 'Active investigation',
          live: true,
        });
      }
    }
    for (const r of roster) {
      if (!r.address || seen.has(r.address)) continue;
      if (out.length >= 8) break;
      seen.add(r.address);
      out.push({
        address: r.address,
        seat: r.seat || r.address,
        label: r.address === 'strategist' ? 'Orchestrator' : roleName(r.address),
        question: r.question || r.specialty || r.seat || 'Roster colleague',
        live: activeWorkByTarget.has(r.address),
      });
    }
    return out;
  }, [roster, work, activeWorkByTarget]);

  const inspectedClaim = inspectedId ? byId.get(inspectedId) ?? null : null;
  const inspectedLinks = useMemo(
    () => (inspectedClaim ? links.filter((l) => l.from === inspectedClaim.id || l.to === inspectedClaim.id) : []),
    [inspectedClaim, links],
  );
  const inspectedDependents = useMemo(
    () => (inspectedClaim ? claims.filter((c) => c.depends.includes(inspectedClaim.id)) : []),
    [inspectedClaim, claims],
  );

  // Toggle local "Simulate proved" and query backend what-if live
  const toggleSimulate = async (claimId: string) => {
    const next = new Set(simulated);
    if (next.has(claimId)) next.delete(claimId);
    else next.add(claimId);
    setSimulated(next);
    if (!next.size) {
      setSimResult(null);
      return;
    }
    try {
      const data = await institutionalAction(id, 'network', {
        query: `what-if ${[...next].join(' ')} --exploratory`,
      });
      setSimResult(data);
    } catch {
      setSimResult(null);
    }
  };

  const runCommand = async (migrate = false, apply = false) => {
    setBusy(true);
    setError('');
    try {
      const data = await institutionalAction(id, migrate ? 'migrate-network' : 'network', migrate ? { apply } : { query });
      if (migrate) setPreview(data);
      else setQueryResult(data);
      if (apply) setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const notifyClaim = async (claimId: string) => {
    try {
      setBusy(true);
      await institutionalAction(id, 'personal-listener', { command: 'listen claim ' + claimId });
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const withdrawAcceptance = async () => {
    try {
      await institutionalAction(id, 'withdraw-acceptance', { reason });
      setLive(await institutionalAction(id, 'network', {}));
      setReason('');
    } catch (e: any) {
      setError(e.message);
    }
  };

  const resetCircuit = async (seat: string) => {
    try {
      setBusy(true);
      await institutionalAction(id, 'reset-circuit', { seat });
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const flagStateStale = async () => {
    try {
      setBusy(true);
      await institutionalAction(id, 'flag-state-stale', { reason: 'Flagged stale from Research Map' });
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const submitNewTrack = async () => {
    try {
      setBusy(true);
      setError('');
      await institutionalAction(id, 'track-action', { sub: 'open', ...newTrack });
      setNewTrack({ title: '', target: '', leverage: '', bridge: '', kill: '' });
      setShowNewTrack(false);
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const retireTrack = async (tid: string) => {
    const why = window.prompt(`Reason for retiring ${tid} into the Graveyard:`);
    if (!why?.trim()) return;
    try {
      setBusy(true);
      await institutionalAction(id, 'track-action', { sub: 'retire', tid, reason: why.trim() });
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const openWorkspaceFile = async (workspace: string, path: string) => {
    try {
      setBusy(true);
      const data = await institutionalAction(id, 'workspace-file', { workspace, path });
      setWsPreview({ workspace, path: data.path, content: data.content, truncated: data.truncated });
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const triggerImmuneProbe = async (target: string) => {
    try {
      setBusy(true);
      setError('');
      await institutionalAction(id, 'immune-probe', { target });
      setLive(await institutionalAction(id, 'network', {}));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const changed = useMemo(() => {
    if (!frame || !compare || !map || !live) return [];
    return ['tracks', 'claims', 'arguments', 'work', 'roster', 'links'].flatMap((k) => {
      const idx = (data: any) =>
        new Map(
          Object.values(data?.[k] ?? {}).map((x: any) => [
            x.id ?? x.address ?? [x.from, x.relation, x.to].join(' '),
            JSON.stringify(x),
          ]),
        );
      const then = idx(map), now = idx(live);
      return Array.from(new Set([...then.keys(), ...now.keys()]))
        .filter((key) => then.get(key) !== now.get(key))
        .map((key) => `${k} / ${key} / ${!now.has(key) ? 'removed' : !then.has(key) ? 'added' : 'changed'}`);
    });
  }, [frame, compare, map, live]);

  const versions = map?.history ?? [];

  return (
    <section className="rm-shell card">
      <button type="button" className="rm-header-toggle" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <div>
          <div className="rm-kicker">
            Research Map{map?.acceptance ? ` · ${map.acceptance}` : ''}{map?.revision ? ` · rev ${map.revision.slice(0, 8)}` : ''}
          </div>
          <strong style={{ fontFamily: 'var(--font-display)', fontSize: '1.08rem' }}>
            {open ? theoremTitle : `Research Map — ${theoremTitle}`}
          </strong>
        </div>
        <span className="rm-chip">{open ? 'Collapse −' : 'Explore proof state +'}</span>
      </button>

      {open && (
        <>
          {error && <p role="alert" style={{ color: 'var(--bad)', margin: 0, fontSize: '0.84rem' }}>{error}</p>}

          {loading && !map ? (
            <ResearchMapSkeleton />
          ) : map ? (
            <>
              {/* Editorial Proof Readiness Hero */}
              <div className="rm-hero">
                <div className="rm-hero-top">
                  <div>
                    <div className="rm-kicker">Proof Readiness Brief</div>
                    <h2 className="rm-hero-title">
                      {counts.total === 0
                        ? 'No mapped claims recorded yet'
                        : counts.proposed === 0
                          ? `All ${counts.verified} mapped claims are verified`
                          : `${counts.proposed} open ${counts.proposed === 1 ? 'proposal remains' : 'proposals remain'} on top of ${counts.verified} verified lemmas`}
                    </h2>
                    <p className="rm-hero-sub">
                      {counts.total === 0
                        ? 'As Explorers verify lemmas and the Field Synthesizer maps dependencies, bottlenecks and foundational theorems appear here automatically.'
                        : 'Click any lemma to read its full statement and support chain, or toggle Simulate proved on open proposals to preview what-if reachability.'}
                    </p>
                  </div>

                  <div className="rm-stats">
                    {tracks.length > 0 && (
                      <div className="rm-stat">
                        <b style={{ color: 'var(--accent-text)' }}>{activeTracks.length}</b>
                        <span>active tracks</span>
                      </div>
                    )}
                    <div className="rm-stat">
                      <b style={{ color: 'var(--ok)' }}>{counts.verified + simulated.size}</b>
                      <span>{simulated.size ? `verified (+${simulated.size} sim)` : 'verified'}</span>
                    </div>
                    <div className="rm-stat">
                      <b style={{ color: 'var(--warn)' }}>{Math.max(0, counts.proposed - simulated.size)}</b>
                      <span>open proposals</span>
                    </div>
                    <div className="rm-stat">
                      <b style={{ color: 'var(--accent-text)' }}>{links.length}</b>
                      <span>advisory links</span>
                    </div>
                    {counts.refuted > 0 && (
                      <div className="rm-stat">
                        <b style={{ color: 'var(--bad)' }}>{counts.refuted}</b>
                        <span>refuted</span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Search + Simulation Controls */}
                <div className="rm-toolbar">
                  <input
                    className="rm-search"
                    type="search"
                    aria-label="Filter claims in Research Map"
                    placeholder={`Search ${counts.total} claims by lemma ID (e.g. L13) or mathematical keyword…`}
                    value={search}
                    onChange={(e) => {
                      setSearch(e.currentTarget.value);
                      setBackboneLimit(12);
                    }}
                  />
                  {simulated.size > 0 && (
                    <button
                      type="button"
                      className="rm-chip"
                      onClick={() => {
                        setSimulated(new Set());
                        setSimResult(null);
                      }}
                    >
                      Clear {simulated.size} simulated
                    </button>
                  )}
                </div>

                {simulated.size > 0 && (
                  <div className="rm-sim-banner">
                    <div>
                      <strong>What-if simulation:</strong> Assuming <span className="mono">{[...simulated].join(', ')}</span> proved
                      {simResult?.reachable?.length != null && (
                        <> — <strong>{simResult.reachable.length}</strong> claims reachable ({simResult.missing?.length ?? 0} remaining gaps)</>
                      )}
                      {simResult?.conflicts?.length > 0 && (
                        <span style={{ color: 'var(--bad)', marginLeft: '0.5rem' }}>
                          · {simResult.conflicts.length} contradiction(s) detected
                        </span>
                      )}
                    </div>
                    <span className="rm-pill ok">Read-only scenario</span>
                  </div>
                )}

                {!frame && map.acceptance === 'Acceptance under review' && (
                  <div className="rm-toolbar">
                    <input
                      className="rm-search"
                      value={reason}
                      onChange={(e) => setReason(e.currentTarget.value)}
                      placeholder="Reason for withdrawing acceptance…"
                    />
                    <button
                      type="button"
                      className="rm-chip"
                      disabled={project.meta.running || !reason.trim()}
                      onClick={() => void withdrawAcceptance()}
                    >
                      Withdraw acceptance
                    </button>
                  </div>
                )}

                {/* Symbiotic Field Homeostasis Strip (STATE.md × Teacher) */}
                {isHybrid && fieldHomeostasis && (
                  <div className="rm-field-strip">
                    <div className="rm-field-meta">
                      <span className="rm-kicker">Shared Field · STATE.md</span>
                      <span
                        className={`rm-pill ${
                          fieldHomeostasis.urgent
                            ? 'bad'
                            : fieldHomeostasis.needs_curation
                              ? 'warn'
                              : 'ok'
                        }`}
                      >
                        {fieldHomeostasis.urgent
                          ? 'contradiction · urgent'
                          : fieldHomeostasis.needs_curation
                            ? 'refresh queued'
                            : 'in homeostasis'}
                      </span>
                      <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                        D={fieldHomeostasis.divergence} × C={fieldHomeostasis.consumption_factor} ({fieldHomeostasis.reads_since_synthesis} reads) → P={fieldHomeostasis.pressure}/{fieldHomeostasis.threshold}
                      </span>
                      {fieldHomeostasis.stale_flags > 0 && (
                        <span className="rm-pill warn">{fieldHomeostasis.stale_flags} stale flag{fieldHomeostasis.stale_flags === 1 ? '' : 's'}</span>
                      )}
                    </div>
                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                      {stateMarkdown && (
                        <button
                          type="button"
                          className="rm-chip"
                          aria-pressed={showStateMd}
                          onClick={() => setShowStateMd((v) => !v)}
                        >
                          {showStateMd ? 'Hide STATE.md −' : 'Read STATE.md'}
                        </button>
                      )}
                      {!frame && (
                        <button
                          type="button"
                          className="rm-chip"
                          disabled={busy}
                          onClick={() => void flagStateStale()}
                          title="Send a staleness signal to Field Synthesizer homeostasis"
                        >
                          Flag stale
                        </button>
                      )}
                    </div>
                    <div className="rm-track-bar" style={{ width: '100%' }} aria-label={`Field pressure ${fieldHomeostasis.pressure} of ${fieldHomeostasis.threshold}`}>
                      <div
                        className={`rm-track-fill${fieldHomeostasis.urgent || fieldHomeostasis.needs_curation ? ' warn' : ''}`}
                        style={{
                          width: `${Math.min(100, Math.round((fieldHomeostasis.pressure / Math.max(0.1, fieldHomeostasis.threshold)) * 100))}%`,
                        }}
                      />
                    </div>
                    {showStateMd && stateMarkdown && (
                      <div className="rm-state-drawer">
                        <MathText text={stateMarkdown} block />
                      </div>
                    )}
                  </div>
                )}

                {/* Tripped Per-Seat Failure Circuit Breakers */}
                {trippedCircuits.length > 0 && (
                  <div className="rm-circuit-banner" role="alert">
                    <div>
                      <strong>Seat circuit breaker tripped:</strong>{' '}
                      {trippedCircuits.map(([seat, entry]) => (
                        <span key={seat} style={{ marginRight: '0.75rem' }}>
                          <span className="mono">{seat}</span> ({entry.failures} consecutive failures
                          {entry.last_error ? ` — ${entry.last_error.slice(0, 90)}` : ''})
                        </span>
                      ))}
                    </div>
                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                      {trippedCircuits.map(([seat]) => (
                        <button
                          key={seat}
                          type="button"
                          className="rm-chip"
                          disabled={busy}
                          onClick={() => void resetCircuit(seat)}
                        >
                          Reset {seat}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* 5-Organ Living Colony Visualizer (ToggleLens) */}
              {isHybrid && (
                <OrganismCanvas
                  tracks={tracks}
                  immune={immune}
                  field={fieldHomeostasis}
                  counts={counts}
                  runningWork={work.filter((w) => w.state === 'running')}
                  running={Boolean(project.meta?.running)}
                  canProbe={!frame}
                  busy={busy}
                  onProbe={(tid) => void triggerImmuneProbe(tid)}
                />
              )}

              {/* Inspected Claim Spotlight Drawer (when user clicks any lemma anywhere) */}
              <AnimatePresence>
                {inspectedClaim && (
                  <motion.div
                    ref={spotlightRef}
                    key={inspectedClaim.id}
                    className="rm-detail-box"
                    initial={{ opacity: 0, y: -4 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -4 }}
                    transition={{ duration: 0.16, ease: [0.23, 1, 0.32, 1] }}
                  >
                    <div className="rm-card-top">
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                        <span className={`rm-dot ${dotClass(inspectedClaim.status)}`} />
                        <strong className="mono" style={{ color: 'var(--accent-text)', fontSize: '0.9rem' }}>
                          {inspectedClaim.id}
                        </strong>
                        <span className={`rm-pill ${statusClass(inspectedClaim.status)}`}>{inspectedClaim.status}</span>
                        {inspectedClaim.revision && (
                          <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--text-dim)' }}>
                            rev {inspectedClaim.revision.slice(0, 8)}
                          </span>
                        )}
                      </div>
                      <div style={{ display: 'flex', gap: '0.4rem' }}>
                        {!frame && !map.acceptance && (
                          <button type="button" className="rm-chip" disabled={busy} onClick={() => void notifyClaim(inspectedClaim.id)}>
                            Notify on change
                          </button>
                        )}
                        <button type="button" className="rm-chip" onClick={() => setInspectedId(null)}>
                          Close ×
                        </button>
                      </div>
                    </div>

                    <div className="rm-card-body" style={{ color: 'var(--text)' }}>
                      <MathText text={inspectedClaim.text} block />
                    </div>

                    {inspectedClaim.check_witness && (
                      <div className="rm-witness-box">
                        <div className="rm-kicker" style={{ marginBottom: '0.35rem', color: 'var(--ok)' }}>
                          Monty Sandbox Witness ✓ (executed before blind Referee review)
                        </div>
                        <details>
                          <summary>Python check script ({inspectedClaim.check_witness.code.split('\n').length} lines)</summary>
                          <pre>{inspectedClaim.check_witness.code}</pre>
                        </details>
                        <pre style={{ marginTop: '0.4rem' }}>{inspectedClaim.check_witness.output}</pre>
                      </div>
                    )}

                    {inspectedClaim.depends.length > 0 && (
                      <div>
                        <div className="rm-kicker" style={{ marginBottom: '0.3rem' }}>
                          Directly builds on ({inspectedClaim.depends.length})
                        </div>
                        <div className="rm-spine">
                          {inspectedClaim.depends.map((depId) => {
                            const dep = byId.get(depId);
                            return (
                              <button
                                key={depId}
                                type="button"
                                className="rm-spine-row"
                                onClick={() => setInspectedId(depId)}
                              >
                                <span className={`rm-dot ${dotClass(dep?.status ?? 'other')}`} style={{ marginTop: '0.32rem' }} />
                                <strong className="mono" style={{ color: 'var(--accent-text)' }}>{depId}</strong>
                                <span style={{ color: 'var(--text-secondary)' }}>
                                  {dep ? <MathText text={headlineOf(dep.text)} /> : 'Referenced lemma'}
                                </span>
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {inspectedDependents.length > 0 && (
                      <div>
                        <div className="rm-kicker" style={{ marginBottom: '0.3rem' }}>
                          Used by ({inspectedDependents.length})
                        </div>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                          {inspectedDependents.slice(0, 14).map((d) => (
                            <button
                              key={d.id}
                              type="button"
                              className="rm-chip"
                              style={{ height: '1.68rem', fontSize: '0.74rem' }}
                              onClick={() => setInspectedId(d.id)}
                              title={headlineOf(d.text)}
                            >
                              <span className={`rm-dot ${dotClass(d.status)}`} />
                              <span className="mono">{d.id}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    )}

                    {inspectedLinks.length > 0 && (
                      <div>
                        <div className="rm-kicker" style={{ marginBottom: '0.3rem' }}>
                          Synthesizer Advisory Links ({inspectedLinks.length})
                        </div>
                        <div className="rm-spine">
                          {inspectedLinks.slice(0, 6).map((l, i) => (
                            <div key={i} className="rm-why" style={{ marginBlock: '0.15rem' }}>
                              <strong className="mono">{l.from}</strong>{' '}
                              <span className="rm-pill accent">{l.relation}</span>{' '}
                              <strong className="mono">{l.to}</strong>
                              {l.why ? ` — ${l.why}` : ''}
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </motion.div>
                )}
              </AnimatePresence>

              {/* Section 0: Living Proof Tracks & Bridge Interoception */}
              {(tracks.length > 0 || isHybrid) && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Living Proof Tracks</div>
                      <h3>Active Proof Tracks ({activeTracks.length})</h3>
                    </div>
                    {!frame && (
                      <button
                        type="button"
                        className="rm-chip"
                        aria-expanded={showNewTrack}
                        onClick={() => setShowNewTrack((v) => !v)}
                      >
                        {showNewTrack ? 'Cancel' : '+ Open track'}
                      </button>
                    )}
                  </div>

                  {showNewTrack && !frame && (
                    <form
                      className="rm-new-track"
                      onSubmit={(e) => {
                        e.preventDefault();
                        void submitNewTrack();
                      }}
                    >
                      <input
                        className="rm-search"
                        required
                        placeholder="Track title (e.g. Discharging on degree-5 triangulation)"
                        value={newTrack.title}
                        onChange={(e) => setNewTrack((v) => ({ ...v, title: e.target.value }))}
                      />
                      <input
                        className="rm-search"
                        required
                        placeholder="Target sub-theorem A"
                        value={newTrack.target}
                        onChange={(e) => setNewTrack((v) => ({ ...v, target: e.target.value }))}
                      />
                      <input
                        className="rm-search"
                        required
                        placeholder="Leverage (why A is strictly easier than the main theorem)"
                        value={newTrack.leverage}
                        onChange={(e) => setNewTrack((v) => ({ ...v, leverage: e.target.value }))}
                      />
                      <input
                        className="rm-search"
                        required
                        placeholder="Bridge (A ⇒ Main Theorem)"
                        value={newTrack.bridge}
                        onChange={(e) => setNewTrack((v) => ({ ...v, bridge: e.target.value }))}
                      />
                      <input
                        className="rm-search"
                        required
                        placeholder="Kill condition (what retires this track)"
                        value={newTrack.kill}
                        onChange={(e) => setNewTrack((v) => ({ ...v, kill: e.target.value }))}
                      />
                      <button type="submit" className="rm-chip on" disabled={busy}>
                        Open in probe phase
                      </button>
                    </form>
                  )}

                  {activeTracks.length > 0 && (
                    <div className="rm-cards">
                      {activeTracks.map((t) => {
                        const pct = t.budget > 0 ? Math.min(100, Math.round((t.used_cycle / t.budget) * 100)) : 0;
                        const weight = typeof t.sampling_weight === 'number' ? t.sampling_weight : 1;
                        return (
                          <article
                            key={t.id}
                            className={`rm-card${t.phase === 'frozen' ? ' refuted' : t.over_budget || t.stalled ? ' rm-card-warn' : ''}`}
                          >
                            <div className="rm-card-top">
                              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
                                <strong className="mono" style={{ color: 'var(--accent-text)', fontSize: '0.86rem' }}>
                                  {t.id}
                                </strong>
                                <span className={`rm-pill ${trackPhaseClass(t.phase, t.over_budget)}`}>
                                  {t.phase === 'frozen'
                                    ? t.freeze_reason === 'target_refuted'
                                      ? 'target refuted'
                                      : 'bridge refuted'
                                    : t.over_budget
                                      ? `${t.phase} · checkpoint`
                                      : t.phase}
                                </span>
                                <span className={`rm-pill ${bridgeStatusClass(t.bridge_status)}`}>
                                  bridge: {t.bridge_status}
                                </span>
                                {!t.leverage?.trim() && (
                                  <span className="rm-pill warn" title="No leverage stated — check whether Target is just the main theorem in disguise">
                                    leverage?
                                  </span>
                                )}
                                {weight < 1 && weight > 0 && (
                                  <span className="rm-pill warn" title="Down-weighted in organic peer sampling; still open for bridge repair">
                                    weight {weight}×
                                  </span>
                                )}
                                {t.stall_count > 0 && (
                                  <span className="rm-pill warn">
                                    stalls {t.stall_count}/{t.max_stalls}
                                  </span>
                                )}
                              </div>
                              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                                <span className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                                  {t.budget > 0 ? `${t.used_cycle}/${t.budget} cycle` : 'repair'} · {t.open_questions} Qs
                                </span>
                                {!frame && (
                                  <button
                                    type="button"
                                    className="rm-chip"
                                    style={{ height: '1.52rem', fontSize: '0.7rem', padding: '0 0.5rem' }}
                                    disabled={busy}
                                    onClick={() => void retireTrack(t.id)}
                                  >
                                    Retire
                                  </button>
                                )}
                              </div>
                            </div>

                            <div className="rm-card-title">
                              {t.title}
                              {t.author && (
                                <span className="mono" style={{ marginLeft: '0.45rem', fontSize: '0.72rem', fontWeight: 400, color: 'var(--text-muted)' }}>
                                  by @{publicHandle(t.author)}
                                </span>
                              )}
                            </div>

                            {t.tension_note && (
                              <div className="rm-why" style={{ borderLeftColor: t.phase === 'frozen' ? 'var(--bad)' : 'var(--warn)' }}>
                                <strong>Interoception:</strong> {t.tension_note}
                              </div>
                            )}

                            {t.budget > 0 && (
                              <div className="rm-track-bar" aria-label={`Cycle budget ${t.used_cycle} of ${t.budget}`}>
                                <div
                                  className={`rm-track-fill${t.over_budget ? ' warn' : ''}`}
                                  style={{ width: `${pct}%` }}
                                />
                              </div>
                            )}

                            <div className="rm-card-body">
                              <p>
                                <strong>Target:</strong> <MathText text={t.target} />
                              </p>
                              <p style={{ marginTop: '0.32rem' }}>
                                <strong>Leverage (why easier than theorem):</strong>{' '}
                                {t.leverage ? (
                                  <MathText text={t.leverage} />
                                ) : (
                                  <em style={{ color: 'var(--warn)' }}>Unspecified — verify target isn&apos;t the theorem in disguise</em>
                                )}
                              </p>
                              <p style={{ marginTop: '0.32rem' }}>
                                <strong>Bridge ⇒ Theorem:</strong> <MathText text={t.bridge} />
                              </p>
                            </div>

                            {t.bridge_note && (
                              <div className="rm-why">
                                <strong>Bridge note:</strong> <MathText text={t.bridge_note} />
                              </div>
                            )}

                            <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', lineHeight: 1.45 }}>
                              <strong>Kill condition:</strong> <MathText text={t.kill_condition} />
                            </div>

                            {(() => {
                              const imm = immuneByTarget.get(t.id);
                              const ops = activeOpsonizations.filter((o) => o.target === t.id);
                              if (!imm && ops.length === 0) return null;
                              return (
                                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.32rem', marginTop: '0.2rem' }}>
                                  {imm && (
                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.4rem', flexWrap: 'wrap' }}>
                                      <span className={`rm-pill ${imm.danger >= imm.threshold ? 'warn' : ''}`}>
                                        Immune danger {imm.danger}/{imm.threshold}
                                        {imm.attack_surface === 'target_mechanism' ? ' · target' : ''}
                                        {imm.anergic ? ' · anergic' : imm.stage > 0 ? ` · stage ${imm.stage}` : ' · privileged'}
                                      </span>
                                      {!frame && (
                                        <button
                                          type="button"
                                          className="rm-chip"
                                          style={{ height: '1.48rem', fontSize: '0.7rem' }}
                                          disabled={busy}
                                          onClick={() => void triggerImmuneProbe(t.id)}
                                        >
                                          Probe now
                                        </button>
                                      )}
                                    </div>
                                  )}
                                  {ops.map((op) => (
                                    <div key={op.id} className="rm-why" style={{ borderLeftColor: op.severity === 'critical' ? 'var(--bad)' : 'var(--warn)' }}>
                                      <strong>{op.id} ({op.severity}):</strong> {op.epitope}
                                      {op.witness ? ` — ${op.witness}` : ''}
                                    </div>
                                  ))}
                                </div>
                              );
                            })()}

                            {(t.bridge_refs?.length ?? 0) > 0 && (
                              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.3rem', marginTop: 'auto', paddingTop: '0.2rem' }}>
                                {t.bridge_refs!.map((ref) => {
                                  const claim = byId.get(ref);
                                  return claim ? (
                                    <button
                                      key={ref}
                                      type="button"
                                      className="rm-chip"
                                      style={{ height: '1.58rem', fontSize: '0.72rem' }}
                                      onClick={() => setInspectedId(ref)}
                                      title={headlineOf(claim.text)}
                                    >
                                      <span className={`rm-dot ${dotClass(claim.status)}`} />
                                      <span className="mono">{ref}</span>
                                    </button>
                                  ) : (
                                    <span key={ref} className="rm-pill">{ref}</span>
                                  );
                                })}
                              </div>
                            )}
                          </article>
                        );
                      })}
                    </div>
                  )}

                  {retiredTracks.length > 0 && (
                    <details className="rm-graveyard">
                      <summary>Retired Tracks / Graveyard ({retiredTracks.length})</summary>
                      <div className="rm-spine" style={{ marginTop: '0.45rem' }}>
                        {retiredTracks.map((t) => (
                          <div key={t.id} className="rm-why" style={{ marginBlock: '0.15rem' }}>
                            <strong className="mono">{t.id}</strong> · <strong>{t.title}</strong> —{' '}
                            {t.kill_reason || t.bridge_note || 'Retired'}
                            {t.kill_refs?.length ? ` (${t.kill_refs.join(', ')})` : ''}
                            {t.superseded_by ? ` → pivoted to ${t.superseded_by}` : ''}
                          </div>
                        ))}
                      </div>
                    </details>
                  )}
                </div>
              )}

              {/* Section 1: Open Bottlenecks & Proposed Claims */}
              {openBottlenecks.length > 0 && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Open Frontier</div>
                      <h3>Open Proposals & Bottlenecks ({openBottlenecks.length})</h3>
                    </div>
                  </div>
                  <div className="rm-cards">
                    {openBottlenecks.slice(0, 6).map((c) => {
                      const isSim = simulated.has(c.id);
                      const isSpineOpen = expandedSpine === c.id;
                      const prereqs = collectPrereqs(c.id, byId, 5);
                      const whyLink = links.find((l) => (l.from === c.id || l.to === c.id) && l.why);
                      const refs = dependentCount.get(c.id) ?? 0;

                      return (
                        <article key={c.id} className={`rm-card${isSim ? ' sim' : ''}`}>
                          <div className="rm-card-top">
                            <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                              <span className={`rm-dot ${isSim ? 'verified' : 'proposed'}`} />
                              <button
                                type="button"
                                className="mono"
                                style={{ fontWeight: 700, color: 'var(--accent-text)', fontSize: '0.84rem', padding: 0 }}
                                onClick={() => setInspectedId(c.id)}
                                title="Inspect full statement & links"
                              >
                                {c.id}
                              </button>
                              <span className={`rm-pill ${isSim ? 'ok' : 'warn'}`}>{isSim ? 'simulated ✓' : c.status}</span>
                              {refs > 0 && <span className="rm-pill">{refs} links</span>}
                            </div>
                            <button
                              type="button"
                              className={`rm-chip${isSim ? ' ok-on' : ''}`}
                              style={{ height: '1.72rem', fontSize: '0.75rem' }}
                              onClick={() => void toggleSimulate(c.id)}
                            >
                              {isSim ? '✓ Simulated' : 'Simulate proved'}
                            </button>
                          </div>

                          <div className="rm-card-title">
                            <MathText text={headlineOf(c.text)} />
                          </div>

                          {whyLink?.why && (
                            <div className="rm-why">
                              <strong>Cartographer ({whyLink.relation}):</strong> {whyLink.why}
                            </div>
                          )}

                          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '0.45rem', marginTop: 'auto', paddingTop: '0.25rem', flexWrap: 'wrap' }}>
                            <button
                              type="button"
                              className="rm-chip"
                              style={{ height: '1.7rem', fontSize: '0.75rem' }}
                              onClick={() => setInspectedId(c.id)}
                            >
                              Read full statement →
                            </button>
                            {prereqs.length > 0 && (
                              <button
                                type="button"
                                className="rm-chip"
                                style={{ height: '1.7rem', fontSize: '0.75rem' }}
                                aria-expanded={isSpineOpen}
                                onClick={() => setExpandedSpine(isSpineOpen ? null : c.id)}
                              >
                                {isSpineOpen ? 'Hide prerequisites −' : `Builds on ${prereqs.length} lemmas +`}
                              </button>
                            )}
                          </div>

                          {isSpineOpen && prereqs.length > 0 && (
                            <div className="rm-spine">
                              {prereqs.map((p) => (
                                <button
                                  key={p.id}
                                  type="button"
                                  className="rm-spine-row"
                                  onClick={() => setInspectedId(p.id)}
                                >
                                  <span className={`rm-dot ${dotClass(p.status)}`} style={{ marginTop: '0.32rem' }} />
                                  <div>
                                    <strong className="mono" style={{ marginRight: '0.4rem', color: 'var(--ok)' }}>{p.id}</strong>
                                    <MathText text={headlineOf(p.text)} />
                                  </div>
                                </button>
                              ))}
                            </div>
                          )}
                        </article>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Section 2: Verified Backbone (Foundations / Recent / Refuted) with plain-English titles */}
              {counts.total > 0 && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Verified Backbone</div>
                      <h3>What Every Lemma Establishes</h3>
                    </div>
                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="rm-chip"
                        aria-pressed={backboneTab === 'foundations'}
                        onClick={() => { setBackboneTab('foundations'); setBackboneLimit(12); }}
                      >
                        Core Foundations ({counts.verified})
                      </button>
                      <button
                        type="button"
                        className="rm-chip"
                        aria-pressed={backboneTab === 'recent'}
                        onClick={() => { setBackboneTab('recent'); setBackboneLimit(12); }}
                      >
                        Newest Verified
                      </button>
                      {counts.refuted > 0 && (
                        <button
                          type="button"
                          className="rm-chip"
                          aria-pressed={backboneTab === 'refuted'}
                          onClick={() => { setBackboneTab('refuted'); setBackboneLimit(12); }}
                        >
                          Refuted ({counts.refuted})
                        </button>
                      )}
                    </div>
                  </div>

                  {!backboneClaims.length ? (
                    <p style={{ color: 'var(--text-muted)', fontSize: '0.84rem', margin: 0 }}>
                      No claims match “{search}”.
                    </p>
                  ) : (
                    <>
                      <div className="rm-backbone-grid">
                        {backboneClaims.slice(0, backboneLimit).map((c) => {
                          const usedBy = dependentCount.get(c.id) ?? 0;
                          return (
                            <button
                              key={c.id}
                              type="button"
                              className={`rm-claim-row${inspectedId === c.id ? ' open' : ''}`}
                              onClick={() => setInspectedId(inspectedId === c.id ? null : c.id)}
                            >
                              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', width: '100%' }}>
                                <span className={`rm-dot ${dotClass(c.status)}`} />
                                <strong className="mono" style={{ fontSize: '0.8rem', color: 'var(--accent-text)' }}>
                                  {c.id}
                                </strong>
                                {usedBy > 0 && (
                                  <span className="rm-pill" style={{ marginLeft: 'auto' }}>
                                    cited by {usedBy}
                                  </span>
                                )}
                              </div>
                              <div style={{ fontSize: '0.82rem', color: 'var(--text)', lineHeight: 1.4 }}>
                                <MathText text={headlineOf(c.text)} />
                              </div>
                            </button>
                          );
                        })}
                      </div>
                      {backboneClaims.length > backboneLimit && (
                        <div style={{ marginTop: '0.65rem' }}>
                          <button type="button" className="rm-chip" onClick={() => setBackboneLimit((n) => n + 18)}>
                            Show more ({backboneClaims.length - backboneLimit} remaining)
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              )}

              {/* Section 3: Active Team Pulse (with context pressure, circuit breakers & scratch workspaces) */}
              {activeTeam.length > 0 && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Team Pulse</div>
                      <h3>Colleagues ({roster.length})</h3>
                    </div>
                  </div>
                  <div className="rm-pulse">
                    {activeTeam.map((p) => {
                      const ctx = sessionContexts[p.address];
                      const ctxPct = ctx && ctx.max_context_tokens > 0 ? Math.round((ctx.context_tokens / ctx.max_context_tokens) * 100) : 0;
                      const breaker = circuits[p.seat] || circuits[p.address];
                      const wsKey = safeWorkspaceName(p.seat);
                      const wsFiles = workspaces[wsKey] || workspaces[safeWorkspaceName(p.address)] || [];
                      return (
                        <div key={p.address} className="rm-person">
                          <span className="rm-avatar">{p.label.slice(0, 1).toUpperCase()}</span>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', flexWrap: 'wrap' }}>
                              <strong style={{ fontSize: '0.84rem', fontFamily: 'var(--font-ui)' }}>{p.label}</strong>
                              {p.live && <span className="rm-pill ok">working</span>}
                              {ctx && ctx.context_tokens > 0 && (
                                <span
                                  className={`rm-pill ${ctxPct >= 75 ? 'warn' : ''}`}
                                  title={`Live provider context window occupancy (${ctx.turns} turns)`}
                                >
                                  {fmtTokens(ctx.context_tokens)}
                                  {ctx.max_context_tokens > 0 ? `/${fmtTokens(ctx.max_context_tokens)}` : ''} ctx
                                </span>
                              )}
                              {breaker?.open && (
                                <button
                                  type="button"
                                  className="rm-pill bad"
                                  disabled={busy}
                                  onClick={() => void resetCircuit(circuits[p.seat] ? p.seat : p.address)}
                                  title={breaker.last_error || 'Circuit breaker tripped — click to reset'}
                                >
                                  breaker tripped · reset
                                </button>
                              )}
                            </div>
                            <div style={{ fontSize: '0.76rem', color: 'var(--text-secondary)', marginTop: '0.18rem', lineHeight: 1.4 }}>
                              {headlineOf(p.question)}
                            </div>
                            {wsFiles.length > 0 && (
                              <details className="rm-ws-files">
                                <summary>Scratch workspace ({wsFiles.length} {wsFiles.length === 1 ? 'file' : 'files'})</summary>
                                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.3rem', marginTop: '0.3rem' }}>
                                  {wsFiles.map((f) => (
                                    <button
                                      key={f.path}
                                      type="button"
                                      className="rm-chip"
                                      style={{ height: '1.48rem', fontSize: '0.7rem' }}
                                      onClick={() => void openWorkspaceFile(workspaces[wsKey] ? wsKey : safeWorkspaceName(p.address), f.path)}
                                    >
                                      <span className="mono">{f.path}</span>
                                    </button>
                                  ))}
                                </div>
                              </details>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {wsPreview && (
                    <div className="rm-witness-box" style={{ marginTop: '0.6rem' }}>
                      <div className="rm-card-top">
                        <strong className="mono" style={{ fontSize: '0.78rem', color: 'var(--accent-text)' }}>
                          workspaces/{wsPreview.workspace}/{wsPreview.path}
                          {wsPreview.truncated ? ' (truncated)' : ''}
                        </strong>
                        <button type="button" className="rm-chip" style={{ height: '1.5rem', fontSize: '0.72rem' }} onClick={() => setWsPreview(null)}>
                          Close ×
                        </button>
                      </div>
                      <pre>{wsPreview.content}</pre>
                    </div>
                  )}
                </div>
              )}

              {/* Section 3b: Adaptive Immune Memory (Memory Antibodies A#) */}
              {(antibodies.length > 0 || activeOpsonizations.length > 0) && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Adaptive Immune Memory</div>
                      <h3>
                        Memory Antibodies ({antibodies.length})
                        {activeOpsonizations.length > 0 ? ` · ${activeOpsonizations.length} Active Opsonizations` : ''}
                      </h3>
                    </div>
                  </div>
                  <div className="rm-papers">
                    {antibodies.map((ab) => (
                      <div key={ab.id} className="rm-paper-row" style={{ alignItems: 'flex-start' }}>
                        <span className="mono" style={{ color: 'var(--bad)', fontSize: '0.76rem', fontWeight: 700 }}>
                          {ab.id}
                        </span>
                        <div style={{ flex: 1, minWidth: 0, fontSize: '0.8rem', color: 'var(--text)' }}>
                          <div>
                            <strong>{ab.epitope}</strong>
                            {ab.source_ref && <span className="rm-pill" style={{ marginLeft: '0.4rem' }}>from {ab.source_ref}</span>}
                            {ab.hits > 0 && <span className="rm-pill warn" style={{ marginLeft: '0.35rem' }}>{ab.hits} hits</span>}
                          </div>
                          {ab.witness && (
                            <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.18rem' }}>
                              Witness: {ab.witness}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Section 4: Direct Paper Reader Cache */}
              {papers.length > 0 && (
                <div>
                  <div className="rm-section-head">
                    <div>
                      <div className="rm-kicker">Direct Literature Cache</div>
                      <h3>Papers Consulted ({papers.length})</h3>
                    </div>
                  </div>
                  <div className="rm-papers">
                    {papers.map((p) => (
                      <div key={p.id} className="rm-paper-row">
                        <span className="mono" style={{ color: 'var(--accent-text)', fontSize: '0.76rem', fontWeight: 600 }}>
                          {p.ref}
                        </span>
                        <span style={{ fontSize: '0.8rem', color: 'var(--text)', flex: 1, minWidth: 0 }}>
                          {p.url ? (
                            <a href={p.url} target="_blank" rel="noreferrer" style={{ color: 'inherit' }}>
                              {p.title}
                            </a>
                          ) : (
                            p.title
                          )}
                        </span>
                        <span className="rm-pill">{Math.max(1, Math.round(p.chars / 1000))}k chars</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Compact Timeline Scrubber */}
              {timeline.length > 1 && (
                <div className="rm-timeline">
                  <label htmlFor="rm-time-range" className="mono" style={{ color: 'var(--accent-text)', fontWeight: 600 }}>
                    {frame ? new Date(+frame * 1000).toLocaleString() : `Current (${timeline.length} snapshots)`}
                  </label>
                  <input
                    id="rm-time-range"
                    type="range"
                    min={0}
                    max={timeline.length}
                    value={frame ? timeline.findIndex((v: any) => String(v.created) === frame) : timeline.length}
                    onChange={(e) => {
                      const idx = Number(e.currentTarget.value);
                      setFrame(idx >= timeline.length ? '' : String(timeline[idx]?.created ?? ''));
                    }}
                  />
                  {frame && (
                    <>
                      <button type="button" className="rm-chip" aria-pressed={compare} onClick={() => setCompare((v) => !v)}>
                        Diff vs current
                      </button>
                      <button type="button" className="rm-chip" onClick={() => { setFrame(''); setCompare(false); }}>
                        Return to current
                      </button>
                    </>
                  )}
                </div>
              )}

              {compare && frame && (
                <div className="rm-advanced">
                  <pre>{changed.join('\n') || 'No changes in these layers.'}</pre>
                </div>
              )}

              {/* Collapsible Power-User Tools (keeps every backend capability without cluttering Overview) */}
              <div className="rm-advanced">
                <details>
                  <summary>Scenario queries, Cartographer log & family tools</summary>
                  <form
                    className="rm-toolbar"
                    style={{ marginTop: '0.65rem' }}
                    onSubmit={(e) => {
                      e.preventDefault();
                      void runCommand(false);
                    }}
                  >
                    <input
                      className="rm-search"
                      aria-label="Research Map query"
                      value={query}
                      onChange={(e) => setQuery(e.currentTarget.value)}
                      placeholder="requires L13, affects L165, without L134, or what-if --all-active-succeed"
                    />
                    <button type="submit" className="rm-chip on" disabled={busy}>
                      Run query
                    </button>
                    {queryResult && (
                      <button type="button" className="rm-chip" onClick={() => setQueryResult(null)}>
                        Clear
                      </button>
                    )}
                  </form>
                  {queryResult && <pre>{JSON.stringify(queryResult, null, 2)}</pre>}

                  {versions.length > 0 && (
                    <div style={{ marginTop: '0.75rem' }}>
                      <div className="rm-kicker">Evidence history ({versions.length} revisions)</div>
                      <input
                        type="range"
                        aria-label="Evidence revision"
                        min={0}
                        max={versions.length - 1}
                        value={Math.min(historyIdx, versions.length - 1)}
                        onChange={(e) => setHistoryIdx(Number(e.currentTarget.value))}
                        style={{ width: '100%', accentColor: 'var(--accent-text)', marginTop: '0.35rem' }}
                      />
                      <pre>{JSON.stringify(versions[Math.min(historyIdx, versions.length - 1)], null, 2)}</pre>
                    </div>
                  )}

                  {(map.family?.length ?? 0) > 0 && (
                    <div style={{ marginTop: '0.75rem' }}>
                      <div className="rm-kicker">Family directory ({map.family.length})</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', marginTop: '0.35rem' }}>
                        {map.family.slice(0, 12).map((r: any) => (
                          <span key={r.project + r.identity} className="rm-pill">
                            {r.project} · @{publicHandle(r.address)}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div style={{ marginTop: '0.75rem', display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
                    <button
                      type="button"
                      className="rm-chip"
                      disabled={busy || project.meta.running}
                      onClick={() => void runCommand(true, false)}
                    >
                      Preview family migration
                    </button>
                    {preview && (
                      <button
                        type="button"
                        className="rm-chip on"
                        disabled={busy || project.meta.running}
                        onClick={() => void runCommand(true, true)}
                      >
                        Apply migration
                      </button>
                    )}
                  </div>
                  {preview && <pre>{JSON.stringify(preview, null, 2)}</pre>}
                </details>
              </div>
            </>
          ) : null}
        </>
      )}
    </section>
  );
}
