"""Async ffmpeg execution: frame extraction, proxy generation, and export job progress."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Literal

from crop.ffmpeg.command import format_commands

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]


@dataclass(slots=True)
class ExportJob:
    """Tracks state and progress subscribers for a single background ffmpeg export."""

    job_id: str
    video_id: str
    output_path: Path
    command: str
    target_duration: float
    status: JobStatus = "queued"
    progress: float = 0.0
    fps: float = 0.0
    speed: str = ""
    out_time: float = 0.0
    error: str | None = None
    pass_index: int = 0  # zero-based index of the ffmpeg pass currently running
    pass_count: int = 1
    output_size: int | None = None  # bytes, set once the export completes
    label: str = ""  # source filename shown in the export history
    created_at: float = field(default_factory=time.time)
    process: asyncio.subprocess.Process | None = field(default=None, repr=False)
    _subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set, repr=False)

    def _eta_seconds(self) -> float | None:
        if self.status != "running":
            return None
        match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)x", self.speed or "")
        if not match:
            return None
        rate = float(match.group(1))
        if rate <= 0.0:
            return None
        remaining_this_pass = max(0.0, self.target_duration - self.out_time)
        remaining_passes = max(0, self.pass_count - 1 - self.pass_index)
        remaining_total = remaining_this_pass + remaining_passes * self.target_duration
        return round(remaining_total / rate, 1)

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of the job's current state."""
        return {
            "job_id": self.job_id,
            "video_id": self.video_id,
            "output_path": str(self.output_path),
            "command": self.command,
            "status": self.status,
            "progress": round(self.progress, 2),
            "fps": round(self.fps, 2),
            "speed": self.speed,
            "eta_seconds": self._eta_seconds(),
            "out_time": round(self.out_time, 3),
            "target_duration": round(self.target_duration, 3),
            "error": self.error,
            "pass_index": self.pass_index,
            "pass_count": self.pass_count,
            "output_size": self.output_size,
            "label": self.label,
            "created_at": self.created_at,
        }

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        """Register an SSE queue and enqueue the current snapshot immediately."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        self._subscribers.add(queue)
        queue.put_nowait(self.snapshot())
        return queue

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        """Remove an SSE subscriber queue."""
        self._subscribers.discard(queue)

    def notify(self) -> None:
        """Broadcast the latest snapshot to all active SSE subscribers."""
        payload = self.snapshot()
        for queue in list(self._subscribers):
            if queue.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    queue.get_nowait()
            with contextlib.suppress(asyncio.QueueFull):
                queue.put_nowait(payload)


TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})


@dataclass(slots=True)
class BatchItem:
    """One queued batch export; `argvs` is None when the item already failed during setup."""

    job: ExportJob
    argvs: list[list[str]] | None
    passlog_prefix: Path | None = None


@dataclass(slots=True)
class Batch:
    """A sequential queue of export jobs sharing one set of settings."""

    batch_id: str
    jobs: list[ExportJob]
    task: asyncio.Task[None] | None = field(default=None, repr=False)

    def snapshot(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot (job command text omitted)."""
        return {
            "batch_id": self.batch_id,
            "done": all(job.status in TERMINAL_STATUSES for job in self.jobs),
            "jobs": [{k: v for k, v in job.snapshot().items() if k != "command"} for job in self.jobs],
        }


