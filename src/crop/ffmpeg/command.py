"""Pure ffmpeg export command construction, validation, and shell formatting."""

from __future__ import annotations

import math
import os
import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

EncoderName = Literal["libx264", "h264_videotoolbox", "hevc_videotoolbox"]
AudioMode = Literal["copy", "aac", "mute"]
OutputFormat = Literal["video", "gif", "webm", "audio"]

VALID_ENCODERS: frozenset[str] = frozenset({"libx264", "h264_videotoolbox", "hevc_videotoolbox"})
VALID_AUDIO_MODES: frozenset[str] = frozenset({"copy", "aac", "mute"})
GIF_DENOISE_FILTERS: dict[str, str | None] = {
    "off": None,
    "light": "hqdn3d=4:4:6:6",
    "strong": "hqdn3d=8:6:10:9",
}
VALID_FORMATS: frozenset[str] = frozenset({"video", "gif", "webm", "audio"})
VALID_RATE_MODES: frozenset[str] = frozenset({"crf", "size"})
VALID_WEBM_RATE_MODES: frozenset[str] = frozenset({"size", "crf"})
VALID_SUBTITLE_MODES: frozenset[str] = frozenset({"strip", "copy", "burn"})
VALID_ROTATIONS: frozenset[int] = frozenset({0, 90, 180, 270})
# suffix, ffmpeg audio encoder args, approximate kbps (for size estimates)
AUDIO_FORMATS: dict[str, tuple[str, tuple[str, ...], int]] = {
    "mp3": (".mp3", ("-c:a", "libmp3lame", "-q:a", "2"), 190),
    "m4a": (".m4a", ("-c:a", "aac", "-b:a", "192k"), 192),
    "opus": (".opus", ("-c:a", "libopus", "-b:a", "128k"), 128),
}
MAX_GIF_DIMENSION = 4096
MAX_DIMENSION = 4096
WEBM_AUDIO_KBPS = 64  # libopus bitrate; reserved out of the size budget when audio is kept
SIZE_MODE_AAC_KBPS = 128  # AAC bitrate used when MP4 targets a file size (copy is unpredictable)
MAX_TARGET_KB = 10_000_000
MAX_WEBM_TARGET_KB = MAX_TARGET_KB
VALID_PRESETS: frozenset[str] = frozenset(
    {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"}
)

# One-click export presets. `options` uses the same keys as the export API payload.
# Platform limits change over time, so treat these as sensible defaults, not guarantees.
EXPORT_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "discord-10",
        "label": "Discord (10 MB)",
        "options": {
            "output_format": "video", "encoder": "libx264", "rate_mode": "size",
            "video_target_kb": 9500, "max_dimension": 1280, "audio_mode": "aac",
        },
    },
    {
        "id": "discord-50",
        "label": "Discord (50 MB)",
        "options": {
            "output_format": "video", "encoder": "libx264", "rate_mode": "size",
            "video_target_kb": 48000, "max_dimension": 1920, "audio_mode": "aac",
        },
    },
    {
        "id": "slack-gif",
        "label": "Slack GIF",
        "options": {
            "output_format": "gif", "gif_max_dimension": 480, "gif_fps": 12, "gif_denoise": "light",
        },
    },
    {
        "id": "whatsapp",
        "label": "WhatsApp (16 MB)",
        "options": {
            "output_format": "video", "encoder": "libx264", "rate_mode": "size",
            "video_target_kb": 15000, "max_dimension": 1280, "audio_mode": "aac",
        },
    },
    {
        "id": "twitter",
        "label": "X / Twitter",
        "options": {
            "output_format": "video", "encoder": "libx264", "rate_mode": "crf",
            "crf": 23, "max_dimension": 1280, "audio_mode": "aac",
        },
    },
)


@dataclass(slots=True, frozen=True)
class CropSpec:
    """Crop rectangle in display-oriented source pixel coordinates."""

    x: int
    y: int
    w: int
    h: int


@dataclass(slots=True, frozen=True)
class TrimSpec:
    """Timeline trim interval in seconds."""

    start: float
    end: float


@dataclass(slots=True, frozen=True)
class ExportOptions:
    """Encoding, audio, and output options for ffmpeg export."""

    encoder: EncoderName = "libx264"
    crf: int = 18
    preset: str = "medium"
    audio_mode: AudioMode = "copy"
    even_snap: bool = True
    overwrite: bool = False
    output_format: OutputFormat = "video"
    gif_max_dimension: int = 480  # longer side in px; 0 keeps the cropped size
    gif_fps: float = 15.0
    gif_speed: float = 1.0
    gif_denoise: str = "off"  # "off" | "light" | "strong": temporal denoise to shrink grainy GIFs
    webm_target_kb: int = 4000  # two-pass VP9 target file size in KB (1 KB = 1000 bytes)
    webm_rate_mode: str = "size"  # "size" (two-pass) | "crf" (single-pass quality)
    webm_crf: int = 30  # VP9 CRF (0..63) when webm_rate_mode == "crf"
    # Video / WebM options (GIF keeps its own gif_* fields above)
    max_dimension: int = 0  # downscale so the longer side is at most this many px; 0 keeps size
    speed: float = 1.0  # playback speed multiplier
    fps: float = 0.0  # output frame rate; 0 keeps the source rate
    rotate: int = 0  # clockwise degrees applied after cropping: 0, 90, 180, 270
    flip_h: bool = False
    flip_v: bool = False
    rate_mode: str = "crf"  # "crf" | "size" (two-pass target size, libx264 only)
    stream_copy: bool = False  # lossless video stream copy (video only, no crop/filters/multi-segment)
    video_target_kb: int = 8000
    audio_format: str = "mp3"  # for output_format == "audio"
    loudnorm: bool = False  # EBU R128 loudness normalization (video, WebM, audio)
    subtitle_mode: str = "strip"  # "strip" | "copy" | "burn" (video only)
    web_safe: bool = True  # strip metadata/chapters/subs and add platform-friendly flags (video, WebM)
    tonemap: bool = True  # tone-map HDR sources to SDR BT.709 (video, WebM)

    def __post_init__(self) -> None:
        if self.encoder not in VALID_ENCODERS:
            raise ValueError(f"Unsupported encoder: {self.encoder!r}")
        if self.audio_mode not in VALID_AUDIO_MODES:
            raise ValueError(f"Unsupported audio mode: {self.audio_mode!r}")
        if self.preset not in VALID_PRESETS:
            raise ValueError(f"Unsupported x264 preset: {self.preset!r}")
        if not (0 <= self.crf <= 51):
            raise ValueError(f"CRF must be between 0 and 51, got {self.crf}")
        if self.output_format not in VALID_FORMATS:
            raise ValueError(f"Unsupported output format: {self.output_format!r}")
        if not (0 <= self.gif_max_dimension <= MAX_GIF_DIMENSION):
            raise ValueError(f"GIF max dimension must be 0..{MAX_GIF_DIMENSION}, got {self.gif_max_dimension}")
        if not math.isfinite(self.gif_fps) or not (0 < self.gif_fps <= 60):
            raise ValueError(f"GIF fps must be in (0, 60], got {self.gif_fps}")
        if self.gif_denoise not in GIF_DENOISE_FILTERS:
            raise ValueError(f"Unsupported GIF denoise level: {self.gif_denoise!r}")
        if not (1 <= self.webm_target_kb <= MAX_TARGET_KB):
            raise ValueError(f"WebM target size must be 1..{MAX_TARGET_KB} KB, got {self.webm_target_kb}")
        if self.webm_rate_mode not in VALID_WEBM_RATE_MODES:
            raise ValueError(f"Unsupported WebM rate mode: {self.webm_rate_mode!r}")
        if not (0 <= self.webm_crf <= 63):
            raise ValueError(f"WebM CRF must be between 0 and 63, got {self.webm_crf}")
        if not math.isfinite(self.gif_speed) or not (0 < self.gif_speed <= 16):
            raise ValueError(f"GIF speed must be in (0, 16], got {self.gif_speed}")
        if not (0 <= self.max_dimension <= MAX_DIMENSION):
            raise ValueError(f"Max dimension must be 0..{MAX_DIMENSION}, got {self.max_dimension}")
        if not math.isfinite(self.speed) or not (0 < self.speed <= 16):
            raise ValueError(f"Speed must be in (0, 16], got {self.speed}")
        if not math.isfinite(self.fps) or not (0 <= self.fps <= 120):
            raise ValueError(f"FPS must be 0 (keep source) or in (0, 120], got {self.fps}")
        if self.rotate not in VALID_ROTATIONS:
            raise ValueError(f"Rotation must be one of 0, 90, 180, 270; got {self.rotate}")
        if self.rate_mode not in VALID_RATE_MODES:
            raise ValueError(f"Unsupported rate mode: {self.rate_mode!r}")
        if not (1 <= self.video_target_kb <= MAX_TARGET_KB):
            raise ValueError(f"Target size must be 1..{MAX_TARGET_KB} KB, got {self.video_target_kb}")
        if self.audio_format not in AUDIO_FORMATS:
            raise ValueError(f"Unsupported audio format: {self.audio_format!r}")
        if self.subtitle_mode not in VALID_SUBTITLE_MODES:
            raise ValueError(f"Unsupported subtitle mode: {self.subtitle_mode!r}")
        if self.stream_copy and self.output_format != "video":
            raise ValueError("Stream copy is only available for Video (MP4) output.")
        if self.output_format == "video" and not self.stream_copy and self.rate_mode == "size" and self.encoder != "libx264":
            raise ValueError("Target-size MP4 export needs the libx264 encoder (two-pass).")


