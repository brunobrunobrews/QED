import type { ComponentProps } from 'react';
import { ModelWheel as SharedWheel } from '../../../../../web/src/lib/components/ModelWheel';
import { magiDisplayText, magiRoleLabel } from '../magi';

export type { RoleEntry } from '../../../../../web/src/lib/components/ModelWheel';

export function ModelWheel({roles = [], ...props}: ComponentProps<typeof SharedWheel>) {
  const count = roles.filter(r => r.id.startsWith('strategist_')).length || 1;
  return <SharedWheel {...props} roles={roles.map(r => ({
    ...r, label: magiRoleLabel(r.id, r.label, count), help: magiDisplayText(r.help ?? ''),
  }))} />;
}
