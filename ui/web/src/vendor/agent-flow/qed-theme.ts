/**
 * QED: fills Agent Flow's palette (lib/colors.ts) from QED's CSS tokens, so the
 * canvas and its panels follow the active theme (light, dark, EVA) instead of
 * upstream's fixed holographic blue. Every drawing reads COLORS at draw time,
 * so rewriting its values in place restyles the next frame.
 */
import { COLORS, ROLE_COLORS, FONT } from './lib/colors';

type RGB = [number, number, number];

let probe: CanvasRenderingContext2D | null = null;

/** Any CSS colour → its RGB, through the canvas colour parser. */
function rgb(color: string, fallback: string): RGB {
  probe ??= document.createElement('canvas').getContext('2d', {willReadFrequently:true});
  if (!probe) return [128, 128, 128];
  probe.fillStyle = fallback;
  if (color) probe.fillStyle = color;
  // EVA borders and surfaces include alpha. Resolve them over the theme background
  // before using them as opaque fills or appending another alpha on canvas.
  const fill = probe.fillStyle;
  probe.fillStyle = fallback;
  probe.fillRect(0,0,1,1);
  probe.fillStyle = fill;
  probe.fillRect(0,0,1,1);
  const [r,g,b] = probe.getImageData(0,0,1,1).data;
  return [r,g,b];
}

const hex = (c: RGB) => '#' + c.map((n) => Math.round(n).toString(16).padStart(2, '0')).join('');
const a = (c: RGB, alpha: number) => `rgba(${c[0]}, ${c[1]}, ${c[2]}, ${alpha})`;
/** Upstream's partial form: the alpha is appended at draw time. */
const base = (c: RGB) => `rgba(${c[0]}, ${c[1]}, ${c[2]},`;

