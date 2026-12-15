import { CropOverlay, parseAspectRatio } from '/static/crop_overlay.js';
import { TrimBar, formatTime } from '/static/trim_bar.js';

const FORMAT_EXT = { gif: '.gif', webm: '.webm', video: '.mp4' };

const el = {
  dropOverlay: document.getElementById('drop-overlay'),
  btnPickLocal: document.getElementById('btn-pick-local'),
  btnEmptyPick: document.getElementById('btn-empty-pick'),
  btnBrowseUpload: document.getElementById('btn-browse-upload'),
  fileInput: document.getElementById('file-input'),
  openPathForm: document.getElementById('open-path-form'),
  pathInput: document.getElementById('path-input'),
  btnInfo: document.getElementById('btn-info'),
  infoDialog: document.getElementById('info-dialog'),
  infoList: document.getElementById('info-list'),

  stageViewport: document.getElementById('stage-viewport'),
  emptyState: document.getElementById('empty-state'),
  stageFrame: document.getElementById('stage-frame'),
  videoPlayer: document.getElementById('video-player'),
  frameFallback: document.getElementById('frame-fallback'),
  cropSvg: document.getElementById('crop-svg'),
  cropBox: document.getElementById('crop-box'),
  maskHole: document.getElementById('mask-hole'),
  cropHandles: document.getElementById('crop-handles'),
  thirdsGrid: document.getElementById('thirds-grid'),
  cropPill: document.getElementById('crop-pill'),
  proxyBanner: document.getElementById('proxy-banner'),

  btnPlay: document.getElementById('btn-play'),
  btnStepBack: document.getElementById('btn-step-back'),
  btnStepFwd: document.getElementById('btn-step-fwd'),
  btnSetIn: document.getElementById('btn-set-in'),
  btnSetOut: document.getElementById('btn-set-out'),
  chkLoopTrim: document.getElementById('chk-loop-trim'),

  btnResetCrop: document.getElementById('btn-reset-crop'),
  btnResetTrim: document.getElementById('btn-reset-trim'),
  presetChips: [...document.querySelectorAll('.preset-chip[data-aspect]')],

  inputX: document.getElementById('input-x'),
  inputY: document.getElementById('input-y'),
  inputW: document.getElementById('input-w'),
  inputH: document.getElementById('input-h'),

  inputTrimStart: document.getElementById('input-trim-start'),
  inputTrimEnd: document.getElementById('input-trim-end'),

  selectFormat: document.getElementById('select-format'),
  gifOptions: document.getElementById('gif-options'),
  videoOptions: document.getElementById('video-options'),
  webmOptions: document.getElementById('webm-options'),
  inputWebmSize: document.getElementById('input-webm-size'),
  inputGifDim: document.getElementById('input-gif-dim'),
  inputGifFps: document.getElementById('input-gif-fps'),
  inputGifSpeed: document.getElementById('input-gif-speed'),
  selectGifDenoise: document.getElementById('select-gif-denoise'),
  selectEncoder: document.getElementById('select-encoder'),
  inputCrf: document.getElementById('input-crf'),
  crfValue: document.getElementById('crf-value'),
  selectAudio: document.getElementById('select-audio'),
  inputOutput: document.getElementById('input-output'),
  chkOverwrite: document.getElementById('chk-overwrite'),

  ffmpegCmd: document.getElementById('ffmpeg-cmd'),
  btnCopyCmd: document.getElementById('btn-copy-cmd'),
  btnExport: document.getElementById('btn-export'),
  btnExportLabel: document.getElementById('btn-export-label'),
  btnCancelExport: document.getElementById('btn-cancel-export'),
  exportProgressWrap: document.getElementById('export-progress-wrap'),
  exportStatusText: document.getElementById('export-status-text'),
  exportPct: document.getElementById('export-pct'),
  exportProgress: document.getElementById('export-progress'),
  exportResult: document.getElementById('export-result'),
  btnReveal: document.getElementById('btn-reveal'),
  srAnnouncer: document.getElementById('sr-announcer'),
};

