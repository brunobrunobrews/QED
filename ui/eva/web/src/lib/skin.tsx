// EVA skin for the shared views in ui/web/src. Behaviour lives in the shared views;
// this file only supplies MAGI wording, NERV decorations and circuit geometry.
import type { ReactNode } from 'react';
import { defaultSkin, type DagNodeProps, type Skin } from '../../../../web/src/lib/skin';
import { magiDisplayText, magiRoleLabel, magiUnitByIndex } from './magi';
import { MotionPicker } from './eva/Atmosphere';
import { EvaAlertFlash } from './eva/AlertFlash';
import { DefenseMap } from './eva/DefenseMap';
import { Package, tracePath } from './eva/CircuitGeometry';
import { AgentChannels, AgentTree } from './eva/AgentCouncil';
import { CallScope } from './eva/ProofInstruments';

function StepPackage({ node }: DagNodeProps) {
  return (
    <>
      <title>
        {node.id} / {node.status}
        {node.is_key ? ' / key step' : ''}
      </title>
      <Package open={node.status !== 'verified'} />
      <text x="-46" y="4" textLength={Math.min(44, String(node.id).length * 8)} lengthAdjust="spacingAndGlyphs">
        {node.id}
      </text>
      <text x="43" y="4" textLength="45" lengthAdjust="spacingAndGlyphs">
        {node.status}
      </text>
      {node.is_key ? (
        <text y="-22" className="key-flag">
          KEY
        </text>
      ) : null}
    </>
  );
}

function RoutesHeader({ cards }: { cards: any[] }) {
  return (
    <div className="dispatch-head">
      STRATEGY MAP // &#x7D4C;&#x8DEF;
      <strong>
        {cards.filter((c) => c.status === 'succeeded').length} SUCCEEDED / {cards.length} ROUTES
      </strong>
    </div>
  );
}

function SwimFrame({ calls, span, children }: { calls: number; span: string; children: ReactNode }) {
  return (
    <div className="swim card" style={{ padding: 0, overflow: 'hidden' }}>
      <div className="eva-tab-bar">
        <span className="eva-tab-head">
          BRANCH SWIMLANE <span className="jp">並列稼働履歴</span>
        </span>
        <span className="eva-tab-meta">
          {calls} CALLS · {span}
        </span>
      </div>
      <div style={{ padding: '0.75rem 0.9rem' }}>{children}</div>
    </div>
  );
}

function Agents({ agents, calls, onConnect }: { agents: any[]; calls: any[]; onConnect: (role: string) => void }) {
  return (
    <div className="channels-spine-grid">
      <AgentChannels agents={agents} calls={calls} onConnect={onConnect} />
      <AgentTree agents={agents} calls={calls} onConnect={onConnect} />
    </div>
  );
}

function MessagesHeader({ count, escalations }: { count: number; escalations: number }) {
  return (
    <div className="dispatch-head">
      MESSAGE RELAY // {count} RECORDS
      <strong>
        {escalations} {escalations === 1 ? 'ESCALATION' : 'ESCALATIONS'}
      </strong>
    </div>
  );
}

export const evaSkin: Skin = {
  copy: {
    composerHint: 'Type @ to message an agent or MAGI unit, or write guidance for all provers… (Ctrl+Enter)',
    composerBriefHint: 'Brief for MAGI-01 (routes to try or avoid, or rules for verifiers)… (Ctrl+Enter)',
    newBriefHint: 'Optional MAGI-01 brief: approaches to try or avoid, verifier rules…',
    briefLabel: 'Brief for MAGI-01',
    brainstormTitle: 'Optional MAGI-01 brainstorm',
    brainstormHelp: 'Run the MAGI panel once for read-only IDEAS.md inspiration.',
    panelSize: 'MAGI Units (panel)',
    mapEmpty: 'Start the run to let MAGI-01 survey literature and map candidate proof routes.',
    themeDark: 'NERV Amber',
    themeLight: 'NERV Daylight',
    motionLabel: 'Motion preset',
    motionHelp:
      'Minimal reduces movement. Operational follows live events. Cinematic adds startup and milestone sequences on this device.',
    viewKeys: 5,
    copied: 'ACQUIRED',
    commCaption: 'SIGNAL ROUTING // 通信',
  },
  text: magiDisplayText,
  mentionSuffix: (name) => (name.startsWith('strategist') ? ` · ${magiRoleLabel(name, name)}` : ''),
  roles: (roles) => {
    const count = roles.filter((r) => r.id.startsWith('strategist_')).length || 1;
    return roles.map((r) => ({ ...r, label: magiRoleLabel(r.id, r.label, count), help: magiDisplayText(r.help ?? '') }));
  },
  shortRole: (name) => {
    const n = (name || '').toLowerCase();
    if (n.includes('strategy judge')) return 'Arb';
    if (n.includes('strategist') || n.includes('magi')) return 'MAGI';
    return undefined;
  },
  panelist: (p) => `${magiUnitByIndex(Number(p.index)).code} (${p.lens})`,
  panelCaption: (count) => `MAGI-01 Consensus Panel (${count} Units)`,
  mathClass: 'typeset-eva',
  // EVA pop-overs slide in at full opacity.
  popMotion: {
    initial: { y: 6, scale: 0.97 },
    animate: { y: 0, scale: 1 },
    exit: { y: 4, scale: 0.97 },
    transition: defaultSkin.popMotion.transition,
  },
  settings: {
    MotionControl: MotionPicker,
    destructiveAlert: <EvaAlertFlash variant="danger" word="DANGER" jp="危険" tag="ALERT" contained />,
  },
  routes: {
    Header: RoutesHeader,
    Map: DefenseMap,
    dag: {
      colW: 224,
      rowH: 76,
      nodeHalfW: 71,
      edgePath: tracePath,
      signal: true,
      Node: StepPackage,
    },
  },
  activity: {
    SwimFrame,
    Agents,
    MessagesHeader,
    TraceHeader: CallScope,
  },
};
