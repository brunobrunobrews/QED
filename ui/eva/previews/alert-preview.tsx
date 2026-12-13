import { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { EvaAlertFlash, type AlertFlashVariant } from '../web/src/lib/eva/AlertFlash';

const scenarios = {
  alert: { jp: '警報', tag: 'GATE LOCK', speed: 0.3, rate: 1, reason: 'Verification is waiting for a review decision.' },
  danger: { jp: '危険', tag: 'ROUTE REFUTED', speed: 0.22, rate: 2, reason: 'The checker recorded a counterexample on Route 02.' },
  emergency: { jp: '非常事態', tag: 'RUN INTERRUPTED', speed: 0.55, rate: 2.4, reason: 'The agent session stopped. Review its last completed call.' },
};

const dialog = document.querySelector<HTMLDialogElement>('#alarm')!;
const canvas = document.querySelector<HTMLDivElement>('#alert-canvas')!;
const root = createRoot(canvas);

function Preview({ variant }: { variant: AlertFlashVariant }) {
  const [open, setOpen] = useState(true);
  const finish = () => setOpen(false);

  useEffect(() => {
    const close = () => root.render(null);
    dialog.addEventListener('close', close, { once: true });
    return () => dialog.removeEventListener('close', close);
  }, []);

  return open
    ? <EvaAlertFlash variant={variant} {...scenarios[variant]} open contained duration={2400} onDone={finish} />
    : <button type="button" className="replay" onClick={() => setOpen(true)}>Replay {variant}</button>;
}

for (const button of document.querySelectorAll<HTMLButtonElement>('button[data-severity]')) {
  button.addEventListener('click', () => {
    const variant = button.dataset.severity as AlertFlashVariant;
    dialog.dataset.severity = variant;
    document.querySelector('#alarm-title')!.textContent = variant.toUpperCase();
    document.querySelector('#alarm-detail')!.textContent = scenarios[variant].reason;
    dialog.showModal();
    root.render(<Preview variant={variant} />);
  });
}
