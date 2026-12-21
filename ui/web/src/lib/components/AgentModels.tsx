import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { useModelSwitch } from './ModelSwitch';
import type { RoleEntry } from './ModelWheel';
import { pickerEfforts } from './astraEfforts';
import './agents.css';

// Legacy watcher/critic IDs collapsed into `synthesizer` and `immune` in the 5-Organ Hybrid architecture.
const COLLAPSED_LEGACY_IDS = new Set([
  'teacher',
  'connector',
  'cartographer',
  'extractor',
  'adversarial_reviewer',
]);

// The 5 core organs of Hybrid mode, in architectural order.
const HYBRID_CORE_ORDER = [
  'researcher',
  'synthesizer',
  'chair',
  'structural_verifier',
  'detailed_verifier',
  'escalated_verifier',
  'immune',
];

const HYBRID_CORE_SET = new Set(HYBRID_CORE_ORDER);

// Optional Hybrid support specialists.
const HYBRID_SUPPORT_SET = new Set([
  'literature_survey',
  'messenger',
  'methodologist',
  'proof_writeup',
  'proof_summary',
]);

const HYBRID_LABELS: Record<string, string> = {
  researcher: '1. Explorers (Researcher)',
  synthesizer: '2. Field Synthesizer (STATE.md)',
  chair: '3. Attention Allocator (Orchestrator)',
  structural_verifier: '4. Blind Referee · Structural',
  detailed_verifier: '4. Blind Referee · Detailed',
  escalated_verifier: '4. Blind Referee · Escalation',
  immune: '5. Adaptive Immune System',
};