def forced_output_suffix(options: ExportOptions) -> str | None:
    """Return the suffix an export format requires, or None when the user's choice stands."""
    if options.output_format == "gif":
        return ".gif"
    if options.output_format == "webm":
        return ".webm"
    if options.output_format == "audio":
        return AUDIO_FORMATS[options.audio_format][0]
    return None


def _snap_even_down(value: int, minimum: int = 2) -> int:
    snapped = value & ~1
    return max(minimum, snapped)


def normalize_crop(
    crop: CropSpec,
    frame_width: int,
    frame_height: int,
    *,
    even_snap: bool = True,
) -> CropSpec:
    """Clamp crop geometry to video bounds and optionally enforce even dimensions.

    Args:
        crop: Requested crop rectangle.
        frame_width: Display-oriented source width in pixels.
        frame_height: Display-oriented source height in pixels.
        even_snap: Whether to snap width and height down to multiples of 2.

    Returns:
        Clamped `CropSpec` guaranteed to lie within `[0..frame_width, 0..frame_height]`.

    Raises:
        ValueError: If source dimensions or crop dimensions are invalid.
    """
    if frame_width < 2 or frame_height < 2:
        raise ValueError(f"Source dimensions too small for cropping: {frame_width}x{frame_height}")

    x = max(0, min(int(crop.x), frame_width - 2))
    y = max(0, min(int(crop.y), frame_height - 2))
    w = max(2, min(int(crop.w), frame_width - x))
    h = max(2, min(int(crop.h), frame_height - y))

    if even_snap:
        w = min(_snap_even_down(w), _snap_even_down(frame_width - x))
        h = min(_snap_even_down(h), _snap_even_down(frame_height - y))

    if w <= 0 or h <= 0:
        raise ValueError(f"Resulting crop rectangle has non-positive size: {w}x{h}")

    return CropSpec(x=x, y=y, w=w, h=h)


def crop_is_full_frame(crop: CropSpec, frame_width: int, frame_height: int) -> bool:
    """True when the (normalized) crop covers the whole frame, so no `crop` filter is needed."""
    return crop.x == 0 and crop.y == 0 and crop.w == frame_width and crop.h == frame_height


def crop_from_percent(pct: dict[str, Any], frame_width: int, frame_height: int) -> CropSpec:
    """Convert a crop expressed as 0..100 percentages of the frame into pixel coordinates."""
    def px(key: str, total: int, default: float) -> int:
        return round(float(pct.get(key, default)) / 100.0 * total)

    return CropSpec(
        x=px("x", frame_width, 0.0),
        y=px("y", frame_height, 0.0),
        w=px("w", frame_width, 100.0),
        h=px("h", frame_height, 100.0),
    )


def normalize_trim(trim: TrimSpec | None, duration: float) -> TrimSpec | None:
    """Validate and normalize an optional trim interval against media duration.

    Returns `None` when no trim is requested or when the interval covers the entire video.
    """
    if trim is None or duration <= 0.0:
        return None

    start = max(0.0, float(trim.start))
    end = min(float(trim.end), float(duration))
    if end - start < 0.05:
        raise ValueError(f"Trim range too short: start={start:.3f}s, end={end:.3f}s")

    # Omit trim flags when effectively spanning the entire video.
    if start <= 0.005 and abs(duration - end) <= 0.02:
        return None

    return TrimSpec(start=round(start, 3), end=round(end, 3))


def normalize_segments(segments: Sequence[TrimSpec] | None, duration: float) -> list[TrimSpec]:
    """Clamp, sort and merge overlapping keep-segments; `[]` means the whole clip."""
    if not segments or duration <= 0.0:
        return []
    spans: list[tuple[float, float]] = []
    for seg in segments:
        start = max(0.0, float(seg.start))
        end = min(float(seg.end), float(duration))
        if end - start < 0.05:
            raise ValueError(f"Segment too short: start={start:.3f}s, end={end:.3f}s")
        spans.append((start, end))
    spans.sort()
    merged = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= merged[-1][1] + 0.005:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out = [TrimSpec(round(s, 3), round(e, 3)) for s, e in merged]
    if len(out) == 1 and out[0].start <= 0.005 and abs(duration - out[0].end) <= 0.02:
        return []
    return out


def resolve_cut(trim: TrimSpec | None, segments: Sequence[TrimSpec] | None, duration: float) -> list[TrimSpec]:
    """Return the ordered source spans to keep: `[]` (whole clip), one trim, or several segments."""
    if segments:
        return normalize_segments(segments, duration)
    norm = normalize_trim(trim, duration)
    return [norm] if norm is not None else []


