import { Switch } from './Switch';
import { useEffect, useRef, useState } from 'react';

export type LimitKey =
  | 'max_decompositions'
  | 'max_revisions'
  | 'max_proof_attempts'
  | 'loose_verify_rounds';

interface LimitItem {
  key: LimitKey;
  label: string;
  tierTag: string;
  value: number;
  min: number;
  max: number;
  presets: number[];
  unit: string;
  help: string;
}

interface LimitWheelProps {
  harnessMode: 'tight' | 'loose';
  maxDecompositions: number;
  autoPlanBudget: boolean;
  planBudget?: { count: number; active: boolean; limit: number };
  pendingResume?: boolean;
  onAutoPlanBudget: (enabled: boolean) => void;
  maxRevisions: number;
  maxProofAttempts: number;
  looseVerifyRounds: number;
  disabled?: boolean;
  onPick: (key: LimitKey, value: number) => void;
}

export function LimitWheel({
  harnessMode,
  maxDecompositions,
  autoPlanBudget, planBudget, pendingResume, onAutoPlanBudget,
  maxRevisions,
  maxProofAttempts,
  looseVerifyRounds,
  disabled = false,
  onPick,
}: LimitWheelProps) {
  const items: LimitItem[] = harnessMode === 'loose'
    ? [
        {
          key: 'loose_verify_rounds',
          label: 'Referee rounds',
          tierTag: 'Loose',
          value: looseVerifyRounds,
          min: 1,
          max: 15,
          presets: [1, 3, 5, 8, 12, 15],
          unit: 'rounds',
          help: 'How many independent verifier → warm prover refinement cycles Loose Mode can run before stopping.',
        },
        {
          key: 'max_decompositions',
          label: 'Fresh plans',
          tierTag: 'Rewrite plan from scratch',
          value: maxDecompositions,
          min: 1,
          max: 50,
          presets: [1, 2, 3, 5, 8, 12, 20],
          unit: 'fresh plans',
          help: 'Tight Mode (REWRITE): how many times to discard the step plan and write a fresh one. With a strategy map, the judge keeps the same strategy if viable, or switches routes (e.g. ST1 → ST2) if blocked.',
        },
      ]
    : [
        {
          key: 'max_decompositions',
          label: 'Fresh plans',
          tierTag: 'Rewrite plan from scratch',
          value: maxDecompositions,
          min: 1,
          max: 50,
          presets: [1, 2, 3, 5, 8, 12, 20],
          unit: 'fresh plans',
          help: 'REWRITE limit: how many times to discard the step plan and write a fresh one. With a strategy map, the Strategy Judge keeps the same strategy if still viable, or switches to a new route (e.g. ST1 → ST2) if blocked.',
        },
        {
          key: 'max_revisions',
          label: 'Plan edits',
          tierTag: 'Fix broken plan steps',
          value: maxRevisions,
          min: 1,
          max: 10,
          presets: [1, 2, 3, 4, 5, 8],
          unit: 'plan edits',
          help: 'REVISE_PLAN limit: how many times to edit, split, or repair broken steps in the current plan without starting the plan over from scratch.',
        },
        {
          key: 'max_proof_attempts',
          label: 'Proof retries',
          tierTag: 'Rewrite proof, same plan',
          value: maxProofAttempts,
          min: 1,
          max: 10,
          presets: [1, 2, 3, 4, 5, 8],
          unit: 'proof retries',
          help: 'REVISE_PROOF limit: how many times provers can rewrite or patch the proof text while keeping the exact same step plan unchanged.',
        },
      ];

  const [activeKey, setActiveKey] = useState<LimitKey>(items[0].key);
  const [editingCustom, setEditingCustom] = useState(false);
  const [customVal, setCustomVal] = useState('');
  const customRef = useRef<HTMLInputElement | null>(null);

  const cur = items.find((it) => it.key === activeKey) ?? items[0];

  useEffect(() => {
    if (editingCustom) customRef.current?.focus();
  }, [editingCustom]);

  const startCustom = () => {
    if (disabled || !cur) return;
    setCustomVal(String(cur.value));
    setEditingCustom(true);
  };

  const commitCustom = () => {
    const parsed = parseInt(customVal.trim(), 10);
    setEditingCustom(false);
    if (!Number.isNaN(parsed) && cur) {
      const clamped = Math.max(cur.min, Math.min(cur.max, parsed));
      if (clamped !== cur.value) onPick(cur.key, clamped);
    }
  };

  const presetValues = cur.presets.includes(cur.value)
    ? cur.presets
    : [...cur.presets, cur.value].sort((a, b) => a - b);

  return (
    <div className={`mw mw-limits${disabled ? ' off' : ''}`}>
      {pendingResume && harnessMode === 'tight' && <div className="mw-note">Changing limits reloads this older runner once at a checkpoint.</div>}
      <div className="mw-head">
        <span>Limit</span>
        <span>{cur.key === 'max_decompositions' && planBudget?.active ? 'Manual minimum' : 'Maximum'}</span>
      </div>
      <div className="mw-cols">
        <div className="mw-col">
          {items.map((it) => (
            <button
              key={it.key}
              type="button"
              className={`mw-it mw-kv${cur.key === it.key ? ' on' : ''}`}
              onClick={() => {
                setActiveKey(it.key);
                setEditingCustom(false);
              }}
            >
              <span className="mw-kv-lbl">
                <span>{it.label}</span>
                <small>{it.tierTag}</small>
              </span>
              <span className="mw-kv-val">{it.value}</span>
            </button>
          ))}
        </div>
        <div className="mw-col">
          {editingCustom ? (
            <input
              ref={customRef}
              type="number"
              min={cur.min}
              max={cur.max}
              className="mw-custom-inp"
              value={customVal}
              onChange={(e) => setCustomVal(e.currentTarget.value)}
              placeholder={`${cur.min}–${cur.max}`}
              onKeyDown={(e) => {
                if (e.key === 'Enter') commitCustom();
                if (e.key === 'Escape') setEditingCustom(false);
              }}
              onBlur={commitCustom}
            />
          ) : (
            <>
              {presetValues.map((n) => (
                <button
                  key={n}
                  type="button"
                  className={`mw-it${cur.value === n ? ' on' : ''}`}
                  onClick={() => onPick(cur.key, n)}
                  onDoubleClick={startCustom}
                  title="Click to select · Double-click to enter a custom limit"
                >
                  {n} {n === 1 ? cur.unit.replace(/ies$/, 'y').replace(/s$/, '') : cur.unit}
                </button>
              ))}
              <button
                type="button"
                className="mw-it mw-custom-btn"
                onClick={startCustom}
                title={`Enter any number from ${cur.min} to ${cur.max}`}
              >
                + Custom ({cur.min}–{cur.max})…
              </button>
            </>
          )}
        </div>
      </div>
      {harnessMode === 'tight' && cur.key === 'max_decompositions' ? (
        <div className="mw-note">
          <div className="sw-row">
            <strong>Cover every strategy in Auto</strong>
            <Switch label="Cover every strategy in Auto" checked={autoPlanBudget} onChange={onAutoPlanBudget} />
          </div>
          {planBudget && planBudget.limit !== maxDecompositions && <div>Saved {maxDecompositions} / Effective {planBudget.limit} including coverage and grants.</div>}
          {autoPlanBudget ? (
            <>
              {planBudget?.active && <div><strong>{planBudget.count} strategies / {planBudget.limit} fresh plans</strong></div>}
              Auto uses the higher of your setting and 1.5 times the strategy count, rounded up.
              Each untried strategy gets a plan before retries can use the remaining budget.
            </>
          ) : 'Use the standard strategy and retry limits.'}

        </div>
      ) : <div className="mw-note">{cur.help}</div>}
    </div>
  );
}
