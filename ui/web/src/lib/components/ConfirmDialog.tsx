import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';

export interface ConfirmOptions {
  title: string;
  body?: ReactNode;
  confirm: string;
  cancel?: string;
  /** For changes that discard work: the confirm button reads as a warning. */
  danger?: boolean;
}

/** The app's own confirmation, styled like the other Harness dialogs, in both themes.
 *  `const [ask, dialog] = useConfirm()`; render `dialog`; `if (!(await ask({...}))) return;` */
export function useConfirm() {
  const [request, setRequest] = useState<{ options: ConfirmOptions; resolve: (ok: boolean) => void } | null>(null);
  const ask = useCallback((options: ConfirmOptions) =>
    new Promise<boolean>(resolve => setRequest({ options, resolve })), []);
  const dialog = request && <ConfirmDialog {...request.options}
    done={ok => { request.resolve(ok); setRequest(null); }} />;
  return [ask, dialog] as const;
}

function ConfirmDialog({ title, body, confirm, cancel = 'Cancel', danger, done }: ConfirmOptions & {
  done: (ok: boolean) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
    cancelButton.current?.focus();
    return () => dialog.current?.close();
  }, []);
  return (
    <dialog ref={dialog} className="model-confirm confirm-dialog" aria-labelledby="confirm-title"
      onCancel={event => { event.preventDefault(); done(false); }}>
      <h2 id="confirm-title">{title}</h2>
      {body && <p>{body}</p>}
      <div>
        <button ref={cancelButton} type="button" onClick={() => done(false)}>{cancel}</button>
        <button type="button" className={danger ? 'danger' : undefined} onClick={() => done(true)}>{confirm}</button>
      </div>
    </dialog>
  );
}
