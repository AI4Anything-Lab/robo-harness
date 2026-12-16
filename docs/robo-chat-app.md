# robo Chat App (development branch)

A Chinese, conversation-first desktop interface for model-generated Python robot
policies. This is a separate delivery surface alongside Robo Studio 0.4. It uses
`LocalHarnessHost` and the public `AppServerSession` API, with the existing
`robo_run_policy` path. Studio's Live-specific controls and image planner are not
implicitly applied to this policy execution path.

## Run locally

Requires Python 3.12+, uv and macOS for Keychain-backed API settings.

```sh
uv sync --locked --group robo-lab
uv run --no-sync python -m vibe.cli.web_ui --port 4182
```

Open `http://127.0.0.1:4182`. In Settings, enter the API base URL, protocol
(Chat Completions or Responses), model ID and API key. The model must support
tool calling. Only enable image support if the provider supports it. The
connection test sends one small model request and may incur provider charges.
Use HTTPS for remote endpoints where available.

The app stores its API key in macOS Keychain (`org.robo.desktop.model`). Public
settings return only whether a key exists. No credentials are included in this
branch. Settings, simulator evidence and Harness session logs live under
`~/Library/Application Support/robo-desktop/`; `ROBO_APP_DATA` can select a
separate data directory. The existing `~/.vibe` profile is not imported or
modified by the launcher.

Choose a scene and enter an instruction. The new-task page remains a clean chat
view. Actual policy code appears from Harness events; the robot camera appears
once a policy is available. The sidebar and input stay present during execution.
Approve requested actions, stop with a hardware receipt, then issue a follow-up
instruction in the same conversation. New task creates a fresh session and
simulator. Historical conversations are read-only (most recent 200 entries);
they do not restore old physical/simulator state.

Available scene configurations: Lift, Stack, PickPlace, PickPlaceAll,
NutAssemblySquare and NutAssembly. The optional `ROBO_SIM_PREVIEW_PATH` writes
atomic JPEG frames without advancing simulation. It defaults off and does not
change existing simulator clients; preview failures do not block control.

## Build the macOS development app

```sh
scripts/macos-chat/build.sh
```

This creates `dist/robo.app`, compiles an AppKit/WKWebView shell and ad-hoc signs
it. The existing `scripts/macos` Studio build is unchanged. The build refuses to
overwrite an existing output. Use `ROBO_APP_OUTPUT` for another output path.
`ROBO_UV_BIN` and `ROBO_PYTHON` can select existing runtimes for local development.
The app bundles source but references the local Python and uv environment: it
is not yet a self-contained, notarized distribution. Native shortcuts are
Command-N (new task), Command-comma (settings) and Command-period (stop).

## Validation and remaining work

The original local implementation completed a real model-generated Lift policy,
independent `lift_object` verification, stop acknowledgment, and a follow-up chat
after interruption. The model corrected a rejected policy before succeeding.
Other scene configurations have not each completed end-to-end App acceptance.
The macOS shell compiles and signs, but native window launch/close acceptance
remains pending. API connection tests do not certify every provider's tool or
image compatibility.

```sh
uv run pytest -o addopts='' tests/cli/web_ui tests/hardware_sim/test_live_preview.py -q
uv run ruff check vibe/cli/web_ui tests/cli/web_ui vibe/hardware_sim/_live_preview.py
uv run pyright vibe/cli/web_ui
node --check vibe/cli/web_ui/static/app.js
```

Settings are pre-session bootstrap settings: an attached runtime is closed before
changing them. History is read through public host/session APIs. No core Vibe
config fields are added, so there is no managed-config schema or allowlist change.
