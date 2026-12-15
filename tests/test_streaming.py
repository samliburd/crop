"""Range streaming must stop reading once the client has disconnected."""

from __future__ import annotations

import asyncio
from pathlib import Path

from crop.server import CHUNK_SIZE, _iter_file_range


class _FakeRequest:
    """Reports a disconnect after `connected_checks` calls to `is_disconnected()`."""

    def __init__(self, connected_checks: int) -> None:
        self._remaining = connected_checks

    async def is_disconnected(self) -> bool:
        if self._remaining > 0:
            self._remaining -= 1
            return False
        return True


async def _collect(path: Path, end: int, request: _FakeRequest | None) -> int:
    total = 0
    async for chunk in _iter_file_range(path, 0, end, request):  # type: ignore[arg-type]
        total += len(chunk)
    return total


def test_iter_file_range_stops_after_disconnect(tmp_path: Path) -> None:
    media = tmp_path / "big.bin"
    media.write_bytes(b"\0" * (CHUNK_SIZE * 10))

    sent = asyncio.run(_collect(media, media.stat().st_size - 1, _FakeRequest(connected_checks=2)))

    assert sent == CHUNK_SIZE * 2


def test_iter_file_range_streams_everything_while_connected(tmp_path: Path) -> None:
    media = tmp_path / "small.bin"
    media.write_bytes(b"\x01" * (CHUNK_SIZE + 123))

    sent = asyncio.run(_collect(media, media.stat().st_size - 1, _FakeRequest(connected_checks=10**6)))

    assert sent == CHUNK_SIZE + 123
