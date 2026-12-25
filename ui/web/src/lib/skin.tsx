// Skin adapter for the shared views (ComposerDock, Settings, Routes, Activity, Proof).
// Views hold all behaviour; a skin only supplies visible wording, layout constants and
// optional decoration slots. The default skin reproduces the classic harness. A themed
// tree (ui/eva) provides its own skin through <SkinContext.Provider>.
import { createContext, useContext, type ComponentType, type ReactNode } from 'react';
import type { HTMLMotionProps } from 'motion/react';
import type { RoleEntry } from './components/ModelWheel';

type Motion = 'on' | 'off';

export interface SkinCopy {
  /** Composer placeholder when a strategy map exists. */
  composerHint: string;
  /** Composer placeholder before the strategy map exists. */
  composerBriefHint: string;
  /** Placeholder of the optional brief for a new project. */
  newBriefHint: string;
  /** Settings label of the project brief. */
  briefLabel: string;
  brainstormTitle: string;
  brainstormHelp: string;
  /** Label of the strategist panel size field. */
  panelSize: string;
  /** Routes view text before the first strategy map. */
  mapEmpty: string;
  themeDark: string;
  themeLight: string;
  motionLabel: string;
  motionHelp: string;
  /** Number of workspace views reachable from the number keys. */
  viewKeys: number;
  /** Feedback shown by the views' copy pills. */
  copied: string;
  /** Caption of the communication graph in Activity. */
  commCaption: string;
}

export interface DagNodeProps {
  node: any;
  picked: boolean;
}

export interface Skin {
  copy: SkinCopy;
  /** Rename internal role names in visible text (e.g. strategist → MAGI). */
  text: (s: string) => string;
  /** Extra label after an @mention name in the composer. */
  mentionSuffix: (name: string) => string;
  /** Display mapping of model-wheel role entries. */
  roles: (roles: RoleEntry[]) => RoleEntry[];
  /** Short role label for swimlane bars; undefined falls back to the built-in table. */
  shortRole: (name: string) => string | undefined;
  /** One strategist panelist in the Routes "under the hood" list. */
  panelist: (p: { index: number; lens: string }) => string;
  panelCaption: (count: number) => string;
  /** Typesetting class the views put on their block-level math. */
  mathClass: string;
  /** Motion of the composer pop-over cards. */
  popMotion: Pick<HTMLMotionProps<'div'>, 'initial' | 'animate' | 'exit' | 'transition'>;

  settings: {
    /** Control for the motion preference; undefined renders a Reduce-motion switch. */
    MotionControl?: ComponentType<{ motion: Motion; change: (motion: Motion) => void }>;
    /** Decoration shown while a destructive checkpoint restore awaits confirmation. */
    destructiveAlert?: ReactNode;
  };

  routes: {
    /** Banner above the routes top strip. */
    Header?: ComponentType<{ cards: any[] }>;
    /** Overview of the filtered routes, between the filter strip and the card grid. */
    Map?: ComponentType<{ routes: any[]; selected: any; pick: (id: string) => void }>;
    /** Show the routes as a honeycomb of hexagons instead of a card grid. */
    hive?: boolean;
    dag: {
      colW: number;
      rowH: number;
      /** Half of the node width; edges attach at ±nodeHalfW. */
      nodeHalfW: number;
      edgePath: (x1: number, y1: number, x2: number, y2: number) => string;
      /** Draw a travelling signal on edges leaving verified steps. */
      signal: boolean;
      Node: ComponentType<DagNodeProps>;
    };
  };

  activity: {
    /** Frame around the swimlane timeline. */
    SwimFrame: ComponentType<{ calls: number; span: string; children: ReactNode }>;
    /** Replaces the role card grid. */
    Agents?: ComponentType<{ agents: any[]; calls: any[]; onConnect: (role: string) => void }>;
    MessagesHeader?: ComponentType<{ count: number; escalations: number }>;
    TraceHeader?: ComponentType<{ calls: any[] }>;
    /** Use the full-width Flow + collapsible tabbed bottom telemetry deck layout. */
    pulseDeck?: boolean;
  };
}

