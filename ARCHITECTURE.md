# Architecture Manual: `crop`

## 1. Executive Summary

`crop` is a local-first, interactive video cropping and trimming workstation built with Python 3.14 (`uv`), Starlette/Uvicorn, `ffmpeg`/`ffprobe`, and a Material Design 3 (`@material/web`) browser UI. Rather than binding to `ffplay` (which lacks native resize handles and timeline scrubbers) or depending on the unmaintained `kkroening/ffmpeg-python` wrapper, `crop` pairs a lightweight local ASGI media server with direct `ffmpeg`/`ffprobe` subprocess orchestration.

The user opens a video via the CLI (`uv run crop path/to/video.mp4`), a native macOS `osascript` file picker, a local path bar, or browser drag-and-drop. The browser displays an aspect-ratio-locked video stage with an SVG Pointer Events crop overlay (supporting Photoshop-style `Shift` and `Option`/`Alt` modifiers) and a unified NLE-style timeline with draggable In/Out trim brackets. Browser-playable MP4/WebM/MOV files stream zero-copy via HTTP `206 Partial Content` `Range` requests, while incompatible containers or codecs (e.g., MKV, ProRes, 10-bit HEVC) seamlessly fall back to on-demand `ffmpeg` JPEG frames and a background H.264 preview proxy while always exporting directly from the original full-quality source.

### Core Technologies & Tooling

| Technology | Version / Scope | Architectural Role |
| :--- | :--- | :--- |
| Python & `uv` / `uv_build` | Python `>=3.14`, `uv_build>=0.12.20` | Package runtime, virtual environment management, and PEP 517 build backend ([`pyproject.toml`](./pyproject.toml)). |
| `ffmpeg` & `ffprobe` | Local system binaries on `$PATH` | Media metadata/rotation probing, frame extraction, proxy transcoding, and crop/trim export ([`src/crop/ffmpeg/`](./src/crop/ffmpeg)). |
| Starlette & Uvicorn | `starlette>=0.46.0`, `uvicorn>=0.34.0` | Async ASGI HTTP server, HTTP `Range` media streaming, multipart upload handling, and SSE job progress ([`src/crop/server.py`](./src/crop/server.py)). |
| `python-multipart` | `>=0.0.20` | Streaming multipart form parser for browser drag-and-drop video uploads. |
| `@material/web` & Material Symbols | Vendored bundle (`static/vendor/`) | Material Design 3 web components, typescale, dark tokens, and `Material Symbols Outlined` icons ([`src/crop/static/index.html`](./src/crop/static/index.html)). |
| `pytest` & `httpx` | Dev group (`pytest>=8.3.0`, `httpx>=0.28.0`) | Unit and synthetic-video end-to-end integration test suite ([`tests/`](./tests)). |

### Module & Subsystem Matrix

| Subsystem / Module | Source File(s) | Module Documentation | Primary Responsibility | Underlying Engine |
| :--- | :--- | :--- | :--- | :--- |
| `crop` CLI | [`src/crop/__init__.py`](./src/crop/__init__.py) | [`docs/cli.md`](./docs/cli.md) | CLI parsing, binary preflight checks, port binding, browser launch, Uvicorn bootstrap | `argparse`, `socket`, `webbrowser`, `uvicorn` |
| `crop.ffmpeg` | [`src/crop/ffmpeg/__init__.py`](./src/crop/ffmpeg/__init__.py), [`probe.py`](./src/crop/ffmpeg/probe.py), [`command.py`](./src/crop/ffmpeg/command.py), [`runner.py`](./src/crop/ffmpeg/runner.py) | [`docs/ffmpeg.md`](./docs/ffmpeg.md) | `ffprobe` rotation normalization, pure `ffmpeg` argv builder, frame/proxy/export execution | `subprocess`, `asyncio.create_subprocess_exec`, `ffmpeg`, `ffprobe` |
| `crop.registry` | [`src/crop/registry.py`](./src/crop/registry.py) | [`docs/registry.md`](./docs/registry.md) | Opaque `video_id` session store, temp upload/cache lifecycle, safe output naming | `tempfile.TemporaryDirectory`, `pathlib.Path`, `uuid` |
| `crop.server` | [`src/crop/server.py`](./src/crop/server.py) | [`docs/server.md`](./docs/server.md) | HTTP `Range` media streaming, macOS `osascript`/Finder hooks, SSE progress API | `starlette`, `mimetypes`, `asyncio` |
| `crop.static` | [`index.html`](./src/crop/static/index.html), [`styles.css`](./src/crop/static/styles.css), [`app.js`](./src/crop/static/app.js), [`crop_overlay.js`](./src/crop/static/crop_overlay.js), [`trim_bar.js`](./src/crop/static/trim_bar.js) | [`docs/frontend.md`](./docs/frontend.md) | Material 3 UI, SVG crop box, unified timeline scrubber, proxy fallback, SSE client | HTML5 `<video>`, SVG Pointer Events, `@material/web`, `EventSource` |
| Automated Tests | [`tests/test_command.py`](./tests/test_command.py), [`tests/test_probe.py`](./tests/test_probe.py), [`tests/test_api_e2e.py`](./tests/test_api_e2e.py) | — | Unit verification for probe/command math and full `ffmpeg` export E2E checks | `pytest`, `starlette.testclient.TestClient`, `ffmpeg` `lavfi` |

---

## 2. Repository Layout

```mermaid
graph TD
    Root["crop (Repository Root)"]
    Root --> Pyproject["pyproject.toml (uv_build & dependencies)"]
    Root --> PyVer[".python-version (3.14)"]
    Root --> Lock["uv.lock (Locked dependency graph)"]
    Root --> SkillsLock["skills-lock.json (Installed agent skills)"]
    Root --> Readme["README.md"]
    Root --> GitIgnore[".gitignore"]
    Root --> Arch["ARCHITECTURE.md (This manual)"]

    Root --> DocsDir["docs/"]
    DocsDir --> DocCLI["cli.md"]
    DocsDir --> DocFF["ffmpeg.md"]
    DocsDir --> DocReg["registry.md"]
    DocsDir --> DocSrv["server.md"]
    DocsDir --> DocUI["frontend.md"]

    Root --> SrcDir["src/crop/"]
    SrcDir --> InitPy["__init__.py (CLI entry point)"]
    SrcDir --> RegPy["registry.py (Session video store)"]
    SrcDir --> SrvPy["server.py (Starlette ASGI app)"]

    SrcDir --> FFDir["ffmpeg/"]
    FFDir --> FFInit["__init__.py (Re-exports)"]
    FFDir --> FFProbe["probe.py (ffprobe metadata & rotation)"]
    FFDir --> FFCmd["command.py (argv builder & clamping)"]
    FFDir --> FFRun["runner.py (Frames, proxies, export jobs)"]

    SrcDir --> StaticDir["static/"]
    StaticDir --> Html["index.html (Material Web shell)"]
    StaticDir --> Css["styles.css (M3 dark tokens & layout)"]
    StaticDir --> AppJs["app.js (Controller & SSE client)"]
    StaticDir --> CropJs["crop_overlay.js (SVG Pointer Events)"]
    StaticDir --> TrimJs["trim_bar.js (Unified trim timeline)"]
    StaticDir --> ThemeJs["theme.js / theme_boot.js (Appearance settings)"]
    StaticDir --> ThemesCss["themes.css (Generated Material You palettes)"]
    StaticDir --> Vendor["vendor/ (bundled @material/web, self-hosted fonts)"]

    Root --> TestsDir["tests/"]
    TestsDir --> TestCmd["test_command.py"]
    TestsDir --> TestProbe["test_probe.py"]
    TestsDir --> TestE2E["test_api_e2e.py"]
    TestsDir --> TestStatic["test_static_assets.py"]
```

### Configuration & Workspace Files

| File | Purpose & Key Settings |
| :--- | :--- |
| [`pyproject.toml`](./pyproject.toml) | Defines `name = "crop"`, `requires-python = ">=3.14"`, runtime dependencies (`python-multipart`, `starlette`, `uvicorn`), `dev` dependency group (`httpx`, `pytest`), `[project.scripts]` entry `crop = "crop:main"`, and `uv_build` backend. |
| [`.python-version`](./.python-version) | Pins local Python interpreter version to `3.14`. |
| [`uv.lock`](./uv.lock) | Cross-platform resolved dependency lockfile managed by `uv`. |
| [`skills-lock.json`](./skills-lock.json) | Records locally installed `.agents/skills/` packages and upstream source hashes. |
| [`.gitignore`](./.gitignore) | Excludes `__pycache__/`, `*.py[oc]`, `build/`, `dist/`, `wheels/`, `*.egg-info`, and `.venv`. |
| [`README.md`](./README.md) | Install, usage and feature overview. |
| [`docs/`](./docs) | Standalone per-submodule technical manuals stitched into Section 5 of [`ARCHITECTURE.md`](./ARCHITECTURE.md). |

### Package & Namespace Wiring

`pyproject.toml` configures `uv_build` with standard `src/` layout discovery. Under `src/crop/`, [`src/crop/__init__.py`](./src/crop/__init__.py) serves both as the root package initializer and as the direct `main()` target bound by `[project.scripts]` (`crop = "crop:main"`), keeping CLI startup concise without an extra `cli.py` wrapper. Subpackages (`crop.ffmpeg`) separate low-level media processing from session state ([`registry.py`](./src/crop/registry.py)) and HTTP transport ([`server.py`](./src/crop/server.py)), while [`src/crop/static/`](./src/crop/static) lives inside the `crop` package directory so `uv_build` bundles all HTML/CSS/JS assets automatically and `server.py` locates them deterministically via `Path(__file__).resolve().parent / "static"`.

---

## 3. System Context

```mermaid
flowchart LR
    subgraph UserEnv["User Environment"]
        Shell["Terminal / uv run crop"]
        Browser["Web Browser (HTML5 Video, SVG, Material Web)"]
        FS[("Local Filesystem (Source Videos & Exports)")]
    end

    subgraph App["crop Python Process (127.0.0.1)"]
        CLI["src/crop/__init__.py (CLI & Uvicorn)"]
        Server["src/crop/server.py (Starlette ASGI)"]
        Registry["src/crop/registry.py (VideoRegistry & TempDir)"]
        FFmpegPkg["src/crop/ffmpeg/ (probe, command, runner)"]
    end

    subgraph OSBinaries["OS & Media Binaries"]
        FFprobe["ffprobe CLI"]
        FFmpeg["ffmpeg CLI (libx264 / VideoToolbox)"]
        MacOS["macOS osascript & open -R"]
    end

    Shell -->|"Invoke crop [video]"| CLI
    Browser <-->|"HTTP, Range 206, Multipart, SSE"| Server
    CLI --> Server
    Server --> Registry
    Server --> FFmpegPkg
    Registry <-->|"Read uploads / cache proxies"| FS
    FFmpegPkg -->|"Probe metadata"| FFprobe
    FFmpegPkg -->|"Frames, proxies, exports"| FFmpeg
    FFprobe -->|"Read headers"| FS
    FFmpeg -->|"Read source & write cropped output"| FS
    Server -->|"Native picker & Finder reveal (Darwin)"| MacOS
```

### Cross-Submodule & Cross-Layer Contract Matrix

