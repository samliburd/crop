# crop

A local video cropper with a browser UI, powered by ffmpeg. Open a video, drag a crop box, set trim points, and export to MP4, animated GIF or two-pass WebM. Everything runs on your machine: the server binds to `127.0.0.1` and the UI makes no external network requests.

## Features

- **Crop** with a draggable box, aspect-ratio chips and numeric fields. Hold `Shift` for 1:1 or axis lock, and `Option`/`Alt` to draw or resize from the centre.
- **Trim** with in/out handles on a timeline, loop playback of the trimmed range and frame stepping.
- **Export formats**
  - **Video (MP4):** H.264 via `libx264` or VideoToolbox, or HEVC via VideoToolbox, with a CRF-style quality slider and audio copy, AAC or mute.
  - **Animated GIF:** palette-optimised, with max size, FPS, speed and optional denoise.
  - **WebM (VP9, two-pass):** pick a target file size and the bitrate is derived from the clip length, with Opus audio at 64 kbps.
- **Live command preview** of the exact `ffmpeg` command(s), so you can copy and run them yourself.
- **Full-quality exports.** Exports always read the original file. Videos the browser can't play (for example MKV/FFV1 or 10-bit HEVC) get a background H.264 preview proxy, used only for playback.
- Rotation-aware coordinates, even-dimension snapping, export progress with cancel, and "Reveal in Finder" on macOS.

## Requirements

- Python 3.14 or newer
- [`uv`](https://docs.astral.sh/uv/)
- `ffmpeg` and `ffprobe` on your `PATH` (`crop` exits with an error if either is missing). WebM export needs an ffmpeg build with `libvpx-vp9` and `libopus`.

## Install

Install as a command-line tool (editable, from a checkout):

```sh
uv tool install -e .
crop path/to/video.mp4
```

Or run it from the checkout without installing:

```sh
uv sync
uv run crop path/to/video.mp4
```

## Usage

```text
crop [video] [--host HOST] [--port PORT] [--no-browser]
```

| Argument | Default | Description |
|---|---|---|
| `video` | none | Optional path to a video to open immediately. You can also open files from the UI by path, file picker (macOS) or drag and drop. |
| `--host` | `127.0.0.1` | Interface to bind. |
| `--port` | `8765` | Port to serve on. A free port is chosen if it is busy. |
| `--no-browser` | off | Don't open the default browser automatically. |

`crop` prints `Serving video cropper at http://<host>:<port>` and runs until you stop it with `Ctrl+C`.

### Keyboard shortcuts

Shortcuts are ignored while a text field is focused.

| Key | Action |
|---|---|
| `Space` | Play / pause |
| `I` / `O` | Set trim in / out at the current time |
| `,` / `.` | Step one frame back / forward |

## Development

```sh
uv sync
uv run pytest -v
```

The tests generate their own synthetic media with ffmpeg `lavfi` sources. The browser UI isn't covered by `pytest`, so check changes under `src/crop/static/` in a real browser. To try the UI with a throwaway clip:

```sh
mkdir -p .testmedia && ffmpeg -hide_banner -loglevel error -y \
  -f lavfi -i "testsrc2=size=1280x720:rate=30:duration=10" \
  -f lavfi -i "sine=frequency=440:duration=10" \
  -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest .testmedia/testsrc.mp4
uv run crop --no-browser .testmedia/testsrc.mp4
```

Further reading: [`ARCHITECTURE.md`](ARCHITECTURE.md) for the overall design, and [`docs/`](docs/) for the CLI, ffmpeg, server, registry and frontend details.
