import { useState } from 'react';
import { toast } from 'sonner';
import { api } from '../api';
import { Switch } from './Switch';
import './runLimits.css';

type Row = {
  key: string; label: string; assigned: boolean; other?: number; threshold?: number;
  meter?: { source: string; remaining: number; observed?: number; reset: number };
};

export function RunLimits({ controls, meta, refresh, query }: {
  controls: any; meta?: any; refresh: () => void; query: string;
}) {
  const [busy, setBusy] = useState(false);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const quick = controls?.quick;
  if (!quick) return null;
  const saved = controls.config?.usage_limit?.weekly_brakes ?? {};
  const auto = quick.auto_plan_budget !== false;
  const plans = quick.plan_budget;
  const all: Row[] = quick.quota_brakes?.models ?? [];
  const showPlans = 'config execution limits automatic cover every strategy in auto fresh plans budget auto_plan_budget'.includes(query);
  const rows = 'config run limits model quota brakes weekly remaining percentage safe stop'.includes(query)
    ? all : all.filter(row => (row.key + ' ' + row.label).toLowerCase().includes(query));
  if (!showPlans && !rows.length) return null;

  async function update(patch: any) {
    setBusy(true);
    try {
      if (meta) await api.updateConfig(meta.id, { quick: patch });
      else await api.putDefaults({ quick: patch });
      refresh();
      toast.success(meta ? 'Project limits saved' : 'Default limits saved');
    } catch (e: any) {
      toast.error('Limits could not be saved', { description: e.message });
    } finally { setBusy(false); }
  }

  const brake = (key: string, value?: number) => {
    const next = { ...saved };
    if (value === undefined) delete next[key];
    else next[key] = value;
    return update({ weekly_brakes: next });
  };

  return <section className="sec card run-limits">
    <h3>Run limits</h3>
    {showPlans && <div className="sw-row sub">
      <div>
        <strong>Cover every strategy in Auto</strong>
        <div className="fhelp">Tight Auto reserves at least 1.5 fresh plans per mapped strategy, rounded up.
          Higher manual limits still apply. {plans?.active && <b>{plans.count} strategies / {plans.limit} plans.</b>}
          {meta?.running && !meta.live_strategy_controls && ' Changing limits reloads this older runner once at a checkpoint.'}</div>
      </div>
      <div className="limit-action"><b>{auto ? 'On' : 'Off'}</b>
        <Switch label="Cover every strategy in Auto" checked={auto} disabled={busy}
          onChange={v => update({ auto_plan_budget: v })} />
      </div>
    </div>}
    {!!rows.length && <>
      <div><strong>Weekly quota brakes</strong>
        <div className="fhelp">Set the percentage to keep in reserve. Any enabled model at or below its threshold triggers Safe Stop for the project and all attached subprojects. Active calls can use more quota while finishing. Codex models share an account balance.</div>
      </div>
      {rows.map(row => {
        const value = edits[row.key] ?? String(saved[row.key] ?? 40);
        const valid = Number.isInteger(+value) && +value >= 1 && +value <= 100;
        const on = saved[row.key] !== undefined;
        const meter = row.meter;
        return <div className="sw-row sub brake-row" key={row.key}>
          <div>
            <strong>{row.label}</strong>
            <div className="fhelp">
              {!row.assigned ? 'Unassigned' : meter ? <span title={meter.observed ? 'Reported ' + new Date(meter.observed * 1000).toLocaleString() : undefined}>
                {meter.remaining}% remaining / {meter.source}
              </span> : <b>No weekly reading. This brake cannot trigger until data arrives.</b>}
              {row.other && <div>Another project in this tree has a {row.other}% brake for this model.</div>}
            </div>
          </div>
          <div className="limit-action">
            <label><input aria-label={row.label + ' weekly reserve percentage'} type="number" min={1} max={100}
              disabled={busy} value={value} onChange={e => setEdits({ ...edits, [row.key]: e.currentTarget.value })} /> % left</label>
            {on && +value !== saved[row.key] && <button type="button" className="btn-pill" disabled={busy || !valid}
              onClick={() => brake(row.key, +value)}>Apply</button>}
            <b>{on ? 'On' : 'Off'}</b>
            <Switch label={row.label + ' weekly quota brake'} checked={on} disabled={busy || (!on && !valid)}
              onChange={v => brake(row.key, v ? +value : undefined)} />
          </div>
        </div>;
      })}
    </>}
    <div className="fhelp">Switches save immediately{meta ? '.' : ' for new projects.'}</div>
  </section>;
}
