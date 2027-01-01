"""Unit tests for ffprobe JSON parsing, rotation handling, and playability heuristics."""

from __future__ import annotations

from pathlib import Path

import pytest

from crop.ffmpeg.probe import ProbeError, parse_probe_json


def _sample_payload(
    *,
    width: int = 1920,
    height: int = 1080,
    codec: str = "h264",
    pix_fmt: str = "yuv420p",
    fps: str = "30000/1001",
    rotation: int | None = None,
    tag_rotate: str | None = None,
    audio_codec: str | None = "aac",
    format_name: str = "mov,mp4,m4a,3gp,3g2,mj2",
) -> dict:
    video_stream: dict = {
        "codec_type": "video",
        "codec_name": codec,
        "width": width,
        "height": height,
        "pix_fmt": pix_fmt,
        "avg_frame_rate": fps,
        "r_frame_rate": fps,
    }
    if rotation is not None:
        video_stream["side_data_list"] = [
            {"side_data_type": "Display Matrix", "rotation": rotation}
        ]
    if tag_rotate is not None:
        video_stream["tags"] = {"rotate": tag_rotate}

    streams = [video_stream]
    if audio_codec is not None:
        streams.append({"codec_type": "audio", "codec_name": audio_codec})

    return {
        "streams": streams,
        "format": {
            "format_name": format_name,
            "duration": "12.345",
            "size": "1048576",
        },
    }


@pytest.mark.parametrize(
    ("rotation", "expected_dw", "expected_dh"),
    [
        (None, 1920, 1080),
        (-90, 1080, 1920),
        (90, 1080, 1920),
        (180, 1920, 1080),
        (270, 1080, 1920),
    ],
)
def test_parse_probe_json_display_orientation(
    rotation: int | None,
    expected_dw: int,
    expected_dh: int,
) -> None:
    """Display dimensions swap width/height when Display Matrix rotates by 90 or 270 deg."""
    meta = parse_probe_json(
        _sample_payload(rotation=rotation),
        Path("/tmp/clip.mp4"),
    )
    assert meta.raw_width == 1920
    assert meta.raw_height == 1080
    assert meta.display_width == expected_dw
    assert meta.display_height == expected_dh
    assert pytest.approx(meta.fps, rel=1e-3) == 29.97
    assert meta.browser_playable is True


def test_parse_probe_json_fallback_tag_rotate() -> None:
    """Legacy stream.tags.rotate swaps dimensions when Display Matrix is absent."""
    meta = parse_probe_json(_sample_payload(tag_rotate="90"), Path("/tmp/clip.mov"))
    assert meta.rotation == 90
    assert (meta.display_width, meta.display_height) == (1080, 1920)


@pytest.mark.parametrize(
    ("filename", "codec", "pix_fmt", "expected_playable"),
    [
        ("clip.mp4", "h264", "yuv420p", True),
        ("clip.webm", "vp9", "yuv420p", True),
        ("clip.mkv", "h264", "yuv420p", False),
        ("clip.mov", "prores", "yuv422p10le", False),
        ("clip.mp4", "hevc", "yuv420p10le", False),
    ],
)
def test_parse_probe_json_browser_playable(
    filename: str,
    codec: str,
    pix_fmt: str,
    expected_playable: bool,
) -> None:
    """Non-browser containers/codecs trigger proxy fallback detection."""
    meta = parse_probe_json(
        _sample_payload(codec=codec, pix_fmt=pix_fmt, audio_codec=None),
        Path(f"/tmp/{filename}"),
    )
    assert meta.browser_playable is expected_playable
    assert meta.has_audio is False


def test_parse_probe_json_raises_without_video_stream() -> None:
    """Audio-only payloads raise ProbeError."""
    payload = {"streams": [{"codec_type": "audio", "codec_name": "aac"}], "format": {}}
    with pytest.raises(ProbeError, match="No video stream"):
        parse_probe_json(payload, Path("/tmp/audio.m4a"))


def test_parse_probe_subtitles_and_keyframes() -> None:
    from crop.ffmpeg.probe import parse_keyframe_csv

    payload = _sample_payload()
    payload["streams"].append({"codec_type": "subtitle", "codec_name": "mov_text"})
    meta = parse_probe_json(payload, Path("/tmp/subbed.mp4"))
    assert meta.has_subtitles is True

    csv_out = "0.000000,0.000000,K_\n0.033333,0.033333,__\n2.500000,2.500000,K_\nN/A,5.000000,K_\n"
    assert parse_keyframe_csv(csv_out) == [0.0, 2.5, 5.0]
