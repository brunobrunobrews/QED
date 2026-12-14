import type { ComponentProps } from 'react';
import { MathText as SharedMathText } from '../../../../../web/src/lib/components/MathText';

// EVA typesetting for math blocks rendered by the EVA-only views.
export function MathText(props: ComponentProps<typeof SharedMathText>) {
  return <SharedMathText className="typeset-eva" {...props} />;
}
