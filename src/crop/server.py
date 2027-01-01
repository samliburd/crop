"""Starlette ASGI backend for video streaming, frame/proxy fallback, and ffmpeg exports."""

from __future__ import annotations

import asyncio
import contextlib
import json
import mimetypes
import re
import sys
import uuid
from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator
from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.datastructures import UploadFile
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from crop.ffmpeg.command import (
    CropSpec,
    ExportOptions,
    TrimSpec,
    EXPORT_PRESETS,
    build_cropdetect_command,
    build_silencedetect_command,
    SampleStats,
    build_estimate_command,
    cut_duration,
    extrapolate_size_kb,
    crop_from_percent,
    crop_is_full_frame,
    build_snapshot_command,
    build_thumbnail_strip_command,
    build_waveform_command,
    parse_cropdetect_output,
    parse_silencedetect_output,
    build_export_commands,
    estimate_output_size_kb,
    export_output_duration,
    forced_output_suffix,
    format_commands,
    measured_size_kb,
    normalize_crop,
    plan_estimate_samples,
    resolve_cut,
)
from crop.ffmpeg.probe import (
    ProbeError,
    async_packet_stats,
    async_probe_keyframes,
    async_probe_payload,
    async_probe_video,
    build_media_report,
)
from crop.ffmpeg.runner import BatchItem, FFmpegRunner, detect_available_encoders
from crop.registry import VideoEntry, VideoRegistry, sanitize_filename, suggest_output_path

STATIC_DIR = Path(__file__).resolve().parent / "static"
CHUNK_SIZE = 64 * 1024
UPLOAD_CHUNK_SIZE = 1024 * 1024
THUMB_HEIGHT = 36  # px; must match the timeline lane height in styles.css

_MEDIA_TYPE_OVERRIDES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
}

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _guess_media_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _MEDIA_TYPE_OVERRIDES:
        return _MEDIA_TYPE_OVERRIDES[ext]
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    """Parse an HTTP `Range: bytes=...` header into an inclusive `(start, end)` pair."""
    match = _RANGE_RE.match(range_header.strip())
    if not match or file_size <= 0:
        return None
    start_str, end_str = match.groups()
    if not start_str and not end_str:
        return None

    if not start_str:
        suffix_len = int(end_str)
        if suffix_len <= 0:
            return None
        start = max(0, file_size - suffix_len)
        end = file_size - 1
        return start, end

    start = int(start_str)
    end = int(end_str) if end_str else file_size - 1
    if start >= file_size:
        return None
    end = min(end, file_size - 1)
    if end < start:
        return None
    return start, end


async def _iter_file_range(
    path: Path,
    start: int,
    end: int,
    request: Request | None = None,
) -> AsyncIterator[bytes]:
    """Yield an inclusive byte range in `CHUNK_SIZE` blocks.

    Browsers abort range requests constantly (seeking, looping the trim region), and
    Starlette's `StreamingResponse` does not stop a generator when the client goes away,
    so without the `is_disconnected()` check the rest of a large file is written into a
    dead socket and asyncio logs `socket.send() raised exception.` for every write.
    Reads run in a worker thread so a large file never blocks the event loop.
    """
    remaining = end - start + 1
    with path.open("rb") as handle:
        handle.seek(start)
        while remaining > 0:
            if request is not None and await request.is_disconnected():
                return
            chunk = await asyncio.to_thread(handle.read, min(CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _range_file_response(request: Request, file_path: Path) -> Response:
    if not file_path.is_file():
        return JSONResponse({"error": "Media file not found"}, status_code=404)

    file_size = file_path.stat().st_size
    media_type = _guess_media_type(file_path)
    range_header = request.headers.get("range")

    if not range_header:
        return StreamingResponse(
            _iter_file_range(file_path, 0, max(0, file_size - 1), request) if file_size > 0 else iter(()),
            status_code=200,
            media_type=media_type,
            headers={
                "Accept-Ranges": "bytes",
                "Content-Length": str(file_size),
            },
        )

    parsed = _parse_range_header(range_header, file_size)
    if parsed is None:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}"},
        )

    start, end = parsed
    content_length = end - start + 1
    return StreamingResponse(
        _iter_file_range(file_path, start, end, request),
        status_code=206,
        media_type=media_type,
        headers={
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Content-Length": str(content_length),
        },
    )


