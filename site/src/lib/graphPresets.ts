// Named looks to compare in the dev tools: the graph lab (/dev/graphs) for the home page's
// preview, and the picker over the playbook detail canvas. "ships" is what the site draws today.
import type { LayoutOpts } from './layout';
import { DEFAULT_LOOK, type PreviewLook } from './previewLook';
import type { BranchVariant } from './branchStyle.svelte';
import type { GlowMode, GlowSpeed } from './edgeGlow';

export interface PreviewPreset {
  title: string;
  layout: LayoutOpts;
  look: PreviewLook;
  /** Width over height of the preview frame (the home page ships 16:10). */
  aspect: number;
}

const calm: PreviewLook = { ...DEFAULT_LOOK, flow: 'main', routed: 'faint', quietOpacity: 0.35, wireWidth: 1.5 };

export const PREVIEW_PRESETS: Record<string, PreviewPreset> = {
  before: { title: 'Before: 16:10, dots on every line', layout: {}, look: DEFAULT_LOOK, aspect: 1.6 },
  calm: { title: 'Calm: column and side lines faint, dots on the main flow only', layout: {}, look: calm, aspect: 1.6 },
  still: { title: 'Still: no moving dots, faint column lines', layout: {}, look: { ...calm, flow: 'off', quietOpacity: 0.3 }, aspect: 1.6 },
  strict: { title: 'Calm, fewer columns: split only where one line crosses', layout: { wrap: 'strict' }, look: calm, aspect: 1.6 },
  taller: { title: 'Calm, taller frame (4:3): steps about 20% larger', layout: {}, look: calm, aspect: 1.3 },
  square: { title: 'Ships: calm lines, square frame', layout: {}, look: calm, aspect: 1.0 },
  squareStill: { title: 'Still, square frame', layout: {}, look: { ...calm, flow: 'off', quietOpacity: 0.3 }, aspect: 1.0 }
};

export interface DetailPreset {
  title: string;
  layout: LayoutOpts;
  variant: BranchVariant;
  spread: boolean;
  color: boolean;
  glow: boolean;
  sweep: GlowMode;
  speed: GlowSpeed;
  /** Column-jump lines drawn faint. */
  quietJumps: boolean;
}

const base = { layout: {}, variant: 'elbow', spread: true, color: false, glow: true, sweep: 'cascade', speed: 'normal', quietJumps: false } as const;

export const DETAIL_PRESETS: Record<string, DetailPreset> = {
  before: { title: 'Before: glow, plain column lines', ...base },
  calm: { title: 'Calm: faint column lines, slow glow', ...base, quietJumps: true, speed: 'slow' },
  clean: { title: 'Ships: no glow, branch colours, faint column lines', ...base, glow: false, color: true, quietJumps: true },
  strict: { title: 'Fewer columns: split only where one line crosses', ...base, layout: { wrap: 'strict' }, quietJumps: true, color: true },
  tree: { title: 'Tree branches, no glow, faint column lines', ...base, variant: 'tree', glow: false, quietJumps: true },
  oneColumn: { title: 'One column: never split (zoom and pan to read)', ...base, layout: { wrap: 'off', sideways: false }, glow: false, color: true }
};

/** What the home page draws. */
export const HOME_PREVIEW = PREVIEW_PRESETS.square;