const state = {
  video: null,
  usingProxy: false,
  usingFrameFallback: false,
  proxyPollTimer: null,
  commandTimer: null,
  activeJobId: null,
  exportEventSource: null,
  lastExportedPath: null,
  currentAspect: 'free',
  frameFetchController: null,
};

function announce(message) {
  el.srAnnouncer.textContent = '';
  requestAnimationFrame(() => {
    el.srAnnouncer.textContent = message;
  });
}

// Prevent action buttons inside <summary> from toggling collapse
for (const summary of document.querySelectorAll('summary.section-header')) {
  summary.addEventListener('click', (event) => {
    if (event.target.closest('.section-action')) {
      event.preventDefault();
    }
  });
}

const cropOverlay = new CropOverlay({
  svg: el.cropSvg,
  box: el.cropBox,
  maskHole: el.maskHole,
  handlesGroup: el.cropHandles,
  thirdsGrid: el.thirdsGrid,
  pill: el.cropPill,
  onChange: (crop) => {
    el.inputX.value = String(crop.x);
    el.inputY.value = String(crop.y);
    el.inputW.value = String(crop.w);
    el.inputH.value = String(crop.h);
    scheduleCommandPreview();
  },
  onAnnounce: announce,
});

const trimBar = new TrimBar({
  track: document.getElementById('timeline-track'),
  dimLeft: document.getElementById('trim-dim-left'),
  dimRight: document.getElementById('trim-dim-right'),
  trimActiveSpan: document.getElementById('trim-active-span'),
  handleIn: document.getElementById('trim-handle-in'),
  handleOut: document.getElementById('trim-handle-out'),
  playheadMarker: document.getElementById('playhead-marker'),
  hoverGuide: document.getElementById('hover-guide'),
  timeCurrentEl: document.getElementById('time-current'),
  timeDurationEl: document.getElementById('time-duration'),
  trimDurationEl: document.getElementById('trim-duration'),
  inputTrimStart: el.inputTrimStart,
  inputTrimEnd: el.inputTrimEnd,
  onSeek: seekTo,
  onTrimChange: () => scheduleCommandPreview(),
});

async function autoResizeOutputPath() {
  const field = el.inputOutput;
  await field.updateComplete?.catch(() => {});
  const inner = field.shadowRoot?.querySelector('textarea');
  if (inner) {
    inner.style.overflow = 'hidden';
    inner.style.overflowWrap = 'anywhere';
    inner.style.wordBreak = 'break-all';
    inner.style.resize = 'none';
    inner.style.height = 'auto';
    inner.style.height = `${Math.max(24, inner.scrollHeight)}px`;
  } else {
    const lineCount = Math.max(1, Math.ceil((field.value?.length || 1) / 34));
    field.rows = Math.min(8, lineCount);
  }
}

const inspectorObserver = new ResizeObserver(() => {
  autoResizeOutputPath();
});
inspectorObserver.observe(el.inputOutput);

function fitStageFrame() {
  if (!state.video) return;
  const { display_width: dw, display_height: dh } = state.video.metadata;
  const rect = el.stageViewport.getBoundingClientRect();
  const availW = Math.max(120, rect.width - 40);
  const availH = Math.max(120, rect.height - 40);
  const scale = Math.min(availW / dw, availH / dh);

  el.stageFrame.style.width = `${Math.floor(dw * scale)}px`;
  el.stageFrame.style.height = `${Math.floor(dh * scale)}px`;
  cropOverlay.renderHandles();
}

const resizeObserver = new ResizeObserver(fitStageFrame);
resizeObserver.observe(el.stageViewport);

function seekTo(seconds) {
  if (!state.video) return;
  const clamped = Math.max(0, Math.min(state.video.metadata.duration, seconds));
  trimBar.setCurrentTime(clamped);

  if (state.usingFrameFallback) {
    loadFallbackFrame(clamped);
  } else {
    el.videoPlayer.currentTime = clamped;
  }
}