def cut_duration(cut: Sequence[TrimSpec], duration: float) -> float:
    """Total source seconds kept by `cut` (the full duration when `cut` is empty)."""
    return sum(seg.end - seg.start for seg in cut) if cut else float(duration)


def _videotoolbox_quality(crf: int) -> int:
    """Map a 0..51 CRF value to a 1..100 VideoToolbox quality score (higher is better)."""
    return max(25, min(95, round(100 - crf * 1.9)))


# --------------------------------------------------------------------------------------
# Filter graph pieces
# --------------------------------------------------------------------------------------


def _orientation_filters(opts: ExportOptions) -> list[str]:
    """Rotate (clockwise) then flip; applied after cropping so crop coordinates stay unchanged."""
    stages: list[str] = []
    if opts.rotate == 90:
        stages.append("transpose=1")
    elif opts.rotate == 180:
        stages.extend(["hflip", "vflip"])
    elif opts.rotate == 270:
        stages.append("transpose=2")
    if opts.flip_h:
        stages.append("hflip")
    if opts.flip_v:
        stages.append("vflip")
    return stages


def _scale_filter(max_dimension: int) -> str:
    """Downscale-only filter capping the longer side; `-2` and an even cap keep dimensions even."""
    d = max(2, max_dimension & ~1)
    return f"scale='if(gte(iw,ih),min({d},iw),-2)':'if(gte(iw,ih),-2,min({d},ih))'"


# HDR (PQ/HLG, BT.2020) to SDR BT.709: linearise, tone-map in float RGB with Hable, then
# re-tag as limited-range BT.709 and drop the HDR mastering side data. Needs ffmpeg's zscale (libzimg).
HDR_TONEMAP_FILTERS = (
    "zscale=t=linear:npl=100",
    "format=gbrpf32le",
    "zscale=p=bt709",
    "tonemap=tonemap=hable:desat=0",
    "zscale=t=bt709:m=bt709:r=tv",
    "format=yuv420p",
    "sidedata=mode=delete",
)
SDR_COLOR_ARGS = ("-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv")


def _escape_filter_path(path: Path) -> str:
    """Escape a filesystem path for ffmpeg's `subtitles=` filtergraph option."""
    text = str(path)
    for ch in ("\\", ":", "'", "[", "]", ",", ";"):
        text = text.replace(ch, f"\\{ch}")
    return text


def build_video_chain(
    crop: CropSpec | None,
    opts: ExportOptions,
    *,
    hdr: bool = False,
    subtitle_source: Path | None = None,
) -> str:
    """Comma-joined video filters for MP4/WebM: [subtitles], [crop], [tone-map], orientation, scale, speed, fps.

    `crop=None` means the whole frame, so the crop stage is omitted.
    """
    stages: list[str] = []
    if subtitle_source is not None and opts.subtitle_mode == "burn":
        stages.append(f"subtitles='{_escape_filter_path(subtitle_source)}'")
    if crop is not None:
        stages.append(f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y}")
    if hdr:
        stages.extend(HDR_TONEMAP_FILTERS)
    stages.extend(_orientation_filters(opts))
    if opts.max_dimension > 0:
        stages.append(_scale_filter(opts.max_dimension))
    if opts.speed != 1.0:
        stages.append(f"setpts=PTS/{opts.speed:g}")
    if opts.fps > 0:
        stages.append(f"fps=fps={opts.fps:g}")
    return ",".join(stages)


def build_audio_chain(speed: float, *, loudnorm: bool = False) -> str:
    """`atempo` and optional `loudnorm` chain for audio processing."""
    stages: list[str] = []
    if speed != 1.0:
        remaining = speed
        while remaining > 2.0:
            stages.append("atempo=2.0")
            remaining /= 2.0
        while remaining < 0.5:
            stages.append("atempo=0.5")
            remaining /= 0.5
        stages.append(f"atempo={remaining:.6g}")
    if loudnorm:
        stages.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    return ",".join(stages)


def _segment_input_args(source: Path, cut: Sequence[TrimSpec]) -> list[str]:
    """One input-seeking `-ss <start> -t <duration> -i <source>` input per kept segment."""
    args: list[str] = []
    for seg in cut:
        if seg.start > 0.0:
            args.extend(["-ss", f"{seg.start:.3f}"])
        args.extend(["-t", f"{max(0.05, seg.end - seg.start):.3f}", "-i", str(source)])
    return args


def _concat_graph(
    count: int,
    want_video: bool,
    want_audio: bool,
    *,
    vlabel: str = "vcat",
    alabel: str = "acat",
) -> str:
    """Filtergraph that concatenates `count` pre-trimmed inputs into `[vlabel]` / `[alabel]`."""
    labels: list[str] = []
    for i in range(count):
        if want_video:
            labels.append(f"[{i}:v]")
        if want_audio:
            labels.append(f"[{i}:a]")
    outs = (f"[{vlabel}]" if want_video else "") + (f"[{alabel}]" if want_audio else "")
    return f"{''.join(labels)}concat=n={count}:v={int(want_video)}:a={int(want_audio)}{outs}"


def build_gif_filter_complex(crop: CropSpec | None, options: ExportOptions, *, cut: Sequence[TrimSpec] = ()) -> str:
    """Build the [crop] + palettegen/paletteuse filter graph for GIF export (pure)."""
    stages = [f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y}"] if crop is not None else []
    stages.extend(_orientation_filters(options))
    denoise = GIF_DENOISE_FILTERS[options.gif_denoise]
    if denoise:
        # Before fps/scale so the filter sees every source frame at full resolution.
        stages.append(denoise)
    if options.gif_speed != 1.0:
        stages.append(f"setpts=PTS/{options.gif_speed:g}")
    stages.append(f"fps=fps={options.gif_fps:g}")
    if options.gif_max_dimension > 0:
        d = options.gif_max_dimension
        stages.append(f"scale='if(gte(iw,ih),{d},-1)':'if(gte(iw,ih),-1,{d})':flags=lanczos")
    prefix, source = "", "[0:v]"
    if len(cut) >= 2:
        prefix, source = _concat_graph(len(cut), True, False) + ";", "[vcat]"
    return (
        f"{prefix}{source}{','.join(stages)},split=2[s0][s1];"
        "[s0]palettegen=max_colors=256:stats_mode=diff:reserve_transparent=0[p];"
        "[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle[out]"
    )


def _input_and_filter_args(
    source: Path,
    cut: Sequence[TrimSpec],
    clip_duration: float,
    vchain: str,
    achain: str,
    *,
    want_video: bool,
    keep_audio: bool,
    input_side_t: bool,
) -> list[str]:
    """Seek/trim, `-i`, and filter/map arguments shared by every non-GIF export pass."""
    args: list[str] = []
    if len(cut) >= 2:
        vlabel = "vcat" if vchain else "vout"
        alabel = "acat" if achain else "aout"
        parts = [_concat_graph(len(cut), want_video, keep_audio, vlabel=vlabel, alabel=alabel)]
        if want_video and vchain:
            parts.append(f"[vcat]{vchain}[vout]")
        if keep_audio and achain:
            parts.append(f"[acat]{achain}[aout]")
        args.extend(_segment_input_args(source, cut))
        args.extend(["-filter_complex", ";".join(parts)])
        if want_video:
            args.extend(["-map", "[vout]"])
        if keep_audio:
            args.extend(["-map", "[aout]"])
        return args

    if cut and cut[0].start > 0.0:
        args.extend(["-ss", f"{cut[0].start:.3f}"])
    if cut and input_side_t:
        args.extend(["-t", f"{max(0.05, clip_duration):.3f}"])
    args.extend(["-i", str(source)])
    if cut and not input_side_t:
        args.extend(["-t", f"{max(0.05, clip_duration):.3f}"])
    if want_video and vchain:
        args.extend(["-vf", vchain])
    if keep_audio and achain:
        args.extend(["-af", achain])
    return args