| Layer / Module | Entry / Invocation | Core Engine | Configuration & Inputs | Staging / Output Strategy | Process & Signal Model | Shared vs Divergent Behavior |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `crop` CLI | `crop = "crop:main"` | `uvicorn.run()` | `argparse` flags (`video`, `--host`, `--port`, `--no-browser`) | No disk writes; validates `initial_video` synchronously before bind | Main thread runs Uvicorn; daemon thread opens browser | Uses synchronous `probe_video()` for fast terminal failure before event loop starts. |
| `crop.ffmpeg.probe` | `probe_video()` / `async_probe_video()` | `ffprobe -print_format json` | `Path` to video file | Read-only inspection | Sync `subprocess.run()` (CLI) vs `asyncio.create_subprocess_exec()` (ASGI) | Diverges into sync/async wrappers sharing pure `parse_probe_json()`. |
| `crop.ffmpeg.command` | `build_export_command()` | Pure Python `argv` builder | `CropSpec`, `TrimSpec`, `ExportOptions`, `VideoMetadata` fields | Deterministic `argv` & `shlex.join()` preview | Stateless pure functions (`0` I/O) | Always clamps to display space and forces even dimensions (`even_snap=True` default). |
| `crop.ffmpeg.runner` | `FFmpegRunner` methods | `ffmpeg` subprocesses | Source `Path`, timestamps, `argv` | Frames via `pipe:1`; proxies staged via `.tmp.mp4` -> atomic rename; exports written directly to target | Async subprocesses tracked per `job_id`; `cancel_export()` runs `terminate()` then `kill()` after `3.0 s` | Export writes directly to destination (deleting partial file on cancel), whereas proxies stage atomically in `cache_dir`. |
| `crop.registry` | `VideoRegistry` | In-memory dict + `TemporaryDirectory` | Local paths or uploaded filenames | Local files stay zero-copy on disk; uploads stored in `upload_dir` and deleted on shutdown | Lifespan-scoped cleanup via `cleanup()` | Defaults local exports to `source.parent` and upload exports to `~/Downloads`. |
| `crop.server` | `create_app()` | Starlette ASGI | JSON payloads, query params, HTTP `Range`, multipart `file` | Streams 64 KiB `Range` slices; streams 1 MiB upload chunks | Async routes + SSE `StreamingResponse` + Darwin-only `osascript`/`open` | Enforces source-overwrite protection (`400`) and conflict guard (`409` unless `overwrite=True`). |
| `crop.static` | `GET /` & `/static/*` | Browser DOM + `@material/web` | REST JSON, SSE snapshots, Pointer Events | In-memory UI state; sends `even_snap: true` explicitly | `ResizeObserver`, `queueMicrotask`, `EventSource` | Debounces `/api/export/command` (`90 ms`) and aborts superseded `/frame` fetches via `AbortController`. |

---

## 4. Execution Flow

### 4.1 Video Opening, Streaming, & Automatic Proxy Fallback

```mermaid
sequenceDiagram
    participant User as User / Browser
    participant Server as crop.server
    participant Reg as VideoRegistry
    participant Probe as async_probe_video()
    participant Run as FFmpegRunner

    alt CLI startup path
        Server->>Probe: async_probe_video(initial_video)
        Probe-->>Server: VideoMetadata
        Server->>Reg: register_local(metadata)
        User->>Server: GET /api/videos/current
    else UI path / picker / drag-drop
        User->>Server: POST open-path, pick-local, or upload
        Server->>Probe: async_probe_video(target_path)
        Probe-->>Server: VideoMetadata
        Server->>Reg: register_local() or register_upload()
    end
    Server-->>User: 200 JSON VideoEntry (with browser_playable flag)

    alt browser_playable is true
        User->>Server: GET /api/videos/{id}/stream (Range bytes=...)
        Server-->>User: 206 Partial Content stream
    else browser_playable is false or video error event fires
        User->>Server: GET /api/videos/{id}/frame?t=0.000
        Server->>Run: extract_frame(source, t)
        Run-->>Server: JPEG bytes
        Server-->>User: 200 image/jpeg
        User->>Server: POST /api/videos/{id}/proxy
        Server->>Run: start_proxy(id, source)
        loop Poll every 800ms
            User->>Server: GET /api/videos/{id}/proxy?status=1
            Server-->>User: generating or ready
        end
        User->>Server: GET /api/videos/{id}/proxy (Range)
        Server-->>User: 206 H.264 proxy MP4 stream
    end
```

1. **Registration & Metadata Probing**: Regardless of whether a video originates from CLI startup, the macOS native picker, local path entry, or drag-and-drop upload, `server.py` calls `async_probe_video()` to extract raw dimensions, display-matrix rotation, FPS, duration, codec/pixel-format compatibility, and `browser_playable`. Invalid uploads are unlinked immediately on `ProbeError`.
2. **Zero-Copy Streaming vs Fallback Activation**: When `browser_playable` is `true`, `<video>` reads directly from `/api/videos/{id}/stream` using HTTP `206 Partial Content` byte ranges. When `browser_playable` is `false` (or if `<video>` emits a runtime `error` event), `app.js` switches to `#frame-fallback` (`<img>`), requests `/frame?t=...` on scrub, and starts background proxy transcoding via `POST /api/videos/{id}/proxy`.
3. **Hot-Swap to Proxy**: While `proxy` reports `generating`, the user can immediately scrub frames and position the crop box. Once `GET /proxy?status=1` returns `ready`, `app.js` binds `<video>` to the H.264 proxy URL and restores the current playhead timestamp.

### 4.2 Interactive Crop, Trim, & Live Command Preview

```mermaid
flowchart LR
    Pointer["Pointer Down on SVG / Handle / Timeline"] --> Branch{"Target Element?"}
    Branch -- "#crop-svg / .handle / #crop-box" --> ModCheck["Read Shift (1:1 or Axis) & Alt (Center)"]
    ModCheck --> Clamp["CropOverlay._clampCrop() (Bounds & Mod-2 Snap)"]
    Clamp --> SyncInputs["Update X, Y, W, H fields & #crop-pill"]
    Branch -- "#timeline-track / #trim-handle-in / #trim-handle-out" --> TrimClamp["TrimBar.setTrim() or setCurrentTime()"]
    TrimClamp --> SeekVideo["Seek video / fallback frame to cut frame"]
    SyncInputs --> Debounce["90ms debounce -> POST /api/export/command"]
    SeekVideo --> Debounce
    Debounce --> Builder["command.py: build_export_commands(include_progress=false)"]
    Builder --> RenderCmd["Update #ffmpeg-cmd & Copy button target"]
```

1. **Coordinate Space Parity**: `#stage-viewport` `ResizeObserver` computes exact integer CSS pixels matching `display_width / display_height` on `#stage-frame`, so SVG coordinates (`0..display_width`, `0..display_height`) match `ffmpeg`'s post-auto-rotate crop filter space with zero letterbox drift.
2. **Photoshop Modifier State Machine**: During any `CropOverlay` drag, `pointermove` and window `keydown`/`keyup` update `modifiers.shift` (constraining draw/resize to `1:1` and move to horizontal/vertical axis) and `modifiers.alt` (anchoring draw/resize symmetrically around the center).
3. **Timeline Scrubbing & Trim Brackets**: Clicking or dragging `#timeline-track` scrubs `<video>` or `#frame-fallback`, while dragging `#trim-handle-in` / `#trim-handle-out` updates `trimStart`/`trimEnd` (`minGap = 0.05 s`) and previews the active cut frame live.
4. **Live Command Synchronization**: All geometry, trim, encoder, CRF, audio, and output-path changes debounce (`90 ms`) a `POST /api/export/command` call, ensuring `#ffmpeg-cmd` always reflects the exact shell-quoted `ffmpeg` invocation.

### 4.3 Export Execution, SSE Progress, & Cancellation

```mermaid
sequenceDiagram
    participant UI as Browser UI
    participant Server as crop.server
    participant Cmd as command.py
    participant Run as FFmpegRunner
    participant FF as ffmpeg Subprocess

    UI->>Server: POST /api/export (crop, trim, encoder, output_path, overwrite)
    Server->>Server: Validate source != output and check existing file conflict (409)
    Server->>Cmd: build_export_commands(include_progress=true)
    Cmd-->>Server: argv list(s) with -progress pipe:1 -nostats
    Server->>Run: start_export(video_id, output_path, argvs, target_duration)
    Server-->>UI: 202 ExportJob snapshot (job_id)

    UI->>Server: GET /api/export/{job_id}/progress (EventSource)
    loop Until completed, failed, or cancelled
        FF-->>Run: stdout progress key=value lines
        Run-->>Server: iter_progress(job_id)
        Server-->>UI: SSE data JSON (progress %, speed, status)
        opt User clicks Cancel
            UI->>Server: POST /api/export/{job_id}/cancel
            Server->>Run: cancel_export(job_id)
            Run->>FF: terminate() -> wait 3s -> kill()
            Run->>Run: Delete partial output_path
        end
    end
```

1. **Conflict & Source Guard**: `POST /api/export` resolves `output_path` relative to `entry.default_output_path.parent` if non-absolute, rejects paths equal to `meta.path` (`400`), and rejects existing destinations unless `overwrite=True` (`409`).
2. **Progress Streaming**: `FFmpegRunner` spawns `ffmpeg` with `-progress pipe:1 -nostats` against the **original source file** (never any proxy), computes percentage from `out_time_us / target_duration`, and emits snapshots over Server-Sent Events (`text/event-stream`).
3. **Completion or Cancellation**: On exit code `0`, `progress` is clamped to `100.0`, status becomes `completed`, and the UI reveals `Reveal in Finder` on macOS. Clicking `Cancel` terminates `ffmpeg` and unlinks any partial output artifact.

---

## 5. Core Components

<!-- BEGIN INCLUDE: docs/cli.md -->
### 5.1 `crop` CLI Entry Point (`src/crop/__init__.py`)

- **Source File(s)**: [`src/crop/__init__.py`](./src/crop/__init__.py)
- **CLI Entry Point**: `crop = "crop:main"` (defined under `[project.scripts]` in [`pyproject.toml`](./pyproject.toml))
- **Architectural Role**: Provides the top-level command-line executable installed by `uv_build`. It parses optional CLI arguments, performs preflight checks for `ffmpeg` and `ffprobe` on `$PATH`, optionally validates an initial local video with `probe_video()`, binds an available TCP port on the loopback (or user-specified) interface, spawns a daemon thread to launch the user's default browser once the socket accepts connections, and hands execution over to `uvicorn.run()`.

#### Execution Flow (`crop` CLI)

```mermaid
sequenceDiagram
    participant User as User Shell
    participant CLI as crop:main()
    participant Probe as probe_video()
    participant Sock as TCP Socket Probe
    participant Thread as Browser Launcher Thread
    participant Uvicorn as uvicorn.run(app)

    User->>CLI: uv run crop [video] [--host] [--port] [--no-browser]
    CLI->>CLI: build_parser().parse_args(argv)
    CLI->>CLI: shutil.which('ffmpeg') and shutil.which('ffprobe')
    alt Missing required binary
        CLI-->>User: Write missing tool error to stderr, return 1
    else Binaries available
        opt Positional video argument provided
            CLI->>Probe: probe_video(candidate)
            alt ProbeError raised
                Probe-->>CLI: ProbeError
                CLI-->>User: Write probe error to stderr, return 1
            else Valid video metadata
                Probe-->>CLI: VideoMetadata
            end
        end
        CLI->>Sock: _find_open_port(args.host, args.port)
        Sock-->>CLI: Bound port integer
        CLI-->>User: Print serving URL to stdout
        opt --no-browser is False
            CLI->>Thread: Start daemon _open_browser_when_ready()
        end
        CLI->>Uvicorn: create_app(initial_video) then uvicorn.run()
        Thread->>Sock: Poll connect_ex((host, port)) every 80ms up to 5s
        Sock-->>Thread: Connection ready (0)
        Thread->>User: webbrowser.open(url)
    end
```

