// Appearance settings: colour mode (system / light / dark) and Material colour palette.
// The palettes themselves are generated CSS (themes.css); this module only picks one.

const STORAGE_KEY = 'crop.theme';
const PALETTES = ['lavender', 'blue', 'teal', 'green', 'amber', 'coral', 'rose'];
const MODES = ['system', 'light', 'dark'];
const DEFAULTS = { palette: 'lavender', mode: 'dark' };

export function loadTheme() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
    return {
      palette: PALETTES.includes(saved.palette) ? saved.palette : DEFAULTS.palette,
      mode: MODES.includes(saved.mode) ? saved.mode : DEFAULTS.mode,
    };
  } catch {
    return { ...DEFAULTS };
  }
}

function saveTheme(theme) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(theme));
  } catch {
    // private mode / storage disabled: the choice just won't persist
  }
}

const systemLight = window.matchMedia('(prefers-color-scheme: light)');

export function applyTheme(theme) {
  const light = theme.mode === 'light' || (theme.mode === 'system' && systemLight.matches);
  const root = document.documentElement;
  root.dataset.palette = theme.palette;
  root.dataset.mode = light ? 'light' : 'dark';
  // Let the browser chrome (mobile address bar, etc.) follow the surface colour.
  const surface = getComputedStyle(root).getPropertyValue('--md-sys-color-surface').trim();
  if (surface) document.querySelector('meta[name="theme-color"]')?.setAttribute('content', surface);
}

/** Wire the appearance dialog: mode chips, palette swatches and persistence. */
export function initThemeSettings({ dialog, openButton, modeChips, swatches, announce }) {
  let theme = loadTheme();

  const render = () => {
    for (const chip of modeChips) {
      const selected = chip.dataset.mode === theme.mode;
      chip.selected = selected;
      chip.toggleAttribute('selected', selected);
    }
    for (const swatch of swatches) {
      swatch.setAttribute('aria-checked', String(swatch.dataset.palette === theme.palette));
    }
  };

  const update = (change) => {
    theme = { ...theme, ...change };
    saveTheme(theme);
    applyTheme(theme);
    render();
  };

  for (const chip of modeChips) {
    // md-filter-chip toggles itself on click; re-assert single selection after it settles.
    chip.addEventListener('click', () => queueMicrotask(() => update({ mode: chip.dataset.mode })));
  }
  for (const swatch of swatches) {
    swatch.addEventListener('click', () => {
      update({ palette: swatch.dataset.palette });
      announce?.(`${swatch.getAttribute('aria-label')} theme`);
    });
  }

  systemLight.addEventListener('change', () => {
    if (theme.mode === 'system') applyTheme(theme);
  });
  openButton.addEventListener('click', () => dialog.show());

  applyTheme(theme);
  render();
}
