"""Unit tests for ffmpeg command construction, crop clamping, and trim normalization."""

from __future__ import annotations

from pathlib import Path

import pytest

from crop.ffmpeg.command import (
    CropSpec,
    ExportOptions,
    TrimSpec,
    build_export_command,
    format_command,
    normalize_crop,
    normalize_trim,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (CropSpec(0, 0, 1920, 1080), CropSpec(0, 0, 1920, 1080)),
        (CropSpec(-20, -10, 501, 303), CropSpec(0, 0, 500, 302)),
        (CropSpec(1900, 1060, 200, 200), CropSpec(1900, 1060, 20, 20)),
        (CropSpec(1919, 1079, 50, 50), CropSpec(1918, 1078, 2, 2)),
    ],
)
def test_normalize_crop_clamps_and_snaps_even(raw: CropSpec, expected: CropSpec) -> None:
    """Crop rectangles clamp inside source bounds and snap dimensions to even integers."""
    result = normalize_crop(raw, frame_width=1920, frame_height=1080, even_snap=True)
    assert result == expected


def test_normalize_crop_rejects_tiny_source() -> None:
    """Source frames smaller than 2x2 cannot be cropped."""
    with pytest.raises(ValueError, match="too small"):
        normalize_crop(CropSpec(0, 0, 1, 1), frame_width=1, frame_height=100)


def test_normalize_trim_omits_full_duration() -> None:
    """Trim spanning the full clip returns None so unnecessary flags are omitted."""
    assert normalize_trim(TrimSpec(0.0, 10.0), duration=10.0) is None
    assert normalize_trim(None, duration=10.0) is None


def test_normalize_trim_clamps_and_rejects_tiny_range() -> None:
    """Trim range clamps to [0, duration] and rejects near-zero segments."""
    norm = normalize_trim(TrimSpec(-1.0, 4.5), duration=10.0)
    assert norm == TrimSpec(start=0.0, end=4.5)

    with pytest.raises(ValueError, match="too short"):
        normalize_trim(TrimSpec(2.0, 2.01), duration=10.0)


@pytest.mark.parametrize(
    ("encoder", "expected_flag"),
    [
        ("libx264", "-crf"),
        ("h264_videotoolbox", "h264_videotoolbox"),
        ("hevc_videotoolbox", "hvc1"),
    ],
)
def test_build_export_command_encoders(encoder: str, expected_flag: str) -> None:
    """Each supported encoder produces its expected codec and quality flags."""
    cmd = build_export_command(
        Path("/tmp/my video.mp4"),
        Path("/tmp/my video_cropped.mp4"),
        frame_width=1280,
        frame_height=720,
        duration=12.0,
        has_audio=True,
        crop=CropSpec(100, 50, 640, 360),
        trim=TrimSpec(1.5, 5.5),
        options=ExportOptions(encoder=encoder, crf=20, audio_mode="copy"),  # type: ignore[arg-type]
    )

    assert expected_flag in cmd
    assert "-ss" in cmd
    assert "1.500" in cmd
    assert "-t" in cmd
    assert "4.000" in cmd
    assert "crop=640:360:100:50" in cmd
    assert "-c:a" in cmd
    assert "copy" in cmd
    assert "+faststart" in cmd

    shell_str = format_command(cmd)
    assert "'/tmp/my video.mp4'" in shell_str


def test_build_export_command_mutes_when_no_audio_or_mute_mode() -> None:
    """Audio is omitted via -an when muted or when source has no audio stream."""
    cmd = build_export_command(
        Path("/tmp/silent.mp4"),
        Path("/tmp/out.mp4"),
        frame_width=640,
        frame_height=360,
        duration=5.0,
        has_audio=False,
        crop=CropSpec(0, 0, 320, 180),
        options=ExportOptions(audio_mode="copy"),
    )
    assert "-an" in cmd
    assert "-c:a" not in cmd

    cmd_mute = build_export_command(
        Path("/tmp/with_audio.mp4"),
        Path("/tmp/out.mp4"),
        frame_width=640,
        frame_height=360,
        duration=5.0,
        has_audio=True,
        crop=CropSpec(0, 0, 320, 180),
        options=ExportOptions(audio_mode="mute"),
    )
    assert "-an" in cmd_mute
    assert "-c:a" not in cmd_mute