1. **Argument Parsing**: `main()` constructs the `argparse.ArgumentParser` via `build_parser()` and parses `argv` (defaulting to `sys.argv[1:]` when `None`).
2. **Binary Preflight Verification**: `shutil.which()` verifies that both `ffmpeg` and `ffprobe` are discoverable on `$PATH`; if either is missing, `main()` prints an actionable diagnostic message to `sys.stderr` and exits with status `1`.
3. **Eager Initial Video Validation**: When a positional `video` path is supplied, `main()` resolves `expanduser().resolve()` and invokes synchronous `probe_video()` before starting the HTTP server, catching `ProbeError` early so invalid paths or non-video files fail fast on the terminal rather than mid-startup inside ASGI lifespan.
4. **Port Negotiation & Browser Launch**: `_find_open_port()` attempts to bind `(host, preferred)` (default `127.0.0.1:8765`) and falls back to ephemeral port `0` if the preferred port is occupied. Unless `--no-browser` is passed, a daemon `threading.Thread` polls `sock.connect_ex()` every `80 ms` (up to `5.0 s`) so `webbrowser.open()` fires only after Uvicorn is listening.
5. **ASGI Server Lifecycle**: `create_app(initial_video=initial_video)` constructs the Starlette app, and `uvicorn.run(app, host=args.host, port=port, log_level="warning")` serves requests until `SIGINT` / `SIGTERM`.

#### Data Models, Constants, & State

`src/crop/__init__.py` defines no module-level constants or classes. Configuration state lives ephemerally in the `argparse.Namespace` returned by `build_parser().parse_args(argv)` and is passed explicitly into `_find_open_port()`, `_open_browser_when_ready()`, and `create_app()`.

#### Symbol & Function Inventory

| Symbol | Signature & Return Type | Detailed Behavior & Side Effects |
| :--- | :--- | :--- |
| `_find_open_port` | `(host: str, preferred: int) -> int` | Probes `(host, preferred)` and then `(host, 0)` with `SO_REUSEADDR` to select an available TCP port; returns `preferred` if neither bind succeeds. |
| `_open_browser_when_ready` | `(host: str, port: int, url: str) -> None` | Polls `socket.connect_ex((host, port))` in `80 ms` intervals up to a `5.0 s` deadline, then calls `webbrowser.open(url)`. |
| `build_parser` | `() -> argparse.ArgumentParser` | Declares positional `video` (`Path`, optional) and `--host`, `--port`, `--no-browser` options for `prog="crop"`. |
| `main` | `(argv: Sequence[str] \| None = None) -> int` | Orchestrates binary checks, synchronous `probe_video()` validation, port selection, optional browser launch thread, `create_app()`, and `uvicorn.run()`. Returns `0` on clean exit or `1` on preflight error. |

#### CLI Flag & Option Mapping Matrix

| CLI Argument / Flag | `argparse` Config (`type`, `nargs`, `default`, `action`) | Downstream Behavior & Mapping |
| :--- | :--- | :--- |
| `video` | Positional, `nargs="?"`, `type=Path`, `default=None` | Expanded/resolved and passed to `probe_video()`; forwarded as `initial_video` to `create_app()`. |
| `--host` | `default="127.0.0.1"` | Bind interface passed to `_find_open_port()` and `uvicorn.run()`. |
| `--port` | `type=int`, `default=8765` | Preferred listening port; auto-falls back to an OS-assigned ephemeral port if occupied. |
| `--no-browser` | `action="store_true"` | Suppresses spawning the `_open_browser_when_ready` daemon thread (useful for headless testing or remote SSH forwarding). |

#### Internal Mechanics, Error Handling, & Signal Contract

- **Dual-Phase Probing**: `main()` runs synchronous `probe_video()` prior to `uvicorn.run()`, and `create_app()`'s `lifespan` runs `async_probe_video()` inside the event loop to register the `VideoEntry` in `VideoRegistry`. Doing synchronous validation upfront prevents Uvicorn from binding a socket and printing a serving URL for a nonexistent file.
- **Port Fallback Trade-off**: Closing the probe socket inside `_find_open_port()` immediately before `uvicorn.run()` introduces a tiny theoretical TOCTOU window on busy hosts, mitigated by `SO_REUSEADDR` and loopback binding.
- **Stream & Exit-Code Contract**:
  - `stdout`: Prints `"Serving video cropper at http://<host>:<port>"`.
  - `stderr`: Prints preflight errors (`"Error: Required tool(s) not found on PATH: ..."` or `ProbeError` details).
  - Exit Codes: `0` (clean server shutdown), `1` (missing `ffmpeg`/`ffprobe` or invalid positional `video` argument).
<!-- END INCLUDE: docs/cli.md -->

---

<!-- BEGIN INCLUDE: docs/ffmpeg.md -->
### 5.2 `crop.ffmpeg` Subpackage (`src/crop/ffmpeg/`)

- **Source File(s)**: [`src/crop/ffmpeg/__init__.py`](./src/crop/ffmpeg/__init__.py), [`src/crop/ffmpeg/probe.py`](./src/crop/ffmpeg/probe.py), [`src/crop/ffmpeg/command.py`](./src/crop/ffmpeg/command.py), [`src/crop/ffmpeg/runner.py`](./src/crop/ffmpeg/runner.py)
- **CLI Entry Point**: Consumed internally by [`src/crop/__init__.py`](./src/crop/__init__.py) and [`src/crop/server.py`](./src/crop/server.py); no direct script entry point.
- **Architectural Role**: Encapsulates all media inspection, pure `ffmpeg` argument-vector construction, frame/proxy generation, and background export execution. Rather than wrapping the unmaintained `kkroening/ffmpeg-python` library, the package executes `ffprobe` and `ffmpeg` directly via `subprocess` and `asyncio.create_subprocess_exec`, guaranteeing 1:1 parity between the previewed shell command and the executed encode, real-time `-progress pipe:1` parsing, and clean subprocess termination.

#### Execution Flow (`crop.ffmpeg`)

```mermaid
sequenceDiagram
    participant Caller as server.py / cli
    participant Probe as probe.py
    participant Cmd as command.py
    participant Run as runner.py
    participant FF as ffmpeg / ffprobe

    Caller->>Probe: async_probe_video(path)
    Probe->>FF: ffprobe -v error -print_format json -show_format -show_streams
    FF-->>Probe: JSON streams + format
    Probe->>Probe: parse_probe_json() — resolve rotation and browser_playable
    Probe-->>Caller: VideoMetadata

    Caller->>Cmd: build_export_commands(source, output, crop, trim, options)
    Cmd->>Cmd: normalize_crop() + normalize_trim() + codec flags
    Cmd-->>Caller: 1 argv list (2 for WebM) + format_commands(argvs)

    Caller->>Run: start_export(video_id, output_path, argvs, target_duration)
    Run->>FF: create_subprocess_exec(*argv with -progress pipe:1)
    loop While stdout emits key=value lines
        FF-->>Run: out_time_us, fps, speed, progress
        Run->>Run: _apply_progress_kv() -> job.notify() to SSE queues
    end
    FF-->>Run: Exit code 0 or non-zero
    Run-->>Caller: ExportJob terminal snapshot (completed, failed, or cancelled)
```

1. **Metadata Normalization (`probe.py`)**: `probe_video()` / `async_probe_video()` invoke `ffprobe` with `-print_format json -show_format -show_streams` and pass the parsed JSON to `parse_probe_json()`. Display-matrix rotation (`90` / `270` degrees) swaps `raw_width` and `raw_height` into `display_width` and `display_height`, while `browser_playable` flags non-HTML5 containers/codecs for proxy fallback.
2. **Pure Command Construction (`command.py`)**: `build_export_command()` (video/GIF; raises for WebM) validates `ExportOptions`, clamps `CropSpec` via `normalize_crop()` (enforcing even dimensions for 4:2:0 codecs), normalizes `TrimSpec` via `normalize_trim()`, and assembles the ordered `ffmpeg` `argv` list. `build_export_commands()` is the entry point the server uses: it returns one argv for video/GIF and two (`build_webm_commands()`: analysis pass, then encode pass) for WebM.
3. **Async Execution & Progress Streaming (`runner.py`)**: `FFmpegRunner.start_export()` registers an `ExportJob` and launches `_run_export_job()` as an `asyncio` task that runs each argv sequentially via `_run_pass()` (two-pass WebM stops at the first failing pass). Progress is scaled across passes (`(pass_index + fraction) / pass_count`) and snapshots carry `pass_index`/`pass_count`. It parses `key=value` lines from `-progress pipe:1` until `progress=end`, pushes updates to non-blocking `asyncio.Queue` subscribers, and exposes `cancel_export()` (`terminate()` with `3.0 s` timeout before `kill()`).

#### Data Models, Constants, & State

| Symbol | Module | Type / Value | Architectural Purpose |
| :--- | :--- | :--- | :--- |
| `BROWSER_VIDEO_CONTAINERS` | `probe.py` | `frozenset({".mp4", ".m4v", ".mov", ".webm"})` | Extensions eligible for direct `<video>` Range streaming. |
| `MP4_COMPAT_CODECS` | `probe.py` | `frozenset({"h264", "av1"})` | Video codecs playable in MP4/MOV `<video>` without transcoding. |
| `WEBM_COMPAT_CODECS` | `probe.py` | `frozenset({"vp8", "vp9", "av1"})` | Video codecs playable in WebM containers. |
| `BROWSER_8BIT_PIX_FMTS` | `probe.py` | `frozenset({"yuv420p", "yuvj420p", "nv12"})` | 8-bit 4:2:0 pixel formats supported across major browsers. |
| `BROWSER_AUDIO_CODECS` | `probe.py` | `frozenset({"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le"})` | Audio streams that do not break native `<video>` playback. |
| `ProbeError` | `probe.py` | `class ProbeError(RuntimeError)` | Raised on missing files, invalid `ffprobe` exit/JSON, or audio-only inputs. |
| `VideoMetadata` | `probe.py` | Frozen dataclass (`slots=True`) | Holds `path`, `filename`, `size_bytes`, `container_format`, `duration`, `raw_width`, `raw_height`, `rotation`, `display_width`, `display_height`, `fps`, `video_codec`, `pix_fmt`, `has_audio`, `audio_codec`, `browser_playable`, `hdr`, `color_transfer`, `color_primaries`. |
| `EncoderName` / `VALID_ENCODERS` | `command.py` | `Literal["libx264", "h264_videotoolbox", "hevc_videotoolbox"]` | Supported output video encoders. |
| `AudioMode` / `VALID_AUDIO_MODES` | `command.py` | `Literal["copy", "aac", "mute"]` | Supported output audio handling strategies. |
| `VALID_PRESETS` | `command.py` | `frozenset` of 9 x264 speed presets | Whitelisted `-preset` values (`ultrafast` through `veryslow`). |
| `CropSpec` | `command.py` | Frozen dataclass `(x: int, y: int, w: int, h: int)` | Display-oriented crop rectangle in pixels. |
| `TrimSpec` | `command.py` | Frozen dataclass `(start: float, end: float)` | Trim interval in seconds. |
| `ExportOptions` | `command.py` | Frozen dataclass (`encoder="libx264"`, `crf=18`, `preset="medium"`, `audio_mode="copy"`, `even_snap=True`, `overwrite=False`, `output_format="video"`, `gif_max_dimension=480`, `gif_fps=15`, `gif_speed=1`, `gif_denoise="off"`, `webm_target_kb=4000`) | Validated encoding options (`__post_init__` checks encoder, audio mode, preset, `0 <= crf <= 51`, format, GIF ranges, and `1 <= webm_target_kb`). |
| `JobStatus` | `runner.py` | `Literal["queued", "running", "completed", "failed", "cancelled"]` | Export lifecycle state machine states. |
| `ExportJob` | `runner.py` | Dataclass (`slots=True`) | Tracks `job_id`, `video_id`, `output_path`, `command`, `target_duration`, progress telemetry (`progress`, `fps`, `speed`, `out_time`), `process`, and `_subscribers` SSE queues. |

