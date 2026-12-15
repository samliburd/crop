"""Pure ffmpeg export command construction, validation, and shell formatting."""

from __future__ import annotations

import math
import os
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

EncoderName = Literal["libx264", "h264_videotoolbox", "hevc_videotoolbox"]
AudioMode = Literal["copy", "aac", "mute"]
OutputFormat = Literal["video", "gif", "webm"]

VALID_ENCODERS: frozenset[str] = frozenset({"libx264", "h264_videotoolbox", "hevc_videotoolbox"})
VALID_AUDIO_MODES: frozenset[str] = frozenset({"copy", "aac", "mute"})
GIF_DENOISE_FILTERS: dict[str, str | None] = {
    "off": None,
    "light": "hqdn3d=4:4:6:6",
    "strong": "hqdn3d=8:6:10:9",
}
VALID_FORMATS: frozenset[str] = frozenset({"video", "gif", "webm"})
WEBM_AUDIO_KBPS = 64  # libopus bitrate; reserved out of the size budget when audio is kept
MAX_WEBM_TARGET_KB = 10_000_000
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
    webm_target_kb: int = 4000  # two-pass VP9 target file size in KB (1 KB = 1000 bytes)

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
        if not (1 <= self.webm_target_kb <= MAX_WEBM_TARGET_KB):
            raise ValueError(f"WebM target size must be 1..{MAX_WEBM_TARGET_KB} KB, got {self.webm_target_kb}")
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
    if opts.output_format == "webm":
        raise ValueError("WebM export is two-pass; use build_webm_commands() / build_export_commands().")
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


def calculate_webm_video_bitrate(clip_duration: float, target_kb: int, keep_audio: bool) -> int:
    """Return the VP9 video bitrate (kbps) that fills `target_kb` over `clip_duration` seconds."""
    total_kbps = int((target_kb * 8) / max(0.05, clip_duration))
    video_kbps = total_kbps - WEBM_AUDIO_KBPS if keep_audio else total_kbps
    if video_kbps <= 0:
        raise ValueError("Target file size is too small for this clip duration.")
    return video_kbps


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
) -> list[list[str]]:
    """Build the two ffmpeg argv lists for a two-pass VP9/Opus WebM export (pure).

    Pass 1 analyses the clip into `passlog_prefix` with no audio and discards the output
    (`-f null`); pass 2 encodes to `output` using that log. Both share the same input
    seeking/trim/crop arguments so the stats match.
    """
    opts = options or ExportOptions(output_format="webm")
    norm_crop = normalize_crop(crop, frame_width, frame_height, even_snap=True)
    norm_trim = normalize_trim(trim, duration)
    clip_duration = norm_trim.end - norm_trim.start if norm_trim is not None else duration
    keep_audio = has_audio and opts.audio_mode != "mute"
    video_kbps = calculate_webm_video_bitrate(clip_duration, opts.webm_target_kb, keep_audio)

    def common(overwrite_flag: str) -> list[str]:
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", overwrite_flag]
        if include_progress:
            cmd.extend(["-progress", "pipe:1", "-nostats"])
        if norm_trim is not None and norm_trim.start > 0.0:
            cmd.extend(["-ss", f"{norm_trim.start:.3f}"])
        cmd.extend(["-i", str(source)])
        if norm_trim is not None:
            cmd.extend(["-t", f"{max(0.05, clip_duration):.3f}"])
        cmd.extend(
            [
                "-vf",
                f"crop={norm_crop.w}:{norm_crop.h}:{norm_crop.x}:{norm_crop.y}",
                "-c:v",
                "libvpx-vp9",
                "-b:v",
                f"{video_kbps}k",
                "-row-mt",
                "1",
                "-pix_fmt",
                "yuv420p",
            ]
        )
        return cmd

    # Pass 1 always overwrites: its destination is the null muxer, not a real file.
    pass1 = [*common("-y"), "-pass:v", "1", "-passlogfile", passlog_prefix, "-an", "-f", "null", os.devnull]
    pass2 = [*common("-y" if opts.overwrite else "-n"), "-pass:v", "2", "-passlogfile", passlog_prefix]
    # WebM cannot carry AAC, so "copy" and "aac" both mean Opus here.
    pass2.extend(["-c:a", "libopus", "-b:a", f"{WEBM_AUDIO_KBPS}k"] if keep_audio else ["-an"])
    pass2.append(str(output))
    return [pass1, pass2]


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
) -> list[list[str]]:
    """Return every ffmpeg invocation needed for the export, in run order (1 or 2 argv lists)."""
    kwargs = dict(
        frame_width=frame_width,
        frame_height=frame_height,
        duration=duration,
        has_audio=has_audio,
        crop=crop,
        trim=trim,
        options=options,
        include_progress=include_progress,
    )
    if options is not None and options.output_format == "webm":
        return build_webm_commands(source, output, passlog_prefix=passlog_prefix, **kwargs)  # type: ignore[arg-type]
    return [build_export_command(source, output, **kwargs)]  # type: ignore[arg-type]


def format_commands(argvs: list[list[str]]) -> str:
    """Format one or more argv lists as newline-separated shell commands."""
    return "\n".join(shlex.join(argv) for argv in argvs)


def format_command(argv: list[str]) -> str:
    """Format an ffmpeg argument vector as a copy-pasteable POSIX shell command."""
    return shlex.join(argv)
