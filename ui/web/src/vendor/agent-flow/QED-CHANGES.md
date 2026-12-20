# Agent Flow in QED

This folder is a copy of the web visualizer from [Agent Flow](https://github.com/patoles/agent-flow)
by Simon Patole (`web/components/agent-visualizer`, `web/hooks`, `web/lib`), licensed under the
Apache License 2.0 (see `LICENSE`). "Agent Flow" is a trademark of its author (see `TRADEMARK.md`);
QED shows this view as **Flow** and credits it as "based on Agent Flow".

## QED changes

- `@/` imports rewritten as relative paths; upstream tests and `hooks/use-vscode-bridge.ts` left out.
- `qed-bridge.ts` (new) replaces the VS Code / relay bridge: it turns QED's Activity snapshot
  into the visualizer's events (agents, calls, artifacts, Board messages, quota waits).
- `components/agent-visualizer/index.tsx`: takes the bridge as a prop, fills its container instead of
  the window, restores a run's history without animating it, QED empty-state text.
- `hooks/simulation/handle-agent-events.ts`: `agent_idle` with `state: 'idle' | 'paused'` rests an agent
  (the Orchestrator between calls) or shows a stopped run; the bridge sends it from QED's heartbeat.
- Runtimes: `lib/agent-types.ts` adds `agy` (Gemini through Agy) to `claude` and `codex`, with
  `RUNTIME_NAME` and `runtimeLabel`; the transcript, feed and bubble labels and the brand mark
  (`draw-agents.ts`, which writes AGY for lack of a mark) use them. The bridge names the provider on
  each call card and puts the call's mode (Tight, Hybrid, Interview…) at the start of its text.
- `hooks/use-agent-simulation.ts`: after a history restore, `arrangeRadially` spreads each
  parent's children evenly around it (replay leaves them in gaps left by agents now gone).
- `hooks/use-keyboard-shortcuts.ts`: shortcuts only while the pointer or focus is on the visualizer.
- `hooks/use-canvas-interaction.ts`: the wheel zooms around the pointer, in proportion to the wheel distance,
  once the flow is clicked (until the pointer leaves), in full screen, or with Ctrl/Cmd; otherwise it scrolls
  the page and a hint says how to zoom. Shift + wheel pans.
- `hooks/use-canvas-camera.ts`: zooming or panning cancels the pending auto-fit, which kept pulling the view back.
- `components/agent-visualizer/agent-detail-card.tsx`: fixed offset inside the card.
- `qed-theme.ts` (new) fills `lib/colors.ts` (palette, plus a new `FONT`) from QED's CSS tokens, so
  the canvas and panels follow QED's light, dark and EVA themes; canvas text uses QED's fonts.
- QED's flat look: no bloom pass (`canvas.tsx`), no star field (`background-layer.ts`), hex grid off by
  default, no glow on the live dot (`control-bar.tsx`).
- `agent-flow.css` (new): Tailwind utilities generated from this folder only, without preflight;
  the glass-card rules from upstream `web/app/globals.css`, restyled as QED cards and scoped to `.qed-agent-flow`.
- Family Flow uses scoped agent identities and double hexagons for linked projects, including
  parked children. Dispatch, return and knowledge transfers travel along project links.
  Project selection and zoom share visibility rules with canvas hit testing.

## Harness integration and local logs

- The project selector in RunFlow isolates a family, its root, a linked project or an imported
  session. JSONL uses Agent Flow visualization events with time, type, payload and optional
  sessionId. The optional QED usage event carries a provider receipt, separately from context_update.
  Watch reads only a user-selected local file. It expects append-only newline-delimited events.
  QED does not install editor hooks, scan CLI histories or start the upstream relay.
- QED reconciles active heartbeat calls with completed ledger entries. Distinct attempts keep
  separate tool IDs, including simultaneous retries. Quota waits and resumed work appear on
  the timeline. Board history and receipt totals include linked work in family scope.
- Files resolves scoped QED addresses through ledger lookup. Imported recordings have no
  project access. The native usage overlay shows reported tokens and amounts. Generic logs
  without QED receipts retain the upstream estimate.
- Review retains prior messages, queues live arrivals, and keeps the event log on rewind.
  Popup placement and camera fitting use the embedded canvas bounds. The scrubber supports
  pointer and keyboard input. The palette resolves translucent EVA theme tokens on the canvas.

Scheduled Watcher turns reuse a single project address. Late tool receipts retire their transient nodes. The usage panel separates cache reads and groups received token deltas by agent or activity at the replay cursor.

QED includes public command and tool events in the bridge and recording timeline. The Actions inspector is scoped to the selected family or project. Observed file timestamps carry no inferred authorship.