##### Export engine additions

All of this lives in the pure `command.py` and is shared by `/api/export/command`, `/api/export` and `/api/batch`.

| Feature | `ExportOptions` / helper | Behaviour |
| :--- | :--- | :--- |
| Presets | `EXPORT_PRESETS` (`GET /api/presets`) | Discord 10 MB / 50 MB, Slack GIF, WhatsApp, X/Twitter: bundles of format, size target, max dimension and fps. The UI applies them to the form; they are editable defaults, not enforced limits. |
| Size-targeted MP4 | `rate_mode="size"`, `video_target_kb` | libx264 only. `build_x264_size_commands()` derives the video bitrate from the target size and output duration (AAC 128k reserved) and returns two passes via the shared `_two_pass_commands()`. |
| Scale | `max_dimension` | Downscale-only `scale` (even-snapped cap, `-2` on the other side). Never upscales. |
| Speed / fps | `speed`, `fps` | `setpts=PTS/speed` then `fps`; audio gets an `atempo` chain (each stage 0.5-2.0). Speed forces an AAC re-encode even when audio is `copy`. `-t` moves before `-i` when speed is not 1. |
| Rotate / flip | `rotate`, `flip_h`, `flip_v` | Applied **after** `crop` so crop coordinates stay in the displayed frame; output-only (the preview is not rotated). |
| Multiple segments | `normalize_segments()`, `resolve_cut()`, `_concat_graph()` | Segments are clamped, sorted and merged; a segment list covering the whole clip collapses to none. Exports use `trim`/`atrim` + `concat` in a filtergraph and no `-ss`/`-t`. |
| Audio only | `output_format="audio"`, `audio_format` (`mp3`, `m4a`, `opus`) | `-vn` with `libmp3lame` / `aac` / `libopus`; the suffix is forced from the format (`forced_output_suffix()`). |
| Size estimate | `estimate_output_size_kb()`, `export_output_duration()` | Exact for size targets; a rough guess otherwise: CRF video scales the source bitrate by crop area, downscale cap, fps, speed, encoder and x264 preset; GIF by pixels × fps; audio by its fixed bitrate. Returned by the preview endpoint as `estimated_kb` / `estimate_kind`. |
| Web-safe output | `web_safe` (default on), `_web_output_args()` | Video and WebM only. `-map_metadata -1 -map_chapters -1 -sn -dn`, `+bitexact` (no encoder/library tags), `-max_muxing_queue_size 1024`, `-profile:v high` for H.264, and stereo 48 kHz AAC whenever audio is re-encoded (`_aac_args()`). Platforms such as Discord and X reject some embedded subtitle/data tracks and odd metadata atoms. |
| HDR to SDR | `tonemap` (default on), `source_hdr`, `HDR_TONEMAP_FILTERS` | `source_hdr` comes from the probe (`is_hdr_stream()`: PQ/HLG transfer, or BT.2020 primaries without an SDR transfer). The video chain gains `zscale` linearise, float RGB, BT.709 primaries, Hable `tonemap`, limited-range BT.709, `yuv420p`, `sidedata=mode=delete` right after `crop`, and the output is tagged `-colorspace/-color_primaries/-color_trc bt709 -color_range tv`. Not applied to GIF or audio. Needs ffmpeg built with libzimg (`zscale`). |
| Full-frame crop | `crop_is_full_frame()`, `_Context.crop_active` | A crop covering the whole frame emits no `crop=` stage (and no `-vf` at all when nothing else is filtering), for video, WebM and GIF. |
| Measured estimate | `plan_estimate_samples()`, `build_estimate_command()`, `measured_size_kb()` | Test-encodes three 2 s windows (centred at 15/50/85 % of the kept footage, inside the kept segments; clips of about 7 s or less are encoded whole) with the real settings, then extrapolates to the full output (`extrapolate_size_kb()`). Two corrections, both read from container packets via `ffprobe` (no decoding): delta frames are extrapolated per frame while keyframes are added back at the realistic count (one per 250 frames), because a 2 s sample holds a whole keyframe; and the source's overall bitrate (input file size / duration) is compared with its bitrate inside the sampled windows, scaling the result by that ratio to the power 0.25 (clamped) so unrepresentative samples are pulled back. Intra-only output (GIF) skips the keyframe model, and a clip that was sampled whole returns its real size. Speed is accounted for. Checked on a 1080p 21 s clip over five settings, the error is -3 to -5 % (plain extrapolation was +9 to +56 %). Size targets, WebM and audio-only are exact or fixed and are not measured. |
| Crop as percent | `crop_from_percent()` | Used by batch export to resolve a crop box against each file's own dimensions. |
| Snapshot | `build_snapshot_command()` | Single cropped PNG frame (`-frames:v 1`), seeked before `-i`. |
| Border detection | `build_cropdetect_command()`, `parse_cropdetect_output()` | `cropdetect` over three sample windows (15/50/80%); the last `crop=` per window is merged into a bounding box. |
| Timeline images | `build_thumbnail_strip_command()`, `build_waveform_command()` | Thumbnail strip: one fast-seeked input per tile joined with `hstack`. Waveform: `showwavespic`, white on black (tinted in CSS with a luminance mask). |

`FFmpegRunner` also owns the batch queue (`Batch`, `BatchItem`, `start_batch()`, `cancel_batch()`: sequential, one failure does not stop the rest), `build_artifact()` (shared, shielded task writing a temp file then atomic `replace()` for timeline images), `run_command()`, and `recent_jobs()` for the history panel. `ExportJob` snapshots carry `pass_index`, `pass_count`, `output_size`, `label` and `created_at`. `shutdown()` cancels batch tasks and artifact tasks before running jobs.

#### Symbol & Function Inventory

| Symbol | Module | Signature & Return Type | Detailed Behavior & Side Effects |
| :--- | :--- | :--- | :--- |
| `_parse_fps` | `probe.py` | `(rate_str: str \| None) -> float` | Parses rational frame rates (e.g., `"30000/1001"`) via `fractions.Fraction`; returns `0.0` on invalid or zero denominators. |
| `_extract_rotation` | `probe.py` | `(video_stream: dict[str, Any]) -> int` | Reads clockwise rotation (`% 360`) from `side_data_list` (`"Display Matrix"`) with fallback to `tags.rotate`. |
| `_is_browser_playable` | `probe.py` | `(suffix: str, video_codec: str, pix_fmt: str, has_audio: bool, audio_codec: str \| None) -> bool` | Checks extension + codec + 8-bit `pix_fmt` + audio codec compatibility to decide direct playback vs proxy fallback. |
| `parse_probe_json` | `probe.py` | `(payload: dict[str, Any], path: Path) -> VideoMetadata` | Pure parser mapping `ffprobe` JSON to `VideoMetadata`; swaps `display_width`/`display_height` for `90`/`270` rotations and defaults unknown FPS to `30.0`. |
| `probe_video` | `probe.py` | `(path: Path) -> VideoMetadata` | Synchronous `subprocess.run()` wrapper around `ffprobe` used by CLI startup and tests. |
| `async_probe_video` | `probe.py` | `async (path: Path) -> VideoMetadata` | Non-blocking `asyncio.create_subprocess_exec()` wrapper used by Starlette routes and lifespan. |
| `is_hdr_stream` | `probe.py` | `(video_stream: dict) -> bool` | PQ (`smpte2084`) or HLG (`arib-std-b67`) transfer, or BT.2020 primaries without an SDR transfer tag. Sets `VideoMetadata.hdr`. |
| `async_probe_payload` | `probe.py` | `async (path) -> dict` | Raw `ffprobe` JSON with `-show_chapters` for the detailed info report. |
| `build_media_report` | `probe.py` | `(payload, display_name, size_bytes=0) -> list[dict]` | Pure MediaInfo-style report: `General`, `Video`, `Audio`, `Text`, `Other`, `Menu` sections of `[label, value]` rows. |
| `PacketStats`, `packet_probe_args`, `parse_packet_stats`, `async_packet_stats` | `probe.py` | `(path, *, start=None, length=None)` | Packet sizes and keyframe flags per stream (whole file or one window), read without decoding; used by the measured size estimate. |
| `_snap_even_down` | `command.py` | `(value: int, minimum: int = 2) -> int` | Masks `value & ~1` and clamps at `minimum` to satisfy `yuv420p` even-dimension constraints. |
| `normalize_crop` | `command.py` | `(crop: CropSpec, frame_width: int, frame_height: int, *, even_snap: bool = True) -> CropSpec` | Clamps `x`, `y`, `w`, `h` within `[0..frame_width, 0..frame_height]` and snaps `w`/`h` to even multiples when `even_snap` is true. |
| `normalize_trim` | `command.py` | `(trim: TrimSpec \| None, duration: float) -> TrimSpec \| None` | Clamps `[start, end]` to `[0, duration]`, rejects ranges `< 0.05 s`, and returns `None` when spanning the entire clip (`start <= 0.005` and `abs(duration - end) <= 0.02`). |
| `_videotoolbox_quality` | `command.py` | `(crf: int) -> int` | Maps CRF `0..51` to VideoToolbox `-q:v` `25..95` (`round(100 - crf * 1.9)`). |
| `build_export_command` | `command.py` | `(source: Path, output: Path, *, frame_width: int, frame_height: int, duration: float, has_audio: bool, crop: CropSpec, trim: TrimSpec \| None = None, options: ExportOptions \| None = None, include_progress: bool = False) -> list[str]` | Builds complete `ffmpeg` argument list with `-y`/`-n`, optional `-progress pipe:1 -nostats`, `-ss` before `-i`, `-t`, `-vf crop=...`, encoder flags, audio handling, and `+faststart`. |
| `format_command` | `command.py` | `(argv: list[str]) -> str` | POSIX shell-quotes `argv` using `shlex.join()`. |
| `build_export_commands` | `command.py` | `(source, output, *, frame_width, frame_height, duration, has_audio, crop, trim=None, options=None, include_progress=False, passlog_prefix="ffmpeg2pass") -> list[list[str]]` | Dispatches on `options.output_format`: returns `[build_export_command(...)]` for video/GIF or `build_webm_commands(...)` for WebM. |
| `build_webm_commands` | `command.py` | same keyword arguments as above | Returns `[pass1, pass2]` for two-pass VP9/Opus WebM (see `output_format = "webm"` below). Raises `ValueError` if the target size is too small for the clip. |
| `calculate_webm_video_bitrate` | `command.py` | `(clip_duration: float, target_kb: int, keep_audio: bool) -> int` | Video kbps for the target size, reserving `WEBM_AUDIO_KBPS` (64) when audio is kept. |
| `format_commands` | `command.py` | `(argvs: list[list[str]]) -> str` | Newline-joins `shlex.join()` of each argv for the preview and `ExportJob.command`. |
| `detect_available_encoders` | `runner.py` | `() -> list[str]` | Runs `ffmpeg -encoders` and returns detected subset of `["libx264", "h264_videotoolbox", "hevc_videotoolbox"]`. |
| `FFmpegRunner.extract_frame` | `runner.py` | `async (source: Path, timestamp: float, max_width: int = 1280) -> bytes` | Extracts a single MJPEG frame (`-q:v 3`) via `pipe:1`; retries at `0.0 s` if seeking past EOF yields empty output. |
| `FFmpegRunner.start_proxy` / `get_proxy_status` / `_build_proxy` | `runner.py` | `start_proxy(video_id: str, source: Path) -> dict[str, Any]` | Deduplicates background H.264/AAC MP4 proxy generation (capped at `1280px` width, preferring `h264_videotoolbox` if available) into `cache_dir` via atomic `.tmp.mp4` rename. |
| `FFmpegRunner.start_export` / `_run_export_job` | `runner.py` | `start_export(video_id: str, output_path: Path, argvs: list[list[str]], target_duration: float, *, passlog_prefix: Path \| None = None) -> ExportJob` | Launches async export subprocess, parses `out_time_us`/`out_time_ms`/`fps`/`speed`/`progress`, drains `stderr`, and updates job state. |
| `FFmpegRunner.cancel_export` / `iter_progress` / `shutdown` | `runner.py` | `async` lifecycle methods | Terminates running `ffmpeg` exports (removing partial output files), streams SSE snapshots, and cleans up all active tasks on server shutdown. |

