import { CropOverlay, parseAspectRatio } from '/static/crop_overlay.js';
import { TrimBar, formatTime } from '/static/trim_bar.js';
import { initThemeSettings } from '/static/theme.js';

const FORMAT_EXT = { gif: '.gif', webm: '.webm', video: '.mp4' };
const FORMAT_LABEL = { video: 'Export Video', gif: 'Export GIF', webm: 'Export WebM', audio: 'Export Audio' };

const el = {
  dropOverlay: document.getElementById('drop-overlay'),
  btnPickLocal: document.getElementById('btn-pick-local'),
  btnEmptyPick: document.getElementById('btn-empty-pick'),
  btnBrowseUpload: document.getElementById('btn-browse-upload'),
  fileInput: document.getElementById('file-input'),
  openPathForm: document.getElementById('open-path-form'),
  pathInput: document.getElementById('path-input'),
  selectVideo: document.getElementById('select-video'),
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
  btnPreviewOrient: document.getElementById('btn-preview-orient'),
  proxyBanner: document.getElementById('proxy-banner'),

  btnPlay: document.getElementById('btn-play'),
  btnJumpBack: document.getElementById('btn-jump-back'),
  btnStepBack: document.getElementById('btn-step-back'),
  btnStepFwd: document.getElementById('btn-step-fwd'),
  btnJumpFwd: document.getElementById('btn-jump-fwd'),
  btnSnapshot: document.getElementById('btn-snapshot'),
  btnMute: document.getElementById('btn-mute'),
  inputVolume: document.getElementById('input-volume'),
  btnCenterCrop: document.getElementById('btn-center-crop'),
  btnDetectCrop: document.getElementById('btn-detect-crop'),
  btnSetIn: document.getElementById('btn-set-in'),
  btnSetOut: document.getElementById('btn-set-out'),
  chkLoopTrim: document.getElementById('chk-loop-trim'),
  btnZoomOut: document.getElementById('btn-zoom-out'),
  btnZoomReset: document.getElementById('btn-zoom-reset'),
  btnZoomIn: document.getElementById('btn-zoom-in'),
  timelineScroll: document.getElementById('timeline-scroll'),
  hoverTime: document.getElementById('hover-time'),

  btnResetCrop: document.getElementById('btn-reset-crop'),
  btnResetTrim: document.getElementById('btn-reset-trim'),
  presetChips: [...document.querySelectorAll('.preset-chip[data-aspect]')],

  inputX: document.getElementById('input-x'),
  inputY: document.getElementById('input-y'),
  inputW: document.getElementById('input-w'),
  inputH: document.getElementById('input-h'),

  inputTrimStart: document.getElementById('input-trim-start'),
  inputTrimEnd: document.getElementById('input-trim-end'),

  selectPreset: document.getElementById('select-preset'),
  selectFormat: document.getElementById('select-format'),
  audioOptions: document.getElementById('audio-options'),
  selectAudioFormat: document.getElementById('select-audio-format'),
  selectRateMode: document.getElementById('select-rate-mode'),
  crfField: document.getElementById('crf-field'),
  sizeField: document.getElementById('size-field'),
  inputVideoSize: document.getElementById('input-video-size'),
  transformOptions: document.getElementById('transform-options'),
  inputMaxDim: document.getElementById('input-max-dim'),
  inputSpeed: document.getElementById('input-speed'),
  inputFps: document.getElementById('input-fps'),
  orientOptions: document.getElementById('orient-options'),
  compatOptions: document.getElementById('compat-options'),
  tonemapRow: document.getElementById('tonemap-row'),
  chkWebSafe: document.getElementById('chk-web-safe'),
  chkTonemap: document.getElementById('chk-tonemap'),
  selectSubtitles: document.getElementById('select-subtitles'),
  loudnormRow: document.getElementById('loudnorm-row'),
  chkLoudnorm: document.getElementById('chk-loudnorm'),
  infoAdvanced: document.getElementById('info-advanced'),
  btnInfoMore: document.getElementById('btn-info-more'),
  selectRotate: document.getElementById('select-rotate'),
  chkFlipH: document.getElementById('chk-flip-h'),
  chkFlipV: document.getElementById('chk-flip-v'),
  sizeEstimate: document.getElementById('size-estimate'),
  btnMeasure: document.getElementById('btn-measure'),
  btnAddSegment: document.getElementById('btn-add-segment'),
  btnCutOut: document.getElementById('btn-cut-out'),
  btnRemoveSilence: document.getElementById('btn-remove-silence'),
  btnClearSegments: document.getElementById('btn-clear-segments'),
  segmentSummary: document.getElementById('segment-summary'),
  segmentList: document.getElementById('segment-list'),
  segmentLayer: document.getElementById('segment-layer'),
  btnSettings: document.getElementById('btn-settings'),
  themeDialog: document.getElementById('theme-dialog'),
  inputSeekStep: document.getElementById('input-seek-step'),
  shortcutSeekStep: document.getElementById('shortcut-seek-step'),
  btnThemeClose: document.getElementById('btn-theme-close'),
  btnShowShortcuts: document.getElementById('btn-show-shortcuts'),
  shortcutsDialog: document.getElementById('shortcuts-dialog'),
  btnShortcutsClose: document.getElementById('btn-shortcuts-close'),
  btnBatch: document.getElementById('btn-batch'),
  batchDialog: document.getElementById('batch-dialog'),
  batchPaths: document.getElementById('batch-paths'),
  batchList: document.getElementById('batch-list'),
  batchError: document.getElementById('batch-error'),
  btnBatchStart: document.getElementById('btn-batch-start'),
  btnBatchCancel: document.getElementById('btn-batch-cancel'),
  btnBatchClose: document.getElementById('btn-batch-close'),
  historyList: document.getElementById('history-list'),
  historyEmpty: document.getElementById('history-empty'),
  timelineTrack: document.getElementById('timeline-track'),
  timelineThumbs: document.getElementById('timeline-thumbs'),
  timelineWave: document.getElementById('timeline-wave'),
  gifOptions: document.getElementById('gif-options'),
  videoOptions: document.getElementById('video-options'),
  videoEncodeFields: document.getElementById('video-encode-fields'),
  chkStreamCopy: document.getElementById('chk-stream-copy'),
  selectX264Preset: document.getElementById('select-x264-preset'),
  webmOptions: document.getElementById('webm-options'),
  selectWebmRateMode: document.getElementById('select-webm-rate-mode'),
  webmSizeField: document.getElementById('webm-size-field'),
  webmCrfField: document.getElementById('webm-crf-field'),
  inputWebmSize: document.getElementById('input-webm-size'),
  inputWebmCrf: document.getElementById('input-webm-crf'),
  webmCrfValue: document.getElementById('webm-crf-value'),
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
  videos: [],
  keyframes: null,
  keyframePromise: null,
  previewOrient: false,
  undoStack: [],
  redoStack: [],
  restoringHistory: false,
  historyTimer: null,
  measured: null,
  outputAuto: true,
  outputCropped: false,
  outputToken: 0,
  usingProxy: false,
  usingFrameFallback: false,
  proxyPollTimer: null,
  commandTimer: null,
  activeJobId: null,
  exportEventSource: null,
  lastExportedPath: null,
  currentAspect: 'free',
  segments: [],
  presets: [],
  applyingPreset: false,
  thumbKey: null,
  canReveal: false,
  seekStepSeconds: 5,
  batchId: null,
  batchTimer: null,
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
    syncOutputName();
    scheduleHistoryPush();
    scheduleCommandPreview();
  },
  onAnnounce: announce,
});