async function loadFallbackFrame(seconds) {
  if (!state.video) return;
  state.frameFetchController?.abort();
  state.frameFetchController = new AbortController();

  const url = `/api/videos/${state.video.video_id}/frame?t=${encodeURIComponent(seconds.toFixed(3))}`;
  try {
    const resp = await fetch(url, { signal: state.frameFetchController.signal });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const objUrl = URL.createObjectURL(blob);
    const prevUrl = el.frameFallback.dataset.objectUrl;
    el.frameFallback.src = objUrl;
    el.frameFallback.dataset.objectUrl = objUrl;
    if (prevUrl) URL.revokeObjectURL(prevUrl);
  } catch (err) {
    if (err.name !== 'AbortError') {
      console.error('Frame preview error:', err);
    }
  }
}

function enterFallbackAndStartProxy(video) {
  if (state.usingFrameFallback && state.proxyPollTimer) return;
  state.usingFrameFallback = true;
  state.usingProxy = false;

  el.videoPlayer.hidden = true;
  el.videoPlayer.pause();
  el.frameFallback.hidden = false;
  el.btnPlay.disabled = true;
  el.proxyBanner.hidden = false;
  el.proxyBanner.textContent = 'Generating browser preview proxy… (export uses original file)';

  loadFallbackFrame(trimBar.currentTime);
  startProxyPolling(video.video_id);
}

async function startProxyPolling(videoId) {
  clearInterval(state.proxyPollTimer);
  try {
    await fetch(`/api/videos/${videoId}/proxy`, { method: 'POST' });
  } catch {
    return;
  }

  state.proxyPollTimer = setInterval(async () => {
    if (!state.video || state.video.video_id !== videoId) {
      clearInterval(state.proxyPollTimer);
      return;
    }
    try {
      const resp = await fetch(`/api/videos/${videoId}/proxy?status=1`);
      const data = await resp.json();
      if (data.status === 'ready') {
        clearInterval(state.proxyPollTimer);
        state.proxyPollTimer = null;
        state.usingFrameFallback = false;
        state.usingProxy = true;
        const resumeAt = trimBar.currentTime;

        el.frameFallback.hidden = true;
        el.videoPlayer.hidden = false;
        el.videoPlayer.src = data.url;
        el.videoPlayer.addEventListener(
          'loadedmetadata',
          () => {
            el.videoPlayer.currentTime = resumeAt;
            el.btnPlay.disabled = false;
          },
          { once: true },
        );
        el.proxyBanner.textContent = 'Proxy preview active (export uses original full-quality source)';
      } else if (data.status === 'failed') {
        clearInterval(state.proxyPollTimer);
        state.proxyPollTimer = null;
        el.proxyBanner.textContent = 'Frame-preview mode (export still uses original source)';
      }
    } catch {
      // keep polling silently
    }
  }, 800);
}

function loadVideoEntry(entry) {
  clearInterval(state.proxyPollTimer);
  state.proxyPollTimer = null;
  state.video = entry;
  state.usingProxy = false;
  state.usingFrameFallback = false;
  state.lastExportedPath = null;

  const meta = entry.metadata;
  el.emptyState.hidden = true;
  el.stageFrame.hidden = false;
  el.btnReveal.hidden = true;
  el.exportResult.textContent = '';
  el.exportResult.className = 'export-result';

  el.btnInfo.disabled = false;
  el.inputOutput.value = entry.default_output_path;
  const outExt = FORMAT_EXT[el.selectFormat.value];
  if (outExt) {
    el.inputOutput.value = entry.default_output_path.replace(/\.[^./\\]+$/, '') + outExt;
  }
  requestAnimationFrame(autoResizeOutputPath);
  // Uploads have no local path (the server hides the temp copy), so clear the field rather
  // than leave the previous video's path next to a different video.
  el.pathInput.value = entry.source_path ?? '';

  for (const control of [
    el.btnPlay,
    el.btnStepBack,
    el.btnStepFwd,
    el.btnSetIn,
    el.btnSetOut,
    el.chkLoopTrim,
    el.btnResetCrop,
    el.btnResetTrim,
    el.inputX,
    el.inputY,
    el.inputW,
    el.inputH,
    el.inputOutput,
    el.btnExport,
  ]) {
    control.disabled = false;
  }

  cropOverlay.setDimensions(meta.display_width, meta.display_height, true);
  trimBar.setDuration(meta.duration, meta.fps);
  fitStageFrame();

  if (meta.browser_playable) {
    el.frameFallback.hidden = true;
    el.videoPlayer.hidden = false;
    el.proxyBanner.hidden = true;
    el.videoPlayer.src = entry.stream_url;
  } else {
    enterFallbackAndStartProxy(entry);
  }

  scheduleCommandPreview();
}

