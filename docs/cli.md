# 5.1 `crop` CLI Entry Point (`src/crop/__init__.py`)

- **Source File(s)**: [`src/crop/__init__.py`](../src/crop/__init__.py)
- **CLI Entry Point**: `crop = "crop:main"` (defined under `[project.scripts]` in [`pyproject.toml`](../pyproject.toml))
- **Architectural Role**: Provides the top-level command-line executable installed by `uv_build`. It parses optional CLI arguments, performs preflight checks for `ffmpeg` and `ffprobe` on `$PATH`, optionally validates an initial local video with `probe_video()`, binds an available TCP port on the loopback (or user-specified) interface, spawns a daemon thread to launch the user's default browser once the socket accepts connections, and hands execution over to `uvicorn.run()`.

## Execution Flow (`crop` CLI)

```mermaid
sequenceDiagram
    participant User as User Shell
    participant CLI as crop:main()
    participant Probe as probe_video()
    participant Sock as TCP Socket Probe
    participant Thread as Browser Launcher Thread
    participant Uvicorn as uvicorn.run(app)

    User->>CLI: uv run crop [video] [--host] [--port] [--no-browser]
    CLI->>CLI: build_parser().parse_args(argv)
    CLI->>CLI: shutil.which('ffmpeg') and shutil.which('ffprobe')
    alt Missing required binary
        CLI-->>User: Write missing tool error to stderr, return 1
    else Binaries available
        opt Positional video argument provided
            CLI->>Probe: probe_video(candidate)
            alt ProbeError raised
                Probe-->>CLI: ProbeError
                CLI-->>User: Write probe error to stderr, return 1
            else Valid video metadata
                Probe-->>CLI: VideoMetadata
            end
        end
        CLI->>Sock: _find_open_port(args.host, args.port)
        Sock-->>CLI: Bound port integer
        CLI-->>User: Print serving URL to stdout
        opt --no-browser is False
            CLI->>Thread: Start daemon _open_browser_when_ready()
        end
        CLI->>Uvicorn: create_app(initial_video) then uvicorn.run()
        Thread->>Sock: Poll connect_ex((host, port)) every 80ms up to 5s
        Sock-->>Thread: Connection ready (0)
        Thread->>User: webbrowser.open(url)
    end
```

1. **Argument Parsing**: `main()` constructs the `argparse.ArgumentParser` via `build_parser()` and parses `argv` (defaulting to `sys.argv[1:]` when `None`).
2. **Binary Preflight Verification**: `shutil.which()` verifies that both `ffmpeg` and `ffprobe` are discoverable on `$PATH`; if either is missing, `main()` prints an actionable diagnostic message to `sys.stderr` and exits with status `1`.
3. **Eager Initial Video Validation**: When a positional `video` path is supplied, `main()` resolves `expanduser().resolve()` and invokes synchronous `probe_video()` before starting the HTTP server, catching `ProbeError` early so invalid paths or non-video files fail fast on the terminal rather than mid-startup inside ASGI lifespan.
4. **Port Negotiation & Browser Launch**: `_find_open_port()` attempts to bind `(host, preferred)` (default `127.0.0.1:8765`) and falls back to ephemeral port `0` if the preferred port is occupied. Unless `--no-browser` is passed, a daemon `threading.Thread` polls `sock.connect_ex()` every `80 ms` (up to `5.0 s`) so `webbrowser.open()` fires only after Uvicorn is listening.
5. **ASGI Server Lifecycle**: `create_app(initial_video=initial_video)` constructs the Starlette app, and `uvicorn.run(app, host=args.host, port=port, log_level="warning")` serves requests until `SIGINT` / `SIGTERM`.

## Data Models, Constants, & State

`src/crop/__init__.py` defines no module-level constants or classes. Configuration state lives ephemerally in the `argparse.Namespace` returned by `build_parser().parse_args(argv)` and is passed explicitly into `_find_open_port()`, `_open_browser_when_ready()`, and `create_app()`.

## Symbol & Function Inventory

| Symbol | Signature & Return Type | Detailed Behavior & Side Effects |
| :--- | :--- | :--- |
| `_find_open_port` | `(host: str, preferred: int) -> int` | Probes `(host, preferred)` and then `(host, 0)` with `SO_REUSEADDR` to select an available TCP port; returns `preferred` if neither bind succeeds. |
| `_open_browser_when_ready` | `(host: str, port: int, url: str) -> None` | Polls `socket.connect_ex((host, port))` in `80 ms` intervals up to a `5.0 s` deadline, then calls `webbrowser.open(url)`. |
| `build_parser` | `() -> argparse.ArgumentParser` | Declares positional `video` (`Path`, optional) and `--host`, `--port`, `--no-browser` options for `prog="crop"`. |
| `main` | `(argv: Sequence[str] \| None = None) -> int` | Orchestrates binary checks, synchronous `probe_video()` validation, port selection, optional browser launch thread, `create_app()`, and `uvicorn.run()`. Returns `0` on clean exit or `1` on preflight error. |

## CLI Flag & Option Mapping Matrix

| CLI Argument / Flag | `argparse` Config (`type`, `nargs`, `default`, `action`) | Downstream Behavior & Mapping |
| :--- | :--- | :--- |
| `video` | Positional, `nargs="?"`, `type=Path`, `default=None` | Expanded/resolved and passed to `probe_video()`; forwarded as `initial_video` to `create_app()`. |
| `--host` | `default="127.0.0.1"` | Bind interface passed to `_find_open_port()` and `uvicorn.run()`. |
| `--port` | `type=int`, `default=8765` | Preferred listening port; auto-falls back to an OS-assigned ephemeral port if occupied. |
| `--no-browser` | `action="store_true"` | Suppresses spawning the `_open_browser_when_ready` daemon thread (useful for headless testing or remote SSH forwarding). |

## Internal Mechanics, Error Handling, & Signal Contract

- **Dual-Phase Probing**: `main()` runs synchronous `probe_video()` prior to `uvicorn.run()`, and `create_app()`'s `lifespan` runs `async_probe_video()` inside the event loop to register the `VideoEntry` in `VideoRegistry`. Doing synchronous validation upfront prevents Uvicorn from binding a socket and printing a serving URL for a nonexistent file.
- **Port Fallback Trade-off**: Closing the probe socket inside `_find_open_port()` immediately before `uvicorn.run()` introduces a tiny theoretical TOCTOU window on busy hosts, mitigated by `SO_REUSEADDR` and loopback binding.
- **Stream & Exit-Code Contract**:
  - `stdout`: Prints `"Serving video cropper at http://<host>:<port>"`.
  - `stderr`: Prints preflight errors (`"Error: Required tool(s) not found on PATH: ..."` or `ProbeError` details).
  - Exit Codes: `0` (clean server shutdown), `1` (missing `ffmpeg`/`ffprobe` or invalid positional `video` argument).
