import {
  Agent,
  ToolCallNode,
  Edge,
  SimulationEvent,
  type TimelineEntry,
  type TimelineBlock,
} from '../../lib/agent-types'
import type { SimulationState, ConversationMessage } from './types'
import { handleAgentSpawn, handleAgentComplete, handleAgentIdle, handlePermissionRequested, handleModelDetected } from './handle-agent-events'
import { handleToolCallStart, handleToolCallEnd } from './handle-tool-events'
import { handleMessage, handleContextUpdate } from './handle-message-events'
import { handleSubagentDispatch, handleSubagentReturn } from './handle-subagent-events'

export interface ProcessEventContext {
  syncForceSimulation: (agents: Map<string, Agent>, edges: Edge[]) => void
  findToolSlot: (agent: Agent, agents: Map<string, Agent>, toolCalls: Map<string, ToolCallNode>, currentTime: number) => { x: number; y: number }
  getContextWindowSize: (modelId?: string) => number
  blockIdCounter: { current: number }
  skipForceSync: boolean
  /** True during history restore / seek: mutates one working state in place and skips transient particles & slot placement (snapVisualState + arrangeRadially finalize them). */
  bulkReplay?: boolean
  /** O(1) index of running toolCall IDs per agent during bulkReplay. */
  runningToolsByAgent?: Map<string, Set<string>>
}

/** Mutable collections that handlers mutate in place during a single processEvent call. */
export interface MutableEventState {
  agents: Map<string, Agent>
  toolCalls: Map<string, ToolCallNode>
  particles: SimulationState['particles']
  edges: Edge[]
  discoveries: SimulationState['discoveries']
  fileAttention: SimulationState['fileAttention']
  timelineEntries: SimulationState['timelineEntries']
  conversations: Map<string, ConversationMessage[]>
}

/** Close the last open block on a timeline entry and push a new one. */
export function pushTimelineBlock(
  entry: TimelineEntry,
  currentTime: number,
  block: Pick<TimelineBlock, 'type' | 'label' | 'color'> & { endTime?: number },
  ctx: ProcessEventContext,
): void {
  const lastBlock = entry.blocks[entry.blocks.length - 1]
  if (lastBlock && !lastBlock.endTime) lastBlock.endTime = currentTime
  entry.blocks.push({
    id: `block-${ctx.blockIdCounter.current++}`,
    type: block.type,
    startTime: currentTime,
    endTime: block.endTime,
    label: block.label,
    color: block.color,
  })
}

/** Shallow-compare two Maps by reference equality of values */
function mapsEqual<K, V>(a: Map<K, V>, b: Map<K, V>): boolean {
  if (a.size !== b.size) return false
  for (const [k, v] of a) if (b.get(k) !== v) return false
  return true
}

export function processEvent(event: SimulationEvent, prev: SimulationState, ctx: ProcessEventContext): SimulationState {
      if (event.type === 'usage') return prev

      const state: MutableEventState = {
        agents: new Map(prev.agents),
        toolCalls: new Map(prev.toolCalls),
        particles: [...prev.particles],
        edges: [...prev.edges],
        discoveries: [...prev.discoveries],
        fileAttention: new Map(prev.fileAttention),
        timelineEntries: new Map(prev.timelineEntries),
        conversations: new Map(prev.conversations),
      }

      switch (event.type) {
        case 'agent_spawn':       handleAgentSpawn(event.payload, prev.currentTime, state, ctx); break
        case 'agent_complete':    handleAgentComplete(event.payload, prev.currentTime, state, ctx); break
        case 'agent_idle':        handleAgentIdle(event.payload, state, prev.currentTime, ctx); break
        case 'model_detected':    handleModelDetected(event.payload, state, ctx); break
        case 'tool_call_start':   handleToolCallStart(event.payload, prev.currentTime, state, ctx); break
        case 'tool_call_end':     handleToolCallEnd(event.payload, prev.currentTime, state, ctx); break
        case 'message':           handleMessage(event.payload, prev.currentTime, state, ctx); break
        case 'context_update':    handleContextUpdate(event.payload, state); break
        case 'subagent_dispatch': handleSubagentDispatch(event.payload, prev.currentTime, state); break
        case 'subagent_return':   handleSubagentReturn(event.payload, prev.currentTime, state); break
        case 'permission_requested': handlePermissionRequested(event.payload, prev.currentTime, state, ctx); break
      }

      // Stabilize references for unchanged collections to prevent
      // downstream React useMemo/re-render cascades (O(n log n) sorts etc.)
      return {
        ...prev,
        agents: state.agents, toolCalls: state.toolCalls,
        particles: state.particles, edges: state.edges,
        discoveries: state.discoveries,
        fileAttention: mapsEqual(prev.fileAttention, state.fileAttention) ? prev.fileAttention : state.fileAttention,
        timelineEntries: mapsEqual(prev.timelineEntries, state.timelineEntries) ? prev.timelineEntries : state.timelineEntries,
        conversations: mapsEqual(prev.conversations, state.conversations) ? prev.conversations : state.conversations,
      }
}

