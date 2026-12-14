import type { ComponentProps } from 'react';
import { CopyPill as SharedCopyPill } from '../../../../../web/src/lib/components/CopyPill';

export function CopyPill(props: ComponentProps<typeof SharedCopyPill>) {
  return <SharedCopyPill doneLabel="ACQUIRED" {...props} />;
}
