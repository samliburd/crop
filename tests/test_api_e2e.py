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