def _head(opts_overwrite_flag: str, include_progress: bool) -> list[str]:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", opts_overwrite_flag]
    if include_progress:
        cmd.extend(["-progress", "pipe:1", "-nostats"])
    return cmd


def calculate_video_bitrate(
    out_duration: float, target_kb: int, keep_audio: bool, audio_kbps: int
) -> int:
    """Return the video bitrate (kbps) that fills `target_kb` over `out_duration` seconds."""
    total_kbps = int((target_kb * 8) / max(0.05, out_duration))
    video_kbps = total_kbps - audio_kbps if keep_audio else total_kbps
    if video_kbps <= 0:
        raise ValueError("Target file size is too small for this clip duration.")
    return video_kbps


def calculate_webm_video_bitrate(clip_duration: float, target_kb: int, keep_audio: bool) -> int:
    """Return the VP9 video bitrate (kbps) that fills `target_kb` over `clip_duration` seconds."""
    return calculate_video_bitrate(clip_duration, target_kb, keep_audio, WEBM_AUDIO_KBPS)


@dataclass(slots=True, frozen=True)
class _Context:
    """Normalized inputs shared by every builder."""

    crop: CropSpec
    cut: list[TrimSpec]
    clip_duration: float  # source seconds kept
    out_duration: float  # output seconds (after speed)
    keep_audio: bool
    achain: str
    hdr: bool = False  # tone-map to SDR in the video chain
    crop_active: bool = True  # False when the crop covers the whole frame (no crop filter)


def _context(
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    trim: TrimSpec | None,
    segments: Sequence[TrimSpec] | None,
    opts: ExportOptions,
    source_hdr: bool = False,
) -> _Context:
    norm_crop = normalize_crop(crop, frame_width, frame_height, even_snap=True)
    cut = resolve_cut(trim, segments, duration)
    clip = cut_duration(cut, duration)
    is_gif = opts.output_format == "gif"
    speed = opts.gif_speed if is_gif else opts.speed
    return _Context(
        crop=norm_crop,
        cut=cut,
        clip_duration=clip,
        out_duration=clip / speed,
        keep_audio=has_audio and opts.audio_mode != "mute" and not is_gif,
        achain="" if is_gif else build_audio_chain(opts.speed, loudnorm=opts.loudnorm),
        hdr=source_hdr and opts.tonemap and opts.output_format in {"video", "webm"} and not opts.stream_copy,
        crop_active=not crop_is_full_frame(norm_crop, frame_width, frame_height),
    )


def _web_output_args(opts: ExportOptions, ctx: _Context) -> list[str]:
    """Output flags that keep uploads accepted by Discord, X, WhatsApp and friends.

    Drops global/stream metadata, chapters, subtitle and data streams (mov_text subs and odd
    metadata atoms are a common rejection cause) and the encoder's identifying tags, and tags
    tone-mapped output as BT.709.
    """
    if not opts.web_safe and not ctx.hdr:
        return []
    args: list[str] = []
    if opts.web_safe:
        args.extend(["-map_metadata", "-1", "-map_chapters", "-1"])
        if opts.subtitle_mode != "copy":
            args.append("-sn")
        args.append("-dn")
        if opts.stream_copy:
            args.extend(["-fflags", "+bitexact", "-max_muxing_queue_size", "1024"])
        else:
            args.extend(["-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact"])
            args.extend(["-max_muxing_queue_size", "1024"])
            if opts.output_format == "video" and opts.encoder in {"libx264", "h264_videotoolbox"}:
                args.extend(["-profile:v", "high"])
    if ctx.hdr:
        args.extend(SDR_COLOR_ARGS)
    return args


def _subtitle_copy_args(opts: ExportOptions, output: Path, cut_len: int) -> list[str]:
    if opts.output_format != "video" or opts.subtitle_mode != "copy":
        return []
    if cut_len >= 2:
        raise ValueError("Keeping soft subtitles is not supported with multiple segments; use Strip or Burn in.")
    return ["-c:s", "mov_text"] if output.suffix.lower() in {".mp4", ".mov", ".m4v"} else ["-c:s", "copy"]


def _aac_args(opts: ExportOptions, bitrate_kbps: int) -> list[str]:
    """AAC re-encode args; web-safe output is stereo 48 kHz, which every platform accepts."""
    args = ["-c:a", "aac", "-b:a", f"{bitrate_kbps}k"]
    if opts.web_safe:
        args.extend(["-ac", "2", "-ar", "48000"])
    return args


def _video_codec_args(opts: ExportOptions) -> list[str]:
    if opts.encoder == "libx264":
        return ["-c:v", "libx264", "-crf", str(opts.crf), "-preset", opts.preset, "-pix_fmt", "yuv420p"]
    if opts.encoder == "h264_videotoolbox":
        return [
            "-c:v", "h264_videotoolbox", "-q:v", str(_videotoolbox_quality(opts.crf)),
            "-allow_sw", "1", "-pix_fmt", "yuv420p",
        ]
    return [
        "-c:v", "hevc_videotoolbox", "-q:v", str(_videotoolbox_quality(opts.crf)),
        "-allow_sw", "1", "-tag:v", "hvc1", "-pix_fmt", "yuv420p",
    ]


