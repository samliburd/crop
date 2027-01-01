# 5.2 `crop.ffmpeg` Subpackage (`src/crop/ffmpeg/`)

- **Source File(s)**: [`src/crop/ffmpeg/__init__.py`](../src/crop/ffmpeg/__init__.py), [`src/crop/ffmpeg/probe.py`](../src/crop/ffmpeg/probe.py), [`src/crop/ffmpeg/command.py`](../src/crop/ffmpeg/command.py), [`src/crop/ffmpeg/runner.py`](../src/crop/ffmpeg/runner.py)
- **CLI Entry Point**: Consumed internally by [`src/crop/__init__.py`](../src/crop/__init__.py) and [`src/crop/server.py`](../src/crop/server.py); no direct script entry point.
- **Architectural Role**: Encapsulates all media inspection, pure `ffmpeg` argument-vector construction, frame/proxy generation, and background export execution. Rather than wrapping the unmaintained `kkroening/ffmpeg-python` library, the package executes `ffprobe` and `ffmpeg` directly via `subprocess` and `asyncio.create_subprocess_exec`, guaranteeing 1:1 parity between the previewed shell command and the executed encode, real-time `-progress pipe:1` parsing, and clean subprocess termination.

## Execution Flow (`crop.ffmpeg`)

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

## Data Models, Constants, & State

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

### Export engine additions

All of this lives in the pure `command.py` and is shared by `/api/export/command`, `/api/export` and `/api/batch`.

| Feature | `ExportOptions` / helper | Behaviour |
| :--- | :--- | :--- |
| Presets | `EXPORT_PRESETS` (`GET /api/presets`) | Discord 10 MB / 50 MB, Slack GIF, WhatsApp, X/Twitter: bundles of format, size target, max dimension and fps. The UI applies them to the form; they are editable defaults, not enforced limits. |
| Size-targeted MP4 | `rate_mode="size"`, `video_target_kb` | libx264 only. `build_x264_size_commands()` derives the video bitrate from the target size and output duration (AAC 128k reserved) and returns two passes via the shared `_two_pass_commands()`. |
| Lossless trim (stream copy) | `stream_copy=True` | Video-only instant cut using `-c:v copy -avoid_negative_ts make_zero` (with audio copy/AAC/mute). Requires full-frame video with no crop, rotation, scale, speed, FPS, burned subtitles, or multiple segments. |
| Speed preset & WebM CRF | `preset`, `webm_rate_mode` (`size` \| `crf`), `webm_crf` | `libx264` speed presets (`ultrafast`..`veryslow`) are exposed in the UI. Two-pass and single-pass CRF WebM (`-b:v 0`) both pass `-deadline good -cpu-used 2 -row-mt 1`. |
| Loudness & subtitles | `loudnorm`, `subtitle_mode` (`strip` \| `copy` \| `burn`) | `loudnorm` appends EBU R128 `loudnorm=I=-16:TP=-1.5:LRA=11` to the audio chain (forcing AAC re-encode). Subtitle mode strips (`-sn`), copies (`-c:s mov_text` / `copy`), or burns in via `subtitles=` before `crop`. |
| Silence & keyframes | `build_silencedetect_command()`, `parse_silencedetect_output()`, `async_probe_keyframes()` | `/silencedetect` scans audio with `silencedetect` and inverts silent spans into padded keep-segments. `/keyframes` reads container packet flags (`K`) with zero decoding for `Shift+←/→` keyframe jumping. |
| Scale | `max_dimension` | Downscale-only `scale` (even-snapped cap, `-2` on the other side). Never upscales. |
| Speed / fps | `speed`, `fps` | `setpts=PTS/speed` then `fps`; audio gets an `atempo` chain (each stage 0.5-2.0). Speed forces an AAC re-encode even when audio is `copy`. `-t` moves before `-i` when speed is not 1. |
| Rotate / flip | `rotate`, `flip_h`, `flip_v` | Applied **after** `crop` so crop coordinates stay in the displayed frame; output-only (the preview is not rotated). |
| Multiple segments | `normalize_segments()`, `resolve_cut()`, `_segment_input_args()`, `_concat_graph()` | Segments are clamped, sorted and merged; a segment list covering the whole clip collapses to none. Exports pass one input-seeking `-ss <start> -t <duration> -i <source>` per segment (omitting `-ss` when `start == 0`) and join them with `concat` in a filtergraph, avoiding full-file decode and buffering stalls. |
| Audio only | `output_format="audio"`, `audio_format` (`mp3`, `m4a`, `opus`) | `-vn` with `libmp3lame` / `aac` / `libopus`; the suffix is forced from the format (`forced_output_suffix()`). |
| Size estimate | `estimate_output_size_kb()`, `export_output_duration()` | Exact for size targets; a rough guess otherwise: CRF video scales the source bitrate by crop area, downscale cap, fps, speed, encoder and x264 preset; GIF by pixels × fps; audio by its fixed bitrate. Returned by the preview endpoint as `estimated_kb` / `estimate_kind`. |
| Web-safe output | `web_safe` (default on), `_web_output_args()` | Video and WebM only. `-map_metadata -1 -map_chapters -1 -sn -dn`, `+bitexact` (no encoder/library tags), `-max_muxing_queue_size 1024`, `-profile:v high` for H.264, and stereo 48 kHz AAC whenever audio is re-encoded (`_aac_args()`). Platforms such as Discord and X reject some embedded subtitle/data tracks and odd metadata atoms. |
| HDR to SDR | `tonemap` (default on), `source_hdr`, `HDR_TONEMAP_FILTERS` | `source_hdr` comes from the probe (`is_hdr_stream()`: PQ/HLG transfer, or BT.2020 primaries without an SDR transfer). The video chain gains `zscale` linearise, float RGB, BT.709 primaries, Hable `tonemap`, limited-range BT.709, `yuv420p`, `sidedata=mode=delete` right after `crop`, and the output is tagged `-colorspace/-color_primaries/-color_trc bt709 -color_range tv`. Not applied to GIF or audio. Needs ffmpeg built with libzimg (`zscale`). |
| Full-frame crop | `crop_is_full_frame()`, `_Context.crop_active` | A crop covering the whole frame emits no `crop=` stage (and no `-vf` at all when nothing else is filtering), for video, WebM and GIF. |
| Measured estimate | `plan_estimate_samples()`, `build_estimate_command()`, `measured_size_kb()` | Test-encodes three 2 s windows (centred at 15/50/85 % of the kept footage, inside the kept segments; clips of about 7 s or less are encoded whole) with the real settings, then extrapolates to the full output (`extrapolate_size_kb()`). Two corrections, both read from container packets via `ffprobe` (no decoding): delta frames are extrapolated per frame while keyframes are added back at the realistic count (one per 250 frames), because a 2 s sample holds a whole keyframe; and the source's overall bitrate (input file size / duration) is compared with its bitrate inside the sampled windows, scaling the result by that ratio to the power 0.25 (clamped) so unrepresentative samples are pulled back. Intra-only output (GIF) skips the keyframe model, and a clip that was sampled whole returns its real size. Speed is accounted for. Checked on a 1080p 21 s clip over five settings, the error is -3 to -5 % (plain extrapolation was +9 to +56 %). Size targets, WebM and audio-only are exact or fixed and are not measured. |
| Crop as percent | `crop_from_percent()` | Used by batch export to resolve a crop box against each file's own dimensions. |
| Snapshot | `build_snapshot_command()` | Single cropped PNG frame (`-frames:v 1`), seeked before `-i`. |
| Border detection | `build_cropdetect_command()`, `parse_cropdetect_output()` | `cropdetect` over three sample windows (15/50/80%) using `-noaccurate_seek`; the last `crop=` per window is merged into a bounding box. |
| Timeline images | `build_thumbnail_strip_command()`, `build_waveform_command()` | Thumbnail strip: one `-noaccurate_seek` fast-seeked input per tile (bucketed to multiples of 8 in the UI) joined with `hstack`. Waveform: `aresample=8000` + mono `showwavespic`, white on black (tinted in CSS with a luminance mask). |

