# 5.5 `crop.static` Browser UI (`src/crop/static/`)

- **Source File(s)**: [`src/crop/static/index.html`](../src/crop/static/index.html), [`src/crop/static/styles.css`](../src/crop/static/styles.css), [`src/crop/static/app.js`](../src/crop/static/app.js), [`src/crop/static/crop_overlay.js`](../src/crop/static/crop_overlay.js), [`src/crop/static/trim_bar.js`](../src/crop/static/trim_bar.js)
- **CLI Entry Point**: Served statically by [`src/crop/server.py`](../src/crop/server.py) (`GET /` and `/static/*`) with no Node build pipeline required.
- **Architectural Role**: Delivers a dark-room Material Design 3 video editing interface built on `@material/web` (a vendored, self-hosted bundle at `static/vendor/material-web.js`) and a self-hosted `Material Symbols Outlined` subset. It coordinates an aspect-ratio-locked `<video>` / fallback `<img>` stage, an interactive SVG Pointer Events crop overlay, a unified NLE-style timeline with draggable In/Out trim brackets, collapsible `<details>` inspector accordions, live `ffmpeg` command preview, and SSE export progress.

## Execution Flow (`crop.static`)

```mermaid
flowchart TD
    Boot["DOM + Material Web Custom Elements Defined"] --> Init["init() fetches /api/health & /api/videos/current"]
    Init --> Load["loadVideoEntry(entry)"]
    Load --> Fit["fitStageFrame() via ResizeObserver locks stage-frame to display_width / display_height"]
    Load --> PlayCheck{"metadata.browser_playable?"}
    PlayCheck -- "true" --> NativeVideo["Bind videoPlayer.src = entry.stream_url"]
    PlayCheck -- "false (or video error)" --> Fallback["enterFallbackAndStartProxy() loads /frame & polls /proxy"]
    Fallback --> Ready["Proxy ready -> hot-swap videoPlayer.src preserving currentTime"]
    Fit --> Interact["Pointer Drag on CropOverlay / TrimBar / Preset Chips"]
    Interact --> Cmd["Debounced 90ms POST /api/export/command updates #ffmpeg-cmd"]
    Cmd --> Export["Click Export -> POST /api/export -> EventSource SSE updates md-linear-progress"]
```

1. **Bootstrap**: `app.js` waits for `customElements.whenDefined('md-outlined-text-field')` and `md-outlined-select` before calling `init()`, populating available encoders from `/api/health` and auto-loading `/api/videos/current`.
2. **Zero-Drift Stage Sizing**: `fitStageFrame()` (driven by `ResizeObserver` on `#stage-viewport`) computes exact CSS pixel dimensions matching `display_width / display_height` so the SVG overlay (`viewBox="0 0 W H"`) maps 1:1 to source video pixels with zero letterboxing mismatch.
3. **Interactive Cropping & Trimming**: `CropOverlay` handles pointer-captured draw, move, and 8-handle resize operations (including `Shift` for `1:1`/axis-lock and `Option`/`Alt` for center-anchored drawing/resizing), while `TrimBar` handles playhead scrubbing and In/Out bracket dragging on one shared track.
4. **Command Preview & Export**: Any geometry, trim, or encoding change debounces (`90 ms`) a `POST /api/export/command` call to refresh `#ffmpeg-cmd`. The `Format` select (`Video (MP4)`, `Animated GIF`, `WebM (VP9, two-pass)`) swaps the option group, the export button label and the output extension via `FORMAT_EXT`; WebM sends `webm_target_kb` (the MB field x 1000). Clicking Export triggers `POST /api/export` and attaches an `EventSource` to `/api/export/{job_id}/progress`; the status text shows `pass n/m` for multi-pass jobs. `scrollInspectorToEnd()` smooth-scrolls the aside to the bottom (instantly under `prefers-reduced-motion`) when an export starts and again on completion, and the completion line renders `snap.output_path` in a `user-select: all` span. The `.transport-bar` is a size container: below `840px` the wrapped `.trim-buttons` row drops its `margin-left: auto` and left-aligns.

## Data Models, Constants, & State

