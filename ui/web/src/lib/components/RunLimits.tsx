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
  const isHybrid = quick.harness_mode === 'hybrid' || Boolean(quick.chair_led);
  const saved = controls.config?.usage_limit?.weekly_brakes ?? {};
  const lightbulb = quick.lightbulb !== false;
  const all: Row[] = quick.quota_brakes?.models ?? [];

  const showImmune = 'config immune adaptive antibody danger falsification counterexample verification'.includes(query);
  const showNetwork = 'network hybrid colony wave wake messenger communication capacity opening independent explorers researchers profile openai'.includes(query);
  const showMethod = 'config methodologist methodology review automatic retrospective efficiency periodic interval investigations auditor'.includes(query);
  const showTightExtras = !isHybrid && quick.harness_mode !== 'loose' && (
    'config execution research adversarial seminar connector lightbulb prover residency hybrid loose competing'.includes(query)
  );
  const showLooseResidency = quick.harness_mode === 'loose' && 'config execution research prover residency adversarial'.includes(query);
  const rows = 'config run limits model quota brakes weekly remaining percentage safe stop'.includes(query)
    ? all : all.filter(row => (row.key + ' ' + row.label).toLowerCase().includes(query));

  if (!showImmune && !showNetwork && !showMethod && !showTightExtras && !showLooseResidency && !rows.length) return null;

  async function update(patch: any) {
    setBusy(true);
    try {
      const response = meta ? await api.updateConfig(meta.id, { quick: patch }) : await api.putDefaults({ quick: patch });
      for (const [key, value] of Object.entries(patch)) {
        if (key !== 'openai_profile' && typeof value === 'boolean' && response.quick?.[key] !== value) {
          throw new Error('The server did not confirm this change. Check that the updated Harness is running.');
        }
      }
      refresh();
      toast.success(meta ? 'Project settings saved' : 'Defaults saved');
    } catch (e: any) {
      toast.error('Settings could not be saved', { description: e.message });
    } finally { setBusy(false); }
  }

  const brake = (key: string, value?: number) => {
    const next = { ...saved };
    if (value === undefined) delete next[key];
    else next[key] = value;
    return update({ weekly_brakes: next });
  };

  const methodBlock = (
    <>
      {quick.method_watch != null && <div className="sw-row sub">
        <div><strong>Methodologist · live reviews</strong>
          <div className="fhelp">Watch for repeated work, shared blockers and concentrated decisions. Advice appears on the Board and uses regular research capacity.</div>
        </div>
        <div className="limit-action">
          {quick.method_watch && <select aria-label="Methodologist seats" disabled={busy} value={quick.methodologists}
            onChange={e => update({ methodologists: Number(e.target.value) })}>
            {[1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n} {n === 1 ? 'seat' : 'seats'}</option>)}</select>}
          <Switch label="Live Methodologist reviews" checked={!!quick.method_watch} disabled={busy}
            onChange={v => update({ method_watch: v })} />
        </div>
      </div>}
      {quick.method_watch && quick.method_review_every != null && <div className="sw-row sub">
        <div><strong>Review every N investigations</strong>
          <div className="fhelp">Compare collaboration across reviews. Each completed review resets the count. Applies on next launch.</div></div>
        <input key={quick.method_review_every} type="number" min={1} step={1} className="btn-pill" style={{ width: '6em' }}
          aria-label="Completed investigations between Methodologist reviews" defaultValue={quick.method_review_every} disabled={busy}
          onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }}
          onBlur={e => {
            const n = e.currentTarget.valueAsNumber;
            e.currentTarget.value = String(quick.method_review_every);
            if (!Number.isSafeInteger(n) || n < 1) toast.error('Enter a positive whole number.');
            else if (n !== quick.method_review_every) update({ method_review_every: n });
          }} />
      </div>}
      <div className="sw-row sub">
        <div><strong>Methodologist · automatic retrospective</strong>
          <div className="fhelp">Run one retrospective audit when the run finishes or stops cleanly.</div>
        </div>
        <Switch label="Automatic Methodologist reviews" checked={!!quick.methodologist_auto} disabled={busy}
          onChange={v => update({ methodologist_auto: v })} />
      </div>
    </>
  );

  return (
    <>
      {/* Card 1: Mode-Scoped Colony / Research Controls */}
      {(showImmune || showNetwork || showMethod || showTightExtras || showLooseResidency) && (
        <section className="sec card run-limits">
          <h3>{isHybrid ? 'Hybrid Colony Controls' : 'Research Controls'}</h3>

          {isHybrid && showImmune && (
            <div className="sw-row sub">
              <div>
                <strong>Adaptive Immune System (@immune)</strong>
                <div className="fhelp">
                  Dual-link Danger sensing across unproven track bridges and target mechanisms, Python/Monty falsification, opsonization, and persistent Memory Antibodies.
                </div>
              </div>
              <div className="limit-action">
                <b>{quick.immune !== false ? 'On' : 'Off'}</b>
                <Switch
                  label="Adaptive Immune System"
                  checked={quick.immune !== false}
                  disabled={busy}
                  onChange={v => update({ immune: v })}
                />
              </div>
            </div>
          )}

          {isHybrid && showNetwork && (
            <>
              {quick.verified_wave_wake != null && (
                <div className="sw-row sub">
                  <div>
                    <strong>Progress-wave wake (verified lemmas)</strong>
                    <div className="fhelp">
                      Coalesced Attention Allocator check-in after every N newly verified Bank lemmas (0 disables). Keeps medium and long runs steered without per-lemma wake spam.
                    </div>
                  </div>
                  <input
                    key={quick.verified_wave_wake}
                    type="number"
                    min={0}
                    max={50}
                    step={1}
                    className="btn-pill"
                    style={{ width: '5.5em' }}
                    aria-label="Progress-wave wake verified lemma count"
                    defaultValue={quick.verified_wave_wake}
                    disabled={busy}
                    onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }}
                    onBlur={e => {
                      const n = e.currentTarget.valueAsNumber;
                      e.currentTarget.value = String(quick.verified_wave_wake);
                      if (!Number.isSafeInteger(n) || n < 0 || n > 50) toast.error('Enter a whole number from 0 to 50.');
                      else if (n !== quick.verified_wave_wake) update({ verified_wave_wake: n });
                    }}
                  />
                </div>
              )}
              <div className="sw-row sub">
                <div>
                  <strong>Independent opening perspectives</strong>
                  <div className="fhelp">Run an initial literature and perspective scan on fresh Hybrid projects before Explorers and the Allocator start.</div>
                </div>
                <Switch
                  label="Independent opening perspectives"
                  checked={quick.opening_readings !== false}
                  disabled={busy}
                  onChange={v => update({ opening_readings: v })}
                />
              </div>
              {quick.opening_peers != null && (
                <div className="sw-row sub">
                  <div>
                    <strong>Opening Explorers</strong>
                    <div className="fhelp">Fresh Hybrid projects only. Number of initial Explorers launched to seed early questions and tracks.</div>
                  </div>
                  <select
                    className="btn-pill"
                    aria-label="Opening Explorers"
                    value={quick.opening_peers}
                    disabled={busy}
                    onChange={e => update({ opening_peers: Number(e.target.value) })}
                  >
                    {[0, 1, 2, 3, 4, 5].map(n => <option key={n} value={n}>{n || 'Off'}</option>)}
                  </select>
                </div>
              )}
              <div className="sw-row sub">
                <div>
                  <strong>Separate communication slots</strong>
                  <div className="fhelp">Allow one Messenger and one direct reply above the family call limit so peer communication never blocks worker slots.</div>
                </div>
                <Switch
                  label="Separate communication slots"
                  checked={quick.communication_capacity !== false}
                  disabled={busy}
                  onChange={v => update({ communication_capacity: v })}
                />
              </div>
              <div className="sw-row sub">
                <div>
                  <strong>OpenAI research profile</strong>
                  <div className="fhelp">One-click preset: Astra for reasoning and verification, Sol for synthesis and routine work, Luna for Messenger.</div>
                </div>
                <button
                  className="btn-pill"
                  disabled={busy || meta?.running}
                  onClick={() => {
                    if (window.confirm('Replace model and reasoning effort choices for every category and agent?')) {
                      void update({ openai_profile: true });
                    }
                  }}
                >
                  Apply profile…
                </button>
              </div>
            </>
          )}

          {/* Tight & Loose mode controls (strictly hidden in Hybrid mode) */}
          {!isHybrid && (showTightExtras || showLooseResidency) && (
            <>
              {typeof quick.prover_residency === 'boolean' && (
                <div className="sw-row sub">
                  <div>
                    <strong>Prover Residency</strong>
                    <div className="fhelp">Let Key, Detail and Single Provers follow useful leads within an assignment.</div>
                  </div>
                  <div className="limit-action">
                    <b>{quick.prover_residency ? 'On' : 'Off'}</b>
                    <Switch label="Prover Residency" checked={quick.prover_residency} disabled={busy}
                      onChange={v => update({ prover_residency: v })} />
                  </div>
                </div>
              )}
              {typeof quick.adversarial === 'boolean' && (
                <div className="sw-row sub">
                  <div>
                    <strong>Adversarial checks</strong>
                    <div className="fhelp">Allow private counterexample checks before a full proof exists.</div>
                  </div>
                  <div className="limit-action">
                    <b>{quick.adversarial ? 'On' : 'Off'}</b>
                    <Switch label="Adversarial" checked={!!quick.adversarial} disabled={busy}
                      onChange={v => update({ adversarial: v })} />
                  </div>
                </div>
              )}
              {showTightExtras && quick.quota_only && (
                <>
                  <div className="sw-row sub">
                    <div>
                      <strong>SEMINAR (Tight mode)</strong>
                      <div className="fhelp">Convene a brief cross-branch seminar when Tight progress stalls or at {quick.seminar_chance}% of routine reviews.</div>
                    </div>
                    <div className="limit-action">
                      <b>{quick.seminar ? 'On' : 'Off'}</b>
                      <Switch label="SEMINAR" checked={!!quick.seminar} disabled={busy}
                        onChange={v => update({ seminar: v })} />
                    </div>
                  </div>
                  <div className="sw-row sub">
                    <div>
                      <strong>Connector (Tight mode)</strong>
                      <div className="fhelp">Alert the Orchestrator when a finding could unblock another Tight strategy.</div>
                    </div>
                    <div className="limit-action">
                      <b>{lightbulb ? 'On' : 'Off'}</b>
                      <Switch label="Connector" checked={lightbulb} disabled={busy}
                        onChange={v => update({ lightbulb: v })} />
                    </div>
                  </div>
                  <div className="sw-row sub">
                    <div>
                      <strong>Loose subprojects in Tight mode</strong>
                      <div className="fhelp">Let a Tight review lend its slot to a Loose prover with a persistent session.</div>
                    </div>
                    <Switch label="Loose subprojects in Tight mode" checked={!!quick.hybrid} disabled={busy}
                      onChange={v => update({ hybrid: v })} />
                  </div>
                  <div className="sw-row sub">
                    <div>
                      <strong>Parallel Loose subprojects</strong>
                      <div className="fhelp">Allow a Loose child alongside other Tight branches when two or more strategy slots are configured.</div>
                    </div>
                    <Switch label="Parallel Loose subprojects" checked={!!quick.competing} disabled={busy || !quick.hybrid}
                      onChange={v => update({ competing: v })} />
                  </div>
                </>
              )}
            </>
          )}

          {/* Optional Process Auditor (Methodologist) — collapsed by default in Hybrid */}
          {showMethod && (
            isHybrid ? (
              <details open={Boolean(query) || Boolean(quick.method_watch || quick.methodologist_auto)} style={{ marginTop: '0.4rem' }}>
                <summary style={{ cursor: 'pointer', fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.45rem' }}>
                  Optional Process Auditor (Methodologist · {quick.method_watch || quick.methodologist_auto ? 'active' : 'off'})
                </summary>
                {methodBlock}
              </details>
            ) : (
              methodBlock
            )
          )}

          <div className="fhelp">Switches save immediately{meta ? '.' : ' for new projects.'}</div>
        </section>
      )}

      {/* Card 2: Dedicated Weekly Quota Brakes Card */}
      {!!rows.length && (
        <section className="sec card run-limits">
          <h3>Weekly Quota Brakes</h3>
          <div className="fhelp">
            Set the weekly percentage to keep in reserve. {all.every(row => !row.threshold && !row.other) && <b>No weekly reserve is set. </b>}
            Any enabled model at or below its threshold triggers Safe Stop for the project and attached subprojects.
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
                    {meter.remaining}% of weekly quota left · {meter.source}
                    {meter.reset && <> · Resets {new Date(meter.reset * 1000).toLocaleString()}</>}
                  </span> : <b>Weekly quota unknown. This brake needs a reported percentage to trigger.</b>}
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
        </section>
      )}
    </>
  );
}