function buildExportPayload() {
  return {
    video_id: state.video.video_id,
    crop: { ...cropOverlay.crop },
    trim: { start: trimBar.trimStart, end: trimBar.trimEnd },
    encoder: el.selectEncoder.value,
    crf: Number(el.inputCrf.value),
    audio_mode: el.selectAudio.value,
    even_snap: true,
    overwrite: el.chkOverwrite.checked,
    output_format: el.selectFormat.value,
    gif_max_dimension: Number(el.inputGifDim.value) || 0,
    gif_fps: Number(el.inputGifFps.value) || 15,
    gif_speed: Number(el.inputGifSpeed.value) || 1,
    gif_denoise: el.selectGifDenoise.value,
    webm_target_kb: Math.max(1, Math.round((Number(el.inputWebmSize.value) || 4) * 1000)),
    output_path: el.inputOutput.value.trim(),
  };
}

function scheduleCommandPreview() {
  if (!state.video) return;
  clearTimeout(state.commandTimer);
  state.commandTimer = setTimeout(async () => {
    try {
      const resp = await fetch('/api/export/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(buildExportPayload()),
      });
      const data = await resp.json();
      if (resp.ok && data.command) {
        el.ffmpegCmd.textContent = data.command;
      } else if (data.error) {
        el.ffmpegCmd.textContent = `# ${data.error}`;
      }
    } catch {
      // ignore transient network errors during rapid drag
    }
  }, 90);
}

// Playback & Timeline Sync
el.videoPlayer.addEventListener('error', () => {
  if (state.video && !state.usingProxy && !state.usingFrameFallback) {
    enterFallbackAndStartProxy(state.video);
  }
});

el.videoPlayer.addEventListener('play', () => {
  el.btnPlay.textContent = 'Pause';
});

el.videoPlayer.addEventListener('pause', () => {
  el.btnPlay.textContent = 'Play';
});

el.videoPlayer.addEventListener('timeupdate', () => {
  const t = el.videoPlayer.currentTime;
  trimBar.setCurrentTime(t);
  if (el.chkLoopTrim.checked && !el.videoPlayer.paused && t >= trimBar.trimEnd) {
    el.videoPlayer.currentTime = trimBar.trimStart;
  }
});

function togglePlayback() {
  if (!state.video || state.usingFrameFallback) return;
  if (el.videoPlayer.paused) {
    if (el.chkLoopTrim.checked && el.videoPlayer.currentTime >= trimBar.trimEnd) {
      el.videoPlayer.currentTime = trimBar.trimStart;
    }
    el.videoPlayer.play().catch(() => {});
  } else {
    el.videoPlayer.pause();
  }
}

el.btnPlay.addEventListener('click', togglePlayback);

el.btnStepBack.addEventListener('click', () => {
  if (!state.video) return;
  el.videoPlayer.pause();
  const step = 1 / (state.video.metadata.fps || 30);
  seekTo(trimBar.currentTime - step);
});

el.btnStepFwd.addEventListener('click', () => {
  if (!state.video) return;
  el.videoPlayer.pause();
  const step = 1 / (state.video.metadata.fps || 30);
  seekTo(trimBar.currentTime + step);
});

