interface SwitchProps {
  checked: boolean;
  label: string;
  disabled?: boolean;
  onChange?: (next: boolean) => void;
}

export function Switch({ checked, label, disabled = false, onChange }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      className={`sw${checked ? ' on' : ''}`}
      onClick={() => !disabled && onChange?.(!checked)}
    >
      <span className="sw-thumb" aria-hidden="true" />
    </button>
  );
}