#### CLI Flag & Option Mapping Matrix

| `ExportOptions` / `CropSpec` / `TrimSpec` Field | Valid Values / Default | Mapped `ffmpeg` CLI Arguments |
| :--- | :--- | :--- |
| `options.overwrite` | `bool` (default `False`) | `-y` when `True`, `-n` when `False`. |
| `include_progress` | `bool` (default `False`) | `-progress pipe:1 -nostats` when `True` (set on `/api/export`, omitted on `/api/export/command`). |
| `trim.start` / `trim.end` | `float` seconds (optional) | `-ss <start:.3f>` placed before `-i`, plus `-t <end - start:.3f>` after `-i` (omitted when spanning full video). |
| `crop` (`x`, `y`, `w`, `h`) | Clamped even `int` pixels | `-vf crop=<w>:<h>:<x>:<y>`. |
| `options.encoder == "libx264"` | `crf=18`, `preset="medium"` | `-c:v libx264 -crf <crf> -preset <preset> -pix_fmt yuv420p`. |
| `options.encoder == "h264_videotoolbox"` | `crf` mapped to `-q:v` | `-c:v h264_videotoolbox -q:v <25..95> -allow_sw 1 -pix_fmt yuv420p`. |
| `options.encoder == "hevc_videotoolbox"` | `crf` mapped to `-q:v` | `-c:v hevc_videotoolbox -q:v <25..95> -allow_sw 1 -tag:v hvc1 -pix_fmt yuv420p`. |
| `options.output_format` | `"video"` (default), `"gif"` | `"gif"` emits `-filter_complex` from `build_gif_filter_complex()` (`crop`, optional `hqdn3d` (`gif_denoise` light/strong, before `fps`), `setpts=PTS/speed`, `fps`, `scale` longer side to `gif_max_dimension` (0 = keep), `palettegen` (`reserve_transparent=0`) / `paletteuse`), `-map [out] -loop 0`; no encoder, audio or `-movflags` flags. `-t` is placed BEFORE `-i` so it bounds the input span (it would otherwise cover `speed` x the trim). The server forces a `.gif` suffix and divides the progress target duration by `gif_speed`. |
| `options.output_format = "webm"` | two-pass VP9 + Opus | `build_webm_commands()` returns `[pass1, pass2]`; `build_export_commands()` dispatches and returns 1 argv (video/gif) or 2 (webm), and is what the server calls. Video bitrate = `webm_target_kb*8 / clip_duration` minus 64 kbps when audio is kept (`ValueError` if non-positive). Both passes share `-nostdin`, `-ss`/`-i`/`-t`, `crop`, `-c:v libvpx-vp9 -b:v <N>k -row-mt 1 -pix_fmt yuv420p`; pass 1 adds `-pass:v 1 -passlogfile <prefix> -an -f null /dev/null` (always `-y`), pass 2 adds `-pass:v 2` plus `-c:a libopus -b:a 64k` (or `-an` when muted/no audio; `copy` and `aac` both mean Opus). `-pass:v` (not `-pass`) is required or pass 2 looks for an audio stats log. The server forces `.webm`, puts the passlog in `cache_dir` (`<id>_2pass`) and the runner deletes it afterwards. Jobs expose `pass_index`/`pass_count`; progress is scaled across passes and the preview shows both commands newline-separated. |
| `options.audio_mode` | `"copy"` (default), `"aac"`, `"mute"` | `-an` if `not has_audio` or `"mute"`; `-c:a copy` for `"copy"`; `-c:a aac -b:a 192k` for `"aac"`. |
| `output.suffix` | `.mp4`, `.mov`, `.m4v` | Appends `-movflags +faststart` for progressive web playback. |

#### Internal Mechanics, Error Handling, & Signal Contract

- **Rotation-Aware Display Coordinates**: `ffmpeg` automatically applies display-matrix rotation before evaluating `-vf` filters by default. `parse_probe_json()` mirrors this by swapping `display_width` and `display_height` whenever `rotation in (90, 270)`, guaranteeing browser SVG pixel coordinates align 1:1 with `-vf crop=w:h:x:y`.
- **MKV vs WebM Container Disambiguation**: `ffprobe` reports `format_name="matroska,webm"` for both `.mkv` and `.webm` files. `_is_browser_playable()` checks `path.suffix.lower()` alongside codec and 8-bit `pix_fmt` so `.mkv` files properly trigger proxy fallback rather than failing inside `<video>`.
- **Backpressure-Safe SSE Queues**: `ExportJob.notify()` caps each subscriber queue at `maxsize=64` and evicts the oldest snapshot if a slow client lags behind `ffmpeg`'s progress cadence, preventing memory leaks during long encodes.
- **Process Cleanup**: `cancel_export()` deletes any partially written `output_path` after `terminate()`/`kill()` completes, and `shutdown()` cancels all pending proxy tasks and active export jobs on server exit.
<!-- END INCLUDE: docs/ffmpeg.md -->

---

<!-- BEGIN INCLUDE: docs/registry.md -->
### 5.3 `crop.registry` Module (`src/crop/registry.py`)

- **Source File(s)**: [`src/crop/registry.py`](./src/crop/registry.py)
- **CLI Entry Point**: Instantiated inside `create_app()` in [`src/crop/server.py`](./src/crop/server.py).
- **Architectural Role**: Provides session-scoped state management for all opened and uploaded videos. It isolates browser clients behind opaque 12-character hex `video_id` handles (preventing arbitrary filesystem path traversal on `/stream`, `/frame`, and `/proxy` endpoints), provisions and cleans up a `TemporaryDirectory` for browser uploads and transcoded proxies, and computes collision-free default output file paths.

#### Execution Flow (`crop.registry`)

```mermaid
flowchart TD
    Start["Video Opened via CLI / Picker / Upload"] --> Branch{"Source Kind?"}
    Branch -- "Local Path or osascript Picker" --> RegLocal["register_local(metadata)"]
    Branch -- "Browser Drag-and-Drop / File Input" --> Sanitize["sanitize_filename(filename)"]
    Sanitize --> SaveTemp["Stream bytes to upload_dir/{uuid}_{safe_name}"]
    SaveTemp --> RegUpload["register_upload(original_filename, metadata)"]
    RegLocal --> SuggestLocal["suggest_output_path(metadata.path.parent, stem, '.mp4')"]
    RegUpload --> SuggestDL["suggest_output_path(~/Downloads or cwd, stem, '.mp4')"]
    SuggestLocal --> Store["Store VideoEntry in entries[video_id] & set current_video_id"]
    SuggestDL --> Store
    Store --> Shutdown["App Lifespan Exit -> registry.cleanup() removes root_temp"]
```

1. **Filename Sanitization**: Uploaded files pass through `sanitize_filename()`, stripping directory components via `Path(name).name` and replacing non-`[A-Za-z0-9._-]` characters with `_` before writing into `upload_dir`.
2. **Registration & ID Issuance**: `register_local()` and `register_upload()` generate a random `uuid4().hex[:12]` `video_id`, compute a non-colliding `default_output_path`, store the `VideoEntry`, and update `current_video_id`.
3. **Collision-Free Output Naming**: `suggest_output_path(..., cropped=)` picks `<stem>_cropped.mp4`, `_cropped_2.mp4`, ... for cropped exports and `<stem>_1.mp4`, `_2.mp4`, ... when no crop is applied, always the first unused path. The UI re-requests the name from `GET /api/videos/{id}/output-suggestion` when the crop is added or removed, unless the user typed their own path.
4. **Teardown**: On Starlette lifespan shutdown, `VideoRegistry.cleanup()` invokes `TemporaryDirectory.cleanup()`, deleting all temporary uploads (`upload_dir`) and generated H.264 proxies (`cache_dir`).

#### Data Models, Constants, & State

| Symbol | Type / Value | Architectural Purpose |
| :--- | :--- | :--- |
| `SourceKind` | `Literal["local", "upload"]` | Distinguishes zero-copy local disk files from temporary HTTP-uploaded copies. |
| `_SAFE_NAME_RE` | `re.compile(r"[^A-Za-z0-9._-]+")` | Regex used by `sanitize_filename()` to strip unsafe filename characters. |
| `VideoEntry` | Dataclass (`slots=True`) | Holds `video_id`, `metadata: VideoMetadata`, `source_kind`, and `default_output_path`. |
| `VideoRegistry` | Stateful session manager class | Owns `_temp_dir: tempfile.TemporaryDirectory[str]`, `root_temp`, `upload_dir`, `cache_dir`, `entries: dict[str, VideoEntry]`, and `current_video_id`. |

#### Symbol & Function Inventory

| Symbol | Signature & Return Type | Detailed Behavior & Side Effects |
| :--- | :--- | :--- |
| `sanitize_filename` | `(name: str) -> str` | Extracts basename, substitutes disallowed characters with `_`, strips leading/trailing `._`, and falls back to `"video.mp4"`. |
| `suggest_output_path` | `(directory: Path, stem: str, ext: str = ".mp4", *, cropped: bool = False) -> Path` | With `cropped=True` returns `<stem>_cropped<ext>` (then `_cropped_2`, ...); otherwise `<stem>_1<ext>` (then `_2`, ...). |
| `VideoEntry.to_dict` | `() -> dict[str, Any]` | Serializes `video_id`, `source_kind`, `source_path` (`None` for uploads), `default_output_path`, `stream_url`, and nested `metadata.to_dict()`. |
| `VideoRegistry.__init__` | `(base_temp_dir: Path \| None = None) -> None` | Creates `crop-session-*` temp directory with `uploads/` and `cache/` subdirectories. |
| `VideoRegistry.register_local` | `(metadata: VideoMetadata) -> VideoEntry` | Registers a local file with output defaulted to `metadata.path.parent` and marks it current. |
| `VideoRegistry.register_upload` | `(original_filename: str, metadata: VideoMetadata) -> VideoEntry` | Registers an uploaded temp file with output defaulted to `~/Downloads` (or `Path.cwd()` if missing) and marks it current. |
| `VideoRegistry.get` | `(video_id: str) -> VideoEntry \| None` | Looks up an entry by opaque `video_id`. |
| `VideoRegistry.current` | `() -> VideoEntry \| None` | Returns the active `VideoEntry` for `/api/videos/current`. |
| `VideoRegistry.cleanup` | `() -> None` | Recursively deletes `self._temp_dir` on server shutdown. |

#### CLI Flag & Option Mapping Matrix

`crop.registry` does not parse CLI flags directly; `initial_video` probed by [`src/crop/__init__.py`](./src/crop/__init__.py) is registered via `register_local()` inside `create_app()`'s `lifespan` handler.

#### Internal Mechanics, Error Handling, & Signal Contract

