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
HDR_TRANSFERS = frozenset({"smpte2084", "arib-std-b67"})  # PQ and HLG
SDR_BT2020_TRANSFERS = frozenset({"bt709", "bt2020-10", "bt2020-12", "smpte170m", "iec61966-2-1"})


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
    hdr: bool = False
    color_transfer: str = ""
    color_primaries: str = ""
    has_subtitles: bool = False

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
            "hdr": self.hdr,
            "color_transfer": self.color_transfer,
            "color_primaries": self.color_primaries,
            "has_subtitles": self.has_subtitles,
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


def is_hdr_stream(video_stream: dict[str, Any]) -> bool:
    """True for PQ/HLG transfers, or BT.2020 primaries that are not tagged with an SDR transfer."""
    transfer = str(video_stream.get("color_transfer") or "").lower()
    primaries = str(video_stream.get("color_primaries") or "").lower()
    if transfer in HDR_TRANSFERS:
        return True
    return primaries == "bt2020" and transfer not in SDR_BT2020_TRANSFERS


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
    has_subtitles = any(s.get("codec_type") == "subtitle" for s in streams)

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
        hdr=is_hdr_stream(video_stream),
        color_transfer=str(video_stream.get("color_transfer") or ""),
        color_primaries=str(video_stream.get("color_primaries") or ""),
        has_subtitles=has_subtitles,
    )


