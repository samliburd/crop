# 5.4 `crop.server` Module (`src/crop/server.py`)

- **Source File(s)**: [`src/crop/server.py`](../src/crop/server.py)
- **CLI Entry Point**: Instantiated by `create_app()` in [`src/crop/__init__.py`](../src/crop/__init__.py) and served via `uvicorn.run()`.
- **Architectural Role**: Implements the Starlette ASGI HTTP/SSE API, static asset hosting (`/static`), HTTP `206 Partial Content` `Range` media streaming, chunked multipart uploads, macOS native `osascript` file picker and Finder reveal integration, and real-time `ffmpeg` export progress endpoints.

## Execution Flow (`crop.server`)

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

## Data Models, Constants, & State

| Symbol | Type / Value | Architectural Purpose |
| :--- | :--- | :--- |
| `STATIC_DIR` | `Path(__file__).resolve().parent / "static"` | Directory mounted at `/static` and used to serve `index.html`. |
| `CHUNK_SIZE` | `64 * 1024` (`65536` bytes) | Read buffer size for Range video streaming. |
| `UPLOAD_CHUNK_SIZE` | `1024 * 1024` (`1 MiB`) | Streaming chunk size for multipart `/api/videos/upload` writes. |
| `_MEDIA_TYPE_OVERRIDES` | `dict[str, str]` | Explicit MIME mapping for `.mp4`, `.m4v`, `.mov`, `.webm`, `.mkv`, `.avi`. |
| `_RANGE_RE` | `re.compile(r"^bytes=(\d*)-(\d*)$")` | Parser for single-range HTTP `Range` request headers. |

## Symbol & Function Inventory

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

## HTTP API Route Matrix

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

## Internal Mechanics, Error Handling, & Signal Contract

- **Source-File Protection**: `_parse_export_payload()` resolves both `output_path` and `meta.path` and raises `ValueError` if they are identical, preventing in-place truncation of the source video even when `overwrite=True` is enabled.
- **No-Cache Index**: `GET /` serves `index.html` with `Cache-Control: no-store` so reloads during local development never serve stale HTML.
- **Native macOS Integration**: `pick_local_file()` and `reveal_file()` invoke `osascript` and `open -R` asynchronously via `asyncio.create_subprocess_exec()` and gracefully return HTTP `501` on non-Darwin platforms so Linux/Windows clients fall back cleanly to browser file inputs.
