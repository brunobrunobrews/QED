import { DeleteProject } from '../components/DeleteProject';
import { AgentModels } from '../components/AgentModels';
import { RunLimits } from '../components/RunLimits';
import { mergeSettings, useSettings } from '../../Workspace';
import { ThemeSwitch } from '../../ThemeSwitch';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Accordion } from '../components/Accordion';
import { CopyPill } from '../components/CopyPill';
import { Slider } from '../components/Slider';
import { Switch } from '../components/Switch';
import { askNotificationPermission, notificationPermission } from '../runNotices';

/** The desktop-notifications switch: turning it on asks the browser first. */
function NotifyField({ on, change }: { on: boolean; change: (notify: 'on' | 'off') => void }) {
  const [permission, setPermission] = useState(notificationPermission);
  const help =
    permission === 'unsupported'
      ? 'This browser cannot show notifications.'
      : permission === 'denied'
        ? 'The browser blocks notifications for QED. Allow them in the site settings (the icon left of the address), then switch this on.'
        : 'Only when QED is in the background: a main theorem is proved, a run needs your approval, or a run stops on its own.';
  return (
    <div className="field inline-sw">
      <div>
        <div className="flbl">Desktop notifications</div>
        <div className="fhelp">{help}</div>
      </div>
      <Switch
        checked={on && permission === 'granted'}
        label="Desktop notifications"
        onChange={async (next) => {
          if (!next) return change('off');
          const ok = await askNotificationPermission();
          setPermission(notificationPermission());
          if (ok) change('on');
        }}
        disabled={permission === 'unsupported'}
      />
    </div>
  );
}
import { MathText } from '../components/MathText';
import { useSlidingPill } from '../useSlidingPill';
import { api } from '../api';
import { useSkin } from '../skin';

export interface Prefs {
  ui_scale: number;
  theme: 'dark' | 'light';
  motion: 'on' | 'off';
  /** Chime on each stage advance, success sound when a main theorem is proved. */
  sounds?: 'on' | 'off';
  /** Desktop notifications for the few moments that need you (off until the browser allows them). */
  notify?: 'on' | 'off';
}

interface SettingsViewProps {
  mode: 'defaults' | 'project';
  prefs: Prefs;
  project: any;
  defaults: any;
  onPrefChange: (patch: Partial<Prefs>) => void;
  onRefresh: () => void;
  onOpenProject: (id: string | null) => void;
  /** Called after a destructive checkpoint restore has been accepted by the server. */
  onCheckpointRestored?: () => void;
}

function deepClone<T>(x: T): T {
  return JSON.parse(JSON.stringify(x ?? {}));
}