- **Path Privacy for Browser Uploads**: `VideoEntry.to_dict()` intentionally returns `source_path: None` when `source_kind == "upload"`, hiding the ephemeral `/var/folders/.../crop-session-*/uploads/` filesystem path from the UI path bar while routing `/api/videos/{video_id}/stream` and exports directly to `metadata.path` on the server.
- **No Silent Overwrites**: `suggest_output_path()` probes existence via `Path.exists()` so default export targets never overwrite an earlier export unless the user explicitly checks "Overwrite existing output file" in the UI.
<!-- END INCLUDE: docs/registry.md -->

---

<!-- BEGIN INCLUDE: docs/server.md -->
### 5.4 `crop.server` Module (`src/crop/server.py`)

- **Source File(s)**: [`src/crop/server.py`](./src/crop/server.py)
- **CLI Entry Point**: Instantiated by `create_app()` in [`src/crop/__init__.py`](./src/crop/__init__.py) and served via `uvicorn.run()`.
- **Architectural Role**: Implements the Starlette ASGI HTTP/SSE API, static asset hosting (`/static`), HTTP `206 Partial Content` `Range` media streaming, chunked multipart uploads, macOS native `osascript` file picker and Finder reveal integration, and real-time `ffmpeg` export progress endpoints.

#### Execution Flow (`crop.server`)

```mermaid
sequenceDiagram
    participant UI as Browser Client
    participant API as Starlette Routes
    participant Reg as VideoRegistry
    participant Run as FFmpegRunner

    UI->>API: GET /api/videos/current
    API->>Reg: registry.current()
    API-->>UI: 200 JSON VideoEntry

    alt Browser-playable stream
        UI->>API: GET /api/videos/{id}/stream (Range bytes=0-65535)
        API->>API: _parse_range_header() + _iter_file_range()
        API-->>UI: 206 Partial Content + Content-Range
    else Proxy and frame fallback
        UI->>API: GET /api/videos/{id}/frame?t=1.25
        API->>Run: extract_frame(path, 1.25)
        API-->>UI: 200 image/jpeg
        UI->>API: POST /api/videos/{id}/proxy
        API->>Run: start_proxy(id, path)
        API-->>UI: 202 / 200 generating or ready
    end

    UI->>API: POST /api/export (crop, trim, encoder, crf, output_path)
    API->>API: _parse_export_payload() + conflict/source-overwrite guard
    API->>Run: start_export(...)
    API-->>UI: 202 JSON ExportJob snapshot
    UI->>API: GET /api/export/{job_id}/progress (EventSource)
    loop While job active
        Run-->>API: iter_progress(job_id)
        API-->>UI: text/event-stream data JSON
    end
```

1. **Lifespan Management**: `create_app(initial_video)` attaches an `@asynccontextmanager` `lifespan` that asynchronously probes and registers `initial_video` on startup and executes `await runner.shutdown()` followed by `registry.cleanup()` on shutdown.
2. **Range-Aware Media Delivery**: `stream_video()` and `proxy_endpoint()` delegate to `_range_file_response()`, which parses `Range: bytes=...` headers via `_parse_range_header()` and streams 64 KiB slices via `_iter_file_range()`. Invalid or out-of-bounds ranges return HTTP `416 Range Not Satisfiable`.
3. **Export Validation & Execution**: `preview_command()` and `start_export()` share `_parse_export_payload()`. `start_export()` rejects overwriting the source file (`400`) and rejects clobbering an existing destination unless `overwrite=True` (`409`), then builds the argv list(s) with `build_export_commands()` and spawns `runner.start_export()`, returning `202 Accepted`. For `output_format="webm"` (payload `webm_target_kb`) the server forces a `.webm` suffix, creates a per-job passlog prefix `<cache_dir>/<id>_2pass` (deleted by the runner when the job ends), and the job snapshot reports `pass_index`/`pass_count`.
4. **SSE Progress & Cancellation**: `export_progress()` wraps `runner.iter_progress(job_id)` into `text/event-stream` frames (`data: <json>\n\n`), while `cancel_export()` delegates to `runner.cancel_export(job_id)`.

#### Data Models, Constants, & State

| Symbol | Type / Value | Architectural Purpose |
| :--- | :--- | :--- |
| `STATIC_DIR` | `Path(__file__).resolve().parent / "static"` | Directory mounted at `/static` and used to serve `index.html`. |
| `CHUNK_SIZE` | `64 * 1024` (`65536` bytes) | Read buffer size for Range video streaming. |
| `UPLOAD_CHUNK_SIZE` | `1024 * 1024` (`1 MiB`) | Streaming chunk size for multipart `/api/videos/upload` writes. |
| `_MEDIA_TYPE_OVERRIDES` | `dict[str, str]` | Explicit MIME mapping for `.mp4`, `.m4v`, `.mov`, `.webm`, `.mkv`, `.avi`. |
| `_RANGE_RE` | `re.compile(r"^bytes=(\d*)-(\d*)$")` | Parser for single-range HTTP `Range` request headers. |

#### Symbol & Function Inventory

| Symbol | Signature & Return Type | Detailed Behavior & Side Effects |
| :--- | :--- | :--- |
| `_guess_media_type` | `(path: Path) -> str` | Checks `_MEDIA_TYPE_OVERRIDES` before falling back to `mimetypes.guess_type()` or `"application/octet-stream"`. |
| `_parse_range_header` | `(range_header: str, file_size: int) -> tuple[int, int] \| None` | Parses `bytes=start-end`, `bytes=start-`, and suffix `bytes=-N` ranges; returns `None` if malformed or unsatisfiable. |
| `_iter_file_range` | `async (path: Path, start: int, end: int, request: Request \| None = None) -> AsyncIterator[bytes]` | Seeks to `start` and yields `CHUNK_SIZE` blocks (read in a worker thread) up to inclusive byte `end`, returning early once `request.is_disconnected()` so aborted browser range requests stop reading and writing immediately. |
| `_range_file_response` | `(request: Request, file_path: Path) -> Response` | Emits `200` (full stream), `206` (`Content-Range` + `Accept-Ranges: bytes`), `404`, or `416`. |
| `_parse_options` | `(payload: dict[str, Any]) -> ExportOptions` | Builds validated `ExportOptions` (format, rate mode, scale, speed, fps, rotate/flip, audio format, presets-derived fields). Shared by single and batch export. |
| `_parse_export_payload` | `(payload: dict[str, Any], entry: VideoEntry) -> tuple[CropSpec, TrimSpec \| None, list[TrimSpec], ExportOptions, Path]` | Extracts and validates crop, trim, segments, options and output path (forced suffix for audio/gif/webm); raises `ValueError` if output equals source. |
| `_unique_path` | `(path: Path, reserved: set[Path]) -> Path` | Picks the first unused `<stem>_N` name, also avoiding names already claimed by earlier items of the same batch. |
| `create_app` | `(initial_video: Path \| None = None) -> Starlette` | Builds the Starlette ASGI app with lifespan hooks, API route closures, and `/static` mount. |

#### HTTP API Route Matrix

| Method & Route | Request Input | Response Codes & Behavior |
| :--- | :--- | :--- |
| `GET /` | None | `200` `index.html` with `Cache-Control: no-store`. |
| `GET /api/health` | None | `200` `{ status, platform, encoders }`. |
| `GET /api/videos/current` | None | `200` `{ video: VideoEntry \| null }`. |
| `POST /api/videos/open-path` | JSON `{ path }` | `200` `{ video }` or `400` on invalid JSON / `ProbeError`. |
| `POST /api/videos/pick-local` | None | Runs macOS `osascript` `choose file`; returns `200` `{ video }` or `{ cancelled: true }`, or `501` on non-macOS. |
| `POST /api/videos/upload` | Multipart `file` | Streams 1 MiB chunks to `upload_dir`, probes via `async_probe_video()`, returns `200` `{ video }` or cleans up and returns `400`. |
| `GET /api/videos/{video_id}/stream` | `Range` header (optional) | `200` / `206` Range media stream, `404`, or `416`. |
| `GET /api/videos/{video_id}/frame` | Query `t` (float), `w` (160..1920) | `200` `image/jpeg` (`Cache-Control: no-store`), `404`, or `500`. |
| `POST /api/videos/{video_id}/proxy` | None | Triggers background proxy transcode and returns proxy status JSON. |
| `GET /api/videos/{video_id}/proxy` | Query `status=1` (optional) | Returns JSON proxy status if `status=1`, otherwise Range-streams proxy MP4 (`404` if not yet ready). |
| `POST /api/export/command` | Export JSON payload | `200` `{ command, output_path, normalized_crop }` (`command` is newline-separated for two-pass WebM) or `400`. |
| `POST /api/export` | Export JSON payload | `202` `ExportJob` snapshot, `400` on validation error, `404` on unknown video, or `409` on existing file without `overwrite=true`. |
| `GET /api/export/{job_id}/progress` | Path `job_id` | `200` `text/event-stream` SSE snapshots until terminal job state, or `404`. |
| `POST /api/export/{job_id}/cancel` | Path `job_id` | Terminates active `ffmpeg` job and returns updated `ExportJob` snapshot (`404` if unknown). |
| `GET /api/presets` | None | `200` `{ presets }` from `EXPORT_PRESETS`. |
| `POST /api/videos/{video_id}/snapshot` | Export payload (crop) + `t` | Writes a cropped PNG next to the source (unique `_frame_<n>` name) and returns `{ output_path }`. |
| `GET /api/videos/{video_id}/report` | None | MediaInfo-style sections (`General`, `Video`, `Audio`, `Text`, `Other`, `Menu`) from a fresh `ffprobe -show_format -show_streams -show_chapters`, built by the pure `build_media_report()`. Uploads show only their filename. |
| `POST /api/export/estimate` | Same body as `/api/export/command` | Runs the sample encodes sequentially into temp files in the cache dir (always deleted), 120 s timeout each. Returns `{ estimated_kb, estimate_kind: "measured", sampled_seconds }`, or the exact target / fixed audio figure with `target` / `estimate` for modes that need no measuring. `422` if a sample encode fails. |
| `GET /api/videos/{video_id}/output-suggestion` | Query `cropped=0|1`, `ext` | `{ output_path }`: collision-free default name for a cropped or uncropped export. |
| `POST /api/videos/{video_id}/cropdetect` | None | Runs `cropdetect`; returns `{ crop }` or `{ crop: null }` when no borders are found. |
| `GET /api/videos/{video_id}/timeline/thumbnails` | Query `tiles`, `aspect` | `image/jpeg` thumbnail strip (height `THUMB_HEIGHT = 36`), cached in `cache_dir`. |
| `GET /api/videos/{video_id}/timeline/waveform` | Query `w` | `image/png` waveform, cached in `cache_dir`; `404` when the video has no audio. |
| `GET /api/exports` | None | `200` `{ exports }` recent jobs from this session, newest first (history panel). |
| `POST /api/batch` | JSON `{ paths, crop_percent, options, ... }` | `202` batch snapshot. Same settings for every file, crop as percent of each frame, full clips, unique outputs (`<stem>_cropped[_N]` with a crop, `<stem>_N` without) next to each source. |
| `GET /api/batch/{batch_id}` | Path `batch_id` | `200` batch snapshot with per-item status and output size. |
| `POST /api/batch/{batch_id}/cancel` | Path `batch_id` | Cancels the running item and skips the queued ones. |
| `POST /api/reveal` | JSON `{ path }` | Runs `open -R <path>` on macOS (`501` on other OSes, `404` if missing). |
| `GET /static/*` | Static asset path | Serves files from `STATIC_DIR` via Starlette `StaticFiles`. |