export function AgentModels({ quick, meta, refresh, dirty, query }: {
  quick: any; meta?: any; refresh: () => void; dirty: boolean; query: string;
}) {
  const [requestSwitch, dialog] = useModelSwitch(refresh);
  const [busy, setBusy] = useState(false);
  const locked = !!(meta?.running || meta?.status === 'Usage limit' || meta?.status === 'Waiting for quota');
  const isHybrid = quick?.harness_mode === 'hybrid' || Boolean(quick?.chair_led);

  const rawAgents: RoleEntry[] = (quick?.agents ?? [])
    .filter((r: RoleEntry) => !quick.chair_led || r.id !== 'lemma_verifier')
    .filter((r: RoleEntry) => !COLLAPSED_LEGACY_IDS.has(r.id))
    .map((r: RoleEntry) => {
      if (isHybrid && HYBRID_LABELS[r.id]) {
        return { ...r, label: HYBRID_LABELS[r.id] };
      }
      if (quick.chair_led && r.id === 'detailed_verifier') {
        return { ...r, label: '4. Blind Referee · Detailed' };
      }
      return r;
    });

  if (!rawAgents.length) return null;

  const watchers = rawAgents.filter(r => quick.watcher_efforts?.[r.id]);
  const watchSearch = !!query && 'watchers dynamic routine deep reasoning effort'.includes(query);
  const matchesQuery = (r: RoleEntry) =>
    watchSearch
      ? Boolean(quick.watcher_efforts?.[r.id])
      : !query || 'agent models categories category roles effort assignments'.includes(query)
        ? true
        : [r.id, r.label, r.source, r.model, r.inherit].some(v => v?.toLowerCase().includes(query));

  const visible = rawAgents.filter(matchesQuery);
  if (!visible.length) return null;

  const hybridCore = isHybrid
    ? visible
        .filter(r => HYBRID_CORE_SET.has(r.id))
        .sort((a, b) => HYBRID_CORE_ORDER.indexOf(a.id) - HYBRID_CORE_ORDER.indexOf(b.id))
    : [];
  const hybridSupport = isHybrid ? visible.filter(r => HYBRID_SUPPORT_SET.has(r.id)) : [];
  const tightOnly = isHybrid
    ? visible.filter(r => !HYBRID_CORE_SET.has(r.id) && !HYBRID_SUPPORT_SET.has(r.id))
    : visible;

  async function update(id: string, value: string | Record<string, Record<string, boolean | string>>) {
    if (busy || !value) return;
    setBusy(true);
    try {
      const patch = { quick: { [id]: value } };
      const result = meta ? await api.updateConfig(meta.id, patch) : await api.putDefaults(patch);
      refresh();
      const timing = 'effortTiming' in result ? result.effortTiming : null;
      toast.success(timing === 'resume' ? 'Effort saved for the next start or resume'
        : timing === 'next' ? 'Effort updated for the next call' : 'Agent assignments saved');
    } catch (e: any) {
      toast.error('Assignment not saved', { description: e.message });
    } finally {
      setBusy(false);
    }
  }

  const renderRows = (rows: RoleEntry[]) => (
    <div className="agent-grid">
      <b>Agent</b><b>Category</b><b>Model</b><b>Effort</b>
      {rows.map(r => (
        <div className="agent-config-row" key={r.id}>
          <span title={r.help}>{r.label}</span>
          <span>{r.source === 'Override' ? r.inherit : r.source}</span>
          <select
            className="sel"
            disabled={dirty}
            aria-label={r.label + ' model'}
            value={r.source === 'Override' ? r.model : 'inherit'}
            onChange={e => {
              const target = e.currentTarget.value;
              if (locked) {
                if (target !== r.model) requestSwitch(meta, r, target);
              } else update(r.id, target);
            }}
          >
            <option value="inherit" disabled={locked}>
              {r.source === 'Override' ? 'Use ' + r.inherit : r.model + ' (category)'}
            </option>
            {quick.models.map((m: string) => <option key={m}>{m}</option>)}
          </select>
          <select
            className="sel"
            aria-label={r.label + ' effort'}
            value={r.effort}
            onChange={e => update(r.id + '_effort', e.currentTarget.value)}
          >
            {pickerEfforts(r).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </div>
      ))}
    </div>
  );

  return <section className="sec card agent-config">
    <h3>{isHybrid ? 'Hybrid 5-Organ Models' : 'Agent models'}</h3>
    <p className="set-muted">Use the model pill below the prompt to change a category. Choose a model here to override it for one role. Changes save immediately.</p>
    {dirty && <p className="set-muted">Effort changes save immediately. Save your other settings before switching models.</p>}
    <fieldset disabled={busy}>
      {!locked && <label className="agent-all">Apply to all agents
        <select className="sel" disabled={dirty} value="" onChange={e => update('all_agents', e.currentTarget.value)}>
          <option value="">Choose a model for all categories and overrides</option>
          {quick.models.map((m: string) => <option key={m}>{m}</option>)}
        </select>
      </label>}

      {isHybrid ? (
        <>
          {hybridCore.length > 0 && renderRows(hybridCore)}
          {hybridSupport.length > 0 && (
            <>
              <h4 style={{ margin: '1rem 0 0.45rem', fontSize: '0.84rem', color: 'var(--text-secondary)' }}>
                Optional Specialists &amp; Writeup
              </h4>
              {renderRows(hybridSupport)}
            </>
          )}
          {tightOnly.length > 0 && (
            <details open={Boolean(query)} style={{ marginTop: '0.9rem' }}>
              <summary style={{ cursor: 'pointer', fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.5rem' }}>
                Tight &amp; Loose mode pipeline roles ({tightOnly.length} — unused in Hybrid)
              </summary>
              {renderRows(tightOnly)}
            </details>
          )}
        </>
      ) : (
        renderRows(visible)
      )}

      {watchers.some(r => visible.includes(r)) && <>
        <h3>Watcher reasoning</h3>
        <p className="set-muted">Dynamic effort keeps the same model and session. Scheduled readings use Routine. A refutation, revised prerequisite, flagged finding or urgent source triggers Deep for that batch. Direct requests and fixed mode use the agent effort above.</p>
        <div className="agent-grid watcher-grid">
          <b>Watcher</b><b>Mode</b><b>Routine</b><b>Deep</b>
          {watchers.filter(r => visible.includes(r)).map(r => {
            const policy = quick.watcher_efforts[r.id];
            const save = (key: string, v: boolean | string) => update('watcher_efforts', { [r.id]: { [key]: v } });
            return <div className="agent-config-row" key={r.id}>
              <span>{r.label}</span>
              <select className="sel" aria-label={r.label + ' reasoning mode'} value={policy.dynamic ? 'on' : 'off'}
                onChange={e => save('dynamic', e.currentTarget.value === 'on')}>
                <option value="on">Dynamic</option><option value="off">Fixed</option>
              </select>
              {['routine', 'deep'].map(level => <label key={level}>
                <small>{level === 'routine' ? 'Routine' : 'Deep'}</small>
                <select className="sel" aria-label={r.label + ' ' + level + ' effort'} disabled={!policy.dynamic}
                  value={policy.dynamic ? policy[level] : r.effort} onChange={e => save(level, e.currentTarget.value)}>
                  {pickerEfforts(r).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                </select>
              </label>)}
            </div>;
          })}
        </div>
      </>}
    </fieldset>
    {dialog}
  </section>;
}
