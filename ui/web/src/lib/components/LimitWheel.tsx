import { useEffect, useRef, useState } from 'react';

interface LimitWheelProps {
  looseVerifyRounds: number;
  disabled?: boolean;
  onPick: (key: 'loose_verify_rounds', value: number) => void;
}

export function LimitWheel({ looseVerifyRounds, disabled, onPick }: LimitWheelProps) {
  const cur = { key: 'loose_verify_rounds' as const, value: looseVerifyRounds, min: 1, max: 15,
    presets: [1, 3, 5, 8, 12, 15], unit: 'rounds' };
  const [editingCustom, setEditingCustom] = useState(false);
  const [customVal, setCustomVal] = useState('');
  const customRef = useRef<HTMLInputElement | null>(null);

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
      <div className="mw-head"><span>Referee rounds</span><span>Maximum</span></div>
      <div className="mw-cols">
        <div className="mw-col">
          <div className="mw-note">How many times the Key Prover in Loose mode can revise a proof after a referee check.</div>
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
    </div>
  );
}