/**
 * Fast O(N) batch replay for history restore and timeline seek.
 * Clones collections once, maintains an O(1) running-tool index, and skips
 * transient particle/slot work that snapVisualState + arrangeRadially finalize.
 */
export function processEventsBatch(
  prev: SimulationState,
  events: readonly SimulationEvent[],
  ctx: ProcessEventContext,
  startIndex = 0,
  untilTime?: number,
): { state: SimulationState; processed: number } {
  const conversations = new Map<string, ConversationMessage[]>()
  for (const [k, v] of prev.conversations) conversations.set(k, v.slice())
  const fileAttention = new Map(prev.fileAttention)
  for (const [k, v] of fileAttention) fileAttention.set(k, { ...v, agents: [...v.agents] })
  const timelineEntries = new Map(prev.timelineEntries)
  for (const [k, v] of timelineEntries) timelineEntries.set(k, { ...v, blocks: v.blocks.slice() })

  const state: MutableEventState = {
    agents: new Map(prev.agents),
    toolCalls: new Map(prev.toolCalls),
    particles: [],
    edges: [...prev.edges],
    discoveries: [...prev.discoveries],
    fileAttention,
    timelineEntries,
    conversations,
  }

  const runningToolsByAgent = new Map<string, Set<string>>()
  for (const [id, tc] of state.toolCalls) {
    if (tc.state === 'running') {
      let set = runningToolsByAgent.get(tc.agentId)
      if (!set) {
        set = new Set()
        runningToolsByAgent.set(tc.agentId, set)
      }
      set.add(id)
    }
  }

  const batchCtx: ProcessEventContext = {
    ...ctx,
    skipForceSync: true,
    bulkReplay: true,
    runningToolsByAgent,
  }

  let currentTime = prev.currentTime
  let i = startIndex
  for (; i < events.length; i++) {
    const event = events[i]
    if (untilTime !== undefined && event.time > untilTime) break
    currentTime = event.time
    switch (event.type) {
      case 'agent_spawn':          handleAgentSpawn(event.payload, currentTime, state, batchCtx); break
      case 'agent_complete':       handleAgentComplete(event.payload, currentTime, state, batchCtx); break
      case 'agent_idle':           handleAgentIdle(event.payload, state, currentTime, batchCtx); break
      case 'model_detected':       handleModelDetected(event.payload, state, batchCtx); break
      case 'tool_call_start':      handleToolCallStart(event.payload, currentTime, state, batchCtx); break
      case 'tool_call_end':        handleToolCallEnd(event.payload, currentTime, state, batchCtx); break
      case 'message':              handleMessage(event.payload, currentTime, state, batchCtx); break
      case 'context_update':       handleContextUpdate(event.payload, state); break
      case 'permission_requested': handlePermissionRequested(event.payload, currentTime, state, batchCtx); break
      // usage, subagent_dispatch, subagent_return have no persistent state after snapVisualState
    }
  }

  return {
    state: {
      ...prev,
      ...state,
      currentTime,
    },
    processed: i - startIndex,
  }
}
