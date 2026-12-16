import { pickerEfforts } from './astraEfforts';
import { useEffect, useRef, useState } from 'react';

export interface RoleEntry {
  id: string;
  agent?: boolean;
  source?: string;
  inherit?: string;
  label: string;
  model: string;
  model_id: string;
  effort: string;
  efforts: [string, string][];
  help: string;
}

interface ModelWheelProps {
  roles: RoleEntry[];
  models: string[];
  disabled?: boolean;
  disableEffort?: boolean;
  onPick: (role: string, field: 'model' | 'effort', value: string) => void;
}

export function ModelWheel({ roles = [], models = [], disabled = false, disableEffort = false, onPick }: ModelWheelProps) {
  const [activeRoleId, setActiveRoleId] = useState(roles[0]?.id ?? '');
  const [editingCustom, setEditingCustom] = useState(false);
  const [customVal, setCustomVal] = useState('');
  const customRef = useRef<HTMLInputElement | null>(null);

  const cur = roles.find((r) => r.id === activeRoleId) ?? roles[0];

  useEffect(() => {
    if (editingCustom) customRef.current?.focus();
  }, [editingCustom]);

  const startCustom = () => {
    if (disabled || !cur) return;
    setCustomVal(cur.model_id || cur.model);
    setEditingCustom(true);
  };

  const commitCustom = () => {
    const v = customVal.trim();
    setEditingCustom(false);
    if (v && cur && v !== cur.model_id && v !== cur.model) {
      onPick(cur.id, 'model', v);
    }
  };

  return (
    <div className={`mw${disabled ? ' off' : ''}`}>
      <div className="mw-head">
        <span>Categories</span>
        <span>Model</span>
        <span>Effort</span>
      </div>
      <div className="mw-cols">
        <div className="mw-col">
          {roles.map((r) => (
            <button
              key={r.id}
              title={r.label + ' - ' + r.model + ' - ' + r.help}
              style={{whiteSpace: 'normal', overflowWrap: 'anywhere'}}
              type="button"
              className={`mw-it${cur?.id === r.id ? ' on' : ''}`}
              onClick={() => {
                setActiveRoleId(r.id);
                setEditingCustom(false);
              }}
            >
              {r.label}
              <small style={{display: 'block', opacity: .85}}>{r.source ? r.source + ' / ' : ''}{r.model}</small>
            </button>
          ))}
        </div>
        <div className="mw-col">
          {editingCustom ? (
            <input
              ref={customRef}
              className="mw-custom-inp"
              value={customVal}
              onChange={(e) => setCustomVal(e.currentTarget.value)}
              placeholder="claude-… / gemini-… / gpt-…"
              onKeyDown={(e) => {
                if (e.key === 'Enter') commitCustom();
                if (e.key === 'Escape') setEditingCustom(false);
              }}
              onBlur={commitCustom}
            />
          ) : (
            <>
              {models.map((m) => (
                <button
                  key={m}
                  type="button"
                  className={`mw-it${cur?.model === m ? ' on' : ''}`}
                  onClick={() => cur && onPick(cur.id, 'model', m)}
                  onDoubleClick={startCustom}
                  title="Click to select · Double-click to type a custom model id"
                >
                  {m}
                </button>
              ))}
              <button
                type="button"
                className="mw-it mw-custom-btn"
                onClick={startCustom}
                title="Enter any claude-*, gemini-*, or gpt-* model id"
              >
                + Custom model ID…
              </button>
            </>
          )}
        </div>
        <div className="mw-col">
          {pickerEfforts(cur).map(([val, lbl]) => (
            <button
              key={val}
              type="button"
              className={`mw-it${cur?.effort === val ? ' on' : ''}`}
              disabled={disableEffort}
              onClick={() => cur && onPick(cur.id, 'effort', val)}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>
      {cur?.help ? <div className="mw-note">{cur.help}</div> : null}
    </div>
  );
}
