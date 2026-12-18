export type Theme = 'light' | 'dark';
/** Colour palette, independent of light/dark. 'docs' (the default) matches the FortiSOAR API docs. */
export type Palette = 'docs' | 'classic';

/** Dark style, used in dark mode. 'midnight' is the original navy. */
export type DarkStyle = 'midnight' | 'slate' | 'ocean' | 'space' | 'dracula' | 'nord' | 'tokyo' | 'onedark' | 'githubdim' | 'gruvbox' | 'solarized' | 'monokai';

export const DARK_STYLES: { id: DarkStyle; label: string; note: string; swatch: [string, string, string] }[] = [
  { id: 'midnight', label: 'Midnight', note: 'Default navy, darkest', swatch: ['#111728', '#f06292', '#e6e7ea'] },
  { id: 'slate', label: 'Slate', note: 'Lighter blue-grey, same pink', swatch: ['#1e2738', '#f06292', '#eceff5'] },
  { id: 'ocean', label: 'Ocean', note: 'Mid blue, sky accent', swatch: ['#16304f', '#5eb6ff', '#eaf2fb'] },
  { id: 'space', label: 'Space', note: 'Deep violet, cyan glow', swatch: ['#120d2b', '#7dd3fc', '#ece9ff'] },
  { id: 'dracula', label: 'Dracula', note: 'Purple, pink and green', swatch: ['#282a36', '#bd93f9', '#f8f8f2'] },
  { id: 'nord', label: 'Nord', note: 'Cool arctic blues', swatch: ['#2e3440', '#88c0d0', '#eceff4'] },
  { id: 'tokyo', label: 'Tokyo Night', note: 'Indigo with soft blue', swatch: ['#1a1b26', '#7aa2f7', '#c0caf5'] },
  { id: 'onedark', label: 'One Dark', note: 'Atom classic', swatch: ['#282c34', '#61afef', '#d7dae0'] },
  { id: 'githubdim', label: 'GitHub Dimmed', note: 'Soft grey-blue', swatch: ['#22272e', '#539bf5', '#cdd9e5'] },
  { id: 'gruvbox', label: 'Gruvbox', note: 'Warm retro', swatch: ['#282828', '#fabd2f', '#ebdbb2'] },
  { id: 'solarized', label: 'Solarized', note: 'Teal-tinted classic', swatch: ['#00303b', '#2aa198', '#eee8d5'] },
  { id: 'monokai', label: 'Monokai', note: 'Editor favourite', swatch: ['#272822', '#a6e22e', '#f8f8f2'] },
];

const KEY = 'soarshelf-theme';
const DARK_KEY = 'soarshelf-dark';
const PALETTE_KEY = 'soarshelf-palette';

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: the choice still applies for this page view */
  }
}

function stored(): Theme | null {
  const v = read(KEY);
  return v === 'light' || v === 'dark' ? v : null;
}

function system(): Theme {
  return typeof matchMedia !== 'undefined' && matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

class ThemeState {
  current = $state<Theme>('light');
  palette = $state<Palette>('docs');
  darkStyle = $state<DarkStyle>('midnight');

  init() {
    this.current = (document.documentElement.dataset.theme as Theme) || stored() || system();
    this.palette = document.documentElement.dataset.palette === 'classic' ? 'classic' : 'docs';
    const d = document.documentElement.dataset.dark;
    this.darkStyle = DARK_STYLES.some((s) => s.id === d) ? (d as DarkStyle) : 'midnight';
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (!stored()) this.apply(system(), false);
    });
  }

  toggle() {
    this.apply(this.current === 'dark' ? 'light' : 'dark', true);
  }

  set(t: Theme) {
    this.apply(t, true);
  }

  setPalette(p: Palette) {
    this.palette = p;
    if (p === 'docs') delete document.documentElement.dataset.palette;
    else document.documentElement.dataset.palette = p;
    write(PALETTE_KEY, p === 'docs' ? null : p);
  }

  setDarkStyle(s: DarkStyle) {
    this.darkStyle = s;
    if (s === 'midnight') delete document.documentElement.dataset.dark;
    else document.documentElement.dataset.dark = s;
    write(DARK_KEY, s === 'midnight' ? null : s);
    // Picking a dark style shows it: switch to dark mode.
    if (this.current !== 'dark') this.apply('dark', true);
  }

  private apply(t: Theme, persist: boolean) {
    this.current = t;
    document.documentElement.dataset.theme = t;
    if (persist) write(KEY, t);
  }
}

export const theme = new ThemeState();