const trimBar = new TrimBar({
  scrollEl: el.timelineScroll,
  track: document.getElementById('timeline-track'),
  dimLeft: document.getElementById('trim-dim-left'),
  dimRight: document.getElementById('trim-dim-right'),
  trimActiveSpan: document.getElementById('trim-active-span'),
  handleIn: document.getElementById('trim-handle-in'),
  handleOut: document.getElementById('trim-handle-out'),
  playheadMarker: document.getElementById('playhead-marker'),
  hoverGuide: document.getElementById('hover-guide'),
  hoverTimeEl: el.hoverTime,
  timeCurrentEl: document.getElementById('time-current'),
  timeDurationEl: document.getElementById('time-duration'),
  trimDurationEl: document.getElementById('trim-duration'),
  inputTrimStart: el.inputTrimStart,
  inputTrimEnd: el.inputTrimEnd,
  onSeek: seekTo,
  onTrimChange: () => {
    scheduleHistoryPush();
    scheduleCommandPreview();
  },
  onZoomChange: (zoom) => {
    el.btnZoomReset.textContent = `${zoom % 1 === 0 ? zoom : zoom.toFixed(1)}×`;
    el.btnZoomOut.disabled = !state.video || zoom <= 1;
    el.btnZoomIn.disabled = !state.video || zoom >= 20;
  },
});

// Undo / redo history for crop, trim and segments (debounced so a drag is one step).
function captureEditSnapshot() {
  return {
    crop: { ...cropOverlay.crop },
    trimStart: trimBar.trimStart,
    trimEnd: trimBar.trimEnd,
    segments: state.segments.map((s) => ({ ...s })),
  };
}

function snapshotsEqual(a, b) {
  return Boolean(a && b) && JSON.stringify(a) === JSON.stringify(b);
}

function pushHistoryNow() {
  if (!state.video || state.restoringHistory) return;
  const snap = captureEditSnapshot();
  const top = state.undoStack[state.undoStack.length - 1];
  if (snapshotsEqual(top, snap)) return;
  state.undoStack.push(snap);
  if (state.undoStack.length > 50) state.undoStack.shift();
  state.redoStack.length = 0;
}

function scheduleHistoryPush() {
  if (!state.video || state.restoringHistory) return;
  clearTimeout(state.historyTimer);
  state.historyTimer = setTimeout(pushHistoryNow, 250);
}

function applyEditSnapshot(snap) {
  state.restoringHistory = true;
  clearTimeout(state.historyTimer);
  try {
    cropOverlay.setCrop(snap.crop, { notify: true });
    trimBar.setTrim(snap.trimStart, snap.trimEnd, { notify: true });
    state.segments = snap.segments.map((s) => ({ ...s }));
    renderSegments();
  } finally {
    state.restoringHistory = false;
  }
}

function undoEdit() {
  if (!state.video) return;
  pushHistoryNow();
  if (state.undoStack.length < 2) return;
  const current = state.undoStack.pop();
  state.redoStack.push(current);
  applyEditSnapshot(state.undoStack[state.undoStack.length - 1]);
  announce('Undone');
}

function redoEdit() {
  if (!state.video || !state.redoStack.length) return;
  const next = state.redoStack.pop();
  state.undoStack.push(next);
  applyEditSnapshot(next);
  announce('Redone');
}

el.btnZoomOut.addEventListener('click', () => trimBar.setZoom(trimBar.zoom / 1.5));
el.btnZoomReset.addEventListener('click', () => trimBar.setZoom(1));
el.btnZoomIn.addEventListener('click', () => trimBar.setZoom(trimBar.zoom * 1.5));