| Symbol | File | Type / Value | Architectural Purpose |
| :--- | :--- | :--- | :--- |
| `MIN_SIZE` | `crop_overlay.js` | `16` | Minimum crop box width/height in source pixels. |
| `el` | `app.js` | DOM element reference map | Cached references to topbar, stage, transport, inspector, and export controls. |
| `state` | `app.js` | Mutable UI state object | Tracks `video`, `usingProxy`, `usingFrameFallback`, `proxyPollTimer`, `commandTimer`, `activeJobId`, `exportEventSource`, `lastExportedPath`, `currentAspect`, and `frameFetchController`. |
| `copyTimers` / `lastCopyMessage` | `app.js` | `WeakMap` / `string` | Manages copy feedback timeout and VoiceOver duplicate-message `\u00A0` disambiguation. |
| `--md-sys-color-*` | `styles.css` | CSS custom properties on `:root` | Hand-tuned Material Design 3 dark tokens seeded around `rgb(159, 134, 255)` (`#9f86ff`) primary and `#121216` neutral surfaces: the default "Lavender / Dark" theme. Other palettes override these from `themes.css`. |
| `PALETTES` / `MODES` | `theme.js` | Arrays | Seven palettes (lavender, blue, teal, green, amber, coral, rose) and modes `system` / `light` / `dark`. Stored in `localStorage` key `crop.theme`. |

## Vendored assets (`static/vendor/`)

The UI makes no external network requests. `@material/web`, Roboto and the icon font are committed under `src/crop/static/vendor/` and served by the existing `/static` mount:

| File | Purpose |
| :--- | :--- |
| `material-web.entry.js` | Source entry: imports only the components the UI uses (filled/tonal/outlined/text buttons, icon-button, checkbox, chip-set, filter-chip, dialog, divider, icon, linear-progress, outlined-select, select-option, slider, outlined-text-field) plus the M3 typescale stylesheet. |
| `material-web.js` | Minified ESM bundle built from the entry (~270 KB, ~58 KB gzipped). Loaded by `index.html` with `<script type="module">` and `modulepreload`. |
| `fonts.css` | `@font-face` rules for the fonts below. |
| `fonts/roboto-latin.woff2` | Roboto variable font, latin subset (weights 100-900). |
| `fonts/material-symbols-outlined.woff2` | Material Symbols Outlined subset containing only `content_copy`, `content_cut`, `folder_open`, `info`, `keyboard_arrow_down`, `keyboard_arrow_right`, `settings`, `video_file`. |

There is no Node tooling in the repo: no `package.json`, lockfile or `node_modules`. The bundle is a committed build artifact, regenerated only when a component or icon is added or `@material/web` is upgraded.

**Rebuild the bundle** (run from a scratch directory outside the repo, so a stray `.pnp.cjs` in a parent directory cannot hijack module resolution):

```sh
B=$(mktemp -d) && cd "$B" && npm init -y >/dev/null && npm i @material/web esbuild
cp <repo>/src/crop/static/vendor/material-web.entry.js entry.js
./node_modules/.bin/esbuild entry.js --bundle --minify --format=esm --target=es2022 \
  --legal-comments=none --outfile=<repo>/src/crop/static/vendor/material-web.js
```

**Add or change an icon**: icons are a fixed subset. Fetch a new one from `https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:opsz,wght,FILL,GRAD@20..24,400,0,0&icon_names=<comma-separated, alphabetical>&display=block` (send a modern Chrome `User-Agent` to get `woff2`), download the `src: url(...)` file to `fonts/material-symbols-outlined.woff2`, and update the glyph list in `fonts.css` and above. Component internals (chip check mark, select arrow, checkbox tick) are inline SVG and need no icon font.

## Themes

`<html data-palette data-mode>` selects the colour set. `theme_boot.js` runs synchronously in `<head>` and applies the saved choice before first paint (no flash); `theme.js` (`initThemeSettings()`) drives the Appearance dialog opened by the settings icon button in the top bar: mode chips plus palette swatches. `System` follows `prefers-color-scheme` live. `index.html` declares `color-scheme: dark light` and `theme-color` follows the active surface colour.

`themes.css` is **generated**, never hand-edited: for each palette it holds a light and a dark `--md-sys-color-*` token set from Material You's TonalSpot scheme (the Lavender + Dark pair is the base set in `styles.css`), plus the `.theme-swatch` colours for the picker. Regenerate from a scratch directory outside the repo (same rule as the bundle):