export function SettingsView({
  mode,
  prefs,
  project,
  defaults,
  onPrefChange,
  onRefresh,
  onOpenProject,
  onCheckpointRestored,
}: SettingsViewProps) {
  const skin = useSkin();
  const { MotionControl, destructiveAlert } = skin.settings;
  const {query, setQuery, brief, setBrief, proveG, setProveG, verifyG, setVerifyG,
    cfg, setCfg, source, setSource} = useSettings();
  const [pickedResumeIdx, setPickedResumeIdx] = useState(0);
  const [confirmDestructive, setConfirmDestructive] = useState(false);
  const [savingCfg, setSavingCfg] = useState(false);
  const [savingGuide, setSavingGuide] = useState(false);

  const q = query.trim().toLowerCase();
  const hit = (...terms: string[]) => !q || terms.some((t) => t.toLowerCase().includes(q));

  useEffect(() => {
    const current = mode === 'project' ? project?.controls : defaults;
    if (!current) return;
    const scope = mode === 'project' ? project?.meta.id : mode;
    const signature = JSON.stringify([scope,current.config,current.brief,current.prove_guidance,current.verify_rules]);
    if (source === signature) return;
    const previous = source ? JSON.parse(source) : [];
    const same = previous[0] === scope;
    setSource(signature);
    setCfg((draft: any) => same ? mergeSettings(previous[1], draft, current.config) : deepClone(current.config || {}));
    if (mode === 'project') {
      if (!same || brief === (previous[2] || '')) setBrief(current.brief || '');
      if (!same || proveG === (previous[3] || '')) setProveG(current.prove_guidance || '');
      if (!same || verifyG === (previous[4] || '')) setVerifyG(current.verify_rules || '');
    }
  }, [mode, project, defaults, source]);

  const mutateCfg = (fn: (root: any) => void) => {
    setCfg((prev: any) => {
      const next = deepClone(prev || {});
      next.prover ||= { mode: 'tight' };
      next.loose ||= { brainstorm: true, max_verify_rounds: 5, max_cost_usd: 0 };
      next.pipeline ||= {};
      next.pipeline.proof_writeup ||= { enabled: true, verify_polished: true, export_tex: true };
      next.decomposition ||= {};
      next.decomposition.hitl ||= { mode: 'auto', pause_after_map: false, pause_after_plan: false };
      next.decomposition.verification_cascade ||= { enabled: false, screen_effort: 'medium', confirm_passes: 1 };
      next.decomposition.strategist ||= {
        enabled: true,
        count: 3,
        min_strategies: 6,
        max_strategies: 15,
        stagnation_after: 3,
        max_reframes: 0,
      };
      next.decomposition.parallel ||= { branches: 1, max_concurrent_agents: 4, lightbulb: true, cross_pollinate: false };
      next.decomposition.lemma_bank ||= { enabled: true, hide_on_rewrite: true, max_adds_per_call: 2 };
      next.decomposition.economy ||= {
        prechecks: true,
        incremental_screens: true,
        literature_digest: true,
        same_failure_cutoff: true,
      };
      fn(next);
      return next;
    });
  };

  const mutateDecomp = (fn: (d: any) => void) => mutateCfg((r) => fn(r.decomposition));

  const rawProverMode = String(cfg.prover?.mode || 'tight').toLowerCase();
  const harnessMode = rawProverMode === 'loose' ? 'loose'
    : (rawProverMode === 'hybrid' || (cfg.decomposition?.research?.chair_led && cfg.decomposition?.strategist?.enabled !== false)) ? 'hybrid' : 'tight';
  const setHarnessMode = (choice: 'tight' | 'hybrid' | 'loose') => mutateCfg((r) => {
    r.prover.mode = choice;
    r.decomposition.research ||= {};
    r.decomposition.research.chair_led = choice === 'hybrid';
    if (choice === 'hybrid') r.decomposition.strategist.enabled = true;
  });
  const looseCfg = cfg.loose || { brainstorm: true, max_verify_rounds: 5, max_cost_usd: 0 };
  const writeupCfg = cfg.pipeline?.proof_writeup || { enabled: true, verify_polished: true, export_tex: true };
  const decomp = cfg.decomposition || {};
  const unmapped = harnessMode === 'tight' && decomp.strategist?.enabled === false;
  const hitlCfg = decomp.hitl || { mode: 'auto', pause_after_map: false, pause_after_plan: false };
  const vcCfg = decomp.verification_cascade || { enabled: false, screen_effort: 'medium', confirm_passes: 1 };
  const stratCfg = decomp.strategist || { enabled: true, count: 3, stagnation_after: 3 };
  const parCfg = decomp.parallel || { branches: 1, max_concurrent_agents: 4 };
  const lbCfg = decomp.lemma_bank || { enabled: true, hide_on_rewrite: true };
  const ecCfg = decomp.economy || { prechecks: true, incremental_screens: true, literature_digest: true, same_failure_cutoff: true };

  const themePillRef = useSlidingPill(prefs.theme);
  const hitlPillRef = useSlidingPill(hitlCfg.mode);
  const harnessPillRef = useSlidingPill(harnessMode);

  const saveGuidance = async () => {
    if (!project) return;
    setSavingGuide(true);
    try {
      const res = await api.updateGuidance(project.meta.id, { brief, prove_guidance: proveG, verify_rules: verifyG });
      if (res.changed?.length) {
        toast.success('Guidance saved', { description: res.changed.join(', ') });
      } else {
        toast('No changes');
      }
      onRefresh();
    } catch (e: any) {
      toast.error('Could not save guidance', { description: e.message });
    } finally {
      setSavingGuide(false);
    }
  };

  const saveConfig = async () => {
    setSavingCfg(true);
    try {
      if (mode === 'project' && project) {
        await api.updateConfig(project.meta.id, { config: cfg });
      } else {
        await api.putDefaults({ config: cfg });
      }
      toast.success('Settings saved', { description: 'Applied cleanly.' });
      onRefresh();
    } catch (e: any) {
      toast.error('Could not save settings', { description: e.message });
    } finally {
      setSavingCfg(false);
    }
  };

  const doFork = async () => {
    if (!project) return;
    const opt = project.controls.resume_options[pickedResumeIdx];
    if (!opt) return;
    try {
      const res = await api.fork(project.meta.id, opt);
      toast.success('Project forked', { description: `Created "${res.name}" — original untouched.` });
      onOpenProject(res.id);
    } catch (e: any) {
      toast.error('Fork failed', { description: e.message });
    }
  };

  const doResume = async () => {
    if (!project) return;
    const opt = project.controls.resume_options[pickedResumeIdx];
    if (!opt) return;
    setConfirmDestructive(false);
    try {
      await api.resume(project.meta.id, opt, true);
      onCheckpointRestored?.();
      toast.success('Resuming from checkpoint', { description: opt.label });
      onRefresh();
    } catch (e: any) {
      toast.error('Resume failed', { description: e.message });
    }
  };

  return (
    <div className="set-page">
      <div className="set-head">
        <div>
          <h2>{mode === 'defaults' ? 'Preferences & Default Settings' : 'Project Settings'}</h2>
          <p className="set-muted">
            {mode === 'defaults'
              ? 'Desktop appearance, keyboard shortcuts, and defaults for new projects.'
              : 'Guidance, non-destructive checkpoint forking, and run architecture for this project.'}
          </p>
        </div>
        <input
          className="set-search-pill"
          aria-label="Search settings"
          value={query}
          onChange={(e) => setQuery(e.currentTarget.value)}
          placeholder="Search settings…"
        />
      </div>

      {hit('architecture', 'hybrid', 'orchestrator', 'mode', 'tight', 'loose', 'unhobbled', 'writeup', 'simplification', 'strategist', 'brainstorm', 'automatic', 'hitl', 'approval', 'gate', 'prover', 'patch', 'verification', 'cascade', 'strategy', 'parallel', 'lemma', 'economy', 'fresh plans', 'cover every strategy', 'connector', 'lightbulb', 'chair checkpoint', 'on-demand verifier', 'cross-pollinate', 'cross_pollinate', 'auto_plan_budget', 'max_decompositions', 'max_revisions', 'max_proof_attempts', 'attempts', 'budget', 'revisions') ? (
        <div className="sec card">
          <h3>Mode & approvals</h3>

          <div className="sw-row">
            <div>
              <div className="flbl">Harness mode</div>
              <div className="fhelp">
                Hybrid runs the 5-Organ research colony (Explorers, Field Synthesizer, Attention Allocator, Blind Referees, Adaptive Immune System). Tight runs a step-by-step decomposition pipeline. Loose gives one prover direct tools.
              </div>
            </div>
            <div className="seg-track" ref={harnessPillRef}>
              {(['tight', 'hybrid', 'loose'] as const).map(choice =>
                <button key={choice} type="button" disabled={mode === 'project' && !!project?.meta?.running}
                  className={harnessMode === choice ? 'on' : undefined} onClick={() => setHarnessMode(choice)}>
                  {choice[0].toUpperCase() + choice.slice(1)}
                </button>)}
            </div>
          </div>

          {harnessMode === 'loose' ? (
            <div className="two-col" style={{ marginTop: '0.35rem' }}>
              <div className="sw-row sub">
                <div>
                  <div>{skin.copy.brainstormTitle}</div>
                  <div className="fhelp">{skin.copy.brainstormHelp}</div>
                </div>
                <Switch
                  checked={looseCfg.brainstorm !== false}
                  label="Loose brainstorm inspiration"
                  onChange={(v) => mutateCfg((r) => { r.loose.brainstorm = v; })}
                />
              </div>
              <div className="sw-row sub">
                <label className="field" style={{ flex: 1 }}>
                  <span className="flbl">Max referee rounds</span>
                  <input
                    type="number"
                    min={1}
                    max={15}
                    value={looseCfg.max_verify_rounds ?? 5}
                    onChange={(e) => mutateCfg((r) => { r.loose.max_verify_rounds = Number(e.currentTarget.value); })}
                  />
                </label>
              </div>
            </div>
          ) : null}

          <div className="sw-row" style={{ marginTop: '0.35rem' }}>
            <div>
              <div className="flbl">Approval mode</div>
              <div className="fhelp">Auto runs end to end without pausing. HITL (human in the loop) pauses at the enabled gates for your approval.</div>
            </div>
            <div className="seg-track" ref={hitlPillRef}>
              <button
                type="button"
                className={hitlCfg.mode !== 'hitl' ? 'on' : undefined}
                onClick={() => mutateDecomp((d) => { d.hitl.mode = 'auto'; })}
              >
                Auto
              </button>
              <button
                type="button"
                className={hitlCfg.mode === 'hitl' ? 'on' : undefined}
                onClick={() =>
                  mutateDecomp((d) => {
                    d.hitl.mode = 'hitl';
                    d.hitl.pause_after_map = true;
                    d.hitl.pause_after_plan = true;
                  })
                }
              >
                HITL
              </button>
            </div>
          </div>

          {hitlCfg.mode === 'hitl' ? (
            harnessMode === 'hybrid' ? (
              <div className="fhelp" style={{ marginTop: '0.45rem' }}>
                In Hybrid HITL mode, new investigations, subprojects, and proof submissions pause cleanly in <strong>Inbox</strong> until approved.
              </div>
            ) : (
              <div className="two-col" style={{ marginTop: '0.5rem' }}>
                <div className="sw-row sub">
                  <span>Pause after strategy map</span>
                  <Switch
                    checked={!!hitlCfg.pause_after_map}
                    label="Pause after strategy map"
                    onChange={(v) => mutateDecomp((d) => { d.hitl.pause_after_map = v; })}
                  />
                </div>
                <div className="sw-row sub">
                  <span>Pause after proof plan</span>
                  <Switch
                    checked={!!hitlCfg.pause_after_plan}
                    label="Pause after plan"
                    onChange={(v) => mutateDecomp((d) => { d.hitl.pause_after_plan = v; })}
                  />
                </div>
              </div>
            )
          ) : null}

          <div className="two-col" style={{ marginTop: '0.75rem' }}>
            {harnessMode !== 'hybrid' && (
              <>
                <div className="sw-row sub">
                  <div>
                    <div>Split prover (architect + worker)</div>
                    <div className="fhelp">The Key Prover uses the Strategist category for key steps. The Detail Prover uses Worker for routine steps and assembly.</div>
                  </div>
                  <Switch
                    checked={(decomp.prover_mode || 'split') === 'split'}
                    label="Split prover mode"
                    onChange={(v) => mutateDecomp((d) => { d.prover_mode = v ? 'split' : 'single'; })}
                  />
                </div>
                <div className="sw-row sub">
                  <div>
                    <div>Targeted patches on revision</div>
                    <div className="fhelp">Rewrite only steps flagged by the regulator.</div>
                  </div>
                  <Switch
                    checked={decomp.patch_mode !== false}
                    label="Targeted patches"
                    onChange={(v) => mutateDecomp((d) => { d.patch_mode = v; })}
                  />
                </div>
                <div className="sw-row sub">
                  <div>
                    <div>Verification screening cascade</div>
                    <div className="fhelp">Run cheaper screen passes before full-effort confirmation.</div>
                  </div>
                  <Switch
                    checked={!!vcCfg.enabled}
                    label="Verification cascade"
                    onChange={(v) => mutateDecomp((d) => { d.verification_cascade.enabled = v; })}
                  />
                </div>
                <div className="sw-row sub">
                  <div>
                    <div>Strategy map before planning</div>
                    <div className="fhelp">Map diverse mathematical routes before proving.</div>
                  </div>
                  <Switch
                    checked={!!stratCfg.enabled}
                    label="Strategy map"
                    onChange={(v) => mutateDecomp((d) => { d.strategist.enabled = v; if (!v && d.research) d.research.chair_led = false; })}
                  />
                </div>
              </>
            )}
            <div className="sw-row sub">
              <div>
                <div>Independent lemma verification</div>
                <div className="fhelp">{harnessMode === 'hybrid' ? 'Blind Referees check individual lemmas as Explorers find them.' : 'Check individual lemmas with a separate verifier.'}</div>
              </div>
              <Switch checked={lbCfg.independent_verify !== false} label="Independent lemma verification"
                onChange={v => mutateDecomp(d => { d.lemma_bank.independent_verify = v; })} />
            </div>
            {harnessMode === 'tight' && stratCfg.enabled && (
              <div className="sw-row sub">
                <div>
                  <div>Cross-pollinate strategies</div>
                  <div className="fhelp">Share other routes&apos; results and gaps directly with planners after independent review.</div>
                </div>
                <Switch
                  checked={parCfg.cross_pollinate === true}
                  label="Cross-pollinate strategies"
                  onChange={(v) => mutateDecomp((d) => { d.parallel.cross_pollinate = v; })}
                />
              </div>
            )}
            <div className="sw-row sub">
              <div>
                <div>Knowledge Bank / Local lemmas</div>
                <div className="fhelp">{harnessMode === 'hybrid' ? 'Share verified lemmas across tracks and subprojects.' : 'Share verified lemmas across routes and subprojects.'}</div>
              </div>
              <Switch
                checked={lbCfg.enabled !== false}
                label="Local lemmas"
                onChange={(v) => mutateDecomp((d) => { d.lemma_bank.enabled = v; })}
              />
            </div>
            <div className="sw-row sub">
              <div>
                <div>Final proof writeup &amp; simplification</div>
                <div className="fhelp">Polish verified proofs, inline bank lemmas, and verify before promoting.</div>
              </div>
              <Switch
                checked={writeupCfg.enabled !== false}
                label="Final proof writeup"
                onChange={(v) => mutateCfg((r) => { r.pipeline.proof_writeup.enabled = v; })}
              />
            </div>
            {harnessMode !== 'hybrid' && (
              <div className="sw-row sub">
                <div>
                  <div>Deterministic pre-checks</div>
                  <div className="fhelp">Catch placeholders and missing steps in Python at zero token cost.</div>
                </div>
                <Switch
                  checked={ecCfg.prechecks !== false}
                  label="Pre-checks"
                  onChange={(v) => mutateDecomp((d) => { d.economy.prechecks = v; })}
                />
              </div>
            )}
          </div>

          <div className="num-grid">
            {unmapped && <><label className="field">
              <span className="flbl">Fresh plans (REWRITE)</span>
              <input
                type="number"
                min={1}
                max={50}
                value={decomp.max_decompositions ?? 3}
                onChange={(e) => mutateDecomp((d) => { d.max_decompositions = Math.max(1, Math.min(50, Number(e.currentTarget.value) || 1)); })}
              />
              <span className="fhelp">Discard the step plan and write a fresh one (stays on strategy if viable, or switches if blocked).</span>
            </label>
            <label className="field">
              <span className="flbl">Plan edits (REVISE_PLAN)</span>
              <input
                type="number"
                min={1}
                max={10}
                value={decomp.max_revisions ?? 2}
                onChange={(e) => mutateDecomp((d) => { d.max_revisions = Math.max(1, Math.min(10, Number(e.currentTarget.value) || 1)); })}
              />
              <span className="fhelp">Edit or split broken steps in the current plan without starting over.</span>
            </label>
            <label className="field">
              <span className="flbl">Proof retries (REVISE_PROOF)</span>
              <input
                type="number"
                min={1}
                max={10}
                value={decomp.max_proof_attempts ?? 3}
                onChange={(e) => mutateDecomp((d) => { d.max_proof_attempts = Math.max(1, Math.min(10, Number(e.currentTarget.value) || 1)); })}
              />
              <span className="fhelp">Rewrite or patch the proof text while keeping the exact same step plan.</span>
            </label></>}
            {harnessMode !== 'hybrid' && (
              <label className="field">
                <span className="flbl">{skin.copy.panelSize}</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={stratCfg.count ?? 3}
                  onChange={(e) => mutateDecomp((d) => { d.strategist.count = Math.max(1, Math.min(5, Number(e.currentTarget.value))); })}
                />
              </label>
            )}
            {harnessMode === 'tight' && <label className="field">
              <span className="flbl">Parallel branches</span>
              <input
                type="number"
                min={1}
                value={parCfg.branches || 1}
                onChange={(e) => mutateDecomp((d) => { d.parallel.branches = Math.max(1, Math.trunc(Number(e.currentTarget.value)) || 1); })}
              />
            </label>}
            <label className="field">
              <span className="flbl">Family call limit</span>
              <input
                type="number"
                min={1}
                max={32}
                value={cfg.hybrid?.max_concurrent_agents ?? parCfg.max_concurrent_agents ?? 4}
                onChange={(e) => {
                  const n = Math.max(1, Math.min(32, Number(e.currentTarget.value) || 1));
                  mutateCfg((r) => {
                    r.decomposition.parallel.max_concurrent_agents = n;
                    r.hybrid ||= {};
                    r.hybrid.max_concurrent_agents = n;
                  });
                }}
              />
            </label>
            {harnessMode !== 'hybrid' && (
              <label className="field">
                <span className="flbl">Confirm passes</span>
                <input
                  type="number"
                  min={1}
                  max={5}
                  value={vcCfg.confirm_passes || 1}
                  onChange={(e) => mutateDecomp((d) => { d.verification_cascade.confirm_passes = Number(e.currentTarget.value); })}
                />
              </label>
            )}
          </div>

          <div className="act-row">
            <button type="button" className="btn-pill primary" disabled={savingCfg} onClick={saveConfig}>
              {savingCfg ? 'Saving…' : 'Save run settings'}
            </button>
          </div>
        </div>
      ) : null}

      <RunLimits key={mode === 'project' ? project?.meta?.id : 'defaults'}
        controls={mode === 'project' ? project?.controls : defaults}
        meta={mode === 'project' ? project?.meta : undefined} refresh={onRefresh} query={q} />

      <AgentModels quick={mode === 'project' ? project?.controls?.quick : defaults?.quick}
        meta={mode === 'project' ? project?.meta : undefined} refresh={onRefresh} query={q}
        dirty={JSON.stringify(cfg) !== JSON.stringify((mode === 'project' ? project?.controls : defaults)?.config)} />

      {mode === 'defaults' && hit('interface', 'scale', 'theme', 'eva', 'default', 'dark', 'light', 'motion', 'animation', 'sound', 'sounds', 'chime', 'audio', 'notifications', 'notify', 'alerts', 'keyboard', 'shortcuts') ? (
        <div className="sec card">
          <h3>Interface</h3>
          <ThemeSwitch />
          <div className="row-grid">
            <div className="field">
              <div className="flbl">UI Scale</div>
              <Slider
                value={Math.round(prefs.ui_scale * 100)}
                min={80}
                max={125}
                step={5}
                unit="%"
                label="UI Scale"
                onChange={(v) => onPrefChange({ ui_scale: v / 100 })}
              />
            </div>
            <div className="field">
              <div className="flbl">Appearance</div>
              <div className="seg-track" ref={themePillRef}>
                <button type="button" className={prefs.theme === 'dark' ? 'on' : undefined} onClick={() => onPrefChange({ theme: 'dark' })}>
                  {skin.copy.themeDark}
                </button>
                <button type="button" className={prefs.theme === 'light' ? 'on' : undefined} onClick={() => onPrefChange({ theme: 'light' })}>
                  {skin.copy.themeLight}
                </button>
              </div>
            </div>
            <div className="field inline-sw">
              <div>
                <div className="flbl">{skin.copy.motionLabel}</div>
                <div className="fhelp">{skin.copy.motionHelp}</div>
              </div>
              {MotionControl ? (
                <MotionControl motion={prefs.motion} change={(motion) => onPrefChange({ motion })} />
              ) : (
                <Switch checked={prefs.motion === 'off'} label="Reduce motion" onChange={(off) => onPrefChange({ motion: off ? 'off' : 'on' })} />
              )}
            </div>
            <div className="field inline-sw">
              <div>
                <div className="flbl">Sounds</div>
                <div className="fhelp">A chime when the run moves to its next stage, and a success sound when a main theorem is proved.</div>
              </div>
              <Switch checked={prefs.sounds !== 'off'} label="Sounds" onChange={(on) => onPrefChange({ sounds: on ? 'on' : 'off' })} />
            </div>
            <NotifyField on={prefs.notify === 'on'} change={(notify) => onPrefChange({ notify })} />
          </div>

          <div className="kbd-strip">
            <span>
              <kbd>1</kbd>–<kbd>{skin.copy.viewKeys}</kbd> Switch views
            </span>
            <span>
              <kbd>,</kbd> Project settings
            </span>
            <span>
              <kbd>/</kbd> Search projects
            </span>
            <span>
              <kbd>Esc</kbd> Close popovers
            </span>
            <span>
              <kbd>Ctrl+Enter</kbd> Send prompt
            </span>
          </div>
        </div>
      ) : null}

      {mode === 'project' && project ? (
        <>
          {hit('folder', 'delete', 'remove', 'trash', 'project', 'path', 'explorer', 'problem', 'theorem', 'latex') ? (
            <div className="sec card">
              <h3>Project Files</h3>
              <div className="folder-row">
                <div style={{ flex: 1, minWidth: 0 }}>
                  <CopyPill doneLabel={skin.copy.copied} value={project.meta.folder} label="Folder" />
                </div>
                {project.meta.can_reveal ? (
                  <button type="button" className="btn-pill" onClick={() => api.reveal(project.meta.id)}>
                    Show in Explorer
                  </button>
                ) : null}
              </div>
              <Accordion title="Problem statement (LaTeX)">
                <MathText text={project.meta.problem_tex} block className={skin.mathClass} />
                <div style={{ marginTop: '0.5rem' }}>
                  <CopyPill doneLabel={skin.copy.copied} value={project.meta.statement} copyText={project.meta.problem_tex} label="Copy LaTeX" />
                </div>
              </Accordion>
              <DeleteProject key={project.meta.id + project.meta.name + project.meta.running}
                meta={project.meta} onRemoved={() => { onOpenProject(null); onRefresh(); }} />
            </div>
          ) : null}

          {hit('brief', 'attachments', 'guidance', 'prover', 'verifier', 'rules', 'strategist') ? (
            <div className="sec card">
              <h3>Brief & Live Guidance</h3>
              <div className="field">
                <label className="flbl" htmlFor="s-brief">
                  {skin.copy.briefLabel}
                </label>
                <textarea
                  id="s-brief"
                  rows={3}
                  value={brief}
                  onChange={(e) => setBrief(e.currentTarget.value)}
                  placeholder="Routes to try or avoid…"
                />
              </div>
              {project.controls.attachments?.length > 0 && (
                <p className="set-muted" style={{ overflowWrap: 'anywhere' }}>
                  Attached files &middot; {project.controls.attachments.join(', ')}
                </p>
              )}
              <div className="two-col">
                <div className="field">
                  <label className="flbl" htmlFor="s-prove">
                    {harnessMode === 'hybrid' ? 'Guidance for Explorers' : 'Guidance for decomposer, provers & regulator'}
                  </label>
                  <textarea
                    id="s-prove"
                    rows={4}
                    value={proveG}
                    onChange={(e) => setProveG(e.currentTarget.value)}
                    placeholder="Applied at each agent's next call…"
                  />
                </div>
                <div className="field">
                  <label className="flbl" htmlFor="s-ver">
                    {harnessMode === 'hybrid' ? 'Rules for Blind Referees' : 'Rules for verifiers'}
                  </label>
                  <textarea
                    id="s-ver"
                    rows={4}
                    value={verifyG}
                    onChange={(e) => setVerifyG(e.currentTarget.value)}
                    placeholder="Extra checks or standards for the final review…"
                  />
                </div>
              </div>
              <div className="act-row">
                <button type="button" className="btn-pill accent" disabled={savingGuide} onClick={saveGuidance}>
                  {savingGuide ? 'Saving…' : 'Save guidance'}
                </button>
              </div>
            </div>
          ) : null}

          {hit('checkpoint', 'fork', 'resume', 'branch', 'time travel', 'rewind') ? (
            <div className="sec card">
              <h3>Checkpoints — Fork or Resume</h3>
              {!project.controls.resume_options?.length ? (
                <p className="set-muted">No checkpoints recorded yet.</p>
              ) : project.meta.running ? (
                <p className="set-muted">Stop the active run before forking or resuming from a checkpoint.</p>
              ) : (
                <>
                  <div className="field">
                    <label className="flbl" htmlFor="chk-sel">
                      Checkpoint
                    </label>
                    <select
                      id="chk-sel"
                      className="sel"
                      value={pickedResumeIdx}
                      onChange={(e) => setPickedResumeIdx(Number(e.currentTarget.value))}
                    >
                      {project.controls.resume_options.map((opt: any, i: number) => (
                        <option key={i} value={i}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  {confirmDestructive && destructiveAlert ? <div className="eva-set-af">{destructiveAlert}</div> : null}
                  <div className="act-row">
                    <button
                      type="button"
                      className="btn-pill accent"
                      onClick={doFork}
                      title="Creates a sibling project copy up to this checkpoint without modifying the original"
                    >
                      Fork into new project (non-destructive)
                    </button>
                    {!confirmDestructive ? (
                      <button type="button" className="btn-pill danger" onClick={() => setConfirmDestructive(true)}>
                        Discard later work & resume…
                      </button>
                    ) : (
                      <>
                        <button type="button" className="btn-pill danger" onClick={doResume}>
                          Confirm permanent discard & resume
                        </button>
                        <button type="button" className="btn-pill" onClick={() => setConfirmDestructive(false)}>
                          Cancel
                        </button>
                      </>
                    )}
                  </div>
                </>
              )}
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