// Clip-length pill: click to type a duration; the trim end moves to start + duration.
const clipPill = document.getElementById('trim-len-btn');
const clipValue = document.getElementById('trim-duration');
clipPill.addEventListener('click', () => {
  if (!state.video || clipPill.querySelector('input')) return;
  const input = document.createElement('input');
  input.type = 'number';
  input.step = 'any';
  input.className = 'clip-input';
  input.setAttribute('aria-label', 'Clip duration in seconds');
  input.value = Math.max(0, trimBar.trimEnd - trimBar.trimStart).toFixed(3);
  const sizeClipInput = () => {
    input.style.width = `${Math.max(8, input.value.length + 1)}ch`;
  };
  sizeClipInput();
  input.addEventListener('input', sizeClipInput);
  clipValue.hidden = true;
  clipValue.after(input);
  let done = false;
  const finish = (apply) => {
    if (done) return;
    done = true;
    const value = Number(input.value);
    input.remove();
    clipValue.hidden = false;
    if (apply && Number.isFinite(value) && value > 0) trimBar.setClipLength(value);
    clipPill.focus();
  };
  input.addEventListener('keydown', (event) => {
    event.stopPropagation();
    if (event.key === 'Enter') finish(true);
    else if (event.key === 'Escape') finish(false);
  });
  input.addEventListener('blur', () => finish(true));
  input.focus();
  input.select();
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

// Default output names follow the crop: `<name>_cropped` when cropping, `<name>_N` otherwise.
// Only auto-managed names are rewritten; once the user types in the field it is theirs.
function syncOrientationPreview() {
  const rot = Number(el.selectRotate.value) || 0;
  const fh = el.chkFlipH.checked;
  const fv = el.chkFlipV.checked;
  const format = el.selectFormat.value;
  const active = Boolean(state.video) && format !== 'audio' && !(format === 'video' && el.chkStreamCopy.checked) && (rot !== 0 || fh || fv);
  el.btnPreviewOrient.hidden = !active;
  if (!active) state.previewOrient = false;
  el.btnPreviewOrient.setAttribute('aria-pressed', String(state.previewOrient));
  el.btnPreviewOrient.textContent = state.previewOrient ? 'Exit orientation preview' : 'Preview orientation';
  el.cropSvg.hidden = state.previewOrient;

  let transform = '';
  if (state.previewOrient && state.video) {
    const { display_width: dw, display_height: dh } = state.video.metadata;
    const fitScale = rot === 90 || rot === 270 ? Math.min(dw / dh, dh / dw) : 1;
    const parts = [`scale(${fitScale})`];
    if (rot) parts.push(`rotate(${rot}deg)`);
    if (fh) parts.push('scaleX(-1)');
    if (fv) parts.push('scaleY(-1)');
    transform = parts.join(' ');
  }
  el.videoPlayer.style.transform = transform;
  el.frameFallback.style.transform = transform;
}

el.btnPreviewOrient.addEventListener('click', () => {
  state.previewOrient = !state.previewOrient;
  syncOrientationPreview();
});

function syncPlaybackRate() {
  const raw = el.selectFormat.value === 'gif'
    ? Number(el.inputGifSpeed.value) || 1
    : Number(el.inputSpeed.value) || 1;
  const rate = Math.max(0.25, Math.min(4, Number.isFinite(raw) && raw > 0 ? raw : 1));
  try {
    el.videoPlayer.playbackRate = rate;
  } catch {
    // ignore unsupported rate in some browsers
  }
}

function syncAudioUI() {
  const muted = el.videoPlayer.muted || el.videoPlayer.volume === 0;
  el.btnMute.classList.toggle('is-muted', muted);
  el.btnMute.setAttribute('aria-pressed', String(muted));
  el.btnMute.setAttribute('aria-label', muted ? 'Unmute preview' : 'Mute preview');
}

el.btnMute.addEventListener('click', () => {
  if (!state.video) return;
  el.videoPlayer.muted = !el.videoPlayer.muted;
  if (!el.videoPlayer.muted && el.videoPlayer.volume === 0) {
    el.videoPlayer.volume = 0.5;
    el.inputVolume.value = 50;
  }
  syncAudioUI();
});

el.inputVolume.addEventListener('input', () => {
  const vol = Math.max(0, Math.min(1, (Number(el.inputVolume.value) || 0) / 100));
  el.videoPlayer.volume = vol;
  el.videoPlayer.muted = vol === 0;
  syncAudioUI();
});

function isCropApplied(crop) {
  const m = state.video?.metadata;
  if (!m) return false;
  return crop.x > 0 || crop.y > 0 || crop.w < (m.display_width & ~1) || crop.h < (m.display_height & ~1);
}

// `force` re-asks the server even when the crop state is unchanged, e.g. after an export took
// the current name (`name_1.mp4` -> `name_2.mp4`).
async function syncOutputName({ force = false } = {}) {
  if (!state.video || !state.outputAuto) return;
  const cropped = isCropApplied(cropOverlay.crop);
  if (cropped === state.outputCropped && !force) return;
  state.outputCropped = cropped;
  const token = ++state.outputToken;
  const ext = (el.inputOutput.value.match(/\.[^./\\]+$/) ?? [extFor(el.selectFormat.value)])[0];
  try {
    const resp = await fetch(
      `/api/videos/${state.video.video_id}/output-suggestion?cropped=${cropped ? 1 : 0}&ext=${encodeURIComponent(ext)}`,
    );
    const data = await resp.json();
    if (!resp.ok || token !== state.outputToken || !state.outputAuto) return;
    el.inputOutput.value = data.output_path;
    autoResizeOutputPath();
    scheduleCommandPreview();
  } catch {
    // keep the current name
  }
}

el.inputOutput.addEventListener('input', () => {
  state.outputAuto = false;
});

async function refreshVideoList() {
  try {
    const resp = await fetch('/api/videos');
    if (!resp.ok) return;
    const data = await resp.json();
    state.videos = data.videos || [];
    el.selectVideo.hidden = state.videos.length < 2;
    if (state.videos.length >= 2) {
      el.selectVideo.replaceChildren(
        ...state.videos.map((v) => {
          const opt = document.createElement('option');
          opt.value = v.video_id;
          opt.textContent = v.metadata.filename;
          opt.selected = v.video_id === state.video?.video_id;
          return opt;
        }),
      );
    }
  } catch {
    // ignore transient list failures
  }
}

el.selectVideo.addEventListener('change', async () => {
  const id = el.selectVideo.value;
  if (!id || id === state.video?.video_id) return;
  try {
    const resp = await fetch(`/api/videos/${id}/select`, { method: 'POST' });
    const data = await resp.json();
    if (resp.ok && data.video) loadVideoEntry(data.video);
  } catch (err) {
    showResultError(err.message || String(err));
  }
});

function loadVideoEntry(entry) {
  clearInterval(state.proxyPollTimer);
  state.proxyPollTimer = null;
  state.video = entry;
  state.keyframes = null;
  state.keyframePromise = null;
  state.previewOrient = false;
  state.undoStack = [];
  state.redoStack = [];
  clearTimeout(state.historyTimer);
  state.outputAuto = true;
  state.outputCropped = false;
  state.outputToken += 1;
  el.tonemapRow.hidden = !entry.metadata.hdr;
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
  const outExt = extFor(el.selectFormat.value);
  if (outExt && el.selectFormat.value !== 'video') {
    el.inputOutput.value = entry.default_output_path.replace(/\.[^./\\]+$/, '') + outExt;
  }
  requestAnimationFrame(autoResizeOutputPath);
  // Uploads have no local path (the server hides the temp copy), so clear the field rather
  // than leave the previous video's path next to a different video.
  el.pathInput.value = entry.source_path ?? '';

  for (const control of [
    el.btnPlay,
    el.btnJumpBack,
    el.btnStepBack,
    el.btnStepFwd,
    el.btnJumpFwd,
    el.btnSetIn,
    el.btnSetOut,
    el.chkLoopTrim,
    el.btnMute,
    el.inputVolume,
    el.btnZoomOut,
    el.btnZoomReset,
    el.btnZoomIn,
    el.btnResetCrop,
    el.btnResetTrim,
    el.inputX,
    el.inputY,
    el.inputW,
    el.inputH,
    el.inputOutput,
    el.btnExport,
    el.btnAddSegment,
    el.btnCutOut,
    el.btnSnapshot,
    el.btnCenterCrop,
    el.btnDetectCrop,
  ]) {
    control.disabled = false;
  }
  el.btnRemoveSilence.disabled = !meta.has_audio;
  state.segments = [];
  renderSegments();
  loadTimelineVisuals(entry);

  state.restoringHistory = true;
  cropOverlay.setDimensions(meta.display_width, meta.display_height, true);
  trimBar.setDuration(meta.duration, meta.fps);
  state.restoringHistory = false;
  pushHistoryNow();
  fitStageFrame();
  syncFormatUI({ rewriteExtension: false });
  syncAudioUI();
  syncPlaybackRate();
  syncOrientationPreview();
  refreshVideoList();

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

// Settings that describe *how* to encode; shared by single exports and batch exports.
function buildOptionsPayload() {
  return {
    encoder: el.selectEncoder.value,
    crf: Number(el.inputCrf.value),
    preset: el.selectX264Preset.value,
    audio_mode: el.selectAudio.value,
    even_snap: true,
    overwrite: el.chkOverwrite.checked,
    output_format: el.selectFormat.value,
    gif_max_dimension: Number(el.inputGifDim.value) || 0,
    gif_fps: Number(el.inputGifFps.value) || 15,
    gif_speed: Number(el.inputGifSpeed.value) || 1,
    gif_denoise: el.selectGifDenoise.value,
    webm_target_kb: Math.max(1, Math.round((Number(el.inputWebmSize.value) || 4) * 1000)),
    webm_rate_mode: el.selectWebmRateMode.value,
    webm_crf: Number(el.inputWebmCrf.value),
    rate_mode: el.selectRateMode.value,
    stream_copy: el.chkStreamCopy.checked,
    video_target_kb: Math.max(1, Math.round((Number(el.inputVideoSize.value) || 8) * 1000)),
    audio_format: el.selectAudioFormat.value,
    max_dimension: Math.max(0, Math.round(Number(el.inputMaxDim.value) || 0)),
    speed: Number(el.inputSpeed.value) || 1,
    fps: Math.max(0, Number(el.inputFps.value) || 0),
    rotate: Number(el.selectRotate.value) || 0,
    flip_h: el.chkFlipH.checked,
    flip_v: el.chkFlipV.checked,
    web_safe: el.chkWebSafe.checked,
    tonemap: el.chkTonemap.checked,
    loudnorm: el.chkLoudnorm.checked,
    subtitle_mode: el.selectSubtitles.value,
  };
}

function buildExportPayload() {
  return {
    ...buildOptionsPayload(),
    video_id: state.video.video_id,
    crop: { ...cropOverlay.crop },
    trim: { start: trimBar.trimStart, end: trimBar.trimEnd },
    segments: state.segments.map((seg) => ({ ...seg })),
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
        renderSizeEstimate(data.estimated_kb, data.estimate_kind);
      } else if (data.error) {
        el.ffmpegCmd.textContent = `# ${data.error}`;
        renderSizeEstimate(null, null);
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
  if (el.videoPlayer.paused) return;
  if (state.segments.length > 0) {
    const inside = state.segments.some((s) => t >= s.start - 0.04 && t < s.end - 0.02);
    if (!inside) {
      const next = state.segments.find((s) => s.start > t - 0.02);
      if (next) {
        el.videoPlayer.currentTime = next.start;
      } else if (el.chkLoopTrim.checked) {
        el.videoPlayer.currentTime = state.segments[0].start;
      } else {
        el.videoPlayer.pause();
      }
    }
    return;
  }
  if (el.chkLoopTrim.checked && t >= trimBar.trimEnd) {
    el.videoPlayer.currentTime = trimBar.trimStart;
  }
});

function togglePlayback() {
  if (!state.video || state.usingFrameFallback) return;
  if (el.videoPlayer.paused) {
    if (state.segments.length > 0) {
      const t = el.videoPlayer.currentTime;
      const inOrBefore = state.segments.find((s) => t < s.end - 0.02);
      if (!inOrBefore) {
        el.videoPlayer.currentTime = state.segments[0].start;
      } else if (t < inOrBefore.start) {
        el.videoPlayer.currentTime = inOrBefore.start;
      }
    } else if (el.chkLoopTrim.checked && el.videoPlayer.currentTime >= trimBar.trimEnd) {
      el.videoPlayer.currentTime = trimBar.trimStart;
    }
    syncPlaybackRate();
    el.videoPlayer.play().catch(() => {});
  } else {
    el.videoPlayer.pause();
  }
}

el.btnPlay.addEventListener('click', togglePlayback);

el.btnJumpBack.addEventListener('click', () => {
  if (!state.video) return;
  seekTo(trimBar.currentTime - 1);
});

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

el.btnJumpFwd.addEventListener('click', () => {
  if (!state.video) return;
  seekTo(trimBar.currentTime + 1);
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
    ...(m.hdr ? [['Dynamic range', `HDR (${m.color_transfer || m.color_primaries})`]] : []),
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

function setInfoExpanded(expanded) {
  const form = document.getElementById('info-dialog-form');
  form.toggleAttribute('data-expanded', expanded);
  el.infoAdvanced.hidden = !expanded;
  el.btnInfoMore.textContent = expanded ? 'Show less' : 'Show more';
  el.btnInfoMore.setAttribute('aria-expanded', String(expanded));
}

async function renderAdvancedInfo() {
  const note = (text) => {
    const p = document.createElement('p');
    p.className = 'info-note md-typescale-body-medium';
    p.textContent = text;
    el.infoAdvanced.replaceChildren(p);
  };
  note('Reading stream details…');
  const videoId = state.video.video_id;
  try {
    const resp = await fetch(`/api/videos/${videoId}/report`);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Could not read stream details');
    if (state.video?.video_id !== videoId) return;
    el.infoAdvanced.replaceChildren(
      ...data.sections.map(({ title, rows }) => {
        const section = document.createElement('section');
        const heading = document.createElement('h3');
        heading.textContent = title;
        const list = document.createElement('dl');
        list.className = 'info-list';
        for (const [term, value] of rows) {
          const dt = document.createElement('dt');
          dt.textContent = term;
          const dd = document.createElement('dd');
          dd.textContent = value;
          list.append(dt, dd);
        }
        section.append(heading, list);
        return section;
      }),
    );
  } catch (err) {
    note(err.message);
  }
}

el.btnInfoMore.addEventListener('click', () => {
  const expanded = el.infoAdvanced.hidden;
  setInfoExpanded(expanded);
  if (expanded) renderAdvancedInfo();
});

el.btnInfo.addEventListener('click', () => {
  if (!state.video) return;
  renderVideoInfo(state.video);
  setInfoExpanded(false);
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

function formatSizeKb(kb) {
  return kb >= 1000 ? `${(kb / 1000).toFixed(1)} MB` : `${Math.max(1, Math.round(kb))} KB`;
}

// A measured estimate (sample encodes) is only valid for the settings it was taken with: it is
// keyed on the export payload minus the output path/overwrite, and drops out when that changes.
function estimateKey() {
  const { output_path: _path, overwrite: _over, ...rest } = buildExportPayload();
  return JSON.stringify(rest);
}

let lastFormulaEstimate = { kb: null, kind: null };

function renderSizeEstimate(kb, kind) {
  lastFormulaEstimate = { kb, kind };
  if (kb == null) {
    el.sizeEstimate.hidden = true;
    el.btnMeasure.hidden = true;
    return;
  }
  el.sizeEstimate.hidden = false;
  const measured = state.measured && state.measured.key === estimateKey() ? state.measured : null;
  const skipMeasure =
    kind === 'target' ||
    el.selectFormat.value === 'audio' ||
    (el.selectFormat.value === 'video' && el.chkStreamCopy.checked);
  el.btnMeasure.hidden = skipMeasure;
  if (kind === 'target') {
    el.sizeEstimate.textContent = `Target size: ${formatSizeKb(kb)}`;
  } else if (measured) {
    el.sizeEstimate.textContent = `Estimated size: ~${formatSizeKb(measured.kb)} (measured from ${measured.seconds.toFixed(0)} s of samples)`;
    el.btnMeasure.textContent = 'Re-measure';
  } else {
    el.sizeEstimate.textContent = `Estimated size: ~${formatSizeKb(kb)} (rough guess)`;
    el.btnMeasure.textContent = 'Measure';
  }
}

async function measureEstimate() {
  if (!state.video || el.btnMeasure.disabled) return;
  const key = estimateKey();
  const original = el.btnMeasure.textContent;
  let failure = '';
  el.btnMeasure.disabled = true;
  el.btnMeasure.textContent = 'Measuring…';
  el.sizeEstimate.textContent = 'Measuring with short sample encodes…';
  try {
    const resp = await fetch('/api/export/estimate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(buildExportPayload()),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Could not measure the size');
    if (data.estimate_kind === 'measured') {
      state.measured = { key, kb: data.estimated_kb, seconds: data.sampled_seconds };
    }
  } catch (err) {
    state.measured = null;
    failure = err.message;
    announce(err.message);
  } finally {
    el.btnMeasure.disabled = false;
    el.btnMeasure.textContent = original;
    renderSizeEstimate(lastFormulaEstimate.kb, lastFormulaEstimate.kind);
    if (failure) el.sizeEstimate.textContent = failure;
  }
}

el.btnMeasure.addEventListener('click', measureEstimate);

function extFor(format) {
  return format === 'audio' ? `.${el.selectAudioFormat.value}` : (FORMAT_EXT[format] ?? '.mp4');
}

// Show only the option groups that apply to the chosen format and keep the output extension in sync.
function syncFormatUI({ rewriteExtension = true } = {}) {
  const format = el.selectFormat.value;
  const streamCopy = format === 'video' && el.chkStreamCopy.checked;
  el.gifOptions.hidden = format !== 'gif';
  el.webmOptions.hidden = format !== 'webm';
  el.videoOptions.hidden = format !== 'video';
  el.videoEncodeFields.hidden = streamCopy;
  el.audioOptions.hidden = format !== 'audio';
  el.transformOptions.hidden = (format !== 'video' && format !== 'webm') || streamCopy;
  el.orientOptions.hidden = format === 'audio' || streamCopy;
  el.compatOptions.hidden = format !== 'video' && format !== 'webm';
  el.tonemapRow.hidden = !state.video?.metadata.hdr || streamCopy;
  el.selectSubtitles.hidden = format !== 'video' || !state.video?.metadata.has_subtitles;
  el.loudnormRow.hidden = format === 'gif' || (state.video && !state.video.metadata.has_audio) || el.selectAudio.value === 'mute';
  el.btnExportLabel.textContent = FORMAT_LABEL[format] ?? FORMAT_LABEL.video;

  const webmCrf = el.selectWebmRateMode.value === 'crf';
  el.webmSizeField.hidden = webmCrf;
  el.webmCrfField.hidden = !webmCrf;

  // Target-size MP4 and speed preset are libx264 only; hardware encoders fall back to CRF.
  const sizeOption = el.selectRateMode.querySelector('md-select-option[value="size"]');
  const isX264 = el.selectEncoder.value === 'libx264';
  el.selectX264Preset.hidden = !isX264;
  if (sizeOption) sizeOption.disabled = !isX264;
  if (!isX264 && el.selectRateMode.value === 'size') el.selectRateMode.value = 'crf';
  const sizeMode = el.selectRateMode.value === 'size';
  el.crfField.hidden = sizeMode;
  el.sizeField.hidden = !sizeMode;

  syncPlaybackRate();
  syncOrientationPreview();

  const current = el.inputOutput.value.trim();
  if (rewriteExtension && current) {
    el.inputOutput.value = current.replace(/\.[^./\\]+$/, '') + extFor(format);
    autoResizeOutputPath();
  }
}

// Any manual change to an export control means the preset no longer describes the settings.
function onExportControlChange() {
  if (!state.applyingPreset && el.selectPreset.value !== 'custom') el.selectPreset.value = 'custom';
  syncFormatUI({ rewriteExtension: false });
  scheduleCommandPreview();
}

for (const control of [
  el.selectEncoder,
  el.selectX264Preset,
  el.chkStreamCopy,
  el.selectWebmRateMode,
  el.selectAudio,
  el.selectRateMode,
  el.selectRotate,
  el.chkFlipH,
  el.chkFlipV,
  el.chkWebSafe,
  el.chkTonemap,
  el.selectSubtitles,
  el.chkLoudnorm,
  el.inputOutput,
  el.chkOverwrite,
  el.inputGifDim,
  el.inputGifFps,
  el.inputGifSpeed,
  el.selectGifDenoise,
]) {
  control.addEventListener('change', control === el.inputOutput ? scheduleCommandPreview : onExportControlChange);
}
el.inputWebmCrf.addEventListener('input', () => {
  el.webmCrfValue.textContent = String(el.inputWebmCrf.value);
  onExportControlChange();
});
for (const control of [
  el.inputGifDim,
  el.inputGifFps,
  el.inputGifSpeed,
  el.inputWebmSize,
  el.inputVideoSize,
  el.inputMaxDim,
  el.inputSpeed,
  el.inputFps,
]) {
  control.addEventListener('input', onExportControlChange);
}

el.selectFormat.addEventListener('change', () => {
  if (!state.applyingPreset) el.selectPreset.value = 'custom';
  syncFormatUI();
  scheduleCommandPreview();
});

el.selectAudioFormat.addEventListener('change', () => {
  if (!state.applyingPreset) el.selectPreset.value = 'custom';
  syncFormatUI();
  scheduleCommandPreview();
});

// Presets: each one is a map of export-payload keys to apply onto the controls.
function applyPreset(options) {
  state.applyingPreset = true;
  try {
    const set = (control, value) => {
      if (value !== undefined) control.value = String(value);
    };
    set(el.selectFormat, options.output_format);
    set(el.selectEncoder, options.encoder);
    set(el.selectRateMode, options.rate_mode);
    if (options.crf !== undefined) {
      el.inputCrf.value = options.crf;
      el.crfValue.textContent = String(options.crf);
    }
    if (options.video_target_kb !== undefined) set(el.inputVideoSize, options.video_target_kb / 1000);
    set(el.inputMaxDim, options.max_dimension);
    set(el.selectAudio, options.audio_mode);
    set(el.inputGifDim, options.gif_max_dimension);
    set(el.inputGifFps, options.gif_fps);
    set(el.selectGifDenoise, options.gif_denoise);
    syncFormatUI();
  } finally {
    state.applyingPreset = false;
  }
  scheduleCommandPreview();
}

el.selectPreset.addEventListener('change', () => {
  const preset = state.presets.find((p) => p.id === el.selectPreset.value);
  if (preset) applyPreset(preset.options);
});

function populatePresets(presets) {
  state.presets = presets;
  for (const preset of presets) {
    const opt = document.createElement('md-select-option');
    opt.value = preset.id;
    const headline = document.createElement('div');
    headline.slot = 'headline';
    headline.textContent = preset.label;
    opt.appendChild(headline);
    el.selectPreset.appendChild(opt);
  }
}

// Timeline lanes: thumbnail strip sized to the track so tiles keep the video's aspect ratio,
// and an audio waveform. Both are generated lazily by the server and cached per video.
const THUMB_HEIGHT = 36; // must match THUMB_HEIGHT in server.py and .timeline-thumbs in styles.css

function requestThumbnails() {
  const video = state.video;
  if (!video) return;
  const { display_width: dw, display_height: dh } = video.metadata;
  const baseWidth = el.timelineScroll?.clientWidth || el.timelineThumbs.clientWidth;
  if (!baseWidth) return;
  const ideal = baseWidth / (THUMB_HEIGHT * (dw / dh));
  // Bucket to multiples of 8 (capped at 64) so minor window resizes or timeline zoom reuse cache.
  const tiles = Math.max(8, Math.min(64, Math.ceil(ideal / 8) * 8));
  const key = `${video.video_id}:${tiles}`;
  if (state.thumbKey === key) return;
  state.thumbKey = key;
  // Placeholder tiles with the same width as the real ones pulse until the strip arrives.
  // Set on the track so the rail's tick marks line up with the tiles too.
  el.timelineTrack.style.setProperty('--tile-w', `${baseWidth / tiles}px`);
  el.timelineThumbs.classList.add('is-loading');
  const url = `/api/videos/${video.video_id}/timeline/thumbnails?tiles=${tiles}`;
  const img = new Image();
  const settle = () => {
    if (state.thumbKey === key) el.timelineThumbs.classList.remove('is-loading');
  };
  img.onload = () => {
    if (state.thumbKey === key) el.timelineThumbs.style.backgroundImage = `url("${url}")`;
    settle();
  };
  img.onerror = settle;
  img.src = url;
}

function loadTimelineVisuals(entry) {
  state.thumbKey = null;
  el.timelineThumbs.style.backgroundImage = '';
  el.timelineThumbs.classList.remove('is-loading');
  el.timelineWave.style.removeProperty('--wave-url');
  el.timelineWave.hidden = !entry.metadata.has_audio;
  requestThumbnails();
  if (entry.metadata.has_audio) {
    const url = `/api/videos/${entry.video_id}/timeline/waveform`;
    const img = new Image();
    img.onload = () => {
      if (state.video?.video_id === entry.video_id) el.timelineWave.style.setProperty('--wave-url', `url("${url}")`);
    };
    img.src = url;
  }
}

let thumbResizeTimer = null;
new ResizeObserver(() => {
  clearTimeout(thumbResizeTimer);
  thumbResizeTimer = setTimeout(requestThumbnails, 300);
}).observe(el.timelineTrack);

// Export history (this session's jobs, newest first)
async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    announce('Path copied');
  } catch {
    announce('Could not copy the path');
  }
}

async function revealPath(path) {
  await fetch('/api/reveal', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path }),
  });
}

function historyStatus(item) {
  if (item.status === 'completed') return item.output_size ? formatSizeKb(item.output_size / 1000) : 'Done';
  if (item.status === 'running') return `${Math.round(item.progress)}%`;
  if (item.status === 'failed') return 'Failed';
  if (item.status === 'cancelled') return 'Cancelled';
  return 'Queued';
}

function renderHistory(items) {
  el.historyEmpty.hidden = items.length > 0;
  el.historyList.replaceChildren(
    ...items.map((item) => {
      const li = document.createElement('li');
      li.className = `history-item is-${item.status}`;

      const name = document.createElement('span');
      name.className = 'history-name';
      name.textContent = item.output_path.split(/[\\/]/).pop();
      name.title = item.output_path;

      const meta = document.createElement('span');
      meta.className = 'history-meta tabular';
      const when = new Date(item.created_at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
      meta.textContent = `${historyStatus(item)} · ${when}`;
      if (item.status === 'failed' && item.error) meta.title = item.error;

      const actions = document.createElement('span');
      actions.className = 'history-actions';
      if (item.status === 'completed') {
        const copy = document.createElement('button');
        copy.type = 'button';
        copy.className = 'link-button';
        copy.textContent = 'Copy path';
        copy.addEventListener('click', () => copyText(item.output_path));
        actions.append(copy);
        if (state.canReveal) {
          const reveal = document.createElement('button');
          reveal.type = 'button';
          reveal.className = 'link-button';
          reveal.textContent = 'Reveal';
          reveal.addEventListener('click', () => revealPath(item.output_path));
          actions.append(reveal);
        }
      }
      li.append(name, meta, actions);
      return li;
    }),
  );
}

async function refreshHistory() {
  try {
    const resp = await fetch('/api/exports');
    renderHistory((await resp.json()).exports || []);
  } catch {
    // history is a convenience; ignore transient failures
  }
}

// Batch export: same settings for many files, crop expressed as percentages of each frame
function batchCropPercent() {
  if (!state.video) return { x: 0, y: 0, w: 100, h: 100 };
  const { display_width: dw, display_height: dh } = state.video.metadata;
  const { x, y, w, h } = cropOverlay.crop;
  return { x: (x / dw) * 100, y: (y / dh) * 100, w: (w / dw) * 100, h: (h / dh) * 100 };
}

function renderBatch(snapshot) {
  el.batchList.hidden = false;
  el.batchList.replaceChildren(
    ...snapshot.jobs.map((job) => {
      const li = document.createElement('li');
      li.className = `batch-item is-${job.status}`;
      const name = document.createElement('span');
      name.className = 'batch-name';
      name.textContent = job.label || job.output_path.split(/[\\/]/).pop();
      const status = document.createElement('span');
      status.className = 'batch-status tabular';
      const detail =
        job.status === 'running'
          ? `${Math.round(job.progress)}%`
          : job.status === 'failed'
            ? `Failed: ${job.error || 'unknown error'}`
            : job.status === 'completed'
              ? `Done${job.output_size ? ` (${formatSizeKb(job.output_size / 1000)})` : ''}`
              : job.status[0].toUpperCase() + job.status.slice(1);
      status.textContent = detail;
      li.append(name, status);
      return li;
    }),
  );
}

function setBatchRunning(running) {
  el.btnBatchStart.disabled = running;
  el.btnBatchCancel.hidden = !running;
  el.batchPaths.disabled = running;
}

async function pollBatch() {
  if (!state.batchId) return;
  try {
    const resp = await fetch(`/api/batch/${state.batchId}`);
    const snapshot = await resp.json();
    if (!resp.ok) throw new Error(snapshot.error || 'Batch lookup failed');
    renderBatch(snapshot);
    if (snapshot.done) {
      state.batchId = null;
      setBatchRunning(false);
      refreshHistory();
      const failed = snapshot.jobs.filter((job) => job.status === 'failed').length;
      announce(failed ? `Batch finished with ${failed} failed` : 'Batch finished');
      return;
    }
  } catch (err) {
    showBatchError(err.message || String(err));
    state.batchId = null;
    setBatchRunning(false);
    return;
  }
  state.batchTimer = setTimeout(pollBatch, 700);
}

function showBatchError(message) {
  el.batchError.hidden = !message;
  el.batchError.textContent = message || '';
}

el.btnBatch.addEventListener('click', () => {
  if (!state.batchId && !el.batchPaths.value.trim()) {
    const localPaths = state.videos.map((v) => v.source_path).filter(Boolean);
    if (localPaths.length) {
      el.batchPaths.value = localPaths.join('\n');
    } else if (state.video?.source_path) {
      el.batchPaths.value = state.video.source_path;
    }
  }
  el.batchDialog.show();
});

el.btnBatchClose.addEventListener('click', () => el.batchDialog.close());

el.btnBatchStart.addEventListener('click', async () => {
  showBatchError('');
  const paths = el.batchPaths.value.split('\n').map((line) => line.trim()).filter(Boolean);
  if (!paths.length) {
    showBatchError('Add at least one video path.');
    return;
  }
  setBatchRunning(true);
  try {
    const resp = await fetch('/api/batch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...buildOptionsPayload(), paths, crop_pct: batchCropPercent() }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Could not start the batch');
    state.batchId = data.batch_id;
    renderBatch(data);
    pollBatch();
  } catch (err) {
    showBatchError(err.message || String(err));
    setBatchRunning(false);
  }
});

el.btnBatchCancel.addEventListener('click', async () => {
  if (!state.batchId) return;
  await fetch(`/api/batch/${state.batchId}/cancel`, { method: 'POST' });
});

// Keep-segments: several ranges concatenated into one output. They override the single trim range.
function subtractRange(seg, cutStart, cutEnd) {
  if (cutEnd <= seg.start || cutStart >= seg.end) return [seg];
  const parts = [];
  if (cutStart > seg.start) parts.push({ start: seg.start, end: cutStart });
  if (cutEnd < seg.end) parts.push({ start: cutEnd, end: seg.end });
  return parts;
}

function setSegments(list) {
  const minLen = 0.05;
  state.segments = list
    .map((seg) => ({ start: Number(seg.start.toFixed(3)), end: Number(seg.end.toFixed(3)) }))
    .filter((seg) => seg.end - seg.start >= minLen)
    .sort((a, b) => a.start - b.start);
  renderSegments();
}

function renderSegments() {
  const duration = state.video?.metadata.duration || 0;
  const items = state.segments.map((seg, index) => {
    const li = document.createElement('li');
    li.className = 'segment-item';

    const load = document.createElement('button');
    load.type = 'button';
    load.className = 'segment-load tabular';
    load.textContent = `${formatTime(seg.start)} – ${formatTime(seg.end)}`;
    load.title = 'Load into the trim handles';
    load.addEventListener('click', () => {
      trimBar.setTrim(seg.start, seg.end, { notify: true });
      seekTo(seg.start);
    });

    const length = document.createElement('span');
    length.className = 'segment-len tabular';
    length.textContent = `${(seg.end - seg.start).toFixed(3)}s`;

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'segment-remove';
    remove.textContent = 'Remove';
    remove.setAttribute('aria-label', `Remove segment ${index + 1}`);
    remove.addEventListener('click', () => setSegments(state.segments.filter((_, i) => i !== index)));

    li.append(load, length, remove);
    return li;
  });
  el.segmentList.replaceChildren(...items);

  const total = state.segments.reduce((sum, seg) => sum + seg.end - seg.start, 0);
  el.segmentSummary.hidden = state.segments.length === 0;
  el.segmentSummary.textContent = `${state.segments.length} segment${state.segments.length === 1 ? '' : 's'}, ${total.toFixed(3)}s kept. Export uses these instead of the trim range.`;
  el.btnClearSegments.disabled = state.segments.length === 0;

  el.segmentLayer.replaceChildren(
    ...state.segments.map((seg) => {
      const block = document.createElement('div');
      block.className = 'segment-block';
      block.style.left = `${(seg.start / duration) * 100}%`;
      block.style.width = `${((seg.end - seg.start) / duration) * 100}%`;
      return block;
    }),
  );
  scheduleCommandPreview();
}

el.btnAddSegment.addEventListener('click', () => {
  if (!state.video) return;
  setSegments([...state.segments, { start: trimBar.trimStart, end: trimBar.trimEnd }]);
  pushHistoryNow();
});

el.btnCutOut.addEventListener('click', () => {
  if (!state.video) return;
  const base = state.segments.length ? state.segments : [{ start: 0, end: state.video.metadata.duration }];
  setSegments(base.flatMap((seg) => subtractRange(seg, trimBar.trimStart, trimBar.trimEnd)));
  pushHistoryNow();
});

el.btnRemoveSilence.addEventListener('click', async () => {
  if (!state.video || el.btnRemoveSilence.disabled) return;
  el.btnRemoveSilence.disabled = true;
  el.btnRemoveSilence.textContent = 'Scanning…';
  try {
    const resp = await fetch(`/api/videos/${state.video.video_id}/silencedetect`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Silence detection failed');
    if (data.segments?.length) {
      setSegments(data.segments);
      pushHistoryNow();
      announce(`Found ${data.segments.length} non-silent segments`);
    } else {
      el.exportResult.className = 'export-result';
      el.exportResult.textContent = 'No silent stretches detected.';
      announce('No silent stretches detected');
    }
  } catch (err) {
    showResultError(err.message || String(err));
  } finally {
    el.btnRemoveSilence.disabled = !state.video?.metadata.has_audio;
    el.btnRemoveSilence.textContent = 'Remove silence';
  }
});

el.btnClearSegments.addEventListener('click', () => {
  setSegments([]);
  pushHistoryNow();
});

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

// Export settings reset: the defaults are whatever the markup ships with, captured once at startup.
const EXPORT_KEEP_IDS = new Set(['input-output', 'chk-overwrite', 'btn-reset-export']);
const exportControls = [
  ...document.querySelectorAll(
    '#export-settings md-outlined-select[id], #export-settings md-outlined-text-field[id], #export-settings md-slider[id], #export-settings md-checkbox[id]',
  ),
].filter((control) => !EXPORT_KEEP_IDS.has(control.id));
const exportDefaults = new Map(
  exportControls.map((control) => [
    control,
    control.localName === 'md-checkbox' ? control.hasAttribute('checked') : control.getAttribute('value') ?? '',
  ]),
);

function resetExportSettings() {
  state.applyingPreset = true;
  try {
    for (const [control, value] of exportDefaults) {
      if (control.localName === 'md-checkbox') control.checked = value;
      else control.value = String(value);
    }
    el.crfValue.textContent = String(el.inputCrf.value);
    el.webmCrfValue.textContent = String(el.inputWebmCrf.value);
    el.selectPreset.value = 'custom';
    syncFormatUI();
  } finally {
    state.applyingPreset = false;
  }
  scheduleCommandPreview();
}

el.btnResetExport = document.getElementById('btn-reset-export');
el.btnResetExport.addEventListener('click', resetExportSettings);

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
  try {
    const resp = await fetch('/api/videos/open-path', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      showResultError(data.error || 'Failed to open path');
      return;
    }
    loadVideoEntry(data.video);
  } catch (err) {
    showResultError(err.message || 'Could not open path');
  }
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
  const largeNote = file.size > 500 * 1024 * 1024
    ? ` (${formatBytes(file.size)} — for local files, Open File… or pasting the path avoids copying)`
    : '';
  el.exportResult.textContent = `Uploading ${file.name}${largeNote}…`;
  const formData = new FormData();
  formData.append('file', file);
  try {
    const resp = await fetch('/api/videos/upload', {
      method: 'POST',
      body: formData,
    });
    const data = await resp.json();
    if (!resp.ok) {
      showResultError(data.error || 'Upload failed');
      return;
    }
    loadVideoEntry(data.video);
  } catch (err) {
    showResultError(err.message || 'Upload failed');
  }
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
function showSavedResult(prefix, outputPath, note = '') {
  const pathSpan = document.createElement('span');
  pathSpan.style.userSelect = 'all';
  pathSpan.textContent = outputPath;
  el.exportResult.replaceChildren(prefix, pathSpan, note);
  el.exportResult.className = 'export-result is-success';
  state.lastExportedPath = outputPath;
  el.btnReveal.hidden = false;
}

function showResultError(message) {
  el.exportResult.textContent = message;
  el.exportResult.className = 'export-result is-error';
}

function scrollInspectorToEnd() {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  document
    .querySelector('.inspector')
    ?.lastElementChild?.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'end' });
}

function formatEta(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return '';
  const total = Math.ceil(seconds);
  if (total < 60) return `~${total}s left`;
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `~${mins}m ${secs}s left`;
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
    refreshHistory();
    state.exportEventSource?.close();
    const es = new EventSource(`/api/export/${data.job_id}/progress`);
    state.exportEventSource = es;

    es.onmessage = (msg) => {
      const snap = JSON.parse(msg.data);
      const pct = Math.max(0, Math.min(100, snap.progress || 0));
      el.exportProgress.indeterminate = pct <= 0 && snap.status === 'running';
      el.exportProgress.value = pct / 100;
      el.exportPct.textContent = `${pct.toFixed(0)}%`;
      const etaNote = snap.eta_seconds ? `, ${formatEta(snap.eta_seconds)}` : '';
      const speedNote = snap.speed ? ` (${snap.speed}${etaNote})` : etaNote ? ` (${formatEta(snap.eta_seconds)})` : '';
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
        const sizeNote = snap.output_size ? ` (${formatSizeKb(snap.output_size / 1000)})` : '';
        showSavedResult('Saved: ', snap.output_path, sizeNote);
        syncOutputName({ force: true });
        refreshHistory();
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
        refreshHistory();
      }
    };

    es.onerror = () => {
      es.close();
      const wasActive = Boolean(state.activeJobId);
      state.activeJobId = null;
      el.btnExport.disabled = false;
      el.btnCancelExport.hidden = true;
      el.exportProgress.indeterminate = false;
      if (wasActive) {
        el.exportStatusText.textContent = 'Disconnected';
        showResultError('Lost connection while tracking export progress.');
      }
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

// Frame snapshot, centre, border detection
async function saveSnapshot() {
  if (!state.video || el.btnSnapshot.disabled) return;
  el.btnSnapshot.disabled = true;
  try {
    const resp = await fetch(`/api/videos/${state.video.video_id}/snapshot`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        t: trimBar.currentTime,
        crop: { ...cropOverlay.crop },
        format: 'png',
        rotate: Number(el.selectRotate.value) || 0,
        flip_h: el.chkFlipH.checked,
        flip_v: el.chkFlipV.checked,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Could not save frame');
    showSavedResult('Saved frame: ', data.output_path);
    announce('Frame saved');
  } catch (err) {
    showResultError(err.message || String(err));
  } finally {
    el.btnSnapshot.disabled = false;
    scrollInspectorToEnd();
  }
}

el.btnSnapshot.addEventListener('click', saveSnapshot);

el.btnCenterCrop.addEventListener('click', () => {
  if (!state.video) return;
  const { display_width: dw, display_height: dh } = state.video.metadata;
  const { w, h } = cropOverlay.crop;
  cropOverlay.setCrop(
    { x: Math.round((dw - w) / 2), y: Math.round((dh - h) / 2), w, h },
    { notify: true },
  );
  announce('Crop centred');
});

el.btnDetectCrop.addEventListener('click', async () => {
  if (!state.video) return;
  el.btnDetectCrop.disabled = true;
  el.btnDetectCrop.textContent = 'Detecting…';
  try {
    const resp = await fetch(`/api/videos/${state.video.video_id}/cropdetect`, { method: 'POST' });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Border detection failed');
    if (data.borders_found) {
      setActiveAspect('free');
      cropOverlay.setCrop(data.crop, { notify: true });
      announce('Black borders detected and cropped');
    } else {
      el.exportResult.className = 'export-result';
      el.exportResult.textContent = 'No black borders detected.';
      announce('No black borders detected');
    }
  } catch (err) {
    showResultError(err.message || String(err));
  } finally {
    el.btnDetectCrop.disabled = false;
    el.btnDetectCrop.textContent = 'Detect borders';
  }
});

// Appearance (mode + Material colour palette) and the shortcut reference
initThemeSettings({
  dialog: el.themeDialog,
  openButton: el.btnSettings,
  modeChips: [...document.querySelectorAll('#mode-chips md-filter-chip')],
  swatches: [...document.querySelectorAll('.theme-swatch')],
  announce,
});
el.btnThemeClose.addEventListener('click', () => el.themeDialog.close());

function applySeekStep(value) {
  if (!Number.isFinite(value) || value <= 0) return false;
  state.seekStepSeconds = value;
  el.shortcutSeekStep.textContent = String(value);
  return true;
}

el.inputSeekStep.addEventListener('input', () => {
  applySeekStep(Number(el.inputSeekStep.value));
});
el.inputSeekStep.addEventListener('change', () => {
  if (!applySeekStep(Number(el.inputSeekStep.value))) {
    el.inputSeekStep.value = String(state.seekStepSeconds);
  }
});
el.btnShortcutsClose.addEventListener('click', () => el.shortcutsDialog.close());
el.btnShowShortcuts.addEventListener('click', () => {
  el.themeDialog.close();
  el.shortcutsDialog.show();
});

async function ensureKeyframes() {
  if (!state.video) return [];
  if (state.keyframes) return state.keyframes;
  const videoId = state.video.video_id;
  if (!state.keyframePromise) {
    state.keyframePromise = fetch(`/api/videos/${videoId}/keyframes`)
      .then((r) => (r.ok ? r.json() : { keyframes: [] }))
      .then((d) => {
        if (state.video?.video_id === videoId) state.keyframes = d.keyframes || [];
        return d.keyframes || [];
      })
      .catch(() => [])
      .finally(() => {
        if (state.video?.video_id === videoId) state.keyframePromise = null;
      });
  }
  return state.keyframePromise;
}

async function jumpKeyframe(direction) {
  const frames = await ensureKeyframes();
  if (!frames.length || !state.video) return;
  const t = trimBar.currentTime;
  if (direction > 0) {
    const next = frames.find((k) => k > t + 0.05);
    if (next !== undefined) seekTo(next);
  } else {
    for (let i = frames.length - 1; i >= 0; i -= 1) {
      if (frames[i] < t - 0.05) {
        seekTo(frames[i]);
        break;
      }
    }
  }
}

// Global Keyboard Shortcuts (outside text inputs / Material fields)
document.addEventListener('keydown', (event) => {
  if (event.defaultPrevented) return;
  if (document.querySelector('md-dialog[open]')) return;
  const tag = event.target.tagName?.toLowerCase() || '';
  if (
    event.target.matches?.('input, select, textarea, md-outlined-text-field, md-outlined-select') ||
    (tag.startsWith('md-') && !tag.endsWith('-button')) ||
    event.target === el.cropBox ||
    event.target.closest?.('.trim-handle')
  ) {
    return;
  }
  if (event.key === '?') {
    el.shortcutsDialog.show();
    return;
  }
  if (!state.video) return;

  if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 'z') {
    event.preventDefault();
    if (event.shiftKey) redoEdit();
    else undoEdit();
    return;
  }

  if (event.code === 'Space') {
    event.preventDefault();
    togglePlayback();
  } else if (event.key === 'ArrowLeft' && !event.metaKey && !event.ctrlKey && !event.altKey) {
    event.preventDefault();
    if (event.shiftKey) jumpKeyframe(-1);
    else seekTo(trimBar.currentTime - state.seekStepSeconds);
  } else if (event.key === 'ArrowRight' && !event.metaKey && !event.ctrlKey && !event.altKey) {
    event.preventDefault();
    if (event.shiftKey) jumpKeyframe(1);
    else seekTo(trimBar.currentTime + state.seekStepSeconds);
  } else if (event.key === 'm' || event.key === 'M') {
    el.btnMute.click();
  } else if (event.key === 'Escape' && state.previewOrient) {
    state.previewOrient = false;
    syncOrientationPreview();
  } else if (event.key === 'i' || event.key === 'I') {
    trimBar.setTrim(trimBar.currentTime, trimBar.trimEnd, { notify: true });
  } else if (event.key === 'o' || event.key === 'O') {
    trimBar.setTrim(trimBar.trimStart, trimBar.currentTime, { notify: true });
  } else if (event.key === ',') {
    el.btnStepBack.click();
  } else if (event.key === '.') {
    el.btnStepFwd.click();
  } else if (event.key === 's' || event.key === 'S') {
    saveSnapshot();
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

    syncFormatUI({ rewriteExtension: false });

    try {
      const presetResp = await fetch('/api/presets');
      populatePresets((await presetResp.json()).presets || []);
    } catch (err) {
      console.error('Could not load presets:', err);
    }

    state.canReveal = Boolean(health.platform?.includes('darwin'));
    refreshHistory();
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