def build_export_command(
    source: Path,
    output: Path,
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    trim: TrimSpec | None = None,
    options: ExportOptions | None = None,
    include_progress: bool = False,
    segments: Sequence[TrimSpec] | None = None,
    source_hdr: bool = False,
) -> list[str]:
    """Build the ffmpeg argv list for a single-pass export (video, GIF or audio-only).

    Args:
        source: Original input video path.
        output: Target output path.
        frame_width: Display-oriented source width in pixels.
        frame_height: Display-oriented source height in pixels.
        duration: Source duration in seconds.
        has_audio: Whether the source video contains an audio stream.
        crop: Crop rectangle in display coordinates.
        trim: Optional trim start/end timestamps in seconds.
        options: Encoding, audio, and snapping options.
        include_progress: Whether to include `-progress pipe:1 -nostats` for job tracking.
        segments: Optional keep-segments (two or more are concatenated); overrides `trim`.
        source_hdr: Whether the source is HDR (PQ/HLG); tone-mapped to SDR unless disabled.

    Returns:
        Full `ffmpeg` argument list suitable for `subprocess` execution and `shlex.join`.
    """
    opts = options or ExportOptions()
    if (opts.output_format == "webm" and opts.webm_rate_mode == "size") or (
        opts.output_format == "video" and not opts.stream_copy and opts.rate_mode == "size"
    ):
        raise ValueError("This export is two-pass; use build_export_commands() instead.")

    ctx = _context(
        frame_width=frame_width, frame_height=frame_height, duration=duration,
        has_audio=has_audio, crop=crop, trim=trim, segments=segments, opts=opts,
        source_hdr=source_hdr,
    )
    cmd = _head("-y" if opts.overwrite else "-n", include_progress)

    if opts.output_format == "audio":
        if not has_audio:
            raise ValueError("The source has no audio stream to extract.")
        if opts.audio_mode == "mute":
            raise ValueError("Audio extraction cannot be combined with muted audio.")
        cmd.extend(
            _input_and_filter_args(
                source, ctx.cut, ctx.clip_duration, "", ctx.achain,
                want_video=False, keep_audio=True, input_side_t=opts.speed != 1.0,
            )
        )
        cmd.extend(["-vn", *AUDIO_FORMATS[opts.audio_format][1], str(output)])
        return cmd

    if opts.output_format == "gif":
        # GIF speed rescales timestamps, so -t must bound the INPUT span (before -i) or the
        # output would cover speed x the trimmed range.
        if len(ctx.cut) >= 2:
            cmd.extend(_segment_input_args(source, ctx.cut))
        else:
            if len(ctx.cut) == 1:
                if ctx.cut[0].start > 0.0:
                    cmd.extend(["-ss", f"{ctx.cut[0].start:.3f}"])
                cmd.extend(["-t", f"{max(0.05, ctx.clip_duration):.3f}"])
            cmd.extend(["-i", str(source)])
        cmd.extend(
            [
                "-filter_complex", build_gif_filter_complex(ctx.crop if ctx.crop_active else None, opts, cut=ctx.cut),
                "-map", "[out]", "-loop", "0", str(output),
            ]
        )
        return cmd

    if opts.output_format == "webm":
        vchain = build_video_chain(ctx.crop if ctx.crop_active else None, opts, hdr=ctx.hdr)
        cmd.extend(
            _input_and_filter_args(
                source, ctx.cut, ctx.clip_duration, vchain, ctx.achain,
                want_video=True, keep_audio=ctx.keep_audio, input_side_t=opts.speed != 1.0,
            )
        )
        cmd.extend([
            "-c:v", "libvpx-vp9", "-crf", str(opts.webm_crf), "-b:v", "0",
            "-deadline", "good", "-cpu-used", "2", "-row-mt", "1", "-pix_fmt", "yuv420p",
            *_web_output_args(opts, ctx),
        ])
        cmd.extend(["-c:a", "libopus", "-b:a", f"{WEBM_AUDIO_KBPS}k"] if ctx.keep_audio else ["-an"])
        cmd.append(str(output))
        return cmd

    if opts.stream_copy:
        if len(ctx.cut) >= 2:
            raise ValueError("Stream copy only supports a single trim range, not multiple segments.")
        if (
            ctx.crop_active
            or opts.rotate != 0
            or opts.flip_h
            or opts.flip_v
            or opts.max_dimension > 0
            or opts.speed != 1.0
            or opts.fps > 0
            or opts.subtitle_mode == "burn"
        ):
            raise ValueError(
                "Stream copy requires full-frame video with no crop, rotation, scale, speed, FPS, or burned subtitles."
            )
        if ctx.cut and ctx.cut[0].start > 0.0:
            cmd.extend(["-ss", f"{ctx.cut[0].start:.3f}"])
        cmd.extend(["-i", str(source)])
        if ctx.cut:
            cmd.extend(["-t", f"{max(0.05, ctx.clip_duration):.3f}"])
        if ctx.keep_audio and ctx.achain:
            cmd.extend(["-af", ctx.achain])
        cmd.extend(["-c:v", "copy", "-avoid_negative_ts", "make_zero"])
        cmd.extend(_web_output_args(opts, ctx))
        if not ctx.keep_audio:
            cmd.append("-an")
        elif opts.audio_mode == "copy" and not ctx.achain:
            cmd.extend(["-c:a", "copy"])
        else:
            cmd.extend(_aac_args(opts, 192))
        cmd.extend(_subtitle_copy_args(opts, output, len(ctx.cut)))
        if output.suffix.lower() in {".mp4", ".mov", ".m4v"}:
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(output))
        return cmd

    sub_source = source if opts.subtitle_mode == "burn" else None
    sub_copy_args = _subtitle_copy_args(opts, output, len(ctx.cut))
    vchain = build_video_chain(
        ctx.crop if ctx.crop_active else None, opts, hdr=ctx.hdr, subtitle_source=sub_source
    )
    cmd.extend(
        _input_and_filter_args(
            source, ctx.cut, ctx.clip_duration, vchain, ctx.achain,
            want_video=True, keep_audio=ctx.keep_audio, input_side_t=opts.speed != 1.0,
        )
    )
    cmd.extend(_video_codec_args(opts))
    cmd.extend(_web_output_args(opts, ctx))

    if not ctx.keep_audio:
        cmd.append("-an")
    elif opts.audio_mode == "copy" and not ctx.achain and len(ctx.cut) < 2:
        cmd.extend(["-c:a", "copy"])
    else:
        # Filters (speed, concat, loudnorm) force a re-encode even when "copy" was requested.
        cmd.extend(_aac_args(opts, 192))

    cmd.extend(sub_copy_args)
    if output.suffix.lower() in {".mp4", ".mov", ".m4v"}:
        cmd.extend(["-movflags", "+faststart"])

    cmd.append(str(output))
    return cmd


def _two_pass_commands(
    source: Path,
    output: Path,
    ctx: _Context,
    opts: ExportOptions,
    *,
    vchain: str,
    codec_args: list[str],
    audio_args: list[str],
    include_progress: bool,
    passlog_prefix: str,
) -> list[list[str]]:
    """Pass 1 (analysis, no audio, null output) and pass 2 (encode) sharing the same input args."""

    def common(flag: str, with_audio: bool) -> list[str]:
        cmd = _head(flag, include_progress)
        cmd.extend(
            _input_and_filter_args(
                source, ctx.cut, ctx.clip_duration, vchain, ctx.achain,
                want_video=True, keep_audio=with_audio, input_side_t=opts.speed != 1.0,
            )
        )
        cmd.extend(codec_args)
        return cmd

    # Pass 1 always overwrites: its destination is the null muxer, not a real file.
    # `-pass:v` (not `-pass`) so pass 2 does not demand an audio stats log.
    sub_copy_args = _subtitle_copy_args(opts, output, len(ctx.cut))
    pass1 = [*common("-y", False), "-pass:v", "1", "-passlogfile", passlog_prefix, "-an", "-f", "null", os.devnull]
    pass2 = [
        *common("-y" if opts.overwrite else "-n", ctx.keep_audio),
        "-pass:v", "2", "-passlogfile", passlog_prefix,
        *(audio_args if ctx.keep_audio else ["-an"]),
        *sub_copy_args,
    ]
    if output.suffix.lower() in {".mp4", ".mov", ".m4v"}:
        pass2.extend(["-movflags", "+faststart"])
    pass2.append(str(output))
    return [pass1, pass2]


