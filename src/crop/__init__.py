"""CLI entry point for the interactive ffmpeg video cropper."""

from __future__ import annotations

import argparse
import shutil
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Sequence

import uvicorn

from crop.ffmpeg.probe import ProbeError, probe_video
from crop.server import create_app


def _find_open_port(host: str, preferred: int) -> int:
    """Bind a socket to `preferred` or fall back to an ephemeral open port."""
    for candidate in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, candidate))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    return preferred


def _open_browser_when_ready(host: str, port: int, url: str) -> None:
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            if sock.connect_ex((host, port)) == 0:
                webbrowser.open(url)
                return
        time.sleep(0.08)
    webbrowser.open(url)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for `crop`."""
    parser = argparse.ArgumentParser(
        prog="crop",
        description="Open a video in a local browser UI, drag a crop box, and export with ffmpeg.",
    )
    parser.add_argument(
        "video",
        nargs="*",
        type=Path,
        help="Optional path(s) to local video file(s) to open immediately.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to bind (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="Port to serve on (default: 8765, auto-picks free port if busy).",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the default web browser.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the `crop` web server and optionally open a video."""
    args = build_parser().parse_args(argv)

    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    if missing:
        print(
            f"Error: Required tool(s) not found on PATH: {', '.join(missing)}.",
            file=sys.stderr,
        )
        return 1

    initial_videos: list[Path] = []
    for raw_video in args.video or []:
        candidate = raw_video.expanduser().resolve()
        try:
            probe_video(candidate)
        except ProbeError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        initial_videos.append(candidate)

    port = _find_open_port(args.host, args.port)
    url = f"http://{args.host}:{port}"
    print(f"Serving video cropper at {url}")

    if not args.no_browser:
        threading.Thread(
            target=_open_browser_when_ready,
            args=(args.host, port, url),
            daemon=True,
        ).start()

    app = create_app(initial_videos=initial_videos)
    uvicorn.run(app, host=args.host, port=port, log_level="warning")
    return 0
