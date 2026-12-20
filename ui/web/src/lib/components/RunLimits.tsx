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
  const lightbulb = quick.lightbulb !== false;
  const showConnector = quick.harness_mode !== 'loose'
    && 'config strategy connector lightbulb chair checkpoint discoveries paused routes'.includes(query);
  const all: Row[] = quick.quota_brakes?.models ?? [];
  const showAdversarial = 'config execution research adversarial verification verifier on-demand counterexample'.includes(query);
  const showNetwork = 'network messenger communication capacity opening independent strategist panel researchers colleagues'.includes(query);
  const showMethod = 'config methodologist methodology review automatic retrospective efficiency periodic interval investigations'.includes(query);
  const showResidency = 'config execution research prover residency key detail single loose hybrid tight'.includes(query);
  const showResearch = quick.harness_mode !== 'loose'
    && 'config execution research quota brakes budget orchestrator chair review adversarial seminar hybrid loose chair pollinate interview brief bounded competing teacher cartographer'.includes(query);
  const rows = 'config run limits model quota brakes weekly remaining percentage safe stop'.includes(query)
    ? all : all.filter(row => (row.key + ' ' + row.label).toLowerCase().includes(query));
  if (!showNetwork && !showMethod && !showResidency && !showAdversarial && !showResearch && !showConnector && !rows.length) return null;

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

  return <section className="sec card run-limits">
    <h3>Research and quota</h3>
    {showNetwork && <>
      <div className="sw-row sub"><div><strong>OpenAI research profile</strong>
        <div className="fhelp">Astra for reasoning and review, Sol for synthesis and routine work, Luna for Messenger. Replaces role and panel overrides.</div></div>
        <button className="btn-pill" disabled={busy||meta?.running} onClick={()=>{if(window.confirm('Replace model and reasoning effort choices for every category and agent?')) void update({openai_profile:true});}}>Apply profile…</button></div>
      <div className="sw-row sub"><div><strong>Separate communication slots</strong>
        <div className="fhelp">Allow one Messenger and one direct specialist reply above the family call limit. Quota brakes still apply. Takes effect on launch at the family root.</div></div>
        <Switch label="Separate communication slots" checked={quick.communication_capacity !== false} disabled={busy}
          onChange={v => update({ communication_capacity: v })}/></div>
      <div className="sw-row sub"><div><strong>Independent opening perspectives</strong>
        <div className="fhelp">Literature Survey opens a fresh Hybrid project. Each Strategist then reads the Knowledge Bank independently before the researchers and Orchestrator start.</div></div>
        <Switch label="Independent opening perspectives" checked={quick.opening_readings !== false} disabled={busy}
          onChange={v => update({ opening_readings: v })}/></div>
      {quick.opening_peers != null && <div className="sw-row sub"><div><strong>Opening researchers</strong>
        <div className="fhelp">Fresh Hybrid projects only. After the readings, these colleagues choose their own questions and can form groups. With the panel off they start from the problem. Each uses a regular slot and quota.</div></div>
        <select className="btn-pill" aria-label="Opening researchers" value={quick.opening_peers} disabled={busy}
          onChange={e => update({opening_peers: Number(e.target.value)})}>
          {[0,1,2,3,4,5].map(n => <option key={n} value={n}>{n || 'Off'}</option>)}</select></div>}
    </>}
    {showResidency && typeof quick.prover_residency === 'boolean' && <div className="sw-row sub">
      <div><strong>Prover Residency</strong>
        <div className="fhelp">Let Key, Detail and Single Provers follow useful leads within an assignment.
          Turn off to keep them focused on the requested proof. Applies from the next assignment in every mode.</div>
      </div>
      <div className="limit-action"><b>{quick.prover_residency ? 'On' : 'Off'}</b>
        <Switch label="Prover Residency" checked={quick.prover_residency} disabled={busy}
          onChange={v => update({ prover_residency: v })} />
      </div>
    </div>}
    {showMethod && <>
      {quick.method_watch != null && <div className="sw-row sub">
        <div><strong>Methodologist · live reviews</strong>
          <div className="fhelp">On launch, watch for repeated work, shared blockers and concentrated decisions. Each incident goes to one reviewer. Advice appears on the Board and uses regular research capacity.</div>
        </div>
        <div className="limit-action">
          {quick.method_watch && <select aria-label="Methodologist seats" disabled={busy} value={quick.methodologists}
            onChange={e => update({methodologists: Number(e.target.value)})}>
            {[1,2,3,4,5].map(n => <option key={n} value={n}>{n} {n === 1 ? 'seat' : 'seats'}</option>)}</select>}
          <Switch label="Live Methodologist reviews" checked={!!quick.method_watch} disabled={busy}
            onChange={v => update({method_watch: v})} />
        </div>
      </div>}
      {quick.method_watch && quick.method_review_every != null && <div className="sw-row sub">
        <div><strong>Review every N investigations</strong>
          <div className="fhelp">Compare collaboration across reviews. Each completed review resets the count. Incidents and listeners can bring a review forward. Applies on next launch.</div></div>
        <input key={quick.method_review_every} type="number" min={1} step={1} className="btn-pill" style={{width:'6em'}}
          aria-label="Completed investigations between Methodologist reviews" defaultValue={quick.method_review_every} disabled={busy}
          onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }}
          onBlur={e => {
            const n=e.currentTarget.valueAsNumber;
            e.currentTarget.value=String(quick.method_review_every);
            if (!Number.isSafeInteger(n) || n<1) toast.error('Enter a positive whole number.');
            else if (n!==quick.method_review_every) update({method_review_every:n});
          }} />
      </div>}
      <div className="sw-row sub">
        <div><strong>Methodologist · automatic retrospective</strong>
          <div className="fhelp">Look for duplicated work, delays and unnecessary handoffs. One advisory call uses quota when the family is idle after a conclusion or Safe Stop, or after five new observations at an eligible stop.
            Applies on the next launch in Auto. In HITL, request a review in Activity.</div>
        </div>
        <Switch label="Automatic Methodologist reviews" checked={!!quick.methodologist_auto} disabled={busy}
          onChange={v => update({ methodologist_auto: v })} />
      </div>
    </>}
    {showResearch && quick.quota_only && <>
      {quick.chair_led ? <>
        <div className="sw-row sub">
          <div><strong>Hybrid mode</strong>
            <div className="fhelp">Any colleague can open an investigation, convene a Seminar or propose a subproject. HITL holds new work in Research → Inbox. Waiting releases capacity.</div>
          </div>
        </div>
      </> : <>
      <div>
        <strong>Orchestrator reviews</strong>
        <div className="fhelp">The Orchestrator reviews each strategy judgment and every {quick.review_every} failed checks.
          It decides whether to continue, change direction or pause. Plans, edits and retries have no fixed cap.
          Weekly quota brakes apply separately.</div>
      </div>
      <div><strong>Focused research</strong>
        <div className="fhelp">The Orchestrator can commission one assignment in this branch's slot.
          HITL asks first. Turning off a mode cancels its assignment.</div>
      </div></>}
        <div className="sw-row sub">
          <div><strong>SEMINAR</strong>
            <div className="fhelp">{quick.chair_led ? 'Any colleague may invite the family to discuss a question.' : 'The Orchestrator can convene a seminar when progress stalls or at '+quick.seminar_chance+'% of routine reviews.'}
              Family contributors, including provers from unsuccessful branches, give brief talks.
              Optional Q&amp;A and one shared Coffee follow. Allow three calls per participant plus the Orchestrator’s summary.</div>
          </div>
          <div className="limit-action"><b>{quick.seminar ? 'On' : 'Off'}</b>
            <Switch label="SEMINAR" checked={!!quick.seminar} disabled={busy}
              onChange={v => update({ seminar: v })} />
          </div>
        </div>
        {!quick.chair_led && <><div className="sw-row sub">
          <div><strong>Loose subprojects in Tight mode</strong>
            <div className="fhelp">Let a Tight research review lend its slot to a Key Prover with a persistent session and independent proof checks. HITL asks before launch.
              {quick.branches > 1 && ' With multiple strategy slots, also enable Parallel Loose subprojects below.'}</div>
          </div>
          <Switch label="Loose subprojects in Tight mode" checked={!!quick.hybrid} disabled={busy}
            onChange={v => update({ hybrid: v })} />
        </div>
        <div className="sw-row sub">
          <div><strong>Parallel Loose subprojects</strong>
            <div className="fhelp">Allow a Loose child alongside other Tight branches when two or more strategy slots are configured. This can use more quota.</div>
          </div>
          <Switch label="Parallel Loose subprojects" checked={!!quick.competing} disabled={busy || !quick.hybrid}
            onChange={v => update({ competing: v })} />
        </div></>}
    </>}
    {typeof quick.adversarial !== 'boolean' && <div role="alert">Research settings are unavailable. Update the running Harness server to use these controls.</div>}
    {showAdversarial && typeof quick.adversarial === 'boolean' && <div className="sw-row sub">
      <div><strong>Adversarial</strong>
        <div className="fhelp">Any agent can privately ping @adversarial to look for a counterexample before a proof exists.
          {quick.quota_only && ' The Orchestrator can also commission a search at a review.'} Results are provisional.</div>
      </div>
      <div className="limit-action"><b>{quick.adversarial ? 'On' : 'Off'}</b>
        <Switch label="Adversarial" checked={!!quick.adversarial} disabled={busy}
          onChange={v => update({ adversarial: v })} />
      </div>
    </div>}
    {showConnector && <div className="sw-row sub">
      <div>
        <strong>Connector</strong>
        <div className="fhelp">Alert the Orchestrator when a finding could unblock another strategy. Uses extra model calls.
          Turning this off keeps paused routes and Orchestrator checkpoints available.</div>
      </div>
      <div className="limit-action"><b>{lightbulb ? 'On' : 'Off'}</b>
        <Switch label="Connector" checked={lightbulb} disabled={busy}
          onChange={v => update({ lightbulb: v })} />
      </div>
    </div>}
    {!!rows.length && <>
      <div><strong>Weekly quota brakes</strong>
        <div className="fhelp">Set the percentage to keep in reserve. {all.every(row => !row.threshold && !row.other) && <b>No weekly reserve is set. </b>} Any enabled model at or below its threshold triggers Safe Stop for the project and all attached subprojects. Active calls can use more quota while finishing. Codex models share the same weekly account quota. Other providers need a local quota meter.</div>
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
    </>}
    <div className="fhelp">Switches save immediately{meta ? '.' : ' for new projects.'}</div>
  </section>;
}