@functools.lru_cache(maxsize=1)
def _cached_encoders(ffmpeg_path: str) -> tuple[str, ...]:
    import subprocess

    proc = subprocess.run(
        [ffmpeg_path, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return ("libx264",)

    output = proc.stdout
    candidates = ("libx264", "h264_videotoolbox", "hevc_videotoolbox")
    available = tuple(enc for enc in candidates if re.search(rf"\b{re.escape(enc)}\b", output))
    return available or ("libx264",)


def detect_available_encoders() -> list[str]:
    """Check which supported H.264/HEVC encoders exist in the local ffmpeg binary."""
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path is None:
        return []
    return list(_cached_encoders(ffmpeg_path))


async def _terminate_process(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=3.0)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()


class FFmpegRunner:
    """Manages frame extraction, proxy transcoding, and concurrent export jobs."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, ExportJob] = {}
        self.proxy_paths: dict[str, Path] = {}
        self.proxy_tasks: dict[str, asyncio.Task[Path]] = {}
        self.proxy_errors: dict[str, str] = {}
        self.artifact_tasks: dict[str, asyncio.Task[Path]] = {}
        self.keyframe_cache: dict[str, list[float]] = {}
        self.batches: dict[str, Batch] = {}
        self._export_tasks: set[asyncio.Task[None]] = set()

    async def run_command(self, argv: list[str]) -> tuple[int, bytes, bytes]:
        """Run one short ffmpeg command to completion; terminate child on cancellation."""
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await proc.communicate()
        except asyncio.CancelledError:
            await _terminate_process(proc)
            raise
        return proc.returncode if proc.returncode is not None else -1, stdout_bytes, stderr_bytes

    async def build_artifact(self, key: str, target: Path, make_argv: Callable[[Path], list[str]]) -> Path:
        """Generate a cached file once; concurrent callers share one ffmpeg run.

        `make_argv` receives a temporary output path (same extension as `target`) and the
        finished file is promoted with an atomic rename.
        """
        if target.is_file():
            return target
        task = self.artifact_tasks.get(key)
        if task is None or task.done():
            task = asyncio.create_task(self._build_artifact(target, make_argv))
            self.artifact_tasks[key] = task
        # Shield so one client disconnecting does not cancel the run other callers wait on.
        return await asyncio.shield(task)

    async def _build_artifact(self, target: Path, make_argv: Callable[[Path], list[str]]) -> Path:
        temp = target.with_name(f"{target.stem}.tmp{target.suffix}")
        try:
            code, _out, err = await self.run_command(make_argv(temp))
        except asyncio.CancelledError:
            with contextlib.suppress(OSError):
                temp.unlink()
            raise
        if code != 0 or not temp.is_file():
            with contextlib.suppress(OSError):
                temp.unlink()
            lines = err.decode(errors="replace").strip().splitlines()
            raise RuntimeError(lines[-1] if lines else "ffmpeg failed")
        temp.replace(target)
        return target

    async def extract_frame(
        self,
        source: Path,
        timestamp: float,
        max_width: int = 1280,
    ) -> bytes:
        """Extract a single auto-oriented JPEG frame at `timestamp` seconds."""
        clamped_ts = max(0.0, float(timestamp))
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{clamped_ts:.3f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-vf",
            f"scale='min({max_width},iw)':-2",
            "-f",
            "image2",
            "-c:v",
            "mjpeg",
            "-q:v",
            "3",
            "pipe:1",
        ]
        code, stdout_bytes, stderr_bytes = await self.run_command(cmd)
        if code != 0 or not stdout_bytes:
            # Fallback: retry from start of stream if seek overshot duration
            if clamped_ts > 0.0:
                return await self.extract_frame(source, 0.0, max_width=max_width)
            detail = stderr_bytes.decode(errors="replace").strip() or "Failed to extract frame"
            raise RuntimeError(detail)
        return stdout_bytes

    def get_proxy_status(self, video_id: str) -> dict[str, Any]:
        """Return current proxy generation status for a video."""
        proxy_path = self.proxy_paths.get(video_id)
        if proxy_path and proxy_path.is_file():
            return {"status": "ready", "url": f"/api/videos/{video_id}/proxy"}
        if video_id in self.proxy_errors:
            return {"status": "failed", "error": self.proxy_errors[video_id]}
        task = self.proxy_tasks.get(video_id)
        if task and not task.done():
            return {"status": "generating"}
        return {"status": "idle"}

    def start_proxy(self, video_id: str, source: Path) -> dict[str, Any]:
        """Ensure a browser-playable H.264 MP4 proxy is generated in the background."""
        existing = self.proxy_paths.get(video_id)
        if existing and existing.is_file():
            return {"status": "ready", "url": f"/api/videos/{video_id}/proxy"}

        task = self.proxy_tasks.get(video_id)
        if task and not task.done():
            return {"status": "generating"}

        self.proxy_errors.pop(video_id, None)
        self.proxy_tasks[video_id] = asyncio.create_task(self._build_proxy(video_id, source))
        return {"status": "generating"}

    async def _build_proxy(self, video_id: str, source: Path) -> Path:
        target = self.cache_dir / f"{video_id}_proxy.mp4"
        temp_target = self.cache_dir / f"{video_id}_proxy.tmp.mp4"

        encoders = detect_available_encoders()
        if "h264_videotoolbox" in encoders:
            video_args = ["-c:v", "h264_videotoolbox", "-q:v", "55", "-allow_sw", "1"]
        else:
            video_args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "24"]

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vf",
            "scale='min(1280,iw)':-2",
            *video_args,
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(temp_target),
        ]
        try:
            code, _, stderr_bytes = await self.run_command(cmd)
        except asyncio.CancelledError:
            with contextlib.suppress(OSError):
                temp_target.unlink()
            raise
        if code != 0 or not temp_target.is_file():
            with contextlib.suppress(OSError):
                temp_target.unlink()
            err = stderr_bytes.decode(errors="replace").strip() or "Proxy generation failed"
            self.proxy_errors[video_id] = err
            raise RuntimeError(err)

        temp_target.replace(target)
        self.proxy_paths[video_id] = target
        return target

    def register_job(
        self,
        video_id: str,
        output_path: Path,
        argvs: list[list[str]],
        target_duration: float,
        *,
        label: str = "",
    ) -> ExportJob:
        """Create and record a queued export job without starting it."""
        job = ExportJob(
            job_id=uuid.uuid4().hex[:10],
            video_id=video_id,
            output_path=output_path,
            command=format_commands(argvs),
            target_duration=max(0.05, float(target_duration)),
            pass_count=max(1, len(argvs)),
            label=label,
        )
        self.jobs[job.job_id] = job
        return job

    def start_export(
        self,
        video_id: str,
        output_path: Path,
        argvs: list[list[str]],
        target_duration: float,
        *,
        passlog_prefix: Path | None = None,
        label: str = "",
    ) -> ExportJob:
        """Start an asynchronous export (one or more sequential ffmpeg passes) and return its record.

        `passlog_prefix`, when given, names two-pass stats files that are deleted afterwards.
        """
        output_path.parent.mkdir(parents=True, exist_ok=True)
        job = self.register_job(video_id, output_path, argvs, target_duration, label=label)
        task = asyncio.create_task(self._run_export_job(job, argvs, passlog_prefix))
        self._export_tasks.add(task)
        task.add_done_callback(self._export_tasks.discard)
        return job

    def start_batch(self, items: list[BatchItem]) -> Batch:
        """Run the items one after another in the background and return the batch record."""
        batch = Batch(batch_id=uuid.uuid4().hex[:10], jobs=[item.job for item in items])
        self.batches[batch.batch_id] = batch
        batch.task = asyncio.create_task(self._run_batch(items))
        return batch

    async def _run_batch(self, items: list[BatchItem]) -> None:
        for item in items:
            if item.argvs is None or item.job.status != "queued":
                continue  # failed during setup, or cancelled while waiting
            item.job.output_path.parent.mkdir(parents=True, exist_ok=True)
            await self._run_export_job(item.job, item.argvs, item.passlog_prefix)

    async def cancel_batch(self, batch_id: str) -> Batch | None:
        """Cancel every unfinished job in a batch."""
        batch = self.batches.get(batch_id)
        if batch is None:
            return None
        for job in batch.jobs:
            if job.status not in TERMINAL_STATUSES:
                await self.cancel_export(job.job_id)
        return batch

    async def _run_pass(self, job: ExportJob, argv: list[str]) -> tuple[int, str]:
        """Run a single ffmpeg pass, streaming progress; return (exit code, stderr text)."""
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        job.process = proc

        assert proc.stdout is not None
        assert proc.stderr is not None

        stderr_task = asyncio.create_task(proc.stderr.read())

        while True:
            line_bytes = await proc.stdout.readline()
            if not line_bytes:
                break
            line = line_bytes.decode(errors="replace").strip()
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            self._apply_progress_kv(job, key.strip(), value.strip())
            if key.strip() == "progress":
                job.notify()

        return_code = await proc.wait()
        stderr_bytes = await stderr_task
        return return_code, stderr_bytes.decode(errors="replace").strip()

    async def _run_export_job(
        self,
        job: ExportJob,
        argvs: list[list[str]],
        passlog_prefix: Path | None = None,
    ) -> None:
        job.status = "running"
        job.notify()

        try:
            return_code, stderr_text = 0, ""
            for index, argv in enumerate(argvs):
                if job.status == "cancelled":
                    break
                job.pass_index = index
                job.out_time = 0.0
                job.notify()
                return_code, stderr_text = await self._run_pass(job, argv)
                if return_code != 0:
                    break

            if job.status == "cancelled":
                with contextlib.suppress(OSError):
                    if job.output_path.is_file():
                        job.output_path.unlink()
                job.notify()
                return

            if return_code == 0 and job.output_path.is_file():
                job.progress = 100.0
                job.output_size = job.output_path.stat().st_size
                job.status = "completed"
            else:
                job.status = "failed"
                last_lines = "\n".join(stderr_text.splitlines()[-4:]) if stderr_text else ""
                pass_label = f"pass {job.pass_index + 1}/{job.pass_count}: " if job.pass_count > 1 else ""
                job.error = last_lines or f"{pass_label}ffmpeg exited with code {return_code}"
        except Exception as exc:  # noqa: BLE001
            if job.status != "cancelled":
                job.status = "failed"
                job.error = str(exc)
        finally:
            job.process = None
            if passlog_prefix is not None:
                for stale in passlog_prefix.parent.glob(f"{passlog_prefix.name}*"):
                    with contextlib.suppress(OSError):
                        stale.unlink()
            job.notify()

    @staticmethod
    def _set_pass_progress(job: ExportJob, seconds: float) -> None:
        job.out_time = seconds
        fraction = min(1.0, seconds / job.target_duration)
        overall = (job.pass_index + fraction) / job.pass_count
        job.progress = min(99.5, overall * 100.0)

    @classmethod
    def _apply_progress_kv(cls, job: ExportJob, key: str, value: str) -> None:
        if key == "out_time_us":
            try:
                cls._set_pass_progress(job, max(0.0, int(value) / 1_000_000.0))
            except ValueError:
                pass
        elif key == "out_time_ms" and job.out_time == 0.0:
            try:
                cls._set_pass_progress(job, max(0.0, int(value) / 1_000_000.0))
            except ValueError:
                pass
        elif key == "fps":
            try:
                job.fps = float(value)
            except ValueError:
                pass
        elif key == "speed":
            job.speed = value
        elif key == "progress" and value == "end" and job.pass_index == job.pass_count - 1:
            job.progress = 100.0

    def recent_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        """Newest-first job snapshots for the export history (command text omitted)."""
        jobs = sorted(self.jobs.values(), key=lambda job: job.created_at, reverse=True)[:limit]
        return [{k: v for k, v in job.snapshot().items() if k != "command"} for job in jobs]

    async def cancel_export(self, job_id: str) -> ExportJob | None:
        """Cancel an in-flight export job by terminating its ffmpeg process."""
        job = self.jobs.get(job_id)
        if job is None:
            return None
        if job.status in {"completed", "failed", "cancelled"}:
            return job

        job.status = "cancelled"
        proc = job.process
        if proc is not None and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                proc.kill()
        job.notify()
        return job

    async def iter_progress(self, job_id: str) -> AsyncIterator[dict[str, Any]]:
        """Yield job snapshots until the export job finishes."""
        job = self.jobs.get(job_id)
        if job is None:
            return
        queue = job.subscribe()
        try:
            while True:
                snapshot = await queue.get()
                yield snapshot
                if snapshot["status"] in {"completed", "failed", "cancelled"}:
                    break
        finally:
            job.unsubscribe(queue)

    async def shutdown(self) -> None:
        """Cancel all running background proxy, artifact, batch, and export tasks on shutdown."""
        pending: list[asyncio.Task[Any]] = []
        for batch in self.batches.values():
            if batch.task is not None and not batch.task.done():
                batch.task.cancel()
                pending.append(batch.task)
        for task in [*self.proxy_tasks.values(), *self.artifact_tasks.values()]:
            if not task.done():
                task.cancel()
                pending.append(task)
        for job_id, job in list(self.jobs.items()):
            if job.status in {"queued", "running"}:
                await self.cancel_export(job_id)
        for task in list(self._export_tasks):
            if not task.done():
                pending.append(task)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
