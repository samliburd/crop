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


# --- scale / speed / fps / orientation -------------------------------------------------

_BASE = dict(
    frame_width=1280, frame_height=720, duration=10.0, has_audio=True, crop=CropSpec(0, 0, 640, 360)
)


def _video(trim: TrimSpec | None = None, **opts: object) -> list[str]:
    return build_export_command(Path("in.mp4"), Path("out.mp4"), **_BASE, trim=trim, options=ExportOptions(**opts))


def test_scale_orientation_speed_fps_filter_order() -> None:
    argv = _video(TrimSpec(1, 5), max_dimension=481, rotate=90, flip_h=True, speed=2.0, fps=24)
    vf = argv[argv.index("-vf") + 1]
    stages = vf.split(",")
    assert stages[0] == "crop=640:360:0:0"
    assert stages[1:3] == ["transpose=1", "hflip"]
    assert "min(480,iw)" in vf  # odd cap snapped to even so yuv420p stays valid
    assert vf.endswith("setpts=PTS/2,fps=fps=24")
    assert argv[argv.index("-af") + 1] == "atempo=2"
    assert "-c:a" in argv and argv[argv.index("-c:a") + 1] == "aac"  # speed forces re-encode
    assert argv.index("-t") < argv.index("-i")  # speed rescales time: -t bounds the input


def test_defaults_keep_plain_crop_and_audio_copy() -> None:
    argv = _video()
    assert argv[argv.index("-vf") + 1] == "crop=640:360:0:0"
    assert "-af" not in argv and argv[argv.index("-c:a") + 1] == "copy"


def test_audio_chain_splits_extreme_speeds() -> None:
    from crop.ffmpeg.command import build_audio_chain

    assert build_audio_chain(1.0) == ""
    assert build_audio_chain(4.0) == "atempo=2.0,atempo=2"
    assert build_audio_chain(0.25) == "atempo=0.5,atempo=0.5"