function stepFill(st: string) {
  if (st === 'verified') return 'var(--ok-bg)';
  if (st === 'failing') return 'var(--bad-bg)';
  if (st === 'blocked') return 'var(--warn-bg)';
  if (st === 'proved') return 'var(--accent-bg)';
  return 'var(--surface-2)';
}

function stepStroke(st: string, isKey: boolean) {
  if (st === 'verified') return 'var(--ok)';
  if (st === 'failing') return 'var(--bad)';
  if (st === 'blocked') return 'var(--warn)';
  if (isKey) return 'var(--accent-text)';
  return 'var(--border)';
}

function DagNode({ node, picked }: DagNodeProps) {
  return (
    <>
      <rect
        x="-52"
        y="-20"
        width="104"
        height="40"
        rx="10"
        fill={stepFill(node.status)}
        stroke={stepStroke(node.status, node.is_key)}
        strokeWidth={picked ? 2.4 : node.is_key ? 2 : 1.3}
      />
      <text y="-2" textAnchor="middle" fill="var(--text)" fontSize="11.5" fontWeight="600">
        {node.id}
      </text>
      <text y="12" textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
        {node.is_key ? 'key · ' : ''}
        {node.status}
      </text>
    </>
  );
}

function SwimFrame({ calls, span, children }: { calls: number; span: string; children: ReactNode }) {
  return (
    <div className="swim card">
      <div className="swim-head">
        <span className="sub-cap" style={{ margin: 0 }}>
          Branch Swimlane Timeline (click any bar to inspect)
        </span>
        <span className="mono muted">
          {calls} calls · {span}
        </span>
      </div>
      {children}
    </div>
  );
}

export const defaultSkin: Skin = {
  copy: {
    composerHint: 'Type @ to message an agent, or write guidance for all provers… (Ctrl+Enter)',
    composerBriefHint: 'Brief for the research lead (routes to try or avoid, or rules for verifiers)… (Ctrl+Enter)',
    newBriefHint: 'Optional brief: approaches to try or avoid, verifier rules…',
    briefLabel: 'Brief for the research lead',
    brainstormTitle: 'Optional strategist brainstorm',
    brainstormHelp: 'Run the strategist panel once for read-only IDEAS.md inspiration.',
    panelSize: 'Strategists (panel)',
    mapEmpty: 'Start the run to let the strategist survey literature and map candidate proof routes.',
    themeDark: 'Warm Dark',
    themeLight: 'Warm Light',
    motionLabel: 'Reduce motion',
    motionHelp: 'Disable transitions and spring animations across the harness.',
    viewKeys: 4,
    copied: 'Copied',
    commCaption: 'Communication Graph',
  },
  text: (s) => s,
  mentionSuffix: () => '',
  roles: (roles) => roles,
  shortRole: () => undefined,
  panelist: (p) => `#${p.index} ${p.lens}`,
  panelCaption: (count) => `Brainstorming Panel (${count} Strategists)`,
  mathClass: '',
  popMotion: {
    initial: { opacity: 0, y: 6, scale: 0.97 },
    animate: { opacity: 1, y: 0, scale: 1 },
    exit: { opacity: 0, y: 4, scale: 0.97 },
    transition: { duration: 0.16, ease: [0.22, 1, 0.36, 1] as const },
  },
  settings: {},
  routes: {
    dag: {
      colW: 152,
      rowH: 62,
      nodeHalfW: 52,
      edgePath: (x1, y1, x2, y2) => {
        const mx = (x1 + x2) / 2;
        return `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
      },
      signal: false,
      Node: DagNode,
    },
  },
  activity: { SwimFrame, pulseDeck: true },
};

export const SkinContext = createContext<Skin>(defaultSkin);

export function useSkin(): Skin {
  return useContext(SkinContext);
}
