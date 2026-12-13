import { useMemo, useState } from 'react';
import {
  EvaFlow,
  EVA_FLOW_SAMPLE,
  EVA_FLOW_SAMPLE_FIT,
  useEvaFlowIntrusion,
  type EvaFlowCell,
  type EvaFlowGraph,
  type EvaFlowLink,
  type EvaFlowNodeSpec,
  type EvaFlowTag,
} from '../evangelion/flow';

interface ProofFlowBoardProps {
  project: any;
  graph: {
    nodes?: any[];
    links?: [string, string][];
    clusters?: any[];
  };
  search: string;
  onSearchChange: (v: string) => void;
  onPick: (nodeId: string) => void;
  previewSample?: boolean;
  onExitPreview?: () => void;
}

const BAD_STATUSES = new Set(['failing', 'refuted', 'failed', 'blocked']);

function shortLabel(s: string, max = 14): string {
  const clean = (s || '').replace(/\s+/g, ' ').trim();
  if (!clean) return '';
  return clean.length <= max ? clean : clean.slice(0, max - 1) + '…';
}

function buildEvaFlowFromProofGraph(
  project: any,
  graph: ProofFlowBoardProps['graph'],
  search: string,
): {
  flow: EvaFlowGraph;
  nodeToOrigId: Record<string, string>;
  breachedBase: Set<string>;
  originNodeId: string;
} {
  const rawNodes = graph.nodes ?? [];
  const clusters = graph.clusters ?? [];
  const lemmas: any[] = project?.routes?.lemmas ?? [];
  const q = search.trim().toLowerCase();

  const nodeToOrigId: Record<string, string> = {};
  const breachedBase = new Set<string>();
  const flowNodes: EvaFlowNodeSpec[] = [];
  const flowLinks: EvaFlowLink[] = [];

  const theoremNode = rawNodes.find((n) => n.kind === 'theorem');
  const theoremId = theoremNode?.id || 'T';
  nodeToOrigId['main'] = theoremId;

  // Build MAIN theorem register stack
  const mainCells: EvaFlowCell[] = [];
  const mainTags: EvaFlowTag[] = [{ at: 0, label: 'T-0' }];

  const stratNodes = rawNodes.filter((n) => n.kind === 'strategy');
  const stepNodes = rawNodes.filter((n) => n.kind === 'step');

  if (clusters.length) {
    clusters.forEach((c: any, idx: number) => {
      const cid = `m_${idx}`;
      const isBad = BAD_STATUSES.has(String(c.status || '').toLowerCase());
      mainCells.push({
        id: cid,
        label: shortLabel(`${c.id} ${c.status || ''}`, 14),
        state: isBad ? 'breach' : 'ok',
      });
      if (isBad) breachedBase.add(cid);
      if (idx > 0 && idx % 3 === 0) {
        mainTags.push({ at: idx, label: `${String.fromCharCode(65 + Math.min(25, idx))}-4` });
      }
    });
  } else {
    mainCells.push({ id: 'm_0', label: 'theorem', state: 'ok' });
  }
  while (mainCells.length < 8) {
    mainCells.push({ id: `m_pad_${mainCells.length}`, label: '' });
  }

  const syncPct = project?.stage_flow?.percent ?? 0;
  const modeLbl = (project?.meta?.harness_mode || 'tight').toUpperCase();
  flowNodes.push({
    id: 'main',
    type: 'stack',
    size: 'lg',
    position: { x: -40, y: -20 },
    tags: mainTags,
    cells: mainCells,
    banner: {
      text: 'MAIN',
      sub: [
        modeLbl,
        `${clusters.length} routes`,
        `${stepNodes.length} steps`,
        `${syncPct}% sync`,
      ],
    },
  });

  // Build one stack per strategy cluster (with its proof steps as cells)
  const clusterIds: string[] = [];
  let firstBadStack = '';

  clusters.forEach((c: any, ci: number) => {
    const stackId = `st_${ci}`;
    clusterIds.push(stackId);
    const stratNode = stratNodes.find((n) => n.cluster === c.id || n.id === `S:${c.id}`);
    nodeToOrigId[stackId] = stratNode?.id || `S:${c.id}`;

    const cSteps = stepNodes.filter((n) => n.cluster === c.id);
    const isRouteBad = BAD_STATUSES.has(String(c.status || '').toLowerCase());
    if (isRouteBad && !firstBadStack) firstBadStack = stackId;

    const cells: EvaFlowCell[] = [];
    const tags: EvaFlowTag[] = [{ at: 0, label: `A-${ci + 1}` }];

    if (cSteps.length) {
      cSteps.slice(0, 18).forEach((stp: any, si: number) => {
        const cellId = `${stackId}_s${si}`;
        const bad = BAD_STATUSES.has(String(stp.status || '').toLowerCase());
        const lbl = shortLabel(stp.label || stp.id, 13);
        const matchDim = q && !`${c.id} ${c.label} ${stp.id} ${stp.label} ${stp.status}`.toLowerCase().includes(q);
        cells.push({
          id: cellId,
          label: matchDim ? `· ${lbl}` : lbl,
          state: bad ? 'breach' : 'ok',
        });
        if (bad) breachedBase.add(cellId);
        if (si > 0 && si % 4 === 0) {
          tags.push({ at: si, label: `${String.fromCharCode(65 + Math.min(25, Math.floor(si / 4)))}-${ci + 1}` });
        }
      });
    } else {
      const cellId = `${stackId}_route`;
      cells.push({
        id: cellId,
        label: shortLabel(c.status || 'mapped', 13),
        state: isRouteBad ? 'breach' : 'ok',
      });
      if (isRouteBad) breachedBase.add(cellId);
      for (let k = 1; k < 6; k++) {
        cells.push({ id: `${stackId}_p${k}`, label: k === 2 ? shortLabel(c.label, 12) : '' });
      }
    }

    const col = ci % 2;
    const row = Math.floor(ci / 2);
    flowNodes.push({
      id: stackId,
      type: 'stack',
      position: { x: 250 + col * 245, y: -10 + row * 285 },
      name: shortLabel(`${c.id} ${c.label}`, 16),
      namePosition: row === 0 ? 'top' : 'bottom',
      tags,
      cells,
    });

    // Wire MAIN -> Strategy stack
    const mainCellId = mainCells[ci]?.id || 'm_0';
    const targetCellId = cells[0]?.id;
    if (targetCellId) {
      flowLinks.push({
        id: `link-main-${stackId}`,
        from: `main.${mainCellId}`,
        to: `${stackId}.${targetCellId}`,
        verifiedCount: cSteps.filter((s:any)=>s.status === "verified").length + Number(c.status === "succeeded"),
        double: c.status === 'succeeded' || c.status === 'active',
        weight: c.status === 'succeeded' ? 3 : isRouteBad ? 2 : 1,
      });
    }
  });

  // Add Lemma Bank / Q-PROG listing box on the right
  const maxColX = clusters.length > 1 ? 745 : 510;
  const sections = lemmas.length
    ? [
        {
          at: 0,
          label: 'bank_lemmas',
          rows: lemmas.slice(0, 10).map((l: any) => shortLabel(`${l.id} ${l.status}`, 13)),
        },
        ...(lemmas.length > 10
          ? [
              {
                at: 14,
                label: 'aux_claims',
                rows: lemmas.slice(10, 18).map((l: any) => shortLabel(`${l.id} ${l.kind}`, 13)),
              },
            ]
          : []),
      ]
    : [
        {
          at: 0,
          label: 'qed_kernel',
          rows: [
            `mode: ${modeLbl.toLowerCase()}`,
            `routes: ${clusters.length}`,
            `steps: ${stepNodes.length}`,
            `sync: ${syncPct}%`,
          ],
        },
      ];

  const qPorts = clusterIds.slice(0, 4).map((sid, idx) => ({
    id: `qp_${idx}`,
    at: 6 + idx * 10,
    sid,
  }));

  flowNodes.push({
    id: 'qprog',
    type: 'listing',
    position: { x: maxColX, y: 20 },
    title: lemmas.length ? `BANK (${lemmas.length})` : 'Q-PROG',
    lines: 56,
    seed: 23 + clusters.length,
    width: 215,
    sideWidth: 115,
    sections,
    ports: qPorts.map(({ id, at }) => ({ id, at })),
    state: project?.meta?.status === 'Failed' ? 'breach' : 'ok',
  });
  if (lemmas[0]?.id) {
    nodeToOrigId['qprog'] = `L:${lemmas[0].id}`;
  } else {
    nodeToOrigId['qprog'] = theoremId;
  }

  // Link strategy stacks -> Q-PROG / Lemma Bank
  qPorts.forEach(({ id, sid }, idx) => {
    const stackNode = flowNodes.find((n) => n.id === sid) as any;
    const srcCell = stackNode?.cells?.[Math.min(2, (stackNode?.cells?.length || 1) - 1)]?.id;
    if (srcCell) {
      flowLinks.push({
        id: `link-${sid}-qprog`,
        from: `${sid}.${srcCell}`,
        to: `qprog.${id}`,
        double: idx === 0,
        weight: idx === 0 ? 2 : 1,
      });
    }
  });

  const originNodeId = firstBadStack || clusterIds[clusterIds.length - 1] || 'main';
  return {
    flow: { nodes: flowNodes, links: flowLinks },
    nodeToOrigId,
    breachedBase,
    originNodeId,
  };
}

