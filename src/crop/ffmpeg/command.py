"""Pure ffmpeg export command construction, validation, and shell formatting."""

from __future__ import annotations

import math
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

EncoderName = Literal["libx264", "h264_videotoolbox", "hevc_videotoolbox"]
AudioMode = Literal["copy", "aac", "mute"]
OutputFormat = Literal["video", "gif"]

VALID_ENCODERS: frozenset[str] = frozenset({"libx264", "h264_videotoolbox", "hevc_videotoolbox"})
VALID_AUDIO_MODES: frozenset[str] = frozenset({"copy", "aac", "mute"})
GIF_DENOISE_FILTERS: dict[str, str | None] = {
    "off": None,
    "light": "hqdn3d=4:4:6:6",
    "strong": "hqdn3d=8:6:10:9",
}
VALID_FORMATS: frozenset[str] = frozenset({"video", "gif"})
MAX_GIF_DIMENSION = 4096
VALID_PRESETS: frozenset[str] = frozenset(
    {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"}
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
        if not math.isfinite(self.gif_speed) or not (0 < self.gif_speed <= 16):
            raise ValueError(f"GIF speed must be in (0, 16], got {self.gif_speed}")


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


def _videotoolbox_quality(crf: int) -> int:
    """Map a 0..51 CRF value to a 1..100 VideoToolbox quality score (higher is better)."""
    return max(25, min(95, round(100 - crf * 1.9)))


def build_gif_filter_complex(crop: CropSpec, options: ExportOptions) -> str:
    """Build the crop + palettegen/paletteuse filter graph for GIF export (pure)."""
    stages = [f"crop={crop.w}:{crop.h}:{crop.x}:{crop.y}"]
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
    return (
        f"[0:v]{','.join(stages)},split=2[s0][s1];"
        "[s0]palettegen=max_colors=256:stats_mode=diff:reserve_transparent=0[p];"
        "[s1][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle[out]"
    )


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
) -> list[str]:
    """Build the ffmpeg argv list for cropping, trimming, and encoding a video.

    Args:
        source: Original input video path.
        output: Target output video path.
        frame_width: Display-oriented source width in pixels.
        frame_height: Display-oriented source height in pixels.
        duration: Source duration in seconds.
        has_audio: Whether the source video contains an audio stream.
        crop: Crop rectangle in display coordinates.
        trim: Optional trim start/end timestamps in seconds.
        options: Encoding, audio, and snapping options.
        include_progress: Whether to include `-progress pipe:1 -nostats` for job tracking.

    Returns:
        Full `ffmpeg` argument list suitable for `subprocess` execution and `shlex.join`.
    """
    opts = options or ExportOptions()
    # H.264/HEVC 4:2:0 encoders require even width and height.
    must_even_snap = opts.even_snap or opts.encoder in VALID_ENCODERS
    norm_crop = normalize_crop(crop, frame_width, frame_height, even_snap=must_even_snap)
    norm_trim = normalize_trim(trim, duration)

    cmd: list[str] = ["ffmpeg", "-hide_banner"]
    cmd.append("-y" if opts.overwrite else "-n")

    if include_progress:
        cmd.extend(["-progress", "pipe:1", "-nostats"])

    if norm_trim is not None and norm_trim.start > 0.0:
        cmd.extend(["-ss", f"{norm_trim.start:.3f}"])

    clip_duration = max(0.05, norm_trim.end - norm_trim.start) if norm_trim is not None else None
    is_gif = opts.output_format == "gif"
    # GIF speed rescales timestamps, so -t must bound the INPUT span (before -i) or the
    # output would cover speed x the trimmed range. Video keeps -t after -i.
    if is_gif and clip_duration is not None:
        cmd.extend(["-t", f"{clip_duration:.3f}"])

    cmd.extend(["-i", str(source)])

    if not is_gif and clip_duration is not None:
        cmd.extend(["-t", f"{clip_duration:.3f}"])

    if opts.output_format == "gif":
        cmd.extend(
            [
                "-filter_complex",
                build_gif_filter_complex(norm_crop, opts),
                "-map",
                "[out]",
                "-loop",
                "0",
                str(output),
            ]
        )
        return cmd

    cmd.extend(["-vf", f"crop={norm_crop.w}:{norm_crop.h}:{norm_crop.x}:{norm_crop.y}"])

    if opts.encoder == "libx264":
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-crf",
                str(opts.crf),
                "-preset",
                opts.preset,
                "-pix_fmt",
                "yuv420p",
            ]
        )
    elif opts.encoder == "h264_videotoolbox":
        cmd.extend(
            [
                "-c:v",
                "h264_videotoolbox",
                "-q:v",
                str(_videotoolbox_quality(opts.crf)),
                "-allow_sw",
                "1",
                "-pix_fmt",
                "yuv420p",
            ]
        )
    elif opts.encoder == "hevc_videotoolbox":
        cmd.extend(
            [
                "-c:v",
                "hevc_videotoolbox",
                "-q:v",
                str(_videotoolbox_quality(opts.crf)),
                "-allow_sw",
                "1",
                "-tag:v",
                "hvc1",
                "-pix_fmt",
                "yuv420p",
            ]
        )

    if not has_audio or opts.audio_mode == "mute":
        cmd.append("-an")
    elif opts.audio_mode == "copy":
        cmd.extend(["-c:a", "copy"])
    else:
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])

    if output.suffix.lower() in {".mp4", ".mov", ".m4v"}:
        cmd.extend(["-movflags", "+faststart"])

    cmd.append(str(output))
    return cmd


def format_command(argv: list[str]) -> str:
    """Format an ffmpeg argument vector as a copy-pasteable POSIX shell command."""
    return shlex.join(argv)