#### Internal Mechanics, Error Handling, & Signal Contract

- **Source-File Protection**: `_parse_export_payload()` resolves both `output_path` and `meta.path` and raises `ValueError` if they are identical, preventing in-place truncation of the source video even when `overwrite=True` is enabled.
- **No-Cache Index**: `GET /` serves `index.html` with `Cache-Control: no-store` so reloads during local development never serve stale HTML.
- **Native macOS Integration**: `pick_local_file()` and `reveal_file()` invoke `osascript` and `open -R` asynchronously via `asyncio.create_subprocess_exec()` and gracefully return HTTP `501` on non-Darwin platforms so Linux/Windows clients fall back cleanly to browser file inputs.
<!-- END INCLUDE: docs/server.md -->

---

<!-- BEGIN INCLUDE: docs/frontend.md -->
### 5.5 `crop.static` Browser UI (`src/crop/static/`)

- **Source File(s)**: [`src/crop/static/index.html`](./src/crop/static/index.html), [`src/crop/static/styles.css`](./src/crop/static/styles.css), [`src/crop/static/app.js`](./src/crop/static/app.js), [`src/crop/static/crop_overlay.js`](./src/crop/static/crop_overlay.js), [`src/crop/static/trim_bar.js`](./src/crop/static/trim_bar.js)
- **CLI Entry Point**: Served statically by [`src/crop/server.py`](./src/crop/server.py) (`GET /` and `/static/*`) with no Node build pipeline required.
- **Architectural Role**: Delivers a dark-room Material Design 3 video editing interface built on `@material/web` (a vendored, self-hosted bundle at `static/vendor/material-web.js`) and a self-hosted `Material Symbols Outlined` subset. It coordinates an aspect-ratio-locked `<video>` / fallback `<img>` stage, an interactive SVG Pointer Events crop overlay, a unified NLE-style timeline with draggable In/Out trim brackets, collapsible `<details>` inspector accordions, live `ffmpeg` command preview, and SSE export progress.

#### Execution Flow (`crop.static`)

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

#### Data Models, Constants, & State

| Symbol | File | Type / Value | Architectural Purpose |
| :--- | :--- | :--- | :--- |
| `MIN_SIZE` | `crop_overlay.js` | `16` | Minimum crop box width/height in source pixels. |
| `el` | `app.js` | DOM element reference map | Cached references to topbar, stage, transport, inspector, and export controls. |
| `state` | `app.js` | Mutable UI state object | Tracks `video`, `usingProxy`, `usingFrameFallback`, `proxyPollTimer`, `commandTimer`, `activeJobId`, `exportEventSource`, `lastExportedPath`, `currentAspect`, and `frameFetchController`. |
| `copyTimers` / `lastCopyMessage` | `app.js` | `WeakMap` / `string` | Manages copy feedback timeout and VoiceOver duplicate-message `\u00A0` disambiguation. |
| `--md-sys-color-*` | `styles.css` | CSS custom properties on `:root` | Hand-tuned Material Design 3 dark tokens seeded around `rgb(159, 134, 255)` (`#9f86ff`) primary and `#121216` neutral surfaces: the default "Lavender / Dark" theme. Other palettes override these from `themes.css`. |
| `PALETTES` / `MODES` | `theme.js` | Arrays | Seven palettes (lavender, blue, teal, green, amber, coral, rose) and modes `system` / `light` / `dark`. Stored in `localStorage` key `crop.theme`. |

#### Vendored assets (`static/vendor/`)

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

#### Themes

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

#### Editing, timeline and workflow UI

- **Export settings**: preset select (`/api/presets`), format (Video / GIF / WebM / Audio only), rate mode (quality CRF or target size), max dimension, speed, fps, rotate and flip checkboxes. `syncFormatUI()` shows the option group for the chosen format; `buildOptionsPayload()` is the single place options are serialised. A live size estimate sits under the command preview; its **Measure** button (hidden for size targets and audio) calls `/api/export/estimate` and shows the measured figure until any export setting changes (`estimateKey()` is the payload minus output path/overwrite). After an export completes, an auto-managed output name is re-requested (`syncOutputName({ force: true })`) so `name_1.mp4` becomes `name_2.mp4`. A "Web-safe output" checkbox (and, only for HDR sources, "Tone-map HDR to SDR") sits under the orientation options for video/WebM. The section header has a Reset button (`resetExportSettings()`) that restores every export control to the value shipped in the markup, captured once at startup; the output path and the overwrite checkbox are left alone. The Info dialog has a Show more / Show less toggle that fetches `/api/videos/{id}/report` and renders the MediaInfo-style sections.
- **Segments**: `#btn-add-segment` keeps the current In/Out range, `#btn-cut-out` removes it from the kept set, Clear resets. `subtractRange()` / `setSegments()` / `renderSegments()` maintain the list and the translucent blocks in `#segment-layer`.
- **Trim precision**: all times display to the millisecond (`formatTime()` rounds to whole ms first). The `Clip: n.nnns` pill is a button: click it to type a duration and the trim end moves to `start + duration` (clamped to the clip; Enter/blur applies, Esc cancels) via `TrimBar.setClipLength()`.
- **Transport layout**: `.transport-controls` is `justify-content: space-between` over two groups (`.transport-main` and `.trim-buttons`). They sit left and right on one line, and when the trim buttons no longer fit they wrap to their own line, where `space-between` left-aligns a lone item. There is no width breakpoint or auto margin to keep in sync with the content.
- **Crop helpers**: Centre, Detect borders (`/cropdetect`), arrow-key nudging (Shift = 10 px) and Save frame (`S`, `/snapshot`).
- **Timeline lanes**: a thumbnail strip and an audio waveform behind the trim bar, requested at the current lane width (ResizeObserver, 300 ms debounce).
- **Recent exports**: `refreshHistory()` / `renderHistory()` list this session's jobs with copy-path and reveal actions.
- **Batch**: top-bar `Batch…` opens a dialog (`#batch-dialog`) taking one path per line; it posts to `/api/batch` with the current settings and crop expressed as percentages (`batchCropPercent()`), then polls `/api/batch/{id}`.
- **Shortcuts**: `?` opens the shortcut reference dialog (also linked from the Appearance dialog).

#### Symbol & Function Inventory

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

#### UI Control & Interaction Mapping Matrix

| Control / Input | Web Component / Element | Event & Bound Handler / Behavior |
| :--- | :--- | :--- |
| Open File / Browse / Path / Window Drop | `md-filled-tonal-button`, `md-outlined-button`, `md-outlined-text-field`, `window` | Triggers `/api/videos/pick-local`, hidden `<input type="file">`, `/api/videos/open-path`, or `/api/videos/upload`. |
| SVG Crop Stage & 8 Handles | `#crop-svg`, `#crop-box`, `.handle` | Pointer capture draw/move/resize; `Shift` (`1:1` ratio or move axis-lock), `Option`/`Alt` (center-anchor), `Arrow` (`2px` / `Shift+Arrow` `10px`). |
| Aspect Ratio Chips | `md-chip-set` + `md-filter-chip` | Single-select ratios (`Free`, `16:9`, `9:16`, `1:1`, `4:5`, `4:3`, `21:9`). |
| Transport & Unified Timeline | `#timeline-track`, `#trim-handle-in`, `#trim-handle-out`, `md-checkbox` | Click/drag track to seek playhead; drag `[` / `]` brackets to trim with live frame preview; shortcuts `Space`, `I`, `O`, `,`, `.`. |
| Collapsible Inspector Sections | `<details open class="panel-section">` + `<summary>` | Uses Material Symbols `keyboard_arrow_down` / `keyboard_arrow_right`; `.section-action` clicks call `preventDefault()` on `<summary>` so `Reset` / `Copy` never toggle collapse. |
| Export Controls | `md-outlined-select`, `md-slider`, `md-outlined-text-field[type="textarea"]`, `md-linear-progress` | Updates `buildExportPayload()` (`even_snap: true` hardcoded) and drives `/api/export/command`, `/api/export`, SSE progress, and cancel. |

#### Internal Mechanics, Error Handling, & Signal Contract

- **Material Web Constraint Validation Safety**: All numeric `<md-outlined-text-field type="number">` inputs specify `step="any"` and omit static `min`/`max` attributes, preventing Material Web's `ElementInternals.setValidity()` from throwing `TypeError` during synchronous `disabled`/`value` transitions on decimal durations.
- **Filter-Chip Single-Select Race Avoidance**: Clicking `<md-filter-chip>` triggers the element's internal toggle handler; `app.js` schedules `setActiveAspect()` via `queueMicrotask()` so single-select state deterministically overrides the internal toggle.
- **Progressive Enhancements & Motion Accessibility**: `@media (prefers-reduced-motion: reduce)` disables CSS transitions.
<!-- END INCLUDE: docs/frontend.md -->

---

## 6. Design Decisions

