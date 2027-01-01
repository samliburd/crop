"""Session registry for opened/uploaded videos and safe output path resolution."""

from __future__ import annotations

import re
import tempfile
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from crop.ffmpeg.probe import VideoMetadata

SourceKind = Literal["local", "upload"]

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(name: str) -> str:
    """Return a filesystem-safe basename for uploaded video files."""
    base = Path(name).name or "video.mp4"
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned or "video.mp4"


def suggest_output_path(
    directory: Path,
    stem: str,
    ext: str = ".mp4",
    *,
    cropped: bool = False,
    reserved: set[Path] | None = None,
) -> Path:
    """Choose a non-colliding output path inside `directory`.

    Cropped exports use `<stem>_cropped<ext>`, `<stem>_cropped_2<ext>`, ...; uncropped ones
    (trim, format or size changes only) use `<stem>_1<ext>`, `<stem>_2<ext>`, ...
    """
    taken = reserved or set()
    safe_stem = stem or "video"
    if cropped:
        candidate = directory / f"{safe_stem}_cropped{ext}"
        if not candidate.exists() and candidate not in taken:
            return candidate
        index = 2
        while True:
            numbered = directory / f"{safe_stem}_cropped_{index}{ext}"
            if not numbered.exists() and numbered not in taken:
                return numbered
            index += 1
    index = 1
    while True:
        numbered = directory / f"{safe_stem}_{index}{ext}"
        if not numbered.exists() and numbered not in taken:
            return numbered
        index += 1


@dataclass(slots=True)
class VideoEntry:
    """Registered video resource associated with an opaque session ID."""

    video_id: str
    metadata: VideoMetadata
    source_kind: SourceKind
    default_output_path: Path

    def to_dict(self) -> dict[str, Any]:
        """Serialize the entry and its metadata for API responses."""
        return {
            "video_id": self.video_id,
            "source_kind": self.source_kind,
            "source_path": str(self.metadata.path) if self.source_kind == "local" else None,
            "default_output_path": str(self.default_output_path),
            "stream_url": f"/api/videos/{self.video_id}/stream",
            "metadata": self.metadata.to_dict(),
        }


class VideoRegistry:
    """In-memory registry for active videos and temporary upload/proxy storage."""

    def __init__(self, base_temp_dir: Path | None = None) -> None:
        self._temp_dir = tempfile.TemporaryDirectory(
            prefix="crop-session-",
            dir=str(base_temp_dir) if base_temp_dir else None,
        )
        self.root_temp = Path(self._temp_dir.name)
        self.upload_dir = self.root_temp / "uploads"
        self.cache_dir = self.root_temp / "cache"
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.entries: dict[str, VideoEntry] = {}
        self.current_video_id: str | None = None

    def register_local(self, metadata: VideoMetadata) -> VideoEntry:
        """Register a video read directly from the local filesystem."""
        video_id = uuid.uuid4().hex[:12]
        default_out = suggest_output_path(metadata.path.parent, metadata.path.stem, ".mp4")
        entry = VideoEntry(
            video_id=video_id,
            metadata=metadata,
            source_kind="local",
            default_output_path=default_out,
        )
        self.entries[video_id] = entry
        self.current_video_id = video_id
        return entry

    def register_upload(self, original_filename: str, metadata: VideoMetadata) -> VideoEntry:
        """Register a browser-uploaded video stored in the session temp directory."""
        video_id = uuid.uuid4().hex[:12]
        downloads_dir = Path.home() / "Downloads"
        target_dir = downloads_dir if downloads_dir.is_dir() else Path.cwd()
        stem = Path(original_filename).stem or "video"
        default_out = suggest_output_path(target_dir, stem, ".mp4")
        clean_meta = replace(metadata, filename=Path(original_filename).name or metadata.filename)
        entry = VideoEntry(
            video_id=video_id,
            metadata=clean_meta,
            source_kind="upload",
            default_output_path=default_out,
        )
        self.entries[video_id] = entry
        self.current_video_id = video_id
        return entry

    def get(self, video_id: str) -> VideoEntry | None:
        """Look up a registered video entry by ID."""
        return self.entries.get(video_id)

    def current(self) -> VideoEntry | None:
        """Return the most recently opened video entry, if any."""
        if self.current_video_id is None:
            return None
        return self.entries.get(self.current_video_id)

    def select(self, video_id: str) -> VideoEntry | None:
        """Make an existing session video the current active one."""
        entry = self.entries.get(video_id)
        if entry is not None:
            self.current_video_id = video_id
        return entry

    def list_entries(self) -> list[VideoEntry]:
        """Return all registered session videos in insertion order."""
        return list(self.entries.values())

    def cleanup(self) -> None:
        """Remove temporary uploaded files and generated proxies."""
        self._temp_dir.cleanup()
