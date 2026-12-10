// How the home page's playbook preview draws its lines. The defaults are what the site ships;
// the dev graph lab (/dev/graphs) changes them to compare looks.

export interface PreviewLook {
  /** The moving dots along the lines: on every line, only on lines in the main flow, or off. */
  flow: 'all' | 'main' | 'off';
  /** Lines that jump between columns or run down beside one: drawn like the others,
   *  faint and solid, faint and dashed, or not drawn. */
  routed: 'same' | 'faint' | 'dashed' | 'hidden';
  quietOpacity: number;
  wireWidth: number;
  labels: boolean;
}

export const DEFAULT_LOOK: PreviewLook = { flow: 'all', routed: 'same', quietOpacity: 0.35, wireWidth: 2, labels: true };