_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class _NoCacheAppStaticFiles(StaticFiles):
    """Force revalidation for app JS/CSS so browser caches never pair new HTML with stale CSS."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        if not path.startswith("vendor/"):
            response.headers["Cache-Control"] = "no-cache"
        return response


class _SameOriginMiddleware:
    """Block cross-origin browser writes to local endpoints while permitting same-origin/CLI calls."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") in _MUTATING_METHODS:
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope.get("headers") or []}
            fetch_site = headers.get("sec-fetch-site", "").strip().lower()
            if fetch_site and fetch_site not in {"same-origin", "none"}:
                resp = JSONResponse({"error": "Cross-origin request blocked"}, status_code=403)
                await resp(scope, receive, send)
                return
            origin = headers.get("origin", "").strip()
            host = headers.get("host", "").strip().lower()
            if origin and host and urlparse(origin).netloc.lower() != host:
                resp = JSONResponse({"error": "Cross-origin request blocked"}, status_code=403)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _parse_options(payload: dict[str, Any]) -> ExportOptions:
    """Build validated `ExportOptions` from an export/batch payload (raises ValueError)."""
    return ExportOptions(
        encoder=payload.get("encoder", "libx264"),
        crf=int(payload.get("crf", 18)),
        preset=str(payload.get("preset", "medium")),
        audio_mode=payload.get("audio_mode", "copy"),
        even_snap=bool(payload.get("even_snap", True)),
        overwrite=bool(payload.get("overwrite", False)),
        output_format=payload.get("output_format", "video"),
        gif_max_dimension=int(payload.get("gif_max_dimension", 480)),
        gif_fps=float(payload.get("gif_fps", 15)),
        gif_speed=float(payload.get("gif_speed", 1)),
        gif_denoise=str(payload.get("gif_denoise", "off")),
        webm_target_kb=int(payload.get("webm_target_kb", 4000)),
        webm_rate_mode=str(payload.get("webm_rate_mode", "size")),
        webm_crf=int(payload.get("webm_crf", 30)),
        max_dimension=int(payload.get("max_dimension", 0)),
        speed=float(payload.get("speed", 1)),
        fps=float(payload.get("fps", 0)),
        rotate=int(payload.get("rotate", 0)),
        flip_h=bool(payload.get("flip_h", False)),
        flip_v=bool(payload.get("flip_v", False)),
        web_safe=bool(payload.get("web_safe", True)),
        tonemap=bool(payload.get("tonemap", True)),
        rate_mode=str(payload.get("rate_mode", "crf")),
        stream_copy=bool(payload.get("stream_copy", False)),
        video_target_kb=int(payload.get("video_target_kb", 8000)),
        audio_format=str(payload.get("audio_format", "mp3")),
        loudnorm=bool(payload.get("loudnorm", False)),
        subtitle_mode=str(payload.get("subtitle_mode", "strip")),
    )


def _parse_export_payload(
    payload: dict[str, Any],
    entry: VideoEntry,
) -> tuple[CropSpec, TrimSpec | None, list[TrimSpec], ExportOptions, Path]:
    meta = entry.metadata
    crop_raw = payload.get("crop") or {}
    crop = CropSpec(
        x=int(crop_raw.get("x", 0)),
        y=int(crop_raw.get("y", 0)),
        w=int(crop_raw.get("w", meta.display_width)),
        h=int(crop_raw.get("h", meta.display_height)),
    )

    trim_raw = payload.get("trim")
    trim: TrimSpec | None = None
    if isinstance(trim_raw, dict) and trim_raw.get("start") is not None and trim_raw.get("end") is not None:
        trim = TrimSpec(start=float(trim_raw["start"]), end=float(trim_raw["end"]))

    segments_raw = payload.get("segments")
    segments: list[TrimSpec] = []
    if isinstance(segments_raw, list):
        segments = [
            TrimSpec(start=float(seg["start"]), end=float(seg["end"]))
            for seg in segments_raw
            if isinstance(seg, dict) and seg.get("start") is not None and seg.get("end") is not None
        ]

    options = _parse_options(payload)

    raw_output = str(payload.get("output_path") or "").strip()
    output_path = Path(raw_output).expanduser() if raw_output else entry.default_output_path
    if not output_path.is_absolute():
        output_path = entry.default_output_path.parent / output_path
    forced_suffix = forced_output_suffix(options)
    if forced_suffix and output_path.suffix.lower() != forced_suffix:
        output_path = output_path.with_suffix(forced_suffix)
    output_path = output_path.resolve()

    if output_path == meta.path.resolve():
        raise ValueError("Output path cannot overwrite the original source video.")

    return crop, trim, segments, options, output_path