| Decision | Rationale | Trade-off |
| :--- | :--- | :--- |
| Direct `ffmpeg`/`ffprobe` `subprocess` execution over `kkroening/ffmpeg-python` or `ffplay` | Direct `subprocess` ([`probe.py`](./src/crop/ffmpeg/probe.py), [`command.py`](./src/crop/ffmpeg/command.py), [`runner.py`](./src/crop/ffmpeg/runner.py)) avoids unmaintained third-party wrapper bugs on Python 3.14, enables real-time `-progress pipe:1` SSE telemetry and `terminate()`/`kill()` cancellation, and guarantees 1:1 parity with the copyable UI command. | Manual argument-list construction must be maintained in [`command.py`](./src/crop/ffmpeg/command.py) rather than using a fluent graph DSL. |
| Local Starlette/Uvicorn web UI over desktop GUI (`PySide6`/`Tkinter`) or Node/Electron | Reuses the `uv` Python 3.14 workspace with pure-Python runtime dependencies ([`pyproject.toml`](./pyproject.toml)), avoids Python 3.14 binary wheel gaps, and leverages native HTML5 `<video>`, SVG Pointer Events, and `@material/web`. | Opening a browser tab replaces a standalone native desktop window; requires loopback HTTP streaming. |
| Hybrid Range streaming + frame/H.264 proxy fallback | Direct `206 Partial Content` streaming ([`server.py`](./src/crop/server.py)) provides instant seeking for H.264/WebM, while `/frame` + background `/proxy` ([`runner.py`](./src/crop/ffmpeg/runner.py)) guarantees MKV, ProRes, and 10-bit HEVC footage remains editable. | Non-browser codecs incur background CPU/GPU proxy transcoding overhead in `cache_dir` before smooth playback begins. |
| Batch queue runs files sequentially with one shared option set; crop travels as percentages | One ffmpeg process at a time keeps CPU/VideoToolbox contention predictable, and percentage crops adapt to mixed resolutions. | No per-file crop or trim in a batch (each file exports in full). |
| Themes: generated `themes.css` from Material You TonalSpot, applied via `data-palette`/`data-mode` on `<html>` | Real M3 tonal palettes (light and dark) with zero runtime colour maths and no flash (a synchronous boot script sets the attributes). | `themes.css` is a build artifact; adding a palette means rerunning the generator from a scratch directory (documented in `docs/frontend.md`). |
| Rotate/flip applied after crop, output only | Crop coordinates keep matching the displayed (auto-rotated) frame, so no coordinate transforms are needed. | The preview is not rotated. |
| Always-on even-pixel (`mod 2`) snapping without UI toggle | H.264 and HEVC `yuv420p` encoders fail on odd dimensions; defaulting `even_snap=True` in [`command.py`](./src/crop/ffmpeg/command.py) and [`crop_overlay.js`](./src/crop/static/crop_overlay.js) prevents preventable `ffmpeg` export failures. | Users cannot produce odd-dimension crops (e.g., `101x101`) without modifying the backend/frontend snap constraint. |
| Vendored `@material/web` bundle and self-hosted Roboto / Material Symbols subset (`static/vendor/`) | The UI works fully offline, loads one ~58 KB gzipped script instead of the full `all.js` module graph, and is pinned to a known `@material/web` version. Matches the local-first purpose of the tool. Deviates from the `quick-start.md` CDN prototyping path in favour of its production guidance (bundle resolved bare specifiers). | The bundle is a committed build artifact: adding a component, adding an icon, or upgrading `@material/web` means rebuilding it (see [`docs/frontend.md`](./docs/frontend.md#vendored-assets-staticvendor)). No Node tooling lives in the repo. |
| `<md-outlined-text-field type="number" step="any">` without static `min`/`max` | Circumvents Material Web's `ElementInternals.setValidity()` `TypeError` during simultaneous `disabled`/decimal `value` updates ([`index.html`](./src/crop/static/index.html), [`trim_bar.js`](./src/crop/static/trim_bar.js)), delegating clamping to JS and backend validators. | Relies on `CropOverlay`, `TrimBar`, and `command.py` rather than native HTML tooltip validation bubbles. |

---

## 7. Deployment & Environment

### Prerequisites & Installation

- **Operating System**: Designed and tested on macOS (Apple Silicon `arm64`, with optional `h264_videotoolbox` / `hevc_videotoolbox` hardware encoders and `osascript` / `open -R` Finder integration). Linux and Windows are supported for core crop/export workflows via browser file upload/drop and `libx264`.
- **Required External Binaries**: `ffmpeg` and `ffprobe` on `$PATH` (verified at CLI startup in [`src/crop/__init__.py`](./src/crop/__init__.py)).
- **Python & Package Manager**: Python `>=3.14` managed by `uv`.

```bash
# Install runtime and dev dependencies
uv sync

# Launch the cropper (optionally pre-loading a local video)
uv run crop /path/to/video.mp4

# Run the automated test suite (25 unit & synthetic ffmpeg E2E tests)
uv run pytest -v
```

### Environment Variables & Runtime Configuration

`crop` intentionally avoids external config files or custom environment variables; all runtime settings are supplied via CLI flags or the web UI:

| Option / Variable | Consumed By | Default / Fallback | Description |
| :--- | :--- | :--- | :--- |
| `$PATH` | [`src/crop/__init__.py`](./src/crop/__init__.py), [`probe.py`](./src/crop/ffmpeg/probe.py), [`runner.py`](./src/crop/ffmpeg/runner.py) | OS default `$PATH` | Must expose `ffmpeg` and `ffprobe` (plus `osascript`/`open` on macOS). |
| `$TMPDIR` (via `tempfile`) | [`src/crop/registry.py`](./src/crop/registry.py) | OS temp directory | Base location for `crop-session-*` upload and proxy cache folders. |
| `--host` | [`src/crop/__init__.py`](./src/crop/__init__.py) | `127.0.0.1` | Network interface passed to Uvicorn; kept loopback-only by default. |
| `--port` | [`src/crop/__init__.py`](./src/crop/__init__.py) | `8765` (falls back to OS port `0`) | Listening TCP port; auto-selects an open port if `8765` is busy. |
| `--no-browser` | [`src/crop/__init__.py`](./src/crop/__init__.py) | `False` | Disables automatic `webbrowser.open()` launch after socket bind. |

---

## 8. Security & Privacy

- **Loopback Binding**: `crop` binds to `127.0.0.1` by default so local video streams and filesystem path endpoints (`/api/videos/open-path`, `/api/reveal`) are not exposed on LAN interfaces.
- **Opaque Session IDs**: Media streaming endpoints (`/stream`, `/frame`, `/proxy`) accept only 12-character hex `video_id` keys registered in [`VideoRegistry`](./src/crop/registry.py), preventing arbitrary local file reads via forged query/path parameters.
- **No Shell Interpolation**: Every `ffprobe`, `ffmpeg`, `osascript`, and `open` invocation uses `subprocess.run()` or `asyncio.create_subprocess_exec()` with discrete argument arrays rather than `shell=True`, preventing shell injection from filenames containing spaces or metacharacters. `shlex.join()` is used strictly for the human-readable UI command preview.
- **Upload Sanitization & Ephemeral Cleanup**: Browser uploads pass through `sanitize_filename()` and reside inside `tempfile.TemporaryDirectory`, which is automatically deleted on ASGI lifespan shutdown.
- **Overwrite & Source-Clobber Protection**: `_parse_export_payload()` forbids setting `output_path` equal to the source `meta.path`, and `start_export()` returns HTTP `409` if the target file exists unless `overwrite=True` is explicitly checked.

---

## 9. Performance Characteristics

- **Zero-Copy Range Media Delivery**: Browser-playable videos stream in `64 KiB` chunks directly from disk via HTTP `206 Partial Content` without buffering entire files into memory (`upload` also streams in `1 MiB` chunks).
- **Hardware-Accelerated Encoding & Proxies**: [`detect_available_encoders()`](./src/crop/ffmpeg/runner.py) probes for `h264_videotoolbox` and `hevc_videotoolbox`. Background proxies automatically use `h264_videotoolbox` (capped at `1280px` width) when present, dramatically reducing proxy startup latency on Apple Silicon while exposing hardware encoders in the UI selector.
- **Fast Keyframe-Assisted Seeking**: Placing `-ss <start>` before `-i` lets `ffmpeg` seek demuxer keyframes quickly before decoding and trimming accurately to `-t <duration>` during re-encoding.
- **Debounced & Abortable UI Requests**: `app.js` debounces `/api/export/command` requests by `90 ms` during high-frequency pointer drags and cancels in-flight `/frame` JPEG requests with `AbortController` when scrubbing rapidly.
- **Known Bottlenecks**: Frame-fallback scrubbing invokes one `ffmpeg` subprocess per seek position until the background H.264 proxy completes; large high-bitrate 4K ProRes files may take several seconds to finish initial proxy generation.

---

## 10. Troubleshooting

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `Error: Required tool(s) not found on PATH: ffmpeg, ffprobe.` | `ffmpeg` or `ffprobe` is missing or not on `$PATH`. | Install FFmpeg (e.g., `brew install ffmpeg`) and verify `which ffmpeg ffprobe`. |
| Video playback stays black or shows a tiny frame with `ElementInternals.setValidity` in browser console | Outdated cached `index.html` missing `step="any"` on decimal numeric Material Web fields. | Hard-reload the browser (`Cmd+Shift+R`) and ensure [`src/crop/static/index.html`](./src/crop/static/index.html) includes `step="any"` on numeric fields. |
| Browser `<video>` cannot play an `.mkv`, ProRes `.mov`, or 10-bit HEVC file directly | Browser `<video>` lacks container/codec decoder support. | Wait briefly for the automatic H.264 proxy banner to finish (`Proxy preview active`); scrub using frame preview in the meantime. Final export still uses the original source. |
| `Output file already exists` (`409` error on export) | A file already exists at `output_path` and `Overwrite existing output file` is unchecked. | Either check `Overwrite existing output file` or edit the output filename in the `Output path` textarea. |
| `Export` fails with `Output path cannot overwrite the original source video.` | The edited `Output path` resolves to the exact same path as the opened input file. | Use a distinct output filename (such as the default `<stem>_1.mp4`). |
| Native `Open File…` or `Reveal in Finder` returns HTTP `501` | Running on Linux or Windows where `osascript` / `open -R` are unavailable. | Use `Browse / Upload…`, drag-and-drop onto the window, or paste a path into the `Local video path` bar. |
| A new `<md-*>` element renders unstyled/empty | Its component is not imported in `static/vendor/material-web.entry.js`, so the custom element is never defined. | Add the import and rebuild the bundle (see [`docs/frontend.md`](./docs/frontend.md#vendored-assets-staticvendor)). |
| An icon renders as its ligature text (e.g. `content_copy`) | The glyph is not in the subset font `fonts/material-symbols-outlined.woff2`. | Regenerate the subset font with the new icon name. |

---

## 11. Appendices

### 11.1 Reading Paths

1. **New Contributor**:
   1. Read [`pyproject.toml`](./pyproject.toml) and [`src/crop/__init__.py`](./src/crop/__init__.py) to see how `uv` wires and boots the `crop` CLI.
   2. Read [`src/crop/ffmpeg/probe.py`](./src/crop/ffmpeg/probe.py) and [`src/crop/ffmpeg/command.py`](./src/crop/ffmpeg/command.py) alongside [`tests/test_probe.py`](./tests/test_probe.py) and [`tests/test_command.py`](./tests/test_command.py) to understand rotation normalization and pure command construction.
   3. Read [`src/crop/registry.py`](./src/crop/registry.py), [`src/crop/server.py`](./src/crop/server.py), and [`tests/test_api_e2e.py`](./tests/test_api_e2e.py) to trace session storage, HTTP Range delivery, and SSE progress.
   4. Inspect [`src/crop/static/`](./src/crop/static) (`index.html` -> `styles.css` -> `crop_overlay.js` -> `trim_bar.js` -> `app.js`).

2. **Operator / End User**:
   1. Start with Section 7 (*Deployment & Environment*) to install dependencies via `uv sync` and launch `uv run crop <video>`.
   2. Review Section 4.2 (*Interactive Crop, Trim, & Live Command Preview*) for `Shift` (`1:1` / axis-lock), `Option`/`Alt` (center-anchor), and keyboard shortcuts (`Space`, `I`, `O`, `,`, `.`, `Arrow`).
   3. Consult Section 10 (*Troubleshooting*) if an exotic codec triggers proxy generation or an output path triggers an overwrite guard.

3. **Architecture / Code Reviewer**:
   1. Read Section 3 (*System Context* & *Cross-Submodule Contract Matrix*) and Section 6 (*Design Decisions*).
   2. Audit [`src/crop/server.py`](./src/crop/server.py) and [`src/crop/registry.py`](./src/crop/registry.py) for Range parsing, source-overwrite prevention, and temp-file cleanup guarantees.
   3. Audit [`src/crop/ffmpeg/runner.py`](./src/crop/ffmpeg/runner.py) for `asyncio` subprocess lifecycle management, SSE queue backpressure, and cancellation cleanup.

### 11.2 Glossary

| Term | Definition |
| :--- | :--- |
| **Display Matrix Rotation** | Stream metadata (`side_data_list` rotation or `tags.rotate`) instructing players and `ffmpeg` to rotate raw coded pixels by 90°, 180°, or 270° for display. |
| **Even-Pixel Snapping (`mod 2`)** | Rounding/masking crop width and height down to multiples of 2 (`value & ~1`) as required by 4:2:0 chroma subsampling (`yuv420p`) in H.264/HEVC encoders. |
| **HTTP `206 Partial Content`** | Byte-range response protocol (`Accept-Ranges: bytes`, `Content-Range`) allowing `<video>` elements to seek immediately without downloading entire files. |
| **Proxy Fallback** | Automatic background transcode of non-browser-playable formats (MKV, ProRes, 10-bit HEVC) into a `1280px`-capped H.264 MP4 preview while keeping the original file for final export. |
| **SSE (Server-Sent Events)** | Unidirectional `text/event-stream` HTTP response used by `/api/export/{job_id}/progress` to push real-time `ffmpeg` progress snapshots to the browser. |
| **CRF (Constant Rate Factor)** | Quality-based rate control scale (`0..51`, default `18`) used directly by `libx264` and mapped to `-q:v` (`25..95`) for Apple VideoToolbox encoders. |