def build_webm_commands(
    source: Path,
    output: Path,
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    trim: TrimSpec | None = None,
    options: ExportOptions | None = None,
    include_progress: bool = False,
    passlog_prefix: str = "ffmpeg2pass",
    segments: Sequence[TrimSpec] | None = None,
    source_hdr: bool = False,
) -> list[list[str]]:
    """Build the two ffmpeg argv lists for a two-pass VP9/Opus WebM export (pure)."""
    opts = options or ExportOptions(output_format="webm")
    ctx = _context(
        frame_width=frame_width, frame_height=frame_height, duration=duration,
        has_audio=has_audio, crop=crop, trim=trim, segments=segments, opts=opts,
        source_hdr=source_hdr,
    )
    video_kbps = calculate_webm_video_bitrate(ctx.out_duration, opts.webm_target_kb, ctx.keep_audio)
    codec_args = [
        "-c:v", "libvpx-vp9", "-b:v", f"{video_kbps}k",
        "-deadline", "good", "-cpu-used", "2", "-row-mt", "1", "-pix_fmt", "yuv420p",
        *_web_output_args(opts, ctx),
    ]
    # WebM cannot carry AAC, so "copy" and "aac" both mean Opus here.
    audio_args = ["-c:a", "libopus", "-b:a", f"{WEBM_AUDIO_KBPS}k"]
    return _two_pass_commands(
        source, output, ctx, opts,
        vchain=build_video_chain(ctx.crop if ctx.crop_active else None, opts, hdr=ctx.hdr), codec_args=codec_args, audio_args=audio_args,
        include_progress=include_progress, passlog_prefix=passlog_prefix,
    )


def build_x264_size_commands(
    source: Path,
    output: Path,
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    trim: TrimSpec | None = None,
    options: ExportOptions | None = None,
    include_progress: bool = False,
    passlog_prefix: str = "ffmpeg2pass",
    segments: Sequence[TrimSpec] | None = None,
    source_hdr: bool = False,
) -> list[list[str]]:
    """Build the two argv lists for a target-size, two-pass libx264/AAC MP4 export (pure)."""
    opts = options or ExportOptions(rate_mode="size")
    ctx = _context(
        frame_width=frame_width, frame_height=frame_height, duration=duration,
        has_audio=has_audio, crop=crop, trim=trim, segments=segments, opts=opts,
        source_hdr=source_hdr,
    )
    video_kbps = calculate_video_bitrate(
        ctx.out_duration, opts.video_target_kb, ctx.keep_audio, SIZE_MODE_AAC_KBPS
    )
    codec_args = [
        "-c:v", "libx264", "-b:v", f"{video_kbps}k", "-preset", opts.preset, "-pix_fmt", "yuv420p",
        *_web_output_args(opts, ctx),
    ]
    audio_args = _aac_args(opts, SIZE_MODE_AAC_KBPS)
    sub_source = source if opts.subtitle_mode == "burn" else None
    return _two_pass_commands(
        source, output, ctx, opts,
        vchain=build_video_chain(ctx.crop if ctx.crop_active else None, opts, hdr=ctx.hdr, subtitle_source=sub_source),
        codec_args=codec_args, audio_args=audio_args,
        include_progress=include_progress, passlog_prefix=passlog_prefix,
    )


def build_export_commands(
    source: Path,
    output: Path,
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    trim: TrimSpec | None = None,
    options: ExportOptions | None = None,
    include_progress: bool = False,
    passlog_prefix: str = "ffmpeg2pass",
    segments: Sequence[TrimSpec] | None = None,
    source_hdr: bool = False,
) -> list[list[str]]:
    """Return every ffmpeg invocation needed for the export, in run order (1 or 2 argv lists)."""
    kwargs: dict[str, Any] = {
        "frame_width": frame_width, "frame_height": frame_height, "duration": duration,
        "has_audio": has_audio, "crop": crop, "trim": trim, "options": options,
        "include_progress": include_progress, "segments": segments,
        "source_hdr": source_hdr,
    }
    if options is not None and options.output_format == "webm" and options.webm_rate_mode == "size":
        return build_webm_commands(source, output, passlog_prefix=passlog_prefix, **kwargs)
    if options is not None and options.output_format == "video" and not options.stream_copy and options.rate_mode == "size":
        return build_x264_size_commands(source, output, passlog_prefix=passlog_prefix, **kwargs)
    return [build_export_command(source, output, **kwargs)]


def export_output_duration(
    *,
    duration: float,
    trim: TrimSpec | None,
    segments: Sequence[TrimSpec] | None,
    options: ExportOptions,
) -> float:
    """Output seconds ffmpeg will report progress against (kept span divided by speed)."""
    cut = resolve_cut(trim, segments, duration)
    speed = options.gif_speed if options.output_format == "gif" else options.speed
    return max(0.05, cut_duration(cut, duration) / speed)


_ENCODER_BITRATE_FACTOR = {"libx264": 1.0, "h264_videotoolbox": 1.6, "hevc_videotoolbox": 1.1}
_PRESET_BITRATE_FACTOR = {
    "ultrafast": 1.6, "superfast": 1.4, "veryfast": 1.2, "faster": 1.1, "fast": 1.05,
    "medium": 1.0, "slow": 0.93, "slower": 0.88, "veryslow": 0.85,
}


def _scaled_size(w: int, h: int, max_dimension: int) -> tuple[int, int]:
    """Output size after the downscale-only `max_dimension` cap (longer side)."""
    if max_dimension > 0 and max(w, h) > max_dimension:
        ratio = max_dimension / max(w, h)
        return max(2, round(w * ratio)), max(2, round(h * ratio))
    return w, h