```sh
B=$(mktemp -d) && cd "$B" && npm init -y >/dev/null && npm i @material/material-color-utilities esbuild
# gen-themes.mjs: for each seed, SchemeTonalSpot(Hct.fromInt(argbFromHex(seed)), isDark, 0) ->
#   MaterialDynamicColors roles -> `:root[data-palette][data-mode] { --md-sys-color-*: ... }`
./node_modules/.bin/esbuild gen-themes.mjs --bundle --platform=node --format=esm --outfile=gen.mjs
node gen.mjs > <repo>/src/crop/static/themes.css
```

(Node cannot import the package's extensionless ESM directly, hence the esbuild step.) To add a palette, add a seed to the generator, a swatch button in `index.html` and the id to `PALETTES` in `theme.js`; `tests/test_static_assets.py` fails if they disagree. Overlays that sit on the video (`.crop-pill`, `.proxy-banner`) intentionally stay dark in every theme; everything else must use tokens (`color-mix()` for translucency), never colour literals.

## Editing, timeline and workflow UI

- **Export settings**: preset select (`/api/presets`), format (Video / GIF / WebM / Audio only), rate mode (quality CRF or target size), max dimension, speed, fps, rotate and flip checkboxes. `syncFormatUI()` shows the option group for the chosen format; `buildOptionsPayload()` is the single place options are serialised. A live size estimate sits under the command preview; its **Measure** button (hidden for size targets and audio) calls `/api/export/estimate` and shows the measured figure until any export setting changes (`estimateKey()` is the payload minus output path/overwrite). After an export completes, an auto-managed output name is re-requested (`syncOutputName({ force: true })`) so `name_1.mp4` becomes `name_2.mp4`. A "Web-safe output" checkbox (and, only for HDR sources, "Tone-map HDR to SDR") sits under the orientation options for video/WebM. The section header has a Reset button (`resetExportSettings()`) that restores every export control to the value shipped in the markup, captured once at startup; the output path and the overwrite checkbox are left alone. The Info dialog has a Show more / Show less toggle that fetches `/api/videos/{id}/report` and renders the MediaInfo-style sections.
- **Segments**: `#btn-add-segment` keeps the current In/Out range, `#btn-cut-out` removes it from the kept set, Clear resets. `subtractRange()` / `setSegments()` / `renderSegments()` maintain the list and the translucent blocks in `#segment-layer`.
- **Trim precision**: all times display to the millisecond (`formatTime()` rounds to whole ms first). The `Clip: n.nnns` pill is a button: click it to type a duration and the trim end moves to `start + duration` (clamped to the clip; Enter/blur applies, Esc cancels) via `TrimBar.setClipLength()`.
- **Transport layout**: `.transport-controls` is `justify-content: space-between` over two groups (`.transport-main` and `.trim-buttons`). They sit left and right on one line, and when the trim buttons no longer fit they wrap to their own line, where `space-between` left-aligns a lone item. There is no width breakpoint or auto margin to keep in sync with the content.
- **Crop helpers**: Centre, Detect borders (`/cropdetect`), arrow-key nudging (Shift = 10 px) and Save frame (`S`, `/snapshot`).
- **Timeline lanes**: a thumbnail strip and an audio waveform behind the trim bar, requested at the current lane width (ResizeObserver, 300 ms debounce).
- **Recent exports**: `refreshHistory()` / `renderHistory()` list this session's jobs with copy-path and reveal actions.
- **Batch**: top-bar `Batch…` opens a dialog (`#batch-dialog`) taking one path per line; it posts to `/api/batch` with the current settings and crop expressed as percentages (`batchCropPercent()`), then polls `/api/batch/{id}`.
- **Shortcuts**: `?` opens the shortcut reference dialog (also linked from the Appearance dialog).

## Symbol & Function Inventory

| Symbol | File | Signature & Behavior |
| :--- | :--- | :--- |
| `parseAspectRatio` | `crop_overlay.js` | `(value) -> number \| null` — parses `"16:9"`, `"1:1"`, etc., or returns `null` for `"free"`. |
| `snapEven` | `crop_overlay.js` | `(value, minVal = 2) -> int` — rounds and masks `& ~1` for even dimensions. |
| `CropOverlay` | `crop_overlay.js` | Class managing `setDimensions()`, `reset()`, `setAspectRatio()`, `setCrop()`, `_clampCrop()`, `_render()`, `_fitRatioInBounds()`, `_applyPointerDrag()`, and `keydown`/`keyup` mid-drag `Shift`/`Alt` synchronization. |
| `formatTime` | `trim_bar.js` | `(seconds) -> string` — formats seconds as `MM:SS.cc`. |
| `TrimBar` | `trim_bar.js` | Class managing `setDuration()`, `resetTrim()`, `setCurrentTime()`, `setTrim()`, `_syncUI()`, `_clientXToTime()`, `_applyPointerTime()`, pointer-captured track/handle dragging, hover guide, and `Arrow`/`Home`/`End` handle stepping. |
| `autoResizeOutputPath` | `app.js` | Async helper waiting on `md-outlined-text-field.updateComplete` to adjust the shadow `<textarea>` height so long output paths wrap without clipping. |
| `fitStageFrame` | `app.js` | Computes container-fitted pixel size for `#stage-frame` preserving source display aspect ratio. |
| `enterFallbackAndStartProxy` / `startProxyPolling` | `app.js` | Switches to `/frame` JPEG preview and polls `/proxy?status=1` every `800 ms` until H.264 proxy MP4 is ready. |
| `renderVideoInfo` / `formatBytes` | `app.js` | Fills the `<dl>` in `<md-dialog id="info-dialog">` (file, location for local files only, container, size, duration, dimensions, rotation, fps, codecs, audio, playback mode) when the topbar `Info` button is clicked. |
| `loadVideoEntry` | `app.js` | Enables the topbar `Info` button (whose dialog is rendered by `renderVideoInfo`), sets the default output path, crop/trim bounds, and selects direct streaming or proxy fallback. |
| `applyAspectSelection` / `setActiveAspect` | `app.js` | Single-select coordinator for `<md-filter-chip>` presets using `queueMicrotask`; selection animation is `md-filter-chip`'s own M3 state layer (no page-level View Transition). |
| `init` | `app.js` | Fetches `/api/health` (populating available encoders and hiding macOS-only buttons off Darwin) and `/api/videos/current`. |

## UI Control & Interaction Mapping Matrix

| Control / Input | Web Component / Element | Event & Bound Handler / Behavior |
| :--- | :--- | :--- |
| Open File / Browse / Path / Window Drop | `md-filled-tonal-button`, `md-outlined-button`, `md-outlined-text-field`, `window` | Triggers `/api/videos/pick-local`, hidden `<input type="file">`, `/api/videos/open-path`, or `/api/videos/upload`. |
| SVG Crop Stage & 8 Handles | `#crop-svg`, `#crop-box`, `.handle` | Pointer capture draw/move/resize; `Shift` (`1:1` ratio or move axis-lock), `Option`/`Alt` (center-anchor), `Arrow` (`2px` / `Shift+Arrow` `10px`). |
| Aspect Ratio Chips | `md-chip-set` + `md-filter-chip` | Single-select ratios (`Free`, `16:9`, `9:16`, `1:1`, `4:5`, `4:3`, `21:9`). |
| Transport & Unified Timeline | `#timeline-track`, `#trim-handle-in`, `#trim-handle-out`, `md-checkbox` | Click/drag track to seek playhead; drag `[` / `]` brackets to trim with live frame preview; shortcuts `Space`, `I`, `O`, `,`, `.`. |
| Collapsible Inspector Sections | `<details open class="panel-section">` + `<summary>` | Uses Material Symbols `keyboard_arrow_down` / `keyboard_arrow_right`; `.section-action` clicks call `preventDefault()` on `<summary>` so `Reset` / `Copy` never toggle collapse. |
| Export Controls | `md-outlined-select`, `md-slider`, `md-outlined-text-field[type="textarea"]`, `md-linear-progress` | Updates `buildExportPayload()` (`even_snap: true` hardcoded) and drives `/api/export/command`, `/api/export`, SSE progress, and cancel. |

## Internal Mechanics, Error Handling, & Signal Contract

- **Material Web Constraint Validation Safety**: All numeric `<md-outlined-text-field type="number">` inputs specify `step="any"` and omit static `min`/`max` attributes, preventing Material Web's `ElementInternals.setValidity()` from throwing `TypeError` during synchronous `disabled`/`value` transitions on decimal durations.
- **Filter-Chip Single-Select Race Avoidance**: Clicking `<md-filter-chip>` triggers the element's internal toggle handler; `app.js` schedules `setActiveAspect()` via `queueMicrotask()` so single-select state deterministically overrides the internal toggle.
- **Progressive Enhancements & Motion Accessibility**: `@media (prefers-reduced-motion: reduce)` disables CSS transitions.
