# 5.3 `crop.registry` Module (`src/crop/registry.py`)

- **Source File(s)**: [`src/crop/registry.py`](../src/crop/registry.py)
- **CLI Entry Point**: Instantiated inside `create_app()` in [`src/crop/server.py`](../src/crop/server.py).
- **Architectural Role**: Provides session-scoped state management for all opened and uploaded videos. It isolates browser clients behind opaque 12-character hex `video_id` handles (preventing arbitrary filesystem path traversal on `/stream`, `/frame`, and `/proxy` endpoints), provisions and cleans up a `TemporaryDirectory` for browser uploads and transcoded proxies, and computes collision-free default output file paths.

## Execution Flow (`crop.registry`)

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

## Data Models, Constants, & State

| Symbol | Type / Value | Architectural Purpose |
| :--- | :--- | :--- |
| `SourceKind` | `Literal["local", "upload"]` | Distinguishes zero-copy local disk files from temporary HTTP-uploaded copies. |
| `_SAFE_NAME_RE` | `re.compile(r"[^A-Za-z0-9._-]+")` | Regex used by `sanitize_filename()` to strip unsafe filename characters. |
| `VideoEntry` | Dataclass (`slots=True`) | Holds `video_id`, `metadata: VideoMetadata`, `source_kind`, and `default_output_path`. |
| `VideoRegistry` | Stateful session manager class | Owns `_temp_dir: tempfile.TemporaryDirectory[str]`, `root_temp`, `upload_dir`, `cache_dir`, `entries: dict[str, VideoEntry]`, and `current_video_id`. |

## Symbol & Function Inventory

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

## CLI Flag & Option Mapping Matrix

`crop.registry` does not parse CLI flags directly; `initial_video` probed by [`src/crop/__init__.py`](../src/crop/__init__.py) is registered via `register_local()` inside `create_app()`'s `lifespan` handler.

## Internal Mechanics, Error Handling, & Signal Contract

- **Path Privacy for Browser Uploads**: `VideoEntry.to_dict()` intentionally returns `source_path: None` when `source_kind == "upload"`, hiding the ephemeral `/var/folders/.../crop-session-*/uploads/` filesystem path from the UI path bar while routing `/api/videos/{video_id}/stream` and exports directly to `metadata.path` on the server.
- **No Silent Overwrites**: `suggest_output_path()` probes existence via `Path.exists()` so default export targets never overwrite an earlier export unless the user explicitly checks "Overwrite existing output file" in the UI.
