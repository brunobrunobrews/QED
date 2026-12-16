import { useLayoutEffect, useReducer, useRef, useState } from 'react';
import { AgentVisualizer } from '../../vendor/agent-flow/components/agent-visualizer';
import { useQedBridge } from '../../vendor/agent-flow/qed-bridge';
import { applyQedTheme } from '../../vendor/agent-flow/qed-theme';
import '../../vendor/agent-flow/agent-flow.css';

/** The run drawn by the vendored Agent Flow visualizer, fed from the Activity snapshot. */
export default function RunFlow({ projectId, activity }: { projectId: string; activity: any }) {
  const bridge = useQedBridge(projectId, 'This project', activity);
  const [hint] = useState(() => (activity?.swimlane?.events?.length ? '' : 'Agents appear here as soon as the first call starts.'));
  const root = useRef<HTMLDivElement>(null);
  const [, repaint] = useReducer((n: number) => n + 1, 0);
  // QED's palette and fonts, read from its CSS tokens; read again when the theme switches.
  useState(() => applyQedTheme());
  useLayoutEffect(() => {
    const apply = () => {
      applyQedTheme(root.current ?? undefined);
      repaint();
    };
    apply();
    const watch = new MutationObserver(apply);
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-harness', 'class'] });
    return () => watch.disconnect();
  }, []);
  return (
    <div ref={root} className="qed-agent-flow act-flow-stage">
      <AgentVisualizer bridge={bridge} emptyTitle="No calls yet" emptyHint={hint} />
    </div>
  );
}
