import { useState, type ReactNode } from 'react';

interface AccordionProps {
  title: string;
  badge?: string | number;
  defaultOpen?: boolean;
  open?: boolean;
  onToggle?: (next: boolean) => void;
  children: ReactNode;
}

export function Accordion({
  title,
  badge = '',
  defaultOpen = false,
  open: controlledOpen,
  onToggle,
  children,
}: AccordionProps) {
  const [innerOpen, setInnerOpen] = useState(defaultOpen);
  const isOpen = controlledOpen !== undefined ? controlledOpen : innerOpen;

  const toggle = () => {
    const next = !isOpen;
    if (controlledOpen === undefined) setInnerOpen(next);
    onToggle?.(next);
  };

  return (
    <div className={`acc${isOpen ? ' open' : ''}`}>
      <button type="button" className="acc-head" aria-expanded={isOpen} onClick={toggle}>
        <svg className="chev" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <path d="M6 3.5L10.5 8L6 12.5" />
        </svg>
        <span className="acc-title">{title}</span>
        {badge !== '' && badge !== undefined ? <span className="acc-badge">{badge}</span> : null}
      </button>
      <div className="acc-grid" inert={!isOpen ? true : undefined}>
        <div className="acc-clip">
          <div className="acc-body">{children}</div>
        </div>
      </div>
    </div>
  );
}