el.btnSetIn.addEventListener('click', () => {
  trimBar.setTrim(trimBar.currentTime, trimBar.trimEnd, { notify: true });
});

el.btnSetOut.addEventListener('click', () => {
  trimBar.setTrim(trimBar.trimStart, trimBar.currentTime, { notify: true });
});

function formatBytes(bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
}

function renderVideoInfo(entry) {
  const m = entry.metadata;
  const rows = [['File', m.filename]];
  if (entry.source_path) rows.push(['Location', entry.source_path]);
  rows.push(
    ['Container', m.container_format],
    ['Size', formatBytes(m.size_bytes)],
    ['Duration', `${formatTime(m.duration)} (${m.duration.toFixed(3)} s)`],
    ['Dimensions', `${m.display_width} × ${m.display_height}`],
  );
  if (m.rotation) {
    rows.push(['Rotation', `${m.rotation}° (stored ${m.raw_width} × ${m.raw_height})`]);
  }
  rows.push(
    ['Frame rate', `${m.fps.toFixed(2)} fps`],
    ['Video codec', `${m.video_codec} (${m.pix_fmt})`],
    ['Audio', m.has_audio ? (m.audio_codec || 'Yes') : 'None'],
    ['Browser playback', m.browser_playable ? 'Direct' : 'Preview proxy (export uses the original)'],
  );
  el.infoList.replaceChildren(
    ...rows.flatMap(([term, value]) => {
      const dt = document.createElement('dt');
      dt.textContent = term;
      const dd = document.createElement('dd');
      dd.textContent = String(value);
      return [dt, dd];
    }),
  );
}

el.btnInfo.addEventListener('click', () => {
  if (!state.video) return;
  renderVideoInfo(state.video);
  el.infoDialog.show();
});

el.btnResetTrim.addEventListener('click', () => trimBar.resetTrim());
el.btnResetCrop.addEventListener('click', () => {
  setActiveAspect('free');
  cropOverlay.reset();
});

// Aspect Ratio Chips & Coordinate Inputs
function applyAspectSelection(aspectStr) {
  state.currentAspect = aspectStr;
  for (const chip of el.presetChips) {
    const isTarget = chip.dataset.aspect === aspectStr;
    chip.selected = isTarget;
    if (isTarget) {
      chip.setAttribute('selected', '');
    } else {
      chip.removeAttribute('selected');
    }
  }
  cropOverlay.setAspectRatio(parseAspectRatio(aspectStr));
}

// Selection animation is handled by md-filter-chip itself (M3 check-icon + container fill);
// no page-level View Transition, which snapshotted the whole document on every click.
function setActiveAspect(aspectStr) {
  applyAspectSelection(aspectStr);
}

for (const chip of el.presetChips) {
  chip.addEventListener('click', () => {
    const targetAspect = chip.dataset.aspect;
    // Defer past md-filter-chip's internal selected toggle so single-select always wins
    queueMicrotask(() => {
      setActiveAspect(targetAspect);
    });
  });
}

for (const input of [el.inputX, el.inputY, el.inputW, el.inputH]) {
  input.addEventListener('change', () => {
    cropOverlay.setCrop(
      {
        x: Number(el.inputX.value),
        y: Number(el.inputY.value),
        w: Number(el.inputW.value),
        h: Number(el.inputH.value),
      },
      { notify: true },
    );
  });
}

for (const control of [
  el.selectEncoder,
  el.selectAudio,
  el.inputOutput,
  el.chkOverwrite,
  el.inputGifDim,
  el.inputGifFps,
  el.inputGifSpeed,
  el.selectGifDenoise,
]) {
  control.addEventListener('change', scheduleCommandPreview);
}
for (const control of [el.inputGifDim, el.inputGifFps, el.inputGifSpeed]) {
  control.addEventListener('input', scheduleCommandPreview);
}