def test_gif_export_command() -> None:
    from pathlib import Path

    from crop.ffmpeg.command import CropSpec, ExportOptions, TrimSpec, build_export_command

    argv = build_export_command(
        Path("in.mp4"),
        Path("out.gif"),
        frame_width=1280,
        frame_height=720,
        duration=10.0,
        has_audio=True,
        crop=CropSpec(0, 0, 640, 360),
        trim=TrimSpec(1.0, 4.0),
        options=ExportOptions(output_format="gif", gif_max_dimension=320, gif_fps=12, gif_speed=2),
    )
    graph = argv[argv.index("-filter_complex") + 1]
    assert graph.startswith("[0:v]crop=640:360:0:0,setpts=PTS/2,fps=fps=12,scale=")
    assert "palettegen" in graph and "paletteuse" in graph
    assert "reserve_transparent=0" in graph
    assert argv.index("-ss") < argv.index("-t") < argv.index("-i")  # -t bounds input for GIF
    assert "-c:v" not in argv and "-movflags" not in argv
    assert argv[-4:] == ["-map", "[out]", "-loop", "0"] or argv[-1] == "out.gif"
    assert argv[-1] == "out.gif" and argv[-3:-1] == ["-loop", "0"]
    assert "-vf" not in argv


def test_gif_options_validated() -> None:
    import pytest

    from crop.ffmpeg.command import ExportOptions

    for bad in ({"gif_fps": 0}, {"gif_speed": -1}, {"gif_max_dimension": -5}, {"output_format": "webp"}):
        with pytest.raises(ValueError):
            ExportOptions(**bad)


def test_gif_denoise_filter_placed_after_crop() -> None:
    from crop.ffmpeg.command import CropSpec, ExportOptions, build_gif_filter_complex

    crop = CropSpec(0, 0, 640, 360)
    off = build_gif_filter_complex(crop, ExportOptions(output_format="gif"))
    light = build_gif_filter_complex(crop, ExportOptions(output_format="gif", gif_denoise="light"))
    assert "hqdn3d" not in off
    assert "crop=640:360:0:0,hqdn3d=4:4:6:6,fps=" in light
    import pytest

    with pytest.raises(ValueError):
        ExportOptions(gif_denoise="max")


def test_webm_two_pass_commands() -> None:
    from crop.ffmpeg.command import build_export_commands, build_webm_commands

    kwargs = dict(
        frame_width=1280,
        frame_height=720,
        duration=10.0,
        has_audio=True,
        crop=CropSpec(0, 0, 640, 360),
        trim=TrimSpec(2.0, 6.0),
        options=ExportOptions(output_format="webm", webm_target_kb=1000),
    )
    pass1, pass2 = build_webm_commands(Path("in.mp4"), Path("out.webm"), passlog_prefix="/tmp/pl", **kwargs)
    # 1000 KB over a 4 s clip = 2000 kbps total, minus 64 kbps Opus.
    for argv in (pass1, pass2):
        assert argv[argv.index("-b:v") + 1] == "1936k"
        assert argv[argv.index("-c:v") + 1] == "libvpx-vp9"
        assert argv.index("-ss") < argv.index("-i") < argv.index("-t")
        assert argv[argv.index("-passlogfile") + 1] == "/tmp/pl"
        assert "crop=640:360:0:0" in argv
    assert pass1[pass1.index("-pass:v") + 1] == "1"
    assert pass1[-4:] == ["-an", "-f", "null", "/dev/null"]
    assert "-nostdin" in pass1 and "-nostdin" in pass2
    assert "-y" in pass1 and "-n" in pass2
    assert pass2[pass2.index("-pass:v") + 1] == "2"
    assert pass2[-5:-1] == ["-c:a", "libopus", "-b:a", "64k"] and pass2[-1] == "out.webm"
    assert "-movflags" not in pass2

    assert build_export_commands(Path("in.mp4"), Path("out.webm"), **kwargs)[1][-1] == "out.webm"
    mp4 = build_export_commands(Path("in.mp4"), Path("out.mp4"), **{**kwargs, "options": ExportOptions()})
    assert len(mp4) == 1
    with pytest.raises(ValueError, match="two-pass"):
        build_export_command(Path("in.mp4"), Path("out.webm"), **kwargs)


def test_webm_mute_and_too_small_target() -> None:
    from crop.ffmpeg.command import build_webm_commands

    base = dict(
        frame_width=640, frame_height=360, duration=10.0, crop=CropSpec(0, 0, 640, 360),
    )
    _, pass2 = build_webm_commands(
        Path("in.mp4"), Path("o.webm"), has_audio=True,
        options=ExportOptions(output_format="webm", audio_mode="mute"), **base,
    )
    assert "-an" in pass2 and "libopus" not in pass2
    with pytest.raises(ValueError, match="too small"):
        build_webm_commands(
            Path("in.mp4"), Path("o.webm"), has_audio=True,
            options=ExportOptions(output_format="webm", webm_target_kb=10), **base,
        )
    with pytest.raises(ValueError):
        ExportOptions(output_format="webm", webm_target_kb=0)
