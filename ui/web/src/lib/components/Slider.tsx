import { useState } from 'react';

interface SliderProps {
  value: number;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  label?: string;
  onChange?: (v: number) => void;
}

export function Slider({
  value,
  min = 80,
  max = 125,
  step = 5,
  unit = '%',
  label = 'Scale',
  onChange,
}: SliderProps) {
  const [drag, setDrag] = useState(false);
  const [local, setLocal] = useState(value);
  const display = drag ? local : value;
  const pct = max > min ? Math.max(0, Math.min(100, ((display - min) / (max - min)) * 100)) : 0;

  return (
    <div className={`qsl${drag ? ' drag' : ''}`}>
      <div className="qsl-pill" style={{ left: `${pct}%` }}>
        {Math.round(display)}
        {unit}
      </div>
      <div className="qsl-rail">
        <div className="qsl-track" />
        <span className="qsl-tick l" />
        <span className="qsl-tick r" />
        <div className="qsl-fill" style={{ width: `${pct}%` }} />
        <input
          type="range"
          aria-label={label}
          min={min}
          max={max}
          step={step}
          value={display}
          onPointerDown={() => {
            setLocal(value);
            setDrag(true);
          }}
          onPointerUp={() => setDrag(false)}
          onPointerCancel={() => setDrag(false)}
          onBlur={() => setDrag(false)}
          onChange={(e) => {
            const v = Number(e.currentTarget.value);
            setLocal(v);
            onChange?.(v);
          }}
        />
      </div>
      <div className="qsl-ends">
        <span>
          {min}
          {unit}
        </span>
        <span>
          {max}
          {unit}
        </span>
      </div>
    </div>
  );
}