// Switching format swaps the option group and the output extension (.mp4 / .gif / .webm).
el.selectFormat.addEventListener('change', () => {
  const format = el.selectFormat.value;
  el.gifOptions.hidden = format !== 'gif';
  el.webmOptions.hidden = format !== 'webm';
  el.videoOptions.hidden = format !== 'video';
  el.btnExportLabel.textContent = { gif: 'Export GIF', webm: 'Export WebM' }[format] ?? 'Export Video';
  const current = el.inputOutput.value.trim();
  if (current) {
    el.inputOutput.value = current.replace(/\.[^./\\]+$/, '') + (FORMAT_EXT[format] ?? '.mp4');
    autoResizeOutputPath();
  }
  scheduleCommandPreview();
});
el.inputWebmSize.addEventListener('input', scheduleCommandPreview);

el.inputOutput.addEventListener('input', () => {
  autoResizeOutputPath();
  scheduleCommandPreview();
});

el.inputOutput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    el.inputOutput.blur();
  }
});

el.inputCrf.addEventListener('input', () => {
  el.crfValue.textContent = String(el.inputCrf.value);
  scheduleCommandPreview();
});

// Opening Videos (Local Picker, Path, Upload, Drag & Drop)
async function openLocalPicker() {
  try {
    const resp = await fetch('/api/videos/pick-local', { method: 'POST' });
    const data = await resp.json();
    if (resp.status === 501) {
      el.fileInput.click();
      return;
    }
    if (data.cancelled) return;
    if (!resp.ok) {
      el.exportResult.textContent = data.error || 'Could not open file';
      el.exportResult.className = 'export-result is-error';
      return;
    }
    loadVideoEntry(data.video);
  } catch (err) {
    el.exportResult.textContent = String(err);
    el.exportResult.className = 'export-result is-error';
  }
}

el.btnPickLocal.addEventListener('click', openLocalPicker);
el.btnEmptyPick.addEventListener('click', openLocalPicker);
el.btnBrowseUpload.addEventListener('click', () => el.fileInput.click());

async function openLocalPathFromInput() {
  const path = el.pathInput.value.trim();
  if (!path) return;
  const resp = await fetch('/api/videos/open-path', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path }),
  });
  const data = await resp.json();
  if (!resp.ok) {
    el.exportResult.textContent = data.error || 'Failed to open path';
    el.exportResult.className = 'export-result is-error';
    return;
  }
  loadVideoEntry(data.video);
}

el.openPathForm.addEventListener('submit', async (event) => {
  event.preventDefault();
  await openLocalPathFromInput();
});

el.pathInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    openLocalPathFromInput();
  }
});

async function uploadFile(file) {
  if (!file) return;
  el.exportResult.className = 'export-result';
  el.exportResult.textContent = `Uploading ${file.name}…`;
  const formData = new FormData();
  formData.append('file', file);
  const resp = await fetch('/api/videos/upload', {
    method: 'POST',
    body: formData,
  });
  const data = await resp.json();
  if (!resp.ok) {
    el.exportResult.textContent = data.error || 'Upload failed';
    el.exportResult.className = 'export-result is-error';
    return;
  }
  loadVideoEntry(data.video);
}

el.fileInput.addEventListener('change', () => {
  if (el.fileInput.files?.[0]) {
    uploadFile(el.fileInput.files[0]);
    el.fileInput.value = '';
  }
});

let dragCounter = 0;
window.addEventListener('dragenter', (event) => {
  if (!event.dataTransfer?.types?.includes('Files')) return;
  dragCounter += 1;
  el.dropOverlay.hidden = false;
});
window.addEventListener('dragleave', () => {
  dragCounter = Math.max(0, dragCounter - 1);
  if (dragCounter === 0) el.dropOverlay.hidden = true;
});
window.addEventListener('dragover', (event) => {
  if (event.dataTransfer?.types?.includes('Files')) {
    event.preventDefault();
  }
});
window.addEventListener('drop', (event) => {
  dragCounter = 0;
  el.dropOverlay.hidden = true;
  if (!event.dataTransfer?.files?.length) return;
  event.preventDefault();
  uploadFile(event.dataTransfer.files[0]);
});

