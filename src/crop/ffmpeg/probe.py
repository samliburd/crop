"""Video metadata probing and display-orientation normalization via ffprobe."""

from __future__ import annotations

import asyncio
import json
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

BROWSER_VIDEO_CONTAINERS = frozenset({".mp4", ".m4v", ".mov", ".webm"})
MP4_COMPAT_CODECS = frozenset({"h264", "av1"})
WEBM_COMPAT_CODECS = frozenset({"vp8", "vp9", "av1"})
BROWSER_8BIT_PIX_FMTS = frozenset({"yuv420p", "yuvj420p", "nv12"})
BROWSER_AUDIO_CODECS = frozenset({"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le"})


class ProbeError(RuntimeError):
    """Raised when ffprobe fails or a file has no valid video stream."""


@dataclass(slots=True, frozen=True)
class VideoMetadata:
    """Normalized metadata for an opened video file."""

    path: Path
    filename: str
    size_bytes: int
    container_format: str
    duration: float
    raw_width: int
    raw_height: int
    rotation: int
    display_width: int
    display_height: int
    fps: float
    video_codec: str
    pix_fmt: str
    has_audio: bool
    audio_codec: str | None
    browser_playable: bool

    def to_dict(self) -> dict[str, Any]:
        """Serialize metadata to a JSON-safe dictionary for API responses."""
        return {
            "filename": self.filename,
            "size_bytes": self.size_bytes,
            "container_format": self.container_format,
            "duration": round(self.duration, 6),
            "raw_width": self.raw_width,
            "raw_height": self.raw_height,
            "rotation": self.rotation,
            "display_width": self.display_width,
            "display_height": self.display_height,
            "fps": round(self.fps, 6),
            "video_codec": self.video_codec,
            "pix_fmt": self.pix_fmt,
            "has_audio": self.has_audio,
            "audio_codec": self.audio_codec,
            "browser_playable": self.browser_playable,
        }


def _parse_fps(rate_str: str | None) -> float:
    """Parse an ffprobe rational frame-rate string such as '30000/1001'."""
    if not rate_str or rate_str == "0/0":
        return 0.0
    try:
        value = float(Fraction(rate_str))
    except (ValueError, ZeroDivisionError):
        return 0.0
    return value if value > 0.0 else 0.0


def _extract_rotation(video_stream: dict[str, Any]) -> int:
    """Extract normalized clockwise rotation in degrees (0, 90, 180, or 270)."""
    for side_data in video_stream.get("side_data_list") or []:
        side_type = str(side_data.get("side_data_type", "")).lower()
        if "display matrix" in side_type and "rotation" in side_data:
            try:
                return round(float(side_data["rotation"])) % 360
            except (TypeError, ValueError):
                pass

    tags = video_stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return round(float(tags["rotate"])) % 360
        except (TypeError, ValueError):
            pass

    return 0


def _is_browser_playable(
    suffix: str,
    video_codec: str,
    pix_fmt: str,
    has_audio: bool,
    audio_codec: str | None,
) -> bool:
    """Heuristically determine whether a file plays reliably in HTML5 <video>."""
    ext = suffix.lower()
    if ext not in BROWSER_VIDEO_CONTAINERS:
        return False

    codec = video_codec.lower()
    fmt = pix_fmt.lower()
    if ext == ".webm":
        video_ok = codec in WEBM_COMPAT_CODECS
    else:
        video_ok = codec in MP4_COMPAT_CODECS and fmt in BROWSER_8BIT_PIX_FMTS

    if not video_ok:
        return False

    if has_audio and audio_codec:
        return audio_codec.lower() in BROWSER_AUDIO_CODECS
    return True


def parse_probe_json(payload: dict[str, Any], path: Path) -> VideoMetadata:
    """Parse raw ffprobe JSON output into normalized VideoMetadata.

    Args:
        payload: Parsed JSON dictionary returned by `ffprobe`.
        path: Path to the probed media file.

    Returns:
        Normalized `VideoMetadata` with display-oriented dimensions.

    Raises:
        ProbeError: If no valid video stream or positive dimensions are found.
    """
    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise ProbeError(f"No video stream found in '{path.name}'.")

    raw_width = int(video_stream.get("width") or 0)
    raw_height = int(video_stream.get("height") or 0)
    if raw_width <= 0 or raw_height <= 0:
        raise ProbeError(f"Invalid video dimensions ({raw_width}x{raw_height}) in '{path.name}'.")

    rotation = _extract_rotation(video_stream)
    if rotation in (90, 270):
        display_width, display_height = raw_height, raw_width
    else:
        display_width, display_height = raw_width, raw_height

    fps = _parse_fps(video_stream.get("avg_frame_rate")) or _parse_fps(
        video_stream.get("r_frame_rate")
    )
    if fps <= 0.0:
        fps = 30.0

    duration_raw = fmt.get("duration") or video_stream.get("duration") or 0.0
    try:
        duration = max(0.0, float(duration_raw))
    except (TypeError, ValueError):
        duration = 0.0

    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    has_audio = audio_stream is not None
    audio_codec = str(audio_stream.get("codec_name")) if audio_stream and audio_stream.get("codec_name") else None

    video_codec = str(video_stream.get("codec_name") or "unknown")
    pix_fmt = str(video_stream.get("pix_fmt") or "unknown")
    container_format = str(fmt.get("format_name") or path.suffix.lstrip("."))

    try:
        size_bytes = int(fmt.get("size") or path.stat().st_size)
    except (OSError, TypeError, ValueError):
        size_bytes = 0

    return VideoMetadata(
        path=path,
        filename=path.name,
        size_bytes=size_bytes,
        container_format=container_format,
        duration=duration,
        raw_width=raw_width,
        raw_height=raw_height,
        rotation=rotation,
        display_width=display_width,
        display_height=display_height,
        fps=fps,
        video_codec=video_codec,
        pix_fmt=pix_fmt,
        has_audio=has_audio,
        audio_codec=audio_codec,
        browser_playable=_is_browser_playable(
            suffix=path.suffix,
            video_codec=video_codec,
            pix_fmt=pix_fmt,
            has_audio=has_audio,
            audio_codec=audio_codec,
        ),
    )


def _ffprobe_args(path: Path) -> list[str]:
    return [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]


def probe_video(path: Path) -> VideoMetadata:
    """Synchronously probe a local video file using ffprobe."""
    if not path.is_file():
        raise ProbeError(f"Video file not found: {path}")

    proc = subprocess.run(
        _ffprobe_args(path),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"ffprobe exited with code {proc.returncode}"
        raise ProbeError(f"Failed to probe '{path.name}': {detail}")

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Invalid ffprobe JSON output for '{path.name}': {exc}") from exc

    return parse_probe_json(payload, path)


async def async_probe_video(path: Path) -> VideoMetadata:
    """Asynchronously probe a local video file using ffprobe."""
    if not path.is_file():
        raise ProbeError(f"Video file not found: {path}")

    proc = await asyncio.create_subprocess_exec(
        *_ffprobe_args(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        detail = stderr_bytes.decode(errors="replace").strip() or f"ffprobe exited with code {proc.returncode}"
        raise ProbeError(f"Failed to probe '{path.name}': {detail}")

    try:
        payload = json.loads(stdout_bytes.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Invalid ffprobe JSON output for '{path.name}': {exc}") from exc

    return parse_probe_json(payload, path)