def _unique_path(directory: Path, stem: str, suffix: str, reserved: set[Path] | None = None) -> Path:
    """Pick `<stem><suffix>`, `<stem>_2<suffix>`, ... that neither exists nor is already reserved."""
    taken = reserved or set()
    candidate = directory / f"{stem}{suffix}"
    index = 2
    while candidate.exists() or candidate in taken:
        candidate = directory / f"{stem}_{index}{suffix}"
        index += 1
    return candidate


def create_app(
    initial_video: Path | None = None,
    initial_videos: Sequence[Path] | None = None,
) -> Starlette:
    """Create the Starlette ASGI application for the video cropper."""
    registry = VideoRegistry()
    runner = FFmpegRunner(registry.cache_dir)

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        startup_paths: list[Path] = []
        if initial_video is not None:
            startup_paths.append(initial_video)
        if initial_videos:
            startup_paths.extend(initial_videos)
        first_id: str | None = None
        for raw_path in startup_paths:
            resolved = raw_path.expanduser().resolve()
            metadata = await async_probe_video(resolved)
            entry = registry.register_local(metadata)
            if first_id is None:
                first_id = entry.video_id
        if first_id is not None:
            registry.select(first_id)
        try:
            yield
        finally:
            await runner.shutdown()
            registry.cleanup()

    async def index(_request: Request) -> Response:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-store"},
        )

    async def health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "platform": sys.platform,
                "encoders": detect_available_encoders(),
            }
        )

    async def save_snapshot(request: Request) -> JSONResponse:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        meta = entry.metadata
        try:
            timestamp = max(0.0, min(float(payload.get("t", 0.0)), meta.duration))
            fmt = str(payload.get("format", "png")).lower()
            if fmt not in {"png", "jpg"}:
                raise ValueError(f"Unsupported snapshot format: {fmt!r}")
            options = ExportOptions(
                rotate=int(payload.get("rotate", 0)),
                flip_h=bool(payload.get("flip_h", False)),
                flip_v=bool(payload.get("flip_v", False)),
            )
            crop_raw = payload.get("crop")
            crop = (
                CropSpec(
                    x=int(crop_raw.get("x", 0)), y=int(crop_raw.get("y", 0)),
                    w=int(crop_raw.get("w", meta.display_width)), h=int(crop_raw.get("h", meta.display_height)),
                )
                if isinstance(crop_raw, dict)
                else None
            )
            ms = round(timestamp * 1000)
            base_stem = Path(meta.filename).stem or "video"
            stem = f"{base_stem}_frame_{ms // 60000:02d}m{ms // 1000 % 60:02d}s{ms % 1000:03d}"
            output_path = _unique_path(entry.default_output_path.parent, stem, f".{fmt}").resolve()
            argv = build_snapshot_command(
                meta.path, output_path, timestamp=timestamp,
                frame_width=meta.display_width, frame_height=meta.display_height,
                crop=crop, options=options,
            )
        except (ValueError, TypeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        code, _out, err = await runner.run_command(argv)
        if code != 0 or not output_path.is_file():
            detail = err.decode(errors="replace").strip().splitlines()[-1:] or ["Frame export failed"]
            return JSONResponse({"error": detail[0]}, status_code=500)
        return JSONResponse({"output_path": str(output_path)})

    async def detect_crop(request: Request) -> JSONResponse:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        meta = entry.metadata
        # Sample a few windows across the clip and merge them, so a dark opening scene
        # does not hide the real picture area.
        length = min(2.0, max(0.5, meta.duration))
        latest = max(0.0, meta.duration - length)
        starts = sorted({min(latest, meta.duration * frac) for frac in (0.15, 0.5, 0.8)})
        results = await asyncio.gather(
            *(runner.run_command(build_cropdetect_command(meta.path, start=start, length=length)) for start in starts)
        )
        found = parse_cropdetect_output([err.decode(errors="replace") for _code, _out, err in results])
        if found is None:
            return JSONResponse({"error": "Could not detect a crop area"}, status_code=422)
        norm = normalize_crop(found, meta.display_width, meta.display_height, even_snap=True)
        full = norm == CropSpec(0, 0, meta.display_width & ~1, meta.display_height & ~1)
        return JSONResponse(
            {"crop": {"x": norm.x, "y": norm.y, "w": norm.w, "h": norm.h}, "borders_found": not full}
        )

    async def detect_silence(request: Request) -> JSONResponse:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        meta = entry.metadata
        if not meta.has_audio:
            return JSONResponse({"error": "This video has no audio stream."}, status_code=400)
        try:
            payload = await request.json() if await request.body() else {}
        except json.JSONDecodeError:
            payload = {}
        try:
            noise_db = max(-80.0, min(-5.0, float(payload.get("noise_db", -35.0))))
            min_duration = max(0.1, min(30.0, float(payload.get("min_duration", 0.5))))
        except (TypeError, ValueError):
            return JSONResponse({"error": "Invalid silence detection parameters"}, status_code=400)
        argv = build_silencedetect_command(meta.path, noise_db=noise_db, min_duration=min_duration)
        code, _out, err = await runner.run_command(argv)
        if code != 0:
            tail = err.decode(errors="replace").strip().splitlines()[-1:] or ["Silence detection failed"]
            return JSONResponse({"error": tail[0]}, status_code=500)
        segments = parse_silencedetect_output(err.decode(errors="replace"), meta.duration)
        return JSONResponse(
            {"segments": [{"start": s.start, "end": s.end} for s in segments]}
        )

    async def get_keyframes(request: Request) -> JSONResponse:
        video_id = request.path_params["video_id"]
        entry = registry.get(video_id)
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        cached = runner.keyframe_cache.get(video_id)
        if cached is None:
            try:
                cached = await async_probe_keyframes(entry.metadata.path)
            except ProbeError as exc:
                return JSONResponse({"error": str(exc)}, status_code=422)
            runner.keyframe_cache[video_id] = cached
        return JSONResponse({"keyframes": cached})

    async def measure_estimate(request: Request) -> JSONResponse:
        """Estimate the output size by test-encoding a few short windows with the real settings."""
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
        entry = registry.get(str(payload.get("video_id") or ""))
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        meta = entry.metadata
        try:
            crop, trim, segments, options, output_path = _parse_export_payload(payload, entry)
            cut = resolve_cut(trim, segments, meta.duration)
            out_duration = export_output_duration(
                duration=meta.duration, trim=trim, segments=segments, options=options
            )
            if (
                options.output_format == "audio"
                or (options.output_format == "webm" and options.webm_rate_mode == "size")
                or (options.output_format == "video" and (options.rate_mode == "size" or options.stream_copy))
            ):
                # Targets, fixed-bitrate audio, and stream copy do not need sample encodes.
                norm = normalize_crop(crop, meta.display_width, meta.display_height, even_snap=True)
                source_kbps = meta.size_bytes * 8 / 1000 / max(0.05, meta.duration)
                est = estimate_output_size_kb(
                    options, out_duration=out_duration, crop_area_ratio=1.0,
                    source_kbps=source_kbps, has_audio=meta.has_audio, crop_size=(norm.w, norm.h),
                    source_fps=meta.fps,
                )
                return JSONResponse(
                    {"estimated_kb": est[0] if est else None, "estimate_kind": est[1] if est else None}
                )
            windows = plan_estimate_samples(cut, meta.duration)
            suffix = output_path.suffix or ".mp4"
            tag = uuid.uuid4().hex[:8]
            temp_paths = [runner.cache_dir / f"estimate_{tag}_{i}{suffix}" for i in range(len(windows))]
            argvs = [
                build_estimate_command(
                    meta.path, out, window,
                    frame_width=meta.display_width, frame_height=meta.display_height,
                    duration=meta.duration, has_audio=meta.has_audio, crop=crop,
                    options=options, source_hdr=meta.hdr,
                )
                for window, out in zip(windows, temp_paths, strict=True)
            ]
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        sem = asyncio.Semaphore(3)

        async def _run_sample(
            argv: list[str], window: TrimSpec, out_file: Path
        ) -> tuple[int, SampleStats | None]:
            async with sem:
                code, _out, err = await asyncio.wait_for(runner.run_command(argv), timeout=120)
                if code != 0 or not out_file.is_file():
                    tail = err.decode(errors="replace").strip().splitlines()[-2:]
                    raise RuntimeError("Sample encode failed: " + " ".join(tail))
                size = out_file.stat().st_size
                try:
                    made, source = await asyncio.gather(
                        async_packet_stats(out_file),
                        async_packet_stats(meta.path, start=window.start, length=window.end - window.start),
                    )
                except ProbeError:
                    return size, None
                return size, SampleStats(
                    seconds=window.end - window.start, key_bytes=made.key_bytes,
                    nonkey_bytes=made.nonkey_bytes, key_count=made.key_count, frames=made.frames,
                    other_bytes=made.other_bytes, source_bytes=source.total_bytes,
                )

        try:
            results = await asyncio.gather(
                *(_run_sample(argv, window, out_file) for argv, window, out_file in zip(argvs, windows, temp_paths, strict=True))
            )
        except TimeoutError:
            return JSONResponse({"error": "Sample encode timed out"}, status_code=504)
        except RuntimeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        finally:
            for path in temp_paths:
                path.unlink(missing_ok=True)

        sizes = [r[0] for r in results]
        stats = [r[1] for r in results if r[1] is not None]

        speed = options.gif_speed if options.output_format == "gif" else options.speed
        if len(stats) == len(windows):
            kb = extrapolate_size_kb(
                stats, speed=speed, out_duration=out_duration,
                kept_seconds=cut_duration(cut, meta.duration),
                source_bytes=meta.size_bytes, source_duration=meta.duration,
            )
        else:
            kb = measured_size_kb(sizes, windows, speed=speed, out_duration=out_duration)
        return JSONResponse(
            {
                "estimated_kb": kb,
                "estimate_kind": "measured",
                "sampled_seconds": round(sum(w.end - w.start for w in windows), 3),
            }
        )

    async def output_suggestion(request: Request) -> JSONResponse:
        """Collision-free default output path for a cropped (`_cropped`) or uncropped (`_N`) export."""
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        ext = request.query_params.get("ext") or ".mp4"
        if not re.fullmatch(r"\.[A-Za-z0-9]{1,5}", ext):
            return JSONResponse({"error": "Invalid extension"}, status_code=400)
        cropped = request.query_params.get("cropped") == "1"
        stem = Path(entry.metadata.filename).stem or "video"
        target = suggest_output_path(entry.default_output_path.parent, stem, ext, cropped=cropped)
        return JSONResponse({"output_path": str(target)})

    async def media_report(request: Request) -> JSONResponse:
        """MediaInfo-style detail sections for the info dialog's advanced view."""
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        meta = entry.metadata
        try:
            payload = await async_probe_payload(meta.path)
        except ProbeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=422)
        # Uploads never expose their temp path: show the bare filename instead.
        name = str(meta.path) if entry.source_kind == "local" else meta.filename
        return JSONResponse({"sections": build_media_report(payload, name, meta.size_bytes)})

    async def timeline_image(request: Request) -> Response:
        """Serve the cached thumbnail strip (`kind=thumbnails`) or audio waveform (`kind=waveform`)."""
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        meta = entry.metadata
        kind = request.path_params["kind"]

        if kind == "thumbnails":
            try:
                tiles = max(2, min(120, int(request.query_params.get("tiles", "24"))))
            except ValueError:
                return JSONResponse({"error": "tiles must be an integer"}, status_code=400)
            target = runner.cache_dir / f"{entry.video_id}_thumbs_{tiles}.jpg"
            media_type = "image/jpeg"

            def make_argv(out: Path) -> list[str]:
                return build_thumbnail_strip_command(
                    meta.path, out, duration=meta.duration, tiles=tiles, height=THUMB_HEIGHT
                )

        elif kind == "waveform":
            if not meta.has_audio:
                return JSONResponse({"error": "Video has no audio stream"}, status_code=404)
            target = runner.cache_dir / f"{entry.video_id}_waveform.png"
            media_type = "image/png"

            def make_argv(out: Path) -> list[str]:
                return build_waveform_command(meta.path, out)

        else:
            return JSONResponse({"error": "Unknown timeline image"}, status_code=404)

        try:
            await runner.build_artifact(target.name, target, make_argv)
        except RuntimeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=500)
        return FileResponse(target, media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})

    def _failed_batch_job(path: Path, message: str) -> BatchItem:
        job = runner.register_job("", path, [], 0.05, label=path.name)
        job.status = "failed"
        job.error = message
        return BatchItem(job=job, argvs=None)

    async def start_batch(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        raw_paths = payload.get("paths")
        paths = [str(p).strip() for p in raw_paths if str(p).strip()] if isinstance(raw_paths, list) else []
        if not paths:
            return JSONResponse({"error": "Add at least one video path"}, status_code=400)
        if len(paths) > 200:
            return JSONResponse({"error": "A batch is limited to 200 files"}, status_code=400)
        try:
            options = _parse_options({**payload, "overwrite": False})
        except (ValueError, TypeError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        crop_pct = payload.get("crop_pct") if isinstance(payload.get("crop_pct"), dict) else {}

        items: list[BatchItem] = []
        reserved: set[Path] = set()
        for raw in paths:
            path = Path(raw).expanduser().resolve()
            try:
                meta = await async_probe_video(path)
                crop = crop_from_percent(crop_pct, meta.display_width, meta.display_height)
                full = crop_is_full_frame(
                    normalize_crop(crop, meta.display_width, meta.display_height, even_snap=True),
                    meta.display_width, meta.display_height,
                )
                output = suggest_output_path(
                    path.parent, path.stem,
                    forced_output_suffix(options) or ".mp4",
                    cropped=not full, reserved=reserved,
                )
                reserved.add(output)
                passlog_prefix = runner.cache_dir / f"{uuid.uuid4().hex[:10]}_2pass"
                argvs = build_export_commands(
                    meta.path, output,
                    frame_width=meta.display_width, frame_height=meta.display_height,
                    duration=meta.duration, has_audio=meta.has_audio, crop=crop,
                    options=options, include_progress=True, source_hdr=meta.hdr, passlog_prefix=str(passlog_prefix),
                )
            except (ProbeError, ValueError) as exc:
                items.append(_failed_batch_job(path, str(exc)))
                continue
            job = runner.register_job(
                "", output, argvs,
                export_output_duration(duration=meta.duration, trim=None, segments=None, options=options),
                label=meta.filename,
            )
            items.append(BatchItem(job=job, argvs=argvs, passlog_prefix=passlog_prefix if len(argvs) > 1 else None))

        batch = runner.start_batch(items)
        return JSONResponse(batch.snapshot(), status_code=202)

    async def get_batch(request: Request) -> JSONResponse:
        batch = runner.batches.get(request.path_params["batch_id"])
        if batch is None:
            return JSONResponse({"error": "Batch not found"}, status_code=404)
        return JSONResponse(batch.snapshot())

    async def cancel_batch(request: Request) -> JSONResponse:
        batch = await runner.cancel_batch(request.path_params["batch_id"])
        if batch is None:
            return JSONResponse({"error": "Batch not found"}, status_code=404)
        return JSONResponse(batch.snapshot())

    async def list_exports(_request: Request) -> JSONResponse:
        return JSONResponse({"exports": runner.recent_jobs()})

    async def list_presets(_request: Request) -> JSONResponse:
        return JSONResponse({"presets": list(EXPORT_PRESETS)})

    async def get_current_video(_request: Request) -> JSONResponse:
        entry = registry.current()
        return JSONResponse({"video": entry.to_dict() if entry else None})

    async def list_videos(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "current_video_id": registry.current_video_id,
                "videos": [entry.to_dict() for entry in registry.list_entries()],
            }
        )

    async def select_video(request: Request) -> JSONResponse:
        entry = registry.select(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        return JSONResponse({"video": entry.to_dict()})

    async def open_path(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        raw_path = str(body.get("path") or "").strip()
        if not raw_path:
            return JSONResponse({"error": "Missing video path"}, status_code=400)

        resolved = Path(raw_path).expanduser().resolve()
        try:
            metadata = await async_probe_video(resolved)
        except ProbeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        entry = registry.register_local(metadata)
        return JSONResponse({"video": entry.to_dict()})

    async def pick_local_file(_request: Request) -> JSONResponse:
        if sys.platform != "darwin":
            return JSONResponse(
                {"error": "Native picker is only available on macOS. Drag & drop or enter a path instead."},
                status_code=501,
            )

        script = (
            'POSIX path of (choose file with prompt "Select a video to crop" '
            'of type {"public.movie", "public.video"})'
        )
        proc = await asyncio.create_subprocess_exec(
            "osascript",
            "-e",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await proc.communicate()
        if proc.returncode != 0:
            err_msg = stderr_bytes.decode(errors="replace").strip()
            if "User canceled" in err_msg or "(-128)" in err_msg:
                return JSONResponse({"cancelled": True})
            return JSONResponse({"error": err_msg or "File picker failed"}, status_code=500)

        chosen = Path(stdout_bytes.decode("utf-8").strip()).resolve()
        try:
            metadata = await async_probe_video(chosen)
        except ProbeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        entry = registry.register_local(metadata)
        return JSONResponse({"video": entry.to_dict()})

    async def upload_video(request: Request) -> JSONResponse:
        form = await request.form()
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            return JSONResponse({"error": "Expected multipart 'file' upload"}, status_code=400)

        safe_name = sanitize_filename(upload.filename or "video.mp4")
        dest_path = registry.upload_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"

        try:
            with dest_path.open("wb") as out_file:
                while True:
                    chunk = await upload.read(UPLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    await asyncio.to_thread(out_file.write, chunk)
        finally:
            await upload.close()

        try:
            metadata = await async_probe_video(dest_path)
        except ProbeError as exc:
            with contextlib.suppress(OSError):
                dest_path.unlink()
            return JSONResponse({"error": str(exc)}, status_code=400)

        entry = registry.register_upload(upload.filename or safe_name, metadata)
        return JSONResponse({"video": entry.to_dict()})

    async def stream_video(request: Request) -> Response:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        return _range_file_response(request, entry.metadata.path)

    async def get_frame(request: Request) -> Response:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)

        try:
            ts = float(request.query_params.get("t", "0"))
        except ValueError:
            ts = 0.0
        try:
            max_width = max(160, min(1920, int(request.query_params.get("w", "1280"))))
        except ValueError:
            max_width = 1280

        try:
            jpeg_bytes = await runner.extract_frame(entry.metadata.path, ts, max_width=max_width)
        except RuntimeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=500)

        return Response(
            content=jpeg_bytes,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store"},
        )

    async def trigger_proxy(request: Request) -> JSONResponse:
        entry = registry.get(request.path_params["video_id"])
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)
        status = runner.start_proxy(entry.video_id, entry.metadata.path)
        return JSONResponse(status)

    async def proxy_endpoint(request: Request) -> Response:
        video_id = request.path_params["video_id"]
        entry = registry.get(video_id)
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)

        if request.query_params.get("status") == "1":
            return JSONResponse(runner.get_proxy_status(video_id))

        proxy_path = runner.proxy_paths.get(video_id)
        if proxy_path is None or not proxy_path.is_file():
            return JSONResponse(runner.get_proxy_status(video_id), status_code=404)
        return _range_file_response(request, proxy_path)

    async def preview_command(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        entry = registry.get(str(payload.get("video_id") or ""))
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)

        try:
            crop, trim, segments, options, output_path = _parse_export_payload(payload, entry)
            meta = entry.metadata
            norm_crop = normalize_crop(
                crop,
                meta.display_width,
                meta.display_height,
                even_snap=True,
            )
            argvs = build_export_commands(
                meta.path,
                output_path,
                frame_width=meta.display_width,
                frame_height=meta.display_height,
                duration=meta.duration,
                has_audio=meta.has_audio,
                crop=crop,
                trim=trim,
                segments=segments,
                options=options,
                include_progress=False,
                source_hdr=meta.hdr,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        out_duration = export_output_duration(
            duration=meta.duration, trim=trim, segments=segments, options=options
        )
        source_kbps = meta.size_bytes * 8 / 1000 / max(0.05, meta.duration)
        area_ratio = (norm_crop.w * norm_crop.h) / max(1, meta.display_width * meta.display_height)
        estimate = estimate_output_size_kb(
            options,
            out_duration=out_duration,
            crop_area_ratio=area_ratio,
            source_kbps=source_kbps,
            has_audio=meta.has_audio,
            crop_size=(norm_crop.w, norm_crop.h),
            source_fps=meta.fps,
        )
        return JSONResponse(
            {
                "command": format_commands(argvs),
                "output_path": str(output_path),
                "estimated_kb": estimate[0] if estimate else None,
                "estimate_kind": estimate[1] if estimate else None,
                "normalized_crop": {
                    "x": norm_crop.x,
                    "y": norm_crop.y,
                    "w": norm_crop.w,
                    "h": norm_crop.h,
                },
            }
        )

    async def start_export(request: Request) -> JSONResponse:
        try:
            payload = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        entry = registry.get(str(payload.get("video_id") or ""))
        if entry is None:
            return JSONResponse({"error": "Video not found"}, status_code=404)

        try:
            crop, trim, segments, options, output_path = _parse_export_payload(payload, entry)
            if output_path.exists() and not options.overwrite:
                return JSONResponse(
                    {
                        "error": f"Output file already exists: {output_path.name}. "
                        "Enable 'Overwrite existing file' or choose a new filename."
                    },
                    status_code=409,
                )

            meta = entry.metadata
            passlog_prefix = runner.cache_dir / f"{uuid.uuid4().hex[:10]}_2pass"
            argvs = build_export_commands(
                meta.path,
                output_path,
                frame_width=meta.display_width,
                frame_height=meta.display_height,
                duration=meta.duration,
                has_audio=meta.has_audio,
                crop=crop,
                trim=trim,
                segments=segments,
                options=options,
                include_progress=True,
                passlog_prefix=str(passlog_prefix),
                source_hdr=meta.hdr,
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        target_duration = export_output_duration(
            duration=entry.metadata.duration, trim=trim, segments=segments, options=options
        )
        job = runner.start_export(
            entry.video_id,
            output_path,
            argvs,
            target_duration,
            passlog_prefix=passlog_prefix if len(argvs) > 1 else None,
            label=meta.filename,
        )
        return JSONResponse(job.snapshot(), status_code=202)

    async def export_progress(request: Request) -> Response:
        job_id = request.path_params["job_id"]
        if job_id not in runner.jobs:
            return JSONResponse({"error": "Export job not found"}, status_code=404)

        async def event_stream() -> AsyncIterator[str]:
            async for snapshot in runner.iter_progress(job_id):
                yield f"data: {json.dumps(snapshot)}\n\n"

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )

    async def cancel_export(request: Request) -> JSONResponse:
        job = await runner.cancel_export(request.path_params["job_id"])
        if job is None:
            return JSONResponse({"error": "Export job not found"}, status_code=404)
        return JSONResponse(job.snapshot())

    async def reveal_file(request: Request) -> JSONResponse:
        if sys.platform != "darwin":
            return JSONResponse({"error": "Reveal in Finder is macOS-only"}, status_code=501)
        try:
            body = await request.json()
        except json.JSONDecodeError:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        target = Path(str(body.get("path") or "")).expanduser().resolve()
        if not target.exists():
            return JSONResponse({"error": "File not found"}, status_code=404)

        proc = await asyncio.create_subprocess_exec("open", "-R", str(target))
        await proc.wait()
        return JSONResponse({"ok": proc.returncode == 0})

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/api/health", health, methods=["GET"]),
        Route("/api/presets", list_presets, methods=["GET"]),
        Route("/api/videos", list_videos, methods=["GET"]),
        Route("/api/videos/current", get_current_video, methods=["GET"]),
        Route("/api/videos/{video_id}/select", select_video, methods=["POST"]),
        Route("/api/videos/open-path", open_path, methods=["POST"]),
        Route("/api/videos/pick-local", pick_local_file, methods=["POST"]),
        Route("/api/videos/upload", upload_video, methods=["POST"]),
        Route("/api/videos/{video_id}/stream", stream_video, methods=["GET"]),
        Route("/api/videos/{video_id}/frame", get_frame, methods=["GET"]),
        Route("/api/videos/{video_id}/snapshot", save_snapshot, methods=["POST"]),
        Route("/api/videos/{video_id}/cropdetect", detect_crop, methods=["POST"]),
        Route("/api/videos/{video_id}/silencedetect", detect_silence, methods=["POST"]),
        Route("/api/videos/{video_id}/keyframes", get_keyframes, methods=["GET"]),
        Route("/api/videos/{video_id}/report", media_report, methods=["GET"]),
        Route("/api/export/estimate", measure_estimate, methods=["POST"]),
        Route("/api/videos/{video_id}/output-suggestion", output_suggestion, methods=["GET"]),
        Route("/api/videos/{video_id}/timeline/{kind}", timeline_image, methods=["GET"]),
        Route("/api/videos/{video_id}/proxy", trigger_proxy, methods=["POST"]),
        Route("/api/videos/{video_id}/proxy", proxy_endpoint, methods=["GET"]),
        Route("/api/batch", start_batch, methods=["POST"]),
        Route("/api/batch/{batch_id}", get_batch, methods=["GET"]),
        Route("/api/batch/{batch_id}/cancel", cancel_batch, methods=["POST"]),
        Route("/api/exports", list_exports, methods=["GET"]),
        Route("/api/export/command", preview_command, methods=["POST"]),
        Route("/api/export", start_export, methods=["POST"]),
        Route("/api/export/{job_id}/progress", export_progress, methods=["GET"]),
        Route("/api/export/{job_id}/cancel", cancel_export, methods=["POST"]),
        Route("/api/reveal", reveal_file, methods=["POST"]),
        Mount("/static", _NoCacheAppStaticFiles(directory=str(STATIC_DIR)), name="static"),
    ]

    return Starlette(
        routes=routes,
        lifespan=lifespan,
        middleware=[Middleware(_SameOriginMiddleware)],
    )