export function ProofFlowBoard({
  project,
  graph,
  search,
  onSearchChange,
  onPick,
  previewSample = false,
  onExitPreview,
}: ProofFlowBoardProps) {
  const [seed, setSeed] = useState(4);

  const built = useMemo(() => {
    if (previewSample) {
      return {
        flow: EVA_FLOW_SAMPLE,
        nodeToOrigId: {} as Record<string, string>,
        breachedBase: new Set<string>(),
        originNodeId: 'kr',
      };
    }
    return buildEvaFlowFromProofGraph(project, graph, search);
  }, [previewSample, project, graph, search]);

  const intrusion = useEvaFlowIntrusion(built.flow, {
    origin: built.originNodeId,
    protect: ['main'],
    seed,
  });

  const mergedBreached = useMemo(() => {
    const out = new Set<string>(built.breachedBase);
    for (const id of intrusion.breached) out.add(id);
    return out;
  }, [built.breachedBase, intrusion.breached]);

  return (
    <div className="eva-flow-shell">
      <div className="eva-flow-bar">
        <div className="eva-flow-bar-left">
          {!previewSample ? (
            <input
              className="ov-search-pill"
              style={{ height: '1.8rem', fontSize: '0.76rem', width: '13rem' }}
              value={search}
              onChange={(e) => onSearchChange(e.currentTarget.value)}
              placeholder="Filter stack or step…"
            />
          ) : (
            <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--eu-accent)' }}>
              LOGIC BOARD PREVIEW // EVA_FLOW_SAMPLE
            </span>
          )}
        </div>
        <div className="eva-flow-bar-right">
          <button
            type="button"
            className="eu-btn"
            data-variant="emergency"
            onClick={() => {
              setSeed((s) => s + 1);
              intrusion.start();
            }}
          >
            INTRUDE
          </button>
          <button
            type="button"
            className="eu-btn"
            data-variant="nominal"
            onClick={intrusion.purge}
          >
            PURGE
          </button>
          {previewSample && onExitPreview ? (
            <button type="button" className="eu-btn" onClick={onExitPreview}>
              BACK TO STATUS
            </button>
          ) : null}
        </div>
      </div>
      <div className="eva-flow-canvas">
        <EvaFlow
          graph={built.flow}
          breached={Array.from(mergedBreached)}
          height={540}
          fitViewOptions={previewSample ? EVA_FLOW_SAMPLE_FIT : { padding: 0.14 }}
          onNodeClick={(_ev, node) => {
            const orig = built.nodeToOrigId[node.id];
            if (orig) onPick(orig);
          }}
        />
      </div>
    </div>
  );
}
