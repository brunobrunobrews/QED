import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { useModelSwitch } from './ModelSwitch';
import type { RoleEntry } from './ModelWheel';
import { pickerEfforts } from './astraEfforts';
import './agents.css';

export function AgentModels({ quick, meta, refresh, dirty, query }: {
  quick: any; meta?: any; refresh: () => void; dirty: boolean; query: string;
}) {
  const [requestSwitch, dialog] = useModelSwitch(refresh);
  const [busy, setBusy] = useState(false);
  const locked = !!(meta?.running || meta?.status === 'Usage limit' || meta?.status === 'Waiting for quota');
  const agents: RoleEntry[] = (quick?.agents ?? []).filter((r:RoleEntry) => !quick.chair_led || r.id !== 'lemma_verifier')
    .map((r:RoleEntry) => quick.chair_led && r.id==='detailed_verifier' ? {...r,label:'Detailed Verifier · claims and proofs'} : r);
  if (!agents.length) return null;
  const watchers = agents.filter(r => quick.watcher_efforts?.[r.id]);
  const watchSearch = !!query && 'watchers dynamic routine deep reasoning effort'.includes(query);
  const visible = watchSearch ? watchers : 'agent models categories category roles effort assignments'.includes(query) ? agents : agents.filter(r =>
    [r.label, r.source, r.model, r.inherit].some(v => v?.toLowerCase().includes(query)));
  if (!visible.length) return null;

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

  return <section className="sec card agent-config">
    <h3>Agent models</h3>
    <p className="set-muted">Use the model pill below the prompt to change a category. Choose a model here to override it for one agent. Changes save immediately.</p>
    {dirty && <p className="set-muted">Effort changes save immediately. Save your other settings before switching models.</p>}
    <fieldset disabled={busy}>
      {!locked && <label className="agent-all">Apply to all agents
        <select className="sel" disabled={dirty} value="" onChange={e => update('all_agents', e.currentTarget.value)}>
          <option value="">Choose a model for all categories and overrides</option>
          {quick.models.map((m: string) => <option key={m}>{m}</option>)}
        </select>
      </label>}
      <div className="agent-grid">
        <b>Agent</b><b>Category</b><b>Model</b><b>Effort</b>
        {visible.map(r => <div className="agent-config-row" key={r.id}>
          <span title={r.help}>{r.label}</span>
          <span>{r.source === 'Override' ? r.inherit : r.source}</span>
          <select className="sel" disabled={dirty} aria-label={r.label + ' model'} value={r.source === 'Override' ? r.model : 'inherit'}
            onChange={e => {
              const target = e.currentTarget.value;
              if (locked) {
                if (target !== r.model) requestSwitch(meta, r, target);
              } else update(r.id, target);
            }}>
            <option value="inherit" disabled={locked}>{r.source === 'Override' ? 'Use ' + r.inherit : r.model + ' (category)'}</option>
            {quick.models.map((m: string) => <option key={m}>{m}</option>)}
          </select>
          <select className="sel" aria-label={r.label + ' effort'} value={r.effort}
            onChange={e => update(r.id + '_effort', e.currentTarget.value)}>
            {pickerEfforts(r).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </div>)}
      </div>
      {watchers.some(r => visible.includes(r)) && <>
        <h3>Watcher reasoning</h3>
        <p className="set-muted">Dynamic effort keeps the same model and session. Scheduled readings use Routine. A refutation, revised prerequisite, flagged finding or urgent source triggers Deep for that batch. Direct requests and fixed mode use the agent effort above.</p>
        <div className="agent-grid watcher-grid">
          <b>Watcher</b><b>Mode</b><b>Routine</b><b>Deep</b>
          {watchers.filter(r => visible.includes(r)).map(r => {
            const policy = quick.watcher_efforts[r.id];
            const save = (key:string, v:boolean|string) => update('watcher_efforts',{[r.id]:{[key]:v}});
            return <div className="agent-config-row" key={r.id}>
              <span>{r.label}</span>
              <select className="sel" aria-label={r.label+' reasoning mode'} value={policy.dynamic?'on':'off'}
                onChange={e => save('dynamic',e.currentTarget.value==='on')}>
                <option value="on">Dynamic</option><option value="off">Fixed</option>
              </select>
              {['routine','deep'].map(level => <label key={level}>
                <small>{level==='routine'?'Routine':'Deep'}</small>
                <select className="sel" aria-label={r.label+' '+level+' effort'} disabled={!policy.dynamic}
                  value={policy.dynamic?policy[level]:r.effort} onChange={e => save(level,e.currentTarget.value)}>
                  {pickerEfforts(r).map(([id,name])=><option key={id} value={id}>{name}</option>)}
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