// Copy Command Button
const copyTimers = new WeakMap();
let lastCopyMessage = '';

function reportCopy(button, ok) {
  const tip = button.nextElementSibling;
  clearTimeout(copyTimers.get(button));
  button.removeAttribute('data-copied');
  button.removeAttribute('data-failed');

  let message = ok ? 'Copied' : 'Copy failed';
  if (message === lastCopyMessage) message += '\u00A0';
  lastCopyMessage = message;

  tip.textContent = '';
  void button.offsetWidth;
  button.setAttribute(ok ? 'data-copied' : 'data-failed', '');
  requestAnimationFrame(() => {
    tip.textContent = message;
  });

  copyTimers.set(
    button,
    setTimeout(() => {
      button.removeAttribute('data-copied');
      button.removeAttribute('data-failed');
      tip.textContent = '';
    }, 2000),
  );
}

el.btnCopyCmd.addEventListener('click', async () => {
  const text = el.ffmpegCmd.innerText.trim();
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    reportCopy(el.btnCopyCmd, true);
  } catch {
    reportCopy(el.btnCopyCmd, false);
  }
});

// Export Job Execution & SSE Progress
// Bring the bottom of the aside (progress, result, Reveal) into frame. Scrolling its last
// child also scrolls the page when the layout stacks at the small breakpoint.
function scrollInspectorToEnd() {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document
    .querySelector('.inspector')
    ?.lastElementChild?.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'end' });
}

el.btnExport.addEventListener('click', async () => {
  if (!state.video) return;
  el.exportResult.textContent = '';
  el.exportResult.className = 'export-result';
  el.btnReveal.hidden = true;
  el.btnExport.disabled = true;
  el.btnCancelExport.hidden = false;
  el.exportProgressWrap.hidden = false;
  el.exportProgress.indeterminate = true;
  el.exportProgress.value = 0;
  el.exportPct.textContent = '0%';
  el.exportStatusText.textContent = 'Starting export…';

  scrollInspectorToEnd();

  try {
    const resp = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildExportPayload()),
    });
    const data = await resp.json();
    if (!resp.ok) {
      throw new Error(data.error || 'Export failed to start');
    }

    state.activeJobId = data.job_id;
    state.exportEventSource?.close();
    const es = new EventSource(`/api/export/${data.job_id}/progress`);
    state.exportEventSource = es;

    es.onmessage = (msg) => {
      const snap = JSON.parse(msg.data);
      const pct = Math.max(0, Math.min(100, snap.progress || 0));
      el.exportProgress.indeterminate = pct <= 0 && snap.status === 'running';
      el.exportProgress.value = pct / 100;
      el.exportPct.textContent = `${pct.toFixed(0)}%`;
      const speedNote = snap.speed ? ` (${snap.speed})` : '';
      const passNote = snap.pass_count > 1 ? ` pass ${snap.pass_index + 1}/${snap.pass_count}` : '';
      el.exportStatusText.textContent = snap.status === 'running' ? `Encoding${passNote}…${speedNote}` : snap.status;

      if (snap.status === 'completed') {
        es.close();
        state.activeJobId = null;
        el.btnExport.disabled = false;
        el.btnCancelExport.hidden = true;
        el.exportProgress.indeterminate = false;
        el.exportProgress.value = 1;
        el.exportStatusText.textContent = 'Completed';
        const pathSpan = document.createElement('span');
        pathSpan.style.userSelect = 'all';
        pathSpan.textContent = snap.output_path;
        el.exportResult.replaceChildren('Saved: ', pathSpan);
        el.exportResult.className = 'export-result is-success';
        state.lastExportedPath = snap.output_path;
        el.btnReveal.hidden = false;
        scrollInspectorToEnd();
        announce('Video export completed');
      } else if (snap.status === 'failed' || snap.status === 'cancelled') {
        es.close();
        state.activeJobId = null;
        el.btnExport.disabled = false;
        el.btnCancelExport.hidden = true;
        el.exportProgress.indeterminate = false;
        el.exportStatusText.textContent = snap.status === 'cancelled' ? 'Cancelled' : 'Failed';
        el.exportResult.textContent = snap.error || 'Export did not finish.';
        el.exportResult.className = 'export-result is-error';
      }
    };

    es.onerror = () => {
      es.close();
      state.activeJobId = null;
      el.btnExport.disabled = false;
      el.btnCancelExport.hidden = true;
      el.exportProgress.indeterminate = false;
    };
  } catch (err) {
    el.btnExport.disabled = false;
    el.btnCancelExport.hidden = true;
    el.exportProgressWrap.hidden = true;
    el.exportResult.textContent = err.message || String(err);
    el.exportResult.className = 'export-result is-error';
  }
});