def _ffprobe_args(path: Path, *, chapters: bool = False) -> list[str]:
    return [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        *(["-show_chapters"] if chapters else []),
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


async def async_probe_payload(path: Path) -> dict[str, Any]:
    """Raw ffprobe JSON (format, streams and chapters) for the detailed info report."""
    if not path.is_file():
        raise ProbeError(f"Video file not found: {path}")
    proc = await asyncio.create_subprocess_exec(
        *_ffprobe_args(path, chapters=True),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        detail = stderr_bytes.decode(errors="replace").strip() or f"ffprobe exited with code {proc.returncode}"
        raise ProbeError(f"Failed to probe '{path.name}': {detail}")
    try:
        return json.loads(stdout_bytes.decode("utf-8"))  # type: ignore[no-any-return]
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Invalid ffprobe JSON output for '{path.name}': {exc}") from exc


# --------------------------------------------------------------------------------------
# MediaInfo-style report (pure: ffprobe JSON in, labelled sections out)
# --------------------------------------------------------------------------------------

Row = tuple[str, str]


def _num(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # drop NaN


def _grouped(value: float) -> str:
    """Integer with a space as the thousands separator, as MediaInfo prints it."""
    return f"{round(value):,}".replace(",", " ")


def _fmt_bytes(size: float) -> str:
    for unit, factor in (("GiB", 1024**3), ("MiB", 1024**2), ("KiB", 1024)):
        if size >= factor:
            return f"{size / factor:.1f} {unit}" if unit != "KiB" else f"{size / factor:.0f} {unit}"
    return f"{round(size)} bytes"


def _fmt_bitrate(bps: float) -> str:
    return f"{_grouped(bps / 1000)} kb/s"


def _fmt_duration(seconds: float) -> str:
    total_ms = round(seconds * 1000)
    hours, rem = divmod(total_ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    parts = [f"{hours} h"] if hours else []
    if hours or minutes:
        parts.append(f"{minutes} min")
    parts.append(f"{secs} s")
    if ms:
        parts.append(f"{ms} ms")
    return " ".join(parts)


def _fmt_fps(rate: str | None) -> str | None:
    fps = _parse_fps(rate)
    if fps <= 0:
        return None
    text = f"{fps:.3f}".rstrip("0").rstrip(".")
    if rate and "/" in rate and rate.split("/")[1] not in ("1", "0"):
        return f"{text} ({rate}) FPS"
    return f"{text} FPS"


def _chroma_and_space(pix_fmt: str) -> tuple[str | None, str | None]:
    fmt = pix_fmt.lower()
    if not fmt or fmt == "unknown":
        return None, None
    if fmt.startswith(("gbr", "rgb", "bgr", "argb", "bgra", "rgba")):
        return "RGB", None
    space = "Gray" if fmt.startswith("gray") else "YUV"
    for key, label in (("444", "4:4:4"), ("422", "4:2:2"), ("440", "4:4:0"), ("420", "4:2:0"), ("411", "4:1:1")):
        if key in fmt:
            return space, label
    return space, None


def _bit_depth(stream: dict[str, Any]) -> str | None:
    raw = _num(stream.get("bits_per_raw_sample")) or _num(stream.get("bits_per_sample"))
    if raw:
        return f"{round(raw)} bits"
    fmt = str(stream.get("pix_fmt") or "")
    for depth in (16, 14, 12, 10, 9):
        if f"p{depth}" in fmt or f"{depth}le" in fmt or f"{depth}be" in fmt:
            return f"{depth} bits"
    return "8 bits" if fmt else None


def _aspect(stream: dict[str, Any]) -> str | None:
    dar = stream.get("display_aspect_ratio")
    if dar and dar not in ("0:1", "N/A"):
        return str(dar)
    w, h = int(stream.get("width") or 0), int(stream.get("height") or 0)
    if w > 0 and h > 0:
        frac = Fraction(w, h)
        return f"{frac.numerator}:{frac.denominator}" if frac.denominator < 100 else f"{w / h:.3f}:1"
    return None


def _add(rows: list[Row], label: str, value: Any) -> None:
    if value is None or value == "" or value == "N/A":
        return
    rows.append((label, str(value)))


def _stream_duration(stream: dict[str, Any], fallback: float) -> float:
    return _num(stream.get("duration")) or _num((stream.get("tags") or {}).get("DURATION")) or fallback


def _stream_size(stream: dict[str, Any], duration: float, total: float) -> str | None:
    bps = _num(stream.get("bit_rate"))
    if not bps or duration <= 0:
        return None
    size = bps * duration / 8
    share = f" ({round(size / total * 100)}%)" if total > 0 else ""
    return f"{_fmt_bytes(size)}{share}"


def _general_rows(fmt: dict[str, Any], video: dict[str, Any] | None, name: str, size_bytes: int) -> list[Row]:
    tags = {str(k).lower(): v for k, v in (fmt.get("tags") or {}).items()}
    rows: list[Row] = []
    _add(rows, "Complete name", name)
    _add(rows, "Format", fmt.get("format_long_name") or fmt.get("format_name"))
    _add(rows, "Container names", fmt.get("format_name"))
    brand, compat = tags.get("major_brand"), tags.get("compatible_brands")
    if brand:
        _add(rows, "Codec ID", f"{str(brand).strip()} ({compat})" if compat else str(brand).strip())
    _add(rows, "File size", _fmt_bytes(size_bytes) if size_bytes else None)
    duration = _num(fmt.get("duration"))
    _add(rows, "Duration", _fmt_duration(duration) if duration else None)
    bit_rate = _num(fmt.get("bit_rate"))
    _add(rows, "Overall bit rate", _fmt_bitrate(bit_rate) if bit_rate else None)
    if video is not None:
        _add(rows, "Frame rate", _fmt_fps(video.get("avg_frame_rate") or video.get("r_frame_rate")))
    _add(rows, "Title", tags.get("title"))
    _add(rows, "Encoded date", tags.get("creation_time"))
    _add(rows, "Writing application", tags.get("encoder"))
    streams = fmt.get("nb_streams")
    _add(rows, "Streams", streams)
    return rows


def _video_rows(stream: dict[str, Any], fmt_duration: float, total_bytes: float) -> list[Row]:
    rows: list[Row] = []
    tags = {str(k).lower(): v for k, v in (stream.get("tags") or {}).items()}
    _add(rows, "ID", stream.get("index"))
    _add(rows, "Format", stream.get("codec_long_name") or stream.get("codec_name"))
    _add(rows, "Codec", stream.get("codec_name"))
    profile, level = stream.get("profile"), _num(stream.get("level"))
    if profile and profile != "unknown":
        suffix = ""
        if level and level > 0:
            suffix = f"@L{level / 10:g}" if str(stream.get("codec_name")) == "h264" else f"@L{level / 30:g}"
        _add(rows, "Format profile", f"{profile}{suffix}")
    refs = _num(stream.get("refs"))
    if refs and refs > 0:
        _add(rows, "Reference frames", f"{round(refs)} frames")
    _add(rows, "Codec ID", stream.get("codec_tag_string") if stream.get("codec_tag_string") not in ("[0][0][0][0]", "0x0000") else None)
    duration = _stream_duration(stream, fmt_duration)
    _add(rows, "Duration", _fmt_duration(duration) if duration else None)
    bit_rate = _num(stream.get("bit_rate"))
    _add(rows, "Bit rate", _fmt_bitrate(bit_rate) if bit_rate else None)
    width, height = int(stream.get("width") or 0), int(stream.get("height") or 0)
    _add(rows, "Width", f"{_grouped(width)} pixels" if width else None)
    _add(rows, "Height", f"{_grouped(height)} pixels" if height else None)
    _add(rows, "Display aspect ratio", _aspect(stream))
    rotation = _extract_rotation(stream)
    _add(rows, "Rotation", f"{rotation}°" if rotation else None)
    avg, real = stream.get("avg_frame_rate"), stream.get("r_frame_rate")
    _add(rows, "Frame rate mode", "Constant" if avg and avg == real else "Variable" if avg and real else None)
    _add(rows, "Frame rate", _fmt_fps(avg or real))
    space, chroma = _chroma_and_space(str(stream.get("pix_fmt") or ""))
    _add(rows, "Color space", space)
    _add(rows, "Chroma subsampling", chroma)
    _add(rows, "Bit depth", _bit_depth(stream))
    _add(rows, "Pixel format", stream.get("pix_fmt"))
    field = str(stream.get("field_order") or "")
    _add(rows, "Scan type", "Progressive" if field == "progressive" else "Interlaced" if field and field != "unknown" else None)
    _add(rows, "Color range", {"tv": "Limited", "pc": "Full"}.get(str(stream.get("color_range") or "")))
    _add(rows, "Matrix coefficients", stream.get("color_space"))
    _add(rows, "Color primaries", stream.get("color_primaries"))
    _add(rows, "Transfer characteristics", stream.get("color_transfer"))
    if is_hdr_stream(stream):
        _add(rows, "HDR", "Yes (export can tone-map to SDR)")
    fps = _parse_fps(avg or real)
    if bit_rate and width and height and fps:
        _add(rows, "Bits/(Pixel*Frame)", f"{bit_rate / (width * height * fps):.3f}")
    _add(rows, "Stream size (est.)", _stream_size(stream, duration, total_bytes))
    _add(rows, "Writing library", tags.get("encoder"))
    _add(rows, "Language", tags.get("language") if tags.get("language") not in (None, "und") else None)
    disposition = stream.get("disposition") or {}
    _add(rows, "Default", "Yes" if disposition.get("default") else None)
    return rows


def _audio_rows(stream: dict[str, Any], fmt_duration: float, total_bytes: float) -> list[Row]:
    rows: list[Row] = []
    tags = {str(k).lower(): v for k, v in (stream.get("tags") or {}).items()}
    _add(rows, "ID", stream.get("index"))
    _add(rows, "Format", stream.get("codec_long_name") or stream.get("codec_name"))
    _add(rows, "Codec", stream.get("codec_name"))
    _add(rows, "Format profile", stream.get("profile") if stream.get("profile") != "unknown" else None)
    _add(rows, "Codec ID", stream.get("codec_tag_string") if stream.get("codec_tag_string") not in ("[0][0][0][0]", "0x0000") else None)
    duration = _stream_duration(stream, fmt_duration)
    _add(rows, "Duration", _fmt_duration(duration) if duration else None)
    bit_rate = _num(stream.get("bit_rate"))
    _add(rows, "Bit rate", _fmt_bitrate(bit_rate) if bit_rate else None)
    channels = int(stream.get("channels") or 0)
    _add(rows, "Channel(s)", f"{channels} channel{'s' if channels != 1 else ''}" if channels else None)
    _add(rows, "Channel layout", stream.get("channel_layout"))
    rate = _num(stream.get("sample_rate"))
    _add(rows, "Sampling rate", f"{rate / 1000:g} kHz" if rate else None)
    depth = int(stream.get("bits_per_sample") or 0) or int(_num(stream.get("bits_per_raw_sample")) or 0)
    _add(rows, "Bit depth", f"{depth} bits" if depth else None)
    _add(rows, "Stream size (est.)", _stream_size(stream, duration, total_bytes))
    _add(rows, "Language", tags.get("language") if tags.get("language") not in (None, "und") else None)
    disposition = stream.get("disposition") or {}
    _add(rows, "Default", "Yes" if disposition.get("default") else None)
    return rows


def _other_rows(stream: dict[str, Any]) -> list[Row]:
    rows: list[Row] = []
    tags = {str(k).lower(): v for k, v in (stream.get("tags") or {}).items()}
    _add(rows, "ID", stream.get("index"))
    _add(rows, "Format", stream.get("codec_long_name") or stream.get("codec_name"))
    _add(rows, "Codec ID", stream.get("codec_tag_string") if stream.get("codec_tag_string") not in ("[0][0][0][0]", "0x0000") else None)
    _add(rows, "Title", tags.get("title") or tags.get("handler_name"))
    _add(rows, "Language", tags.get("language") if tags.get("language") not in (None, "und") else None)
    disposition = stream.get("disposition") or {}
    _add(rows, "Default", "Yes" if disposition.get("default") else None)
    return rows


def build_media_report(payload: dict[str, Any], display_name: str, size_bytes: int = 0) -> list[dict[str, Any]]:
    """MediaInfo-style report: a list of `{"title", "rows": [[label, value], ...]}` sections."""
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []
    video = [s for s in streams if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    text = [s for s in streams if s.get("codec_type") == "subtitle"]
    other = [s for s in streams if s not in video and s not in audio and s not in text]
    total_bytes = float(size_bytes or _num(fmt.get("size")) or 0)
    fmt_duration = _num(fmt.get("duration")) or 0.0

    sections: list[dict[str, Any]] = [
        {"title": "General", "rows": _general_rows(fmt, video[0] if video else None, display_name, int(total_bytes))}
    ]

    def numbered(kind: str, items: list[dict[str, Any]], rows_fn: Any) -> None:
        for i, stream in enumerate(items, start=1):
            title = kind if len(items) == 1 else f"{kind} #{i}"
            sections.append({"title": title, "rows": rows_fn(stream)})

    numbered("Video", video, lambda s: _video_rows(s, fmt_duration, total_bytes))
    numbered("Audio", audio, lambda s: _audio_rows(s, fmt_duration, total_bytes))
    numbered("Text", text, _other_rows)
    numbered("Other", other, _other_rows)
    chapters = payload.get("chapters") or []
    if chapters:
        sections.append({"title": "Menu", "rows": [("Chapters", f"{len(chapters)}")]})
    return [{"title": sec["title"], "rows": [list(r) for r in sec["rows"]]} for sec in sections]


# --------------------------------------------------------------------------------------
# Packet statistics (used by the measured size estimate)
# --------------------------------------------------------------------------------------


@dataclass(slots=True, frozen=True)
class PacketStats:
    """Byte and frame counts read from container packets (no decoding)."""

    key_bytes: int  # video keyframe packets
    nonkey_bytes: int  # other video packets
    key_count: int
    frames: int  # video packets
    other_bytes: int  # audio and everything else
    total_bytes: int


def packet_probe_args(path: Path, *, start: float | None = None, length: float | None = None) -> list[str]:
    """ffprobe argv listing packet size/flags per stream, optionally limited to one window."""
    args = [
        "ffprobe", "-v", "error",
        "-show_entries", "packet=stream_index,size,flags:stream=index,codec_type",
        "-of", "json",
    ]
    if start is not None and length is not None:
        args.extend(["-read_intervals", f"{max(0.0, start):.3f}%+{length:.3f}"])
    args.append(str(path))
    return args


def parse_packet_stats(payload: dict[str, Any]) -> PacketStats:
    """Fold ffprobe packet JSON into `PacketStats` for the first video stream."""
    video_index = next(
        (int(s["index"]) for s in payload.get("streams") or [] if s.get("codec_type") == "video"), 0
    )
    key_bytes = nonkey_bytes = key_count = frames = other = 0
    for pkt in payload.get("packets") or []:
        size = int(pkt.get("size") or 0)
        if int(pkt.get("stream_index", -1)) == video_index:
            frames += 1
            if "K" in str(pkt.get("flags") or ""):
                key_bytes += size
                key_count += 1
            else:
                nonkey_bytes += size
        else:
            other += size
    return PacketStats(key_bytes, nonkey_bytes, key_count, frames, other, key_bytes + nonkey_bytes + other)


async def async_packet_stats(path: Path, *, start: float | None = None, length: float | None = None) -> PacketStats:
    """Packet statistics for a whole file or one `start`/`length` window of it."""
    proc = await asyncio.create_subprocess_exec(
        *packet_probe_args(path, start=start, length=length),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        detail = stderr_bytes.decode(errors="replace").strip() or f"ffprobe exited with code {proc.returncode}"
        raise ProbeError(f"Failed to read packets of '{path.name}': {detail}")
    try:
        return parse_packet_stats(json.loads(stdout_bytes.decode("utf-8")))
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Invalid ffprobe JSON output for '{path.name}': {exc}") from exc


def keyframe_probe_args(path: Path) -> list[str]:
    """ffprobe argv listing container packet timestamps and flags for the first video stream."""
    return [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "packet=pts_time,dts_time,flags",
        "-of", "csv=p=0",
        str(path),
    ]


def parse_keyframe_csv(stdout: str) -> list[float]:
    """Extract sorted, deduplicated keyframe timestamps (seconds) from ffprobe CSV packet output."""
    times: list[float] = []
    for line in stdout.splitlines():
        parts = line.strip().split(",")
        if len(parts) < 3 or "K" not in parts[2]:
            continue
        raw = parts[0] if parts[0] not in ("", "N/A") else parts[1]
        try:
            t = float(raw)
        except ValueError:
            continue
        if t >= 0.0 and (not times or t - times[-1] > 1e-4):
            times.append(round(t, 3))
    times.sort()
    return times


async def async_probe_keyframes(path: Path) -> list[float]:
    """Probe keyframe timestamps from container packets (no video decoding)."""
    proc = await asyncio.create_subprocess_exec(
        *keyframe_probe_args(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout_bytes, stderr_bytes = await proc.communicate()
    if proc.returncode != 0:
        detail = stderr_bytes.decode(errors="replace").strip() or f"ffprobe exited with code {proc.returncode}"
        raise ProbeError(f"Failed to read keyframes of '{path.name}': {detail}")
    return parse_keyframe_csv(stdout_bytes.decode("utf-8", errors="replace"))
