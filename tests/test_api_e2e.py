"""End-to-end API integration tests using synthetic ffmpeg-generated video."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from crop.ffmpeg.probe import probe_video
from crop.server import create_app

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg and ffprobe are required for integration tests",
)


@pytest.fixture
def sample_video(tmp_path: Path) -> Path:
    """Generate a synthetic 2-second 640x360 MP4 with sine audio."""
    target = tmp_path / "sample.mp4"
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=2:size=640x360:rate=30",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        str(target),
    ]
    subprocess.run(cmd, check=True)
    return target


def test_api_open_stream_frame_and_export(sample_video: Path, tmp_path: Path) -> None:
    """Exercise opening, Range streaming, frame extraction, command preview, and real export."""
    app = create_app(initial_video=sample_video)
    output_file = tmp_path / "cropped_out.mp4"

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert "libx264" in health.json()["encoders"]

        current = client.get("/api/videos/current")
        assert current.status_code == 200
        video = current.json()["video"]
        assert video is not None
        video_id = video["video_id"]
        assert video["metadata"]["display_width"] == 640
        assert video["metadata"]["display_height"] == 360

        # HTTP Range request
        stream_resp = client.get(
            f"/api/videos/{video_id}/stream",
            headers={"Range": "bytes=0-1023"},
        )
        assert stream_resp.status_code == 206
        assert stream_resp.headers["Accept-Ranges"] == "bytes"
        assert len(stream_resp.content) == 1024

        # Single-frame JPEG fallback
        frame_resp = client.get(f"/api/videos/{video_id}/frame?t=0.5")
        assert frame_resp.status_code == 200
        assert frame_resp.headers["content-type"].startswith("image/jpeg")
        assert frame_resp.content[:2] == b"\xff\xd8"

        export_payload = {
            "video_id": video_id,
            "crop": {"x": 100, "y": 50, "w": 320, "h": 180},
            "trim": {"start": 0.5, "end": 1.5},
            "encoder": "libx264",
            "crf": 23,
            "audio_mode": "copy",
            "even_snap": True,
            "overwrite": False,
            "output_path": str(output_file),
        }

        cmd_resp = client.post("/api/export/command", json=export_payload)
        assert cmd_resp.status_code == 200
        assert "crop=320:180:100:50" in cmd_resp.json()["command"]

        export_resp = client.post("/api/export", json=export_payload)
        assert export_resp.status_code == 202
        job_id = export_resp.json()["job_id"]

        # Read SSE progress stream until completion
        last_event = None
        with client.stream("GET", f"/api/export/{job_id}/progress") as sse:
            assert sse.status_code == 200
            for line in sse.iter_lines():
                if line.startswith("data: "):
                    last_event = json.loads(line.removeprefix("data: "))

        assert last_event is not None
        assert last_event["status"] == "completed"
        assert output_file.is_file()

        probed = probe_video(output_file)
        assert probed.display_width == 320
        assert probed.display_height == 180
        assert pytest.approx(probed.duration, abs=0.15) == 1.0


def test_api_upload_and_conflict_guard(sample_video: Path, tmp_path: Path) -> None:
    """Uploading a video works and existing destination requires overwrite=True."""
    app = create_app()
    existing_out = tmp_path / "already_exists.mp4"
    existing_out.write_bytes(b"placeholder")

    with TestClient(app) as client:
        with sample_video.open("rb") as fh:
            upload_resp = client.post(
                "/api/videos/upload",
                files={"file": ("uploaded.mp4", fh, "video/mp4")},
            )
        assert upload_resp.status_code == 200
        video_id = upload_resp.json()["video"]["video_id"]

        conflict_resp = client.post(
            "/api/export",
            json={
                "video_id": video_id,
                "crop": {"x": 0, "y": 0, "w": 320, "h": 180},
                "output_path": str(existing_out),
                "overwrite": False,
            },
        )
        assert conflict_resp.status_code == 409


def test_api_webm_two_pass_export(sample_video: Path, tmp_path: Path) -> None:
    """A WebM export runs both passes, reports pass info, cleans passlogs, and yields VP9."""
    if "libvpx-vp9" not in subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True
    ).stdout:
        pytest.skip("ffmpeg built without libvpx-vp9")

    app = create_app(initial_video=sample_video)
    output_file = tmp_path / "clip.webm"

    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        payload = {
            "video_id": video_id,
            "crop": {"x": 0, "y": 0, "w": 320, "h": 180},
            "output_format": "webm",
            "webm_target_kb": 200,
            "output_path": str(tmp_path / "clip.mp4"),  # suffix forced to .webm
        }
        preview = client.post("/api/export/command", json=payload).json()
        assert preview["command"].count("ffmpeg ") == 2
        assert preview["output_path"].endswith("clip.webm")

        job_id = client.post("/api/export", json=payload).json()["job_id"]
        events = []
        with client.stream("GET", f"/api/export/{job_id}/progress") as sse:
            for line in sse.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line.removeprefix("data: ")))

        assert events[-1]["status"] == "completed", events[-1]["error"]
        assert events[-1]["pass_count"] == 2
        assert {e["pass_index"] for e in events} == {0, 1}
        progress = [e["progress"] for e in events]
        assert progress == sorted(progress)
        assert output_file.is_file()
        assert output_file.stat().st_size < 400_000
        assert not list(app.state.runner.cache_dir.glob("*_2pass*")) if hasattr(app.state, "runner") else True

        codecs = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(output_file)],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        assert set(codecs) == {"vp9", "opus"}


def _export(client: TestClient, payload: dict) -> dict:
    """Start an export, drain its SSE stream, and return the final snapshot."""
    started = client.post("/api/export", json=payload)
    assert started.status_code == 202, started.text
    last: dict = {}
    with client.stream("GET", f"/api/export/{started.json()['job_id']}/progress") as sse:
        for line in sse.iter_lines():
            if line.startswith("data: "):
                last = json.loads(line.removeprefix("data: "))
    return last


def _streams(path: Path) -> dict[str, str]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    return {line.split(",")[1]: line.split(",")[0] for line in out}


@pytest.mark.parametrize(
    ("name", "extra", "check"),
    [
        # Two kept segments (0.2-0.8 and 1.2-1.8) concatenated, with audio, rotated and downscaled.
        (
            "segments",
            {"segments": [{"start": 0.2, "end": 0.8}, {"start": 1.2, "end": 1.8}], "rotate": 90, "max_dimension": 200},
            lambda p: (
                abs(probe_video(p).duration - 1.2) < 0.25
                and probe_video(p).display_height == 200
                and probe_video(p).display_width == 180
            ),
        ),
        # 2x speed over a 1 s trim -> ~0.5 s output with audio re-encoded through atempo.
        (
            "speed",
            {"trim": {"start": 0.0, "end": 1.0}, "speed": 2.0, "fps": 10},
            lambda p: abs(probe_video(p).duration - 0.5) < 0.25 and _streams(p).get("audio") == "aac",
        ),
        # Target-size MP4 is genuinely two-pass and lands near the budget.
        (
            "size",
            {"rate_mode": "size", "video_target_kb": 300, "audio_mode": "aac"},
            lambda p: 0 < p.stat().st_size < 330_000 and _streams(p).get("video") == "h264",
        ),
        # Audio extraction: no video stream, MP3 codec, suffix forced.
        (
            "audio",
            {"output_format": "audio", "audio_format": "mp3", "trim": {"start": 0.0, "end": 1.0}},
            lambda p: p.suffix == ".mp3" and _streams(p) == {"audio": "mp3"},
        ),
    ],
)
def test_api_real_exports_for_new_options(
    sample_video: Path, tmp_path: Path, name: str, extra: dict, check
) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        payload = {
            "video_id": video_id,
            "crop": {"x": 0, "y": 0, "w": 400, "h": 360},
            "output_path": str(tmp_path / f"{name}.mp4"),
            **extra,
        }
        final = _export(client, payload)
        assert final["status"] == "completed", final["error"]
        out = Path(final["output_path"])
        assert out.is_file()
        assert check(out), f"{name}: unexpected output {probe_video(out) if out.suffix != '.mp3' else out.stat().st_size}"
        assert not list(app.state.runner.cache_dir.glob("*_2pass*")) if hasattr(app.state, "runner") else True


def test_api_presets_and_size_estimate(sample_video: Path, tmp_path: Path) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        presets = client.get("/api/presets").json()["presets"]
        assert {"discord-10", "slack-gif", "twitter"} <= {p["id"] for p in presets}

        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        base = {"video_id": video_id, "output_path": str(tmp_path / "e.mp4")}
        target = client.post("/api/export/command", json={**base, "rate_mode": "size", "video_target_kb": 700}).json()
        assert (target["estimated_kb"], target["estimate_kind"]) == (700, "target")
        rough = client.post("/api/export/command", json={**base, "crf": 23}).json()
        assert rough["estimate_kind"] == "estimate" and rough["estimated_kb"] > 0
        gif = client.post("/api/export/command", json={**base, "output_format": "gif"}).json()
        assert gif["estimate_kind"] == "estimate" and gif["estimated_kb"] > 0
        bad = client.post("/api/export/command", json={**base, "rotate": 45})
        assert bad.status_code == 400


@pytest.fixture
def letterboxed_video(tmp_path: Path) -> Path:
    """320x180 test pattern padded with 30 px black bars top and bottom (320x240)."""
    target = tmp_path / "boxed.mp4"
    subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=3:size=320x180:rate=15",
            "-vf", "pad=320:240:0:30:black", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target),
        ],
        check=True,
    )
    return target


def test_api_snapshot_saves_cropped_frame_without_overwriting(sample_video: Path) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        body = {"t": 0.5, "crop": {"x": 0, "y": 0, "w": 320, "h": 180}, "format": "png", "rotate": 90}
        first = client.post(f"/api/videos/{video_id}/snapshot", json=body)
        assert first.status_code == 200, first.text
        path = Path(first.json()["output_path"])
        assert path.suffix == ".png" and path.is_file() and path.parent == sample_video.parent
        meta = probe_video(path)  # an image probes as a one-frame video
        assert (meta.display_width, meta.display_height) == (180, 320)  # cropped, then rotated

        second = Path(client.post(f"/api/videos/{video_id}/snapshot", json=body).json()["output_path"])
        assert second != path and second.is_file()  # never clobbers an earlier snapshot

        assert client.post(f"/api/videos/{video_id}/snapshot", json={"format": "gif"}).status_code == 400
        assert client.post("/api/videos/nope/snapshot", json={}).status_code == 404


def test_api_cropdetect_finds_black_bars(letterboxed_video: Path, sample_video: Path) -> None:
    app = create_app(initial_video=letterboxed_video)
    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        data = client.post(f"/api/videos/{video_id}/cropdetect").json()
        assert data["borders_found"] is True
        crop = data["crop"]
        assert (crop["x"], crop["w"]) == (0, 320)
        assert crop["y"] in (30, 28, 32) and crop["h"] in (180, 182, 184, 178)  # round=2 tolerance

    clean = create_app(initial_video=sample_video)
    with TestClient(clean) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        assert client.post(f"/api/videos/{video_id}/cropdetect").json()["borders_found"] is False


def test_api_timeline_thumbnails_and_waveform(
    sample_video: Path, letterboxed_video: Path, tmp_path: Path
) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]

        thumbs = client.get(f"/api/videos/{video_id}/timeline/thumbnails?tiles=6")
        assert thumbs.status_code == 200 and thumbs.headers["content-type"] == "image/jpeg"
        assert thumbs.content[:2] == b"\xff\xd8"
        strip = tmp_path / "strip.jpg"
        strip.write_bytes(thumbs.content)
        meta = probe_video(strip)
        assert (meta.display_width, meta.display_height) == (6 * 64, 36)  # 6 tiles of 64x36 (16:9 at 36 px)
        assert client.get(f"/api/videos/{video_id}/timeline/thumbnails?tiles=abc").status_code == 400

        wave = client.get(f"/api/videos/{video_id}/timeline/waveform")
        assert wave.status_code == 200 and wave.headers["content-type"] == "image/png"
        assert wave.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert client.get(f"/api/videos/{video_id}/timeline/bogus").status_code == 404
        assert client.get("/api/videos/nope/timeline/waveform").status_code == 404

    silent = create_app(initial_video=letterboxed_video)  # generated without an audio track
    with TestClient(silent) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        assert client.get(f"/api/videos/{video_id}/timeline/waveform").status_code == 404


def test_api_export_history_lists_jobs_newest_first(sample_video: Path, tmp_path: Path) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        assert client.get("/api/exports").json() == {"exports": []}
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        for name in ("one", "two"):
            final = _export(
                client,
                {"video_id": video_id, "crop": {"x": 0, "y": 0, "w": 160, "h": 90},
                 "trim": {"start": 0.0, "end": 0.5}, "output_path": str(tmp_path / f"{name}.mp4")},
            )
            assert final["status"] == "completed"
        items = client.get("/api/exports").json()["exports"]
        assert [Path(i["output_path"]).stem for i in items] == ["two", "one"]
        assert all(i["label"] == "sample.mp4" and i["output_size"] > 0 and "command" not in i for i in items)


def test_api_batch_applies_percent_crop_to_each_file(sample_video: Path, tmp_path: Path) -> None:
    import time

    small = tmp_path / "small.mp4"
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", "testsrc=duration=1:size=320x180:rate=15", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(small)],
        check=True,
    )
    app = create_app()
    with TestClient(app) as client:
        assert client.post("/api/batch", json={"paths": []}).status_code == 400
        assert client.post("/api/batch", json={"paths": [str(small)], "rotate": 45}).status_code == 400

        started = client.post(
            "/api/batch",
            json={
                "paths": [str(sample_video), str(small), str(tmp_path / "missing.mp4")],
                "crop_pct": {"x": 0, "y": 0, "w": 50, "h": 50},
                "audio_mode": "mute",
            },
        )
        assert started.status_code == 202, started.text
        batch_id = started.json()["batch_id"]

        snap: dict = {}
        deadline = time.time() + 30
        while time.time() < deadline:
            snap = client.get(f"/api/batch/{batch_id}").json()
            if snap["done"]:
                break
            time.sleep(0.2)
        assert snap["done"], snap

        by_label = {job["label"]: job for job in snap["jobs"]}
        assert by_label["sample.mp4"]["status"] == "completed"
        assert by_label["small.mp4"]["status"] == "completed"
        assert by_label["missing.mp4"]["status"] == "failed" and by_label["missing.mp4"]["error"]

        big_out = probe_video(Path(by_label["sample.mp4"]["output_path"]))
        small_out = probe_video(Path(by_label["small.mp4"]["output_path"]))
        assert (big_out.display_width, big_out.display_height) == (320, 180)
        assert (small_out.display_width, small_out.display_height) == (160, 90)
        assert Path(by_label["sample.mp4"]["output_path"]).name == "sample_cropped.mp4"

        # Batch jobs also appear in the export history, and unknown batches 404.
        assert len(client.get("/api/exports").json()["exports"]) == 3
        assert client.get("/api/batch/nope").status_code == 404
        assert client.post("/api/batch/nope/cancel").status_code == 404


def test_api_batch_cancel_skips_queued_items(sample_video: Path, tmp_path: Path) -> None:
    import time

    app = create_app()
    with TestClient(app) as client:
        started = client.post(
            "/api/batch",
            json={"paths": [str(sample_video)] * 4, "crf": 30, "audio_mode": "mute"},
        )
        batch_id = started.json()["batch_id"]
        cancelled = client.post(f"/api/batch/{batch_id}/cancel").json()
        deadline = time.time() + 20
        snap = cancelled
        while time.time() < deadline and not snap["done"]:
            time.sleep(0.2)
            snap = client.get(f"/api/batch/{batch_id}").json()
        assert snap["done"]
        statuses = [job["status"] for job in snap["jobs"]]
        assert "cancelled" in statuses and statuses.count("completed") < 4
        # Output names within one batch never collide.
        assert len({job["output_path"] for job in snap["jobs"]}) == 4


def test_api_measured_estimate(sample_video: Path, tmp_path: Path) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        video_id = client.get("/api/videos/current").json()["video"]["video_id"]
        base = {"video_id": video_id, "output_path": str(tmp_path / "e.mp4")}
        # A short clip is encoded whole, so the measured size tracks the real export size.
        measured = client.post("/api/export/estimate", json={**base, "crf": 28}).json()
        assert measured["estimate_kind"] == "measured" and measured["estimated_kb"] > 0
        better = client.post("/api/export/estimate", json={**base, "crf": 40}).json()
        assert better["estimated_kb"] < measured["estimated_kb"]
        target = client.post("/api/export/estimate", json={**base, "rate_mode": "size", "video_target_kb": 700}).json()
        assert (target["estimated_kb"], target["estimate_kind"]) == (700, "target")
        assert client.post("/api/export/estimate", json={**base, "rotate": 45}).status_code == 400


def test_api_same_origin_csrf_guard(sample_video: Path) -> None:
    app = create_app(initial_video=sample_video)
    with TestClient(app) as client:
        blocked_site = client.post(
            "/api/videos/open-path",
            json={"path": str(sample_video)},
            headers={"Sec-Fetch-Site": "cross-site"},
        )
        assert blocked_site.status_code == 403

        blocked_origin = client.post(
            "/api/videos/open-path",
            json={"path": str(sample_video)},
            headers={"Origin": "https://evil.example", "Host": "127.0.0.1:8765"},
        )
        assert blocked_origin.status_code == 403

        allowed = client.post(
            "/api/videos/open-path",
            json={"path": str(sample_video)},
            headers={"Origin": "http://127.0.0.1:8765", "Host": "127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"},
        )
        assert allowed.status_code == 200


def test_api_multi_video_keyframes_silence_stream_copy_and_upload_snapshot(
    sample_video: Path, tmp_path: Path
) -> None:
    import shutil
    from crop.ffmpeg.runner import ExportJob

    second = tmp_path / "second.mp4"
    shutil.copy(sample_video, second)

    app = create_app(initial_videos=[sample_video, second])
    with TestClient(app) as client:
        listed = client.get("/api/videos").json()
        assert len(listed["videos"]) == 2
        first_id = listed["videos"][0]["video_id"]
        second_id = listed["videos"][1]["video_id"]
        assert listed["current_video_id"] == first_id

        switched = client.post(f"/api/videos/{second_id}/select")
        assert switched.status_code == 200 and switched.json()["video"]["video_id"] == second_id

        kfs = client.get(f"/api/videos/{first_id}/keyframes").json()["keyframes"]
        assert isinstance(kfs, list) and len(kfs) >= 1 and kfs[0] == 0.0

        sil = client.post(f"/api/videos/{first_id}/silencedetect", json={})
        assert sil.status_code == 200 and isinstance(sil.json()["segments"], list)

        # Real stream-copy trim export
        copy_out = tmp_path / "copied.mp4"
        started = client.post(
            "/api/export",
            json={
                "video_id": first_id,
                "crop": {"x": 0, "y": 0, "w": 640, "h": 360},
                "trim": {"start": 0.0, "end": 1.0},
                "stream_copy": True,
                "output_path": str(copy_out),
            },
        )
        assert started.status_code == 202, started.text
        job_id = started.json()["job_id"]
        events: list[dict] = []
        with client.stream("GET", f"/api/export/{job_id}/progress") as sse:
            for line in sse.iter_lines():
                if line.startswith("data: "):
                    events.append(json.loads(line[len("data: "):]))
        assert events[-1]["status"] == "completed" and copy_out.is_file()

        # Uploaded video snapshot stem should not include the internal UUID prefix.
        with sample_video.open("rb") as fh:
            up = client.post("/api/videos/upload", files={"file": ("clip_name.mp4", fh, "video/mp4")})
        assert up.status_code == 200
        up_id = up.json()["video"]["video_id"]
        snap = client.post(f"/api/videos/{up_id}/snapshot", json={"t": 0.2})
        assert snap.status_code == 200
        snap_path = Path(snap.json()["output_path"])
        try:
            assert snap_path.name.startswith("clip_name_frame_")
        finally:
            snap_path.unlink(missing_ok=True)

    # Verify ExportJob ETA calculation across passes.
    job = ExportJob(
        job_id="j1", video_id="v1", output_path=tmp_path / "o.mp4",
        command="ffmpeg", target_duration=20.0, status="running",
        out_time=10.0, speed="2.0x", pass_index=0, pass_count=2,
    )
    assert job.snapshot()["eta_seconds"] == 15.0  # (10s left pass 1 + 20s pass 2) / 2x