el.btnCancelExport.addEventListener('click', async () => {
  if (!state.activeJobId) return;
  await fetch(`/api/export/${state.activeJobId}/cancel`, { method: 'POST' });
});

el.btnReveal.addEventListener('click', async () => {
  if (!state.lastExportedPath) return;
  await fetch('/api/reveal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path: state.lastExportedPath }),
  });
});

// Global Keyboard Shortcuts (outside text inputs / Material fields)
document.addEventListener('keydown', (event) => {
  const tag = event.target.tagName.toLowerCase();
  if (
    event.target.matches('input, select, textarea, md-outlined-text-field, md-outlined-select') ||
    tag.startsWith('md-') && !tag.endsWith('-button') ||
    event.target === el.cropBox
  ) {
    return;
  }
  if (!state.video) return;

  if (event.code === 'Space') {
    event.preventDefault();
    togglePlayback();
  } else if (event.key === 'i' || event.key === 'I') {
    trimBar.setTrim(trimBar.currentTime, trimBar.trimEnd, { notify: true });
  } else if (event.key === 'o' || event.key === 'O') {
    trimBar.setTrim(trimBar.trimStart, trimBar.currentTime, { notify: true });
  } else if (event.key === ',') {
    el.btnStepBack.click();
  } else if (event.key === '.') {
    el.btnStepFwd.click();
  }
});

// Initial Bootstrap
async function init() {
  try {
    const healthResp = await fetch('/api/health');
    const health = await healthResp.json();
    const encoderLabels = {
      libx264: 'Software H.264 (libx264)',
      h264_videotoolbox: 'Apple VideoToolbox H.264 (Hardware)',
      hevc_videotoolbox: 'Apple VideoToolbox HEVC (Hardware)',
    };
    await customElements.whenDefined('md-select-option');
    const available = health.encoders || ['libx264'];
    const existing = new Set([...el.selectEncoder.querySelectorAll('md-select-option')].map((o) => o.value));
    for (const enc of available) {
      if (existing.has(enc)) continue;
      const opt = document.createElement('md-select-option');
      opt.value = enc;
      const headline = document.createElement('div');
      headline.slot = 'headline';
      headline.textContent = encoderLabels[enc] || enc;
      opt.appendChild(headline);
      el.selectEncoder.appendChild(opt);
    }
    el.selectEncoder.value = available[0];

    if (!health.platform?.includes('darwin')) {
      el.btnPickLocal.hidden = true;
      el.btnReveal.remove();
    }
  } catch (err) {
    console.error('Health check failed:', err);
  }

  try {
    const curResp = await fetch('/api/videos/current');
    const curData = await curResp.json();
    if (curData.video) {
      loadVideoEntry(curData.video);
    }
  } catch (err) {
    console.error('Failed to load initial video:', err);
  }
}

Promise.all([
  customElements.whenDefined('md-outlined-text-field'),
  customElements.whenDefined('md-outlined-select'),
]).then(() => init());