def estimate_output_size_kb(
    opts: ExportOptions,
    *,
    out_duration: float,
    crop_area_ratio: float,
    source_kbps: float,
    has_audio: bool,
    crop_size: tuple[int, int] | None = None,
    source_fps: float = 0.0,
) -> tuple[int, str] | None:
    """Estimate the output size in KB as `(kb, kind)`; kind is "target" (exact goal) or "estimate".

    Estimates are deliberately rough because sizes depend on content. CRF video scales the source
    bitrate by cropped area, the downscale cap, frame-rate change, ~2x per 6 CRF steps (relative to
    a typical CRF 23 source), the encoder and the x264 preset. GIF uses a bytes-per-pixel guess.
    """
    if opts.output_format == "webm":
        if opts.webm_rate_mode == "size":
            return opts.webm_target_kb, "target"
        video_kbps = source_kbps * max(0.01, min(1.0, crop_area_ratio)) * 0.75 * 2 ** ((32 - opts.webm_crf) / 8)
        if crop_size is not None:
            w, h = crop_size
            sw, sh = _scaled_size(w, h, opts.max_dimension)
            video_kbps *= ((sw * sh) / max(1, w * h)) ** 0.85
        elif opts.max_dimension > 0:
            video_kbps *= 0.75
        if opts.fps > 0 and source_fps > opts.fps:
            video_kbps *= (opts.fps / source_fps) ** 0.7
        if opts.speed > 1:
            video_kbps *= opts.speed ** 0.5
        audio_kbps = WEBM_AUDIO_KBPS if (has_audio and opts.audio_mode != "mute") else 0
        return round((video_kbps + audio_kbps) * out_duration / 8), "estimate"
    if opts.output_format == "audio":
        kbps = AUDIO_FORMATS[opts.audio_format][2]
        return round(kbps * out_duration / 8), "estimate"
    if opts.output_format == "gif":
        if crop_size is None:
            return None
        w, h = _scaled_size(*crop_size, opts.gif_max_dimension)
        fps = min(opts.gif_fps, source_fps) if source_fps > 0 else opts.gif_fps
        bytes_per_px = {"off": 0.22, "light": 0.17, "strong": 0.13}[opts.gif_denoise]
        return round(w * h * fps * out_duration * bytes_per_px / 1000), "estimate"
    if opts.stream_copy:
        return round(source_kbps * out_duration / 8), "estimate"
    if opts.rate_mode == "size":
        return opts.video_target_kb, "target"
    video_kbps = source_kbps * max(0.01, min(1.0, crop_area_ratio)) * 2 ** ((23 - opts.crf) / 6)
    if crop_size is not None:
        w, h = crop_size
        sw, sh = _scaled_size(w, h, opts.max_dimension)
        video_kbps *= ((sw * sh) / max(1, w * h)) ** 0.85
    elif opts.max_dimension > 0:
        video_kbps *= 0.75  # rough allowance for downscaling
    if opts.fps > 0 and source_fps > opts.fps:
        video_kbps *= (opts.fps / source_fps) ** 0.7
    if opts.speed > 1:
        video_kbps *= opts.speed ** 0.5  # more motion per output second
    video_kbps *= _ENCODER_BITRATE_FACTOR.get(opts.encoder, 1.0)
    if opts.encoder == "libx264":
        video_kbps *= _PRESET_BITRATE_FACTOR.get(opts.preset, 1.0)
    audio_kbps = 0
    if has_audio and opts.audio_mode != "mute":
        audio_kbps = 128 if opts.audio_mode == "aac" else 192
    return round((video_kbps + audio_kbps) * out_duration / 8), "estimate"


# --------------------------------------------------------------------------------------
# Measured size estimate (sample encodes)
# --------------------------------------------------------------------------------------

ESTIMATE_SAMPLES = 3
ESTIMATE_SAMPLE_SECONDS = 2.0


def plan_estimate_samples(
    cut: Sequence[TrimSpec],
    duration: float,
    *,
    samples: int = ESTIMATE_SAMPLES,
    length: float = ESTIMATE_SAMPLE_SECONDS,
) -> list[TrimSpec]:
    """Source windows to test-encode, spread across the kept footage.

    Short clips are encoded whole (the "estimate" is then the real size). Otherwise `samples`
    windows of `length` seconds are centred at 15/50/85 % of the kept time, mapped onto the
    kept segments and clipped to the segment that contains them.
    """
    spans = list(cut) if cut else [TrimSpec(0.0, float(duration))]
    total = sum(sp.end - sp.start for sp in spans)
    if total <= samples * length * 1.2:
        return spans
    windows: list[TrimSpec] = []
    for i in range(samples):
        frac = (0.15, 0.5, 0.85)[i] if samples == 3 else (i + 0.5) / samples
        pos = min(max(0.0, frac * total - length / 2), total - length)
        for sp in spans:
            span_len = sp.end - sp.start
            if pos < span_len or sp is spans[-1]:
                start = sp.start + min(pos, max(0.0, span_len - 0.05))
                end = min(start + length, sp.end)
                if end - start >= 0.05:
                    windows.append(TrimSpec(round(start, 3), round(end, 3)))
                break
            pos -= span_len
    return windows


def build_estimate_command(
    source: Path,
    output: Path,
    window: TrimSpec,
    *,
    frame_width: int,
    frame_height: int,
    duration: float,
    has_audio: bool,
    crop: CropSpec,
    options: ExportOptions,
    source_hdr: bool = False,
) -> list[str]:
    """Single-pass argv that encodes one sample `window` with the user's real settings (pure)."""
    return build_export_command(
        source, output,
        frame_width=frame_width, frame_height=frame_height, duration=duration,
        has_audio=has_audio, crop=crop, trim=window,
        options=replace(options, overwrite=True), source_hdr=source_hdr,
    )


@dataclass(slots=True, frozen=True)
class SampleStats:
    """What one sample encode produced, and how heavy the matching source window was."""

    seconds: float  # source seconds sampled
    key_bytes: int
    nonkey_bytes: int
    key_count: int
    frames: int
    other_bytes: int  # audio etc.
    source_bytes: int  # all packets of the source inside this window


KEYINT = 250  # x264's default maximum keyframe interval, in frames
COMPLEXITY_EXPONENT = 0.25  # how strongly the source's own bitrate shifts the estimate
COMPLEXITY_CLAMP = (0.6, 1.6)


def measured_size_kb(
    sizes_bytes: Sequence[int], windows: Sequence[TrimSpec], *, speed: float, out_duration: float
) -> int:
    """Plain extrapolation of sample file sizes: bytes per output-second x duration."""
    sampled_seconds = sum((w.end - w.start) for w in windows) / max(speed, 1e-6)
    if sampled_seconds <= 0:
        raise ValueError("No sample footage to measure.")
    return round(sum(sizes_bytes) / sampled_seconds * out_duration / 1000)


def extrapolate_size_kb(
    samples: Sequence[SampleStats],
    *,
    speed: float,
    out_duration: float,
    kept_seconds: float,
    source_bytes: int,
    source_duration: float,
) -> int:
    """Predict the output size (KB) from sample encodes, correcting the two big biases.

    1. Keyframes: a 2 s sample holds a whole keyframe (several times larger than a delta frame),
       but a real export has one per `KEYINT` frames. Delta frames are extrapolated per frame and
       keyframes are added back at the realistic count.
    2. Input size: the source's average bitrate is compared with its bitrate inside the sampled
       windows, so samples that happen to be busier (or quieter) than the clip overall are
       scaled back towards it (dampened by `COMPLEXITY_EXPONENT`).
    Intra-only outputs (GIF) and runs that sampled the whole clip skip the keyframe model.
    """
    sampled = sum(s.seconds for s in samples)
    out_sampled = sampled / max(speed, 1e-6)
    if out_sampled <= 0:
        raise ValueError("No sample footage to measure.")
    total = sum(s.key_bytes + s.nonkey_bytes + s.other_bytes for s in samples)
    if sampled >= 0.98 * kept_seconds:
        return round(total / 1000)  # the whole clip was encoded: that is the real size

    frames = sum(s.frames for s in samples)
    keys = sum(s.key_count for s in samples)
    other_rate = sum(s.other_bytes for s in samples) / out_sampled
    if frames == 0 or keys == 0 or keys / frames > 0.5:
        raw = total / out_sampled * out_duration
    else:
        nonkey_rate = sum(s.nonkey_bytes for s in samples) / out_sampled
        key_avg = sum(s.key_bytes for s in samples) / keys
        out_frames = frames / out_sampled * out_duration
        expected_keys = float(max(1, math.ceil(out_frames / KEYINT)))  # frame 0, 250, 500, ...
        raw = (nonkey_rate + other_rate) * out_duration + key_avg * expected_keys

    sample_source_rate = sum(s.source_bytes for s in samples) / sampled
    overall_rate = source_bytes / max(source_duration, 1e-6)
    if sample_source_rate > 0 and overall_rate > 0:
        weight = (overall_rate / sample_source_rate) ** COMPLEXITY_EXPONENT
        raw *= min(max(weight, COMPLEXITY_CLAMP[0]), COMPLEXITY_CLAMP[1])
    return round(raw / 1000)