@pytest.mark.parametrize(
    "bad", [{"rotate": 45}, {"speed": 0}, {"fps": -1}, {"max_dimension": -1}, {"rate_mode": "abr"}, {"audio_format": "wav"}]
)
def test_new_options_validated(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ExportOptions(**bad)


def test_orientation_applies_to_gif_after_crop() -> None:
    from crop.ffmpeg.command import build_gif_filter_complex

    graph = build_gif_filter_complex(CropSpec(0, 0, 64, 64), ExportOptions(output_format="gif", rotate=270, flip_v=True))
    assert graph.startswith("[0:v]crop=64:64:0:0,transpose=2,vflip,fps=")


# --- segments ------------------------------------------------------------------------

def test_normalize_segments_sorts_merges_and_detects_full_clip() -> None:
    from crop.ffmpeg.command import normalize_segments

    out = normalize_segments([TrimSpec(5, 7), TrimSpec(1, 2), TrimSpec(1.5, 3)], 10.0)
    assert out == [TrimSpec(1.0, 3.0), TrimSpec(5.0, 7.0)]
    assert normalize_segments([TrimSpec(0, 4), TrimSpec(4, 10)], 10.0) == []
    with pytest.raises(ValueError, match="too short"):
        normalize_segments([TrimSpec(1, 1.01)], 10.0)


def test_multi_segment_uses_seeking_inputs_and_concat() -> None:
    segs = [TrimSpec(1, 2), TrimSpec(5, 7)]
    argv = build_export_command(
        Path("in.mp4"), Path("out.mp4"), **_BASE, segments=segs, options=ExportOptions(speed=2.0)
    )
    graph = argv[argv.index("-filter_complex") + 1]
    assert argv.count("-i") == 2 and argv.count("-ss") == 2 and argv.count("-t") == 2
    assert "-vf" not in argv
    assert "trim=" not in graph and "atrim=" not in graph
    assert graph.startswith("[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[vcat][acat]")
    assert "[vcat]crop=640:360:0:0,setpts=PTS/2[vout]" in graph and "[acat]atempo=2[aout]" in graph
    assert argv.count("-map") == 2 and "copy" not in argv  # concat forces an audio re-encode
    # Check input-side -ss / -t order and durations.
    i0 = argv.index("-i")
    assert argv[i0 - 4 : i0 + 2] == ["-ss", "1.000", "-t", "1.000", "-i", "in.mp4"]
    i1 = argv.index("-i", i0 + 1)
    assert argv[i1 - 4 : i1 + 2] == ["-ss", "5.000", "-t", "2.000", "-i", "in.mp4"]

    # When there are no post-concat video/audio filters, concat outputs directly to [vout]/[aout].
    plain = build_export_command(
        Path("in.mp4"), Path("out.mp4"),
        frame_width=1280, frame_height=720, duration=10.0, has_audio=True,
        crop=CropSpec(0, 0, 1280, 720), segments=segs,
    )
    assert plain[plain.index("-filter_complex") + 1] == "[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[vout][aout]"

    # GIF also uses per-segment input seeking.
    gif = build_export_command(
        Path("in.mp4"), Path("out.gif"), **_BASE, segments=segs, options=ExportOptions(output_format="gif")
    )
    assert gif.count("-i") == 2 and gif.count("-ss") == 2 and gif.count("-t") == 2
    assert gif[gif.index("-filter_complex") + 1].startswith("[0:v][1:v]concat=n=2:v=1:a=0[vcat];[vcat]")


def test_multi_segment_without_audio_is_video_only() -> None:
    argv = build_export_command(
        Path("in.mp4"), Path("out.mp4"), **{**_BASE, "has_audio": False},
        segments=[TrimSpec(0, 1), TrimSpec(2, 3)],
    )
    graph = argv[argv.index("-filter_complex") + 1]
    assert argv.count("-i") == 2 and argv.count("-ss") == 1  # segment starting at 0 omits -ss
    assert "[0:v][1:v]concat=n=2:v=1:a=0[vcat]" in graph
    assert "-an" in argv


# --- target-size MP4, audio extract, presets, estimates -----------------------------------

def test_size_mode_mp4_is_two_pass_x264() -> None:
    from crop.ffmpeg.command import build_export_commands

    opts = ExportOptions(rate_mode="size", video_target_kb=2000)
    pass1, pass2 = build_export_commands(Path("in.mp4"), Path("o.mp4"), **_BASE, options=opts, passlog_prefix="/p/pl")
    # 2000 KB over 10 s = 1600 kbps, minus 128 kbps AAC.
    assert pass1[pass1.index("-b:v") + 1] == "1472k" == pass2[pass2.index("-b:v") + 1]
    assert pass1[pass1.index("-c:v") + 1] == "libx264"
    assert pass2[-3:-1] == ["-movflags", "+faststart"] and pass2[-1] == "o.mp4"
    assert pass2[pass2.index("-c:a") + 1] == "aac" and "-crf" not in pass2
    with pytest.raises(ValueError, match="two-pass"):
        build_export_command(Path("in.mp4"), Path("o.mp4"), **_BASE, options=opts)
    with pytest.raises(ValueError, match="libx264"):
        ExportOptions(rate_mode="size", encoder="h264_videotoolbox")


def test_audio_extract_command() -> None:
    argv = build_export_command(
        Path("in.mp4"), Path("out.mp3"), **_BASE, trim=TrimSpec(1, 4),
        options=ExportOptions(output_format="audio", audio_format="mp3"),
    )
    assert "-vn" in argv and argv[argv.index("-c:a") + 1] == "libmp3lame"
    assert argv.index("-ss") < argv.index("-i") < argv.index("-t") and argv[-1] == "out.mp3"
    assert "-vf" not in argv
    with pytest.raises(ValueError, match="no audio"):
        build_export_command(
            Path("in.mp4"), Path("o.mp3"), **{**_BASE, "has_audio": False},
            options=ExportOptions(output_format="audio"),
        )
    with pytest.raises(ValueError, match="muted"):
        build_export_command(
            Path("in.mp4"), Path("o.mp3"), **_BASE,
            options=ExportOptions(output_format="audio", audio_mode="mute"),
        )


def test_forced_suffix_and_presets_are_valid() -> None:
    from crop.ffmpeg.command import EXPORT_PRESETS, forced_output_suffix

    assert forced_output_suffix(ExportOptions()) is None
    assert forced_output_suffix(ExportOptions(output_format="audio", audio_format="opus")) == ".opus"
    for preset in EXPORT_PRESETS:  # every preset must build a valid ExportOptions
        ExportOptions(**{k: v for k, v in preset["options"].items() if k in ExportOptions.__dataclass_fields__})


def test_estimate_output_size() -> None:
    from crop.ffmpeg.command import estimate_output_size_kb

    kw = dict(out_duration=10.0, crop_area_ratio=1.0, source_kbps=2000.0, has_audio=True)
    assert estimate_output_size_kb(ExportOptions(output_format="webm", webm_target_kb=900), **kw) == (900, "target")
    assert estimate_output_size_kb(ExportOptions(rate_mode="size", video_target_kb=700), **kw) == (700, "target")
    assert estimate_output_size_kb(ExportOptions(output_format="gif"), **kw) is None  # no crop size
    kb, kind = estimate_output_size_kb(ExportOptions(crf=23), **kw)  # type: ignore[misc]
    assert kind == "estimate" and kb == round((2000 + 192) * 10 / 8)
    smaller, _ = estimate_output_size_kb(ExportOptions(crf=29), **kw)  # type: ignore[misc]
    assert smaller < kb
    audio_kb, _ = estimate_output_size_kb(ExportOptions(output_format="audio", audio_format="opus"), **kw)  # type: ignore[misc]
    assert audio_kb == round(128 * 10 / 8)

    geo = dict(kw, crop_size=(1920, 1080), source_fps=60.0)
    base, _ = estimate_output_size_kb(ExportOptions(crf=23), **geo)  # type: ignore[misc]
    for changed in (
        ExportOptions(crf=23, max_dimension=640),
        ExportOptions(crf=23, fps=30),
        ExportOptions(crf=23, audio_mode="mute"),
        ExportOptions(crf=23, audio_mode="aac"),
        ExportOptions(crf=23, preset="veryslow"),
    ):
        assert estimate_output_size_kb(changed, **geo)[0] < base  # type: ignore[index]
    for changed in (
        ExportOptions(crf=23, encoder="h264_videotoolbox"),
        ExportOptions(crf=23, speed=2.0),
        ExportOptions(crf=23, preset="ultrafast"),
    ):
        assert estimate_output_size_kb(changed, **geo)[0] > base  # type: ignore[index]
    gif_big, _ = estimate_output_size_kb(ExportOptions(output_format="gif", gif_max_dimension=0), **geo)  # type: ignore[misc]
    gif_small, _ = estimate_output_size_kb(ExportOptions(output_format="gif", gif_max_dimension=240), **geo)  # type: ignore[misc]
    assert 0 < gif_small < gif_big


# --- one-shot helpers ------------------------------------------------------------------

def test_snapshot_thumbnail_waveform_and_cropdetect_commands() -> None:
    from crop.ffmpeg.command import (
        build_cropdetect_command,
        build_snapshot_command,
        build_thumbnail_strip_command,
        build_waveform_command,
        parse_cropdetect_output,
    )

    snap = build_snapshot_command(
        Path("in.mp4"), Path("f.jpg"), timestamp=1.5, frame_width=1280, frame_height=720,
        crop=CropSpec(0, 0, 641, 361), options=ExportOptions(rotate=90),
    )
    assert snap[snap.index("-vf") + 1] == "crop=640:360:0:0,transpose=1"
    assert snap.index("-ss") < snap.index("-i") and "-q:v" in snap and snap[-1] == "f.jpg"
    assert "-vf" not in build_snapshot_command(
        Path("in.mp4"), Path("f.png"), timestamp=0, frame_width=64, frame_height=64
    )

    thumbs = build_thumbnail_strip_command(Path("in.mp4"), Path("t.jpg"), duration=30.0, tiles=12)
    assert thumbs.count("-ss") == 12 and thumbs.count("-i") == 12
    assert thumbs[thumbs.index("-ss") + 1] == "1.250"  # centre of the first of 12 tiles over 30 s
    graph = thumbs[thumbs.index("-filter_complex") + 1]
    assert graph.endswith("hstack=inputs=12[strip]") and "[0:v]scale=-2:48,setsar=1[t0]" in graph
    wave = build_waveform_command(Path("in.mp4"), Path("w.png"), width=1000, height=40)
    assert "showwavespic=s=1000x40" in wave[wave.index("-filter_complex") + 1]

    detect = build_cropdetect_command(Path("in.mp4"), start=5.0)
    assert detect[detect.index("-ss") + 1] == "5.000" and "cropdetect=limit=24:round=2:reset=0" in detect

    a = "x crop=1920:800:0:140\nx crop=1920:804:0:138\n"
    b = "x crop=1900:790:10:145\n"
    assert parse_cropdetect_output([a, b]) == CropSpec(0, 138, 1920, 804)
    assert parse_cropdetect_output(["no match"]) is None


def test_crop_from_percent() -> None:
    from crop.ffmpeg.command import crop_from_percent

    assert crop_from_percent({"x": 10, "y": 25, "w": 50, "h": 50}, 1000, 400) == CropSpec(100, 100, 500, 200)
    assert crop_from_percent({}, 640, 360) == CropSpec(0, 0, 640, 360)


# --- web-safe output and HDR tone-mapping ----------------------------------------------

def test_web_safe_flags_and_hdr_tonemap() -> None:
    from crop.ffmpeg.command import HDR_TONEMAP_FILTERS, build_export_commands

    kw = dict(frame_width=1920, frame_height=1080, duration=10.0, has_audio=True, crop=CropSpec(0, 0, 1920, 1080))
    cmd = build_export_command(Path("in.mp4"), Path("out.mp4"), **kw)
    for flag, value in (("-map_metadata", "-1"), ("-map_chapters", "-1")):
        assert cmd[cmd.index(flag) + 1] == value
    assert "-sn" in cmd and "-dn" in cmd and "-colorspace" not in cmd
    assert "-vf" not in cmd  # full-frame crop and nothing else: no filter chain at all

    cropped = dict(kw, crop=CropSpec(10, 20, 1280, 720))
    hdr = build_export_command(Path("in.mp4"), Path("out.mp4"), source_hdr=True, **cropped)
    vf = hdr[hdr.index("-vf") + 1]
    assert vf.startswith("crop=1280:720:10:20," + ",".join(HDR_TONEMAP_FILTERS))
    hdr_full = build_export_command(Path("in.mp4"), Path("o.mp4"), source_hdr=True, **kw)
    assert hdr_full[hdr_full.index("-vf") + 1].startswith("zscale=")
    assert hdr[hdr.index("-color_trc") + 1] == "bt709" and hdr[hdr.index("-color_range") + 1] == "tv"

    off = build_export_command(
        Path("in.mp4"), Path("out.mp4"), source_hdr=True,
        options=ExportOptions(web_safe=False, tonemap=False), **kw,
    )
    assert "-map_metadata" not in off and "zscale" not in " ".join(off)

    gif = build_export_command(Path("in.mp4"), Path("o.gif"), source_hdr=True, options=ExportOptions(output_format="gif"), **kw)
    assert "zscale" not in " ".join(gif) and "-map_metadata" not in gif

    passes = build_export_commands(
        Path("in.mp4"), Path("o.webm"), source_hdr=True, options=ExportOptions(output_format="webm"), **kw
    )
    assert all("zscale" in " ".join(p) and "-map_metadata" in p for p in passes)


def test_media_report_sections() -> None:
    from crop.ffmpeg.probe import build_media_report, is_hdr_stream

    payload = {
        "format": {"format_long_name": "QuickTime / MOV", "format_name": "mov,mp4", "duration": "21.063",
                   "size": "19293798", "bit_rate": "7340000", "tags": {"encoder": "Lavf63"}},
        "streams": [
            {"index": 0, "codec_type": "video", "codec_name": "h264", "codec_long_name": "H.264", "profile": "High",
             "level": 40, "width": 1920, "height": 1080, "pix_fmt": "yuv420p", "avg_frame_rate": "24000/1001",
             "r_frame_rate": "24000/1001", "bit_rate": "7206000", "color_transfer": "smpte2084"},
            {"index": 1, "codec_type": "audio", "codec_name": "aac", "channels": 2, "sample_rate": "48000",
             "bit_rate": "128000"},
        ],
        "chapters": [{}, {}],
    }
    sections = build_media_report(payload, "clip.mp4", 19293798)
    assert [s["title"] for s in sections] == ["General", "Video", "Audio", "Menu"]
    general = dict(sections[0]["rows"])
    assert general["Duration"] == "21 s 63 ms" and general["Overall bit rate"] == "7 340 kb/s"
    video = dict(sections[1]["rows"])
    assert video["Format profile"] == "High@L4" and video["Width"] == "1 920 pixels"
    assert video["Frame rate"] == "23.976 (24000/1001) FPS" and video["Chroma subsampling"] == "4:2:0"
    assert "HDR" in video
    assert is_hdr_stream({"color_transfer": "arib-std-b67"})
    assert not is_hdr_stream({"color_transfer": "bt709", "color_primaries": "bt709"})


def test_full_frame_crop_is_omitted_and_output_names() -> None:
    from crop.ffmpeg.command import crop_is_full_frame
    from crop.registry import suggest_output_path

    kw = dict(frame_width=1280, frame_height=720, duration=10.0, has_audio=False)
    full = build_export_command(
        Path("in.mp4"), Path("out.mp4"), crop=CropSpec(0, 0, 1280, 720), options=ExportOptions(max_dimension=640), **kw
    )
    assert "crop=" not in full[full.index("-vf") + 1]
    gif = build_export_command(
        Path("in.mp4"), Path("o.gif"), crop=CropSpec(0, 0, 1280, 720), options=ExportOptions(output_format="gif"), **kw
    )
    assert "crop=" not in gif[gif.index("-filter_complex") + 1]
    part = build_export_command(Path("in.mp4"), Path("out.mp4"), crop=CropSpec(0, 0, 640, 720), **kw)
    assert part[part.index("-vf") + 1] == "crop=640:720:0:0"
    assert crop_is_full_frame(CropSpec(0, 0, 1280, 720), 1280, 720)
    assert not crop_is_full_frame(CropSpec(0, 0, 1280, 720), 1281, 720)  # odd source: even-snap crop is real


def test_suggest_output_path_naming(tmp_path: Path) -> None:
    from crop.registry import suggest_output_path

    assert suggest_output_path(tmp_path, "clip").name == "clip_1.mp4"
    (tmp_path / "clip_1.mp4").touch()
    assert suggest_output_path(tmp_path, "clip").name == "clip_2.mp4"
    assert suggest_output_path(tmp_path, "clip", cropped=True).name == "clip_cropped.mp4"
    (tmp_path / "clip_cropped.mp4").touch()
    assert suggest_output_path(tmp_path, "clip", ".webm", cropped=True).name == "clip_cropped.webm"
    assert suggest_output_path(tmp_path, "clip", cropped=True).name == "clip_cropped_2.mp4"


def test_estimate_sample_planning_and_extrapolation() -> None:
    from crop.ffmpeg.command import measured_size_kb, plan_estimate_samples

    # Short footage is encoded whole.
    assert plan_estimate_samples([], 5.0) == [TrimSpec(0.0, 5.0)]
    windows = plan_estimate_samples([], 100.0)
    assert len(windows) == 3 and all(abs((w.end - w.start) - 2.0) < 1e-6 for w in windows)
    assert windows[0].start < windows[1].start < windows[2].start
    # Windows stay inside the kept segments.
    segs = [TrimSpec(10.0, 30.0), TrimSpec(60.0, 90.0)]
    for w in plan_estimate_samples(segs, 120.0):
        assert any(s.start <= w.start and w.end <= s.end + 1e-6 for s in segs)
    # 3 windows of 2 s at 1 MB per 6 s -> 1000 KB per 6 s sampled; a 60 s output is 10x that.
    assert measured_size_kb([300_000, 300_000, 400_000], plan_estimate_samples([], 100.0), speed=1.0, out_duration=60.0) == 10_000
    assert measured_size_kb([500_000], [TrimSpec(0, 2)], speed=2.0, out_duration=10.0) == 5_000 * 1 * 1


def test_extrapolate_size_corrects_keyframes_and_source_bitrate() -> None:
    from crop.ffmpeg.command import SampleStats, extrapolate_size_kb

    # Three 2 s samples: one 100 kB keyframe + 47 delta frames of 10 kB, 16 kB of audio each.
    sample = SampleStats(seconds=2.0, key_bytes=100_000, nonkey_bytes=470_000, key_count=1, frames=48,
                         other_bytes=16_000, source_bytes=2_000_000)
    kw = dict(speed=1.0, out_duration=100.0, kept_seconds=100.0, source_duration=100.0)
    # Naive extrapolation would be (586 kB / 2 s) * 100 s = 29 300 kB; the real clip has 10
    # keyframes (2400 frames / 250), not 50.
    est = extrapolate_size_kb([sample] * 3, source_bytes=100_000_000, **kw)  # type: ignore[arg-type]
    assert 23_000 < est < 25_500
    # A source quieter than its sampled windows scales the estimate down, a busier one up.
    quiet = extrapolate_size_kb([sample] * 3, source_bytes=50_000_000, **kw)  # type: ignore[arg-type]
    busy = extrapolate_size_kb([sample] * 3, source_bytes=200_000_000, **kw)  # type: ignore[arg-type]
    assert quiet < est < busy
    # Whole clip sampled: the sample sizes are the answer.
    whole = extrapolate_size_kb([sample], speed=1.0, out_duration=2.0, kept_seconds=2.0,
                                source_bytes=1, source_duration=2.0)
    assert whole == 586
    # Intra-only output (GIF-like) keeps the plain rate.
    gif = SampleStats(seconds=2.0, key_bytes=500_000, nonkey_bytes=0, key_count=30, frames=30,
                      other_bytes=0, source_bytes=2_000_000)
    assert extrapolate_size_kb([gif], speed=1.0, out_duration=20.0, kept_seconds=20.0 * 10,
                               source_bytes=20_000_000, source_duration=20.0 * 10) > 0


# --- stream copy, WebM CRF, loudnorm, subtitles, speedups, silence detect ---------------

def test_stream_copy_trim_command_and_guards() -> None:
    from crop.ffmpeg.command import build_export_commands, estimate_output_size_kb

    full = dict(frame_width=1280, frame_height=720, duration=10.0, has_audio=True, crop=CropSpec(0, 0, 1280, 720))
    argv = build_export_command(
        Path("in.mp4"), Path("out.mp4"), **full, trim=TrimSpec(2.0, 6.0),
        options=ExportOptions(stream_copy=True),
    )
    assert argv[argv.index("-c:v") + 1] == "copy"
    assert argv[argv.index("-c:a") + 1] == "copy"
    assert argv[argv.index("-avoid_negative_ts") + 1] == "make_zero"
    assert "-profile:v" not in argv and "-vf" not in argv
    assert argv.index("-ss") < argv.index("-i") < argv.index("-t")
    assert len(build_export_commands(Path("in.mp4"), Path("out.mp4"), **full, options=ExportOptions(stream_copy=True, rate_mode="size"))) == 1
    assert estimate_output_size_kb(ExportOptions(stream_copy=True), out_duration=4.0, crop_area_ratio=1.0, source_kbps=2000.0, has_audio=True) == (1000, "estimate")

    # Rejects crops, transforms, segments, and non-video output.
    with pytest.raises(ValueError, match="full-frame"):
        build_export_command(Path("in.mp4"), Path("out.mp4"), **_BASE, options=ExportOptions(stream_copy=True))
    with pytest.raises(ValueError, match="single trim"):
        build_export_command(Path("in.mp4"), Path("out.mp4"), **full, segments=[TrimSpec(0, 2), TrimSpec(4, 6)], options=ExportOptions(stream_copy=True))
    with pytest.raises(ValueError, match="Video"):
        ExportOptions(output_format="gif", stream_copy=True)


def test_webm_crf_and_vp9_speed_flags() -> None:
    from crop.ffmpeg.command import build_export_commands, build_webm_commands, estimate_output_size_kb

    passes = build_webm_commands(Path("in.mp4"), Path("out.webm"), **_BASE)
    for argv in passes:
        assert argv[argv.index("-deadline") + 1] == "good"
        assert argv[argv.index("-cpu-used") + 1] == "2"

    crf_opts = ExportOptions(output_format="webm", webm_rate_mode="crf", webm_crf=28)
    cmds = build_export_commands(Path("in.mp4"), Path("out.webm"), **_BASE, options=crf_opts)
    assert len(cmds) == 1
    cmd = cmds[0]
    assert cmd[cmd.index("-c:v") + 1] == "libvpx-vp9"
    assert cmd[cmd.index("-crf") + 1] == "28" and cmd[cmd.index("-b:v") + 1] == "0"
    assert cmd[cmd.index("-cpu-used") + 1] == "2"
    est = estimate_output_size_kb(crf_opts, out_duration=10.0, crop_area_ratio=1.0, source_kbps=2000.0, has_audio=True)
    assert est is not None and est[1] == "estimate" and est[0] > 0


def test_loudnorm_and_subtitle_modes() -> None:
    argv = _video(loudnorm=True, audio_mode="copy")
    assert "loudnorm=I=-16:TP=-1.5:LRA=11" in argv[argv.index("-af") + 1]
    assert argv[argv.index("-c:a") + 1] == "aac"  # loudnorm forces audio re-encode

    copied = _video(subtitle_mode="copy")
    assert "-sn" not in copied and copied[copied.index("-c:s") + 1] == "mov_text"

    burned = _video(subtitle_mode="burn")
    vf = burned[burned.index("-vf") + 1]
    assert vf.startswith("subtitles='in.mp4',crop=640:360:0:0")

    with pytest.raises(ValueError, match="multiple segments"):
        build_export_command(
            Path("in.mp4"), Path("out.mp4"), **_BASE,
            segments=[TrimSpec(0, 2), TrimSpec(4, 6)],
            options=ExportOptions(subtitle_mode="copy"),
        )


def test_speedups_and_silencedetect() -> None:
    from crop.ffmpeg.command import (
        build_cropdetect_command,
        build_silencedetect_command,
        build_thumbnail_strip_command,
        build_waveform_command,
        parse_silencedetect_output,
    )

    thumbs = build_thumbnail_strip_command(Path("in.mp4"), Path("t.jpg"), duration=30.0, tiles=8)
    assert thumbs.count("-noaccurate_seek") == 8
    wave = build_waveform_command(Path("in.mp4"), Path("w.png"))
    assert "aresample=8000" in wave[wave.index("-filter_complex") + 1]
    detect = build_cropdetect_command(Path("in.mp4"), start=5.0)
    assert detect.index("-noaccurate_seek") < detect.index("-ss") < detect.index("-i")

    scmd = build_silencedetect_command(Path("in.mp4"), noise_db=-32, min_duration=0.6)
    assert "silencedetect=noise=-32dB:d=0.6" in scmd[scmd.index("-af") + 1]
    stderr = (
        "[silencedetect @ 0x1] silence_start: 0.0\n"
        "[silencedetect @ 0x1] silence_end: 2.0 | silence_duration: 2.0\n"
        "[silencedetect @ 0x1] silence_start: 5.0\n"
        "[silencedetect @ 0x1] silence_end: 7.0 | silence_duration: 2.0\n"
    )
    kept = parse_silencedetect_output(stderr, duration=10.0, pad=0.1)
    assert kept == [TrimSpec(1.9, 5.1), TrimSpec(6.9, 10.0)]
    assert parse_silencedetect_output("no silence here", duration=10.0) == []
