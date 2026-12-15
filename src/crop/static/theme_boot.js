// Runs synchronously in <head> so the saved theme is applied before first paint (no flash).
// Keep in sync with the storage format in theme.js.
(() => {
  try {
    const saved = JSON.parse(localStorage.getItem('crop.theme') || '{}');
    const palette = typeof saved.palette === 'string' ? saved.palette : 'lavender';
    const mode = saved.mode === 'light' || saved.mode === 'system' ? saved.mode : 'dark';
    const light = mode === 'light' || (mode === 'system' && matchMedia('(prefers-color-scheme: light)').matches);
    document.documentElement.dataset.palette = palette;
    document.documentElement.dataset.mode = light ? 'light' : 'dark';
  } catch {
    // storage unavailable: fall back to the default dark lavender theme
  }
})();