# --------------------------------------------------------------------------------------
# Auxiliary one-shot commands (snapshot, timeline images, crop detection)
# --------------------------------------------------------------------------------------


def build_snapshot_command(
    source: Path,
    output: Path,
    *,
    timestamp: float,
    frame_width: int,
    frame_height: int,
    crop: CropSpec | None = None,
    options: ExportOptions | None = None,
) -> list[str]:
    """Build the argv that saves one (optionally cropped and oriented) frame as PNG/JPEG."""
    opts = options or ExportOptions()
    stages: list[str] = []
    if crop is not None:
        c = normalize_crop(crop, frame_width, frame_height, even_snap=True)
        stages.append(f"crop={c.w}:{c.h}:{c.x}:{c.y}")
    stages.extend(_orientation_filters(opts))
    cmd = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-n",
        "-ss", f"{max(0.0, timestamp):.3f}", "-i", str(source), "-frames:v", "1",
    ]
    if stages:
        cmd.extend(["-vf", ",".join(stages)])
    if output.suffix.lower() in {".jpg", ".jpeg"}:
        cmd.extend(["-q:v", "2"])
    cmd.append(str(output))
    return cmd


def build_thumbnail_strip_command(
    source: Path, output: Path, *, duration: float, tiles: int, height: int = 48
) -> list[str]:
    """Build the argv that renders `tiles` evenly spaced thumbnails into one JPEG strip.

    Each tile is its own fast-seeked input (cheap on long files, unlike decoding every
    frame), scaled to `height` and stacked side by side.
    """
    tiles = max(2, min(120, int(tiles)))
    height = max(16, min(240, int(height)))
    last = max(0.0, duration - 0.1)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y"]
    for i in range(tiles):
        t = min(last, (i + 0.5) / tiles * duration)
        cmd.extend(["-noaccurate_seek", "-ss", f"{t:.3f}", "-i", str(source)])
    scaled = "".join(f"[{i}:v]scale=-2:{height},setsar=1[t{i}];" for i in range(tiles))
    stacked = "".join(f"[t{i}]" for i in range(tiles))
    cmd.extend(
        [
            "-an", "-filter_complex", f"{scaled}{stacked}hstack=inputs={tiles}[strip]",
            "-map", "[strip]", "-frames:v", "1", "-q:v", "5", str(output),
        ]
    )
    return cmd


def build_waveform_command(source: Path, output: Path, *, width: int = 2000, height: int = 48) -> list[str]:
    """Build the argv that renders the mono audio waveform to a white-on-black PNG."""
    graph = f"aresample=8000,aformat=channel_layouts=mono,showwavespic=s={int(width)}x{int(height)}:colors=white:scale=sqrt"
    return [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y",
        "-i", str(source), "-vn", "-filter_complex", graph, "-frames:v", "1", str(output),
    ]


def build_cropdetect_command(source: Path, *, start: float, length: float = 2.0, limit: int = 24) -> list[str]:
    """Build the argv that runs `cropdetect` over one sample window (diagnostics on stderr)."""
    return [
        "ffmpeg", "-hide_banner", "-nostdin", "-noaccurate_seek", "-ss", f"{max(0.0, start):.3f}", "-i", str(source),
        "-t", f"{max(0.5, length):.3f}", "-vf", f"cropdetect=limit={int(limit)}:round=2:reset=0",
        "-an", "-f", "null", os.devnull,
    ]


def build_silencedetect_command(
    source: Path, *, noise_db: float = -35.0, min_duration: float = 0.5
) -> list[str]:
    """Build the argv that scans audio for silent spans via `silencedetect` (stderr output)."""
    return [
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(source), "-vn",
        "-af", f"silencedetect=noise={noise_db:g}dB:d={max(0.1, float(min_duration)):g}",
        "-f", "null", os.devnull,
    ]


_SILENCE_START_RE = re.compile(r"silence_start:\s*(-?\d+(?:\.\d+)?)")
_SILENCE_END_RE = re.compile(r"silence_end:\s*(-?\d+(?:\.\d+)?)")


def parse_silencedetect_output(
    stderr: str, duration: float, *, pad: float = 0.08
) -> list[TrimSpec]:
    """Invert `silencedetect` spans into kept (non-silent) segments with small speech padding."""
    if duration <= 0.0:
        return []
    silences: list[tuple[float, float]] = []
    open_start: float | None = None
    for line in stderr.splitlines():
        if m_start := _SILENCE_START_RE.search(line):
            open_start = max(0.0, float(m_start.group(1)))
        elif m_end := _SILENCE_END_RE.search(line):
            end_t = min(duration, float(m_end.group(1)))
            start_t = open_start if open_start is not None else 0.0
            if end_t > start_t:
                silences.append((start_t, end_t))
            open_start = None
    if open_start is not None and open_start < duration:
        silences.append((open_start, duration))
    if not silences:
        return []

    silences.sort()
    kept: list[TrimSpec] = []
    cursor = 0.0
    for s_start, s_end in silences:
        if s_start - cursor >= 0.05:
            kept.append(TrimSpec(cursor, min(duration, s_start + pad)))
        cursor = max(cursor, max(0.0, s_end - pad))
    if duration - cursor >= 0.05:
        kept.append(TrimSpec(cursor, duration))
    return normalize_segments(kept, duration)


_CROPDETECT_RE = re.compile(r"crop=(\d+):(\d+):(\d+):(\d+)")


def parse_cropdetect_output(stderr_outputs: Sequence[str]) -> CropSpec | None:
    """Merge the last `crop=w:h:x:y` of each sample's stderr into one bounding rectangle."""
    boxes: list[tuple[int, int, int, int]] = []
    for text in stderr_outputs:
        matches = _CROPDETECT_RE.findall(text)
        if matches:
            w, h, x, y = (int(v) for v in matches[-1])
            boxes.append((x, y, x + w, y + h))
    if not boxes:
        return None
    x1 = min(b[0] for b in boxes)
    y1 = min(b[1] for b in boxes)
    x2 = max(b[2] for b in boxes)
    y2 = max(b[3] for b in boxes)
    return CropSpec(x=x1, y=y1, w=x2 - x1, h=y2 - y1)


def format_commands(argvs: list[list[str]]) -> str:
    """Format one or more argv lists as newline-separated shell commands."""
    return "\n".join(shlex.join(argv) for argv in argvs)


def format_command(argv: list[str]) -> str:
    """Format an ffmpeg argument vector as a copy-pasteable POSIX shell command."""
    return shlex.join(argv)