`FFmpegRunner` also owns the batch queue (`Batch`, `BatchItem`, `start_batch()`, `cancel_batch()`: sequential, one failure does not stop the rest), `build_artifact()` (shared, shielded task writing a temp file then atomic `replace()` for timeline images), `run_command()`, and `recent_jobs()` for the history panel. `ExportJob` snapshots carry `pass_index`, `pass_count`, `output_size`, `label` and `created_at`. `shutdown()` cancels batch tasks and artifact tasks before running jobs.

## Symbol & Function Inventory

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

## CLI Flag & Option Mapping Matrix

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

## Internal Mechanics, Error Handling, & Signal Contract

- **Rotation-Aware Display Coordinates**: `ffmpeg` automatically applies display-matrix rotation before evaluating `-vf` filters by default. `parse_probe_json()` mirrors this by swapping `display_width` and `display_height` whenever `rotation in (90, 270)`, guaranteeing browser SVG pixel coordinates align 1:1 with `-vf crop=w:h:x:y`.
- **MKV vs WebM Container Disambiguation**: `ffprobe` reports `format_name="matroska,webm"` for both `.mkv` and `.webm` files. `_is_browser_playable()` checks `path.suffix.lower()` alongside codec and 8-bit `pix_fmt` so `.mkv` files properly trigger proxy fallback rather than failing inside `<video>`.
- **Backpressure-Safe SSE Queues**: `ExportJob.notify()` caps each subscriber queue at `maxsize=64` and evicts the oldest snapshot if a slow client lags behind `ffmpeg`'s progress cadence, preventing memory leaks during long encodes.
- **Process Cleanup**: `cancel_export()` deletes any partially written `output_path` after `terminate()`/`kill()` completes, and `shutdown()` cancels all pending proxy tasks and active export jobs on server exit.