/** Reads QED's tokens from `el` (or the document) and writes them into the palette. */
export function applyQedTheme(el: Element = document.documentElement) {
  const css = getComputedStyle(el);
  const v = (name: string, fallback: string) => rgb(css.getPropertyValue(name).trim(), fallback);
  const f = (name: string, fallback: string) => css.getPropertyValue(name).trim() || fallback;

  const bg = v('--bg', '#141413');
  const surface = v('--surface', '#1c1c1a');
  const border = v('--border', '#343430');
  const borderSubtle = v('--border-subtle', '#262623');
  const text = v('--text', '#ecebe4');
  const muted = v('--text-muted', '#9a998f');
  const dim = v('--text-dim', '#6f6e68');
  const accent = v('--accent-text', '#9dd3f5');
  const accentBg = v('--accent-bg', '#173a52');
  const ok = v('--ok', '#5fd38d');
  const warn = v('--warn', '#f0b956');
  const bad = v('--bad', '#f2867c');
  const badBg = v('--bad-bg', '#3d1d1b');
  const violet = v('--violet', '#c2a3f5');

  const A = hex(accent), T = hex(text), OK = hex(ok), W = hex(warn), B = hex(bad), V = hex(violet);

  Object.assign(COLORS, {
    void: hex(bg),
    hexGrid: hex(borderSubtle),
    holoBase: A,
    holoBright: T,
    holoHot: T,

    idle: hex(muted),
    thinking: A,
    tool_calling: W,
    complete: OK,
    error: B,
    paused: hex(dim),
    waiting_permission: W,

    dispatch: V,
    return: OK,
    tool: W,
    message: A,

    contextSystem: hex(dim),
    contextUser: A,
    contextToolResults: W,
    contextReasoning: V,
    contextSubagent: OK,

    nodeInterior: a(surface, 0.7),
    textPrimary: T,
    textDim: hex(muted),
    textMuted: hex(dim),

    glassBg: a(surface, 0.94),
    glassBorder: hex(border),
    glassHighlight: a(text, 0.04),

    holoBg03: a(text, 0.03),
    holoBg05: a(text, 0.05),
    holoBg10: a(text, 0.08),
    holoBorder06: hex(borderSubtle),
    holoBorder08: hex(borderSubtle),
    holoBorder10: hex(border),
    holoBorder12: hex(border),

    panelBg: a(surface, 0.96),
    panelSeparator: a(text, 0.045),

    toggleActive: hex(accentBg),
    toggleInactive: a(text, 0.04),
    toggleBorder: hex(border),

    liveDot: B,
    liveText: B,
    liveResumeBg: a(bad, 0.14),
    liveResumeBorder: a(bad, 0.38),

    discoveryFile: A,
    discoveryPattern: V,
    discoveryFinding: OK,
    discoveryCode: W,

    tabSelectedBg: hex(accentBg),
    tabInactiveBg: a(text, 0.03),
    tabSelectedBorder: a(accent, 0.38),
    tabInactiveBorder: hex(borderSubtle),
    tabClose: B,

    roleAssistantBg: a(accent, 0.1),
    roleAssistantBgSelected: a(accent, 0.18),
    roleAssistantText: T,
    roleThinkingBg: a(violet, 0.1),
    roleThinkingBgSelected: a(violet, 0.18),
    roleThinkingText: V,
    roleUserBg: a(warn, 0.1),
    roleUserBgSelected: a(warn, 0.18),
    roleUserText: W,

    resultBg: a(ok, 0.06),
    resultBorder: a(ok, 0.2),

    unreadDot: B,

    playBtnBg: a(text, 0.06),
    playBtnActiveBg: hex(accentBg),
    playBtnBorder: hex(border),
    playBtnGlow: 'none',

    scrubberFill: `linear-gradient(90deg, ${a(accent, 0.35)}, ${a(accent, 0.7)})`,
    scrubberHeadGlow: `0 0 0 3px ${a(accent, 0.22)}`,
    reviewBtnBorder: hex(border),

    costActiveBg: a(ok, 0.14),

    bubbleThinkingBase: base(violet),
    bubbleUserBase: base(warn),
    bubbleAssistantBase: base(accent),

    toolCardErrorBase: base(badBg),
    toolCardSelectedBase: base(accent),
    toolCardBase: base(surface),

    cardBgDark: a(bg, 0.9),
    cardBg: a(surface, 0.85),
    cardBgSelected: a(surface, 0.96),
    cardBgError: a(badBg, 0.9),
    cardBgSelectedHolo: a(accent, 0.14),

    toolIndicatorBg: a(warn, 0.12),
    toolIndicatorBorder: a(warn, 0.3),
    toolIndicatorText: W,

    costText: OK,
    costTextDim: OK + '99',
    costPillBg: a(surface, 0.9),
    costPillStroke: a(ok, 0.34),

    barFillMain: a(accent, 0.16),
    barFillSub: a(violet, 0.16),

    userMsgBg: a(warn, 0.07),
    userMsgBorder: a(warn, 0.2),
    userLabel: W + 'b0',
    userText: T,

    assistantLabel: A + 'b0',
    assistantText: T,

    thinkingBgExpanded: a(violet, 0.07),
    thinkingBgCollapsed: a(violet, 0.04),
    thinkingBorder: a(violet, 0.14),
    thinkingLabel: V + '99',
    thinkingArrow: V + '80',
    thinkingPreview: V,
    thinkingTextExpanded: hex(muted),
    thinkingBorderLeft: a(violet, 0.24),

    toolCallBg: a(warn, 0.06),
    toolCallBorder: a(warn, 0.18),

    bashResultBg: a(text, 0.05),
    toolResultBg: a(ok, 0.05),
    bashResultBorder: hex(borderSubtle),
    toolResultBorder: a(ok, 0.16),
    bashResultText: hex(muted),
    toolResultText: hex(muted),
    textFaint: hex(dim),

    searchHighlightBg: a(warn, 0.3),

    codeBlockBg: a(text, 0.05),
    diffRemoved: B,
    diffRemovedBg: a(bad, 0.1),
    diffAdded: OK,
    diffAddedBg: a(ok, 0.1),

    filePathActive: A,
    filePathInactive: A + 'b0',
    todoCompleted: OK,
    todoCompletedText: hex(muted),
    todoPending: hex(dim),
    contentDim: hex(muted),
    searchIcon: hex(dim),

    panelLabel: hex(muted),
    panelLabelDim: hex(dim),
    scrollBtnText: A,
    scrollbarThumb: hex(border),
  });

  Object.assign(ROLE_COLORS.assistant, { bg: COLORS.roleAssistantBg, bgSelected: COLORS.roleAssistantBgSelected, text: COLORS.roleAssistantText });
  Object.assign(ROLE_COLORS.thinking, { bg: COLORS.roleThinkingBg, bgSelected: COLORS.roleThinkingBgSelected, text: COLORS.roleThinkingText });
  Object.assign(ROLE_COLORS.user, { bg: COLORS.roleUserBg, bgSelected: COLORS.roleUserBgSelected, text: COLORS.roleUserText });

  Object.assign(FONT, {
    mono: f('--font-mono', 'ui-monospace, monospace'),
    label: f('--font-ui', 'system-ui, sans-serif'),
    text: f('--font-body', 'system-ui, sans-serif'),
  });
}
