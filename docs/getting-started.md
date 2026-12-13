# Run Robo on your Mac

[Open the 3D lab](https://ai4anything-lab.github.io/robo-showcase/lab/#lang=en&mode=both) or
[download it](assets/robo-lab.zip?raw=true) and open `robo-lab.html` after
unzipping. Already have a checkout? Run `./robo lab --open` to use the
bundled recordings with just `unzip` and a browser. For a fresh simulation,
follow step 1.

Start on an Apple Silicon Mac with Git, [uv](https://docs.astral.sh/uv/) and
Python 3.12+. The robot in this guide is a simulated Panda. Keep physical
hardware disconnected. You can finish step 1 without a model account.

## 1. Run a saved policy locally

```sh
git clone --depth 1 https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
./robo doctor
./robo demo stack --open
```

From a checkout of this revision, skip the first two lines. A successful run
prints `stack_objects   PASSED`, stop ACK, disarm, lease release, close status and
the report location. If your browser stays closed, open the printed HTML file.
Try [other scenes or a different policy](offline-lab.md). The `./robo` launcher
uses uv to manage a separate Python 3.12 environment in `.venv-robo`. It only
supports local commands. On our Mac this installed 38 packages and used about
1 GB. The first install requires access to the packages or a suitable cache.

Use the source revision containing this guide. Record `git rev-parse HEAD`
alongside your results. The earlier reviewed tag `robo-v0.1.2` supports the
model path only. The upstream mistral-vibe package does not install this fork.
Preserve local changes before updating Git.

### Slow package downloads

The first install includes large MuJoCo and Robosuite wheels.
A slow package CDN is separate from model or robot startup. Inspect the package
name in uv's download output before retrying. A larger timeout can help.

```sh
UV_HTTP_TIMEOUT=180 ./robo doctor
```

If your organization provides a trusted mirror or a wheel cache, set
`UV_INDEX` or `UV_FIND_LINKS` in your shell. Keep TLS and lockfile hashes
enabled. For a fresh simulation-only environment use the following commands.

```sh
uv venv --python 3.12 .venv-robo
uv export --locked --only-group robo-lab --output-file .venv-robo/requirements.txt
uv --no-config pip install --python .venv-robo/bin/python --require-hashes -r .venv-robo/requirements.txt
./robo doctor --json
```

For the full model environment in step 2, the equivalent runtime-only
installation with a trusted mirror or predownloaded wheels is below.

```sh
uv venv
uv export --locked --no-dev --extra simulator --no-emit-project > .venv/runtime-requirements.txt
uv --no-config pip install --require-hashes -r .venv/runtime-requirements.txt
uv pip install --no-deps -e .
```

`--no-config` prevents project dependency overrides from replacing the exported
exact pins during hash verification. The requirements file still supplies all
locked versions and hashes.

`UV_INDEX` can select your trusted mirror while retaining PyPI as a fallback;
`UV_FIND_LINKS` can point to locally downloaded official wheels. For any separately
installed wheel, check its full SHA-256 against `uv.lock` first. Do not reuse an
old virtual environment as evidence of a fresh install. The release acceptance
used a new environment, cached/hash-verified official wheels and a mirror because
the local PyPI route was slow. Dependencies and model access are not bundled.

## 2. Configure a vision model and simulator

Continue here to generate fresh policies from language. You need a vision-capable model API account and may incur provider charges.

Install the full CLI and simulator in `.venv` from the same checkout. Use
`uv run --no-sync robo` for agent sessions after this step.

```sh
uv sync --locked --extra simulator --no-dev
uv run --no-sync robo doctor
```

Use a separate Robo user profile so credentials and model selection are available
before workspace trust is granted. This does not overwrite an existing Vibe profile.
Copy the complete template **only if the Robo profile does not already exist**:

```sh
mkdir -p "$HOME/.robo"
if [ ! -e "$HOME/.robo/config.toml" ]; then
  cp examples/robo/first-run-anthropic.toml "$HOME/.robo/config.toml"
fi
```

Edit `~/.robo/config.toml`: replace `YOUR_VISION_MODEL_ID` with a vision/tool-capable
model ID enabled in your account. The template uses the native Anthropic Messages
API. Set `ANTHROPIC_API_KEY` in your shell environment or secret manager; never put
a real key in the TOML file, a policy, or Git.

For a compatible gateway, edit the provider's `api_base` and `api_key_env_var`.
The native Anthropic adapter appends `/v1/messages`: its base URL must not already
end in `/v1`. An OpenAI-compatible gateway is a different API style; do not label
it `anthropic` unless it actually implements Messages.

The historical Opus demo uses the provider-reported ID `claude-opus-5-5` through
the maintainer's gateway. Access to that service is not bundled. Public model IDs,
per-response allowances and availability depend on your provider; using another
model creates a new baseline, not a reproduction of its success rate.

The template retains the recorded configuration's 128,000 per-response output
allowance. If your chosen model rejects it, use that model's supported allowance
and record the change. This is distinct from a task-wide token quota. Output
completeness checks remain active at every allowance.

Already configured? You may keep your existing user profile instead of using
`~/.robo`; omit the `VIBE_HOME` override for the default `~/.vibe` profile.
Merge the simulator block from
[lift-rgbd-h1.toml](../examples/robo/lift-rgbd-h1.toml) and retain your existing
provider. Do not overwrite configuration or create two robo-mujoco servers.
The built-in Mistral setup wizard is also available with
`VIBE_HOME="$HOME/.robo" uv run --no-sync robo --setup`; select an image-capable model and add the same
simulator configuration afterwards.

### Usage and price reporting

`/status` reports tokens and a cost estimate only when both `input_price` and
`output_price` are configured (USD per million tokens in the model entry).
Omitted rates mean **Unknown**, not free. Explicit zero rates are allowed;
`cached_input_price` is optional and otherwise uses the input rate. Estimates use
current configured rates and are not the provider bill, especially after model
changes. Consult your provider's pricing before adding rates. Normal execution
has no task-wide quota; request cancellation when you want to stop.

`robo update` prints source-update instructions. It does not install or upgrade
upstream packages, even if an existing profile enables update checks. Choose a
new release tag in a separate directory; preserve your profile and local edits.

## 3. Start and connect

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

A lease means exclusive control; arming permits motion; a stop ACK confirms the
stop request.

Trust the checkout when prompted. Type `/robot`, select the simulated Panda
(`mujoco-panda-1`), and choose **Connect and read**. Confirm the panel shows the
robot and an RGB observation, then return to the task. Connecting alone does not
acquire a lease, arm, or move the robot. The Unified backend does not yet support
this robot path; keep `--legacy-harness`.

Ask in natural language, without supplying policy code:

> Connect to the simulated Panda, acquire a lease and arm it. Use the available
> RGB-D observations to grasp and lift the red cube. Independently verify
> lift_object, then stop, confirm the stop ACK, disarm and release the lease.
> Report task verification and cleanup separately.

Review and approve requested policies. The interactive default asks permission;
the published unattended simulation experiments separately record when they used
automatic approval. Do not equate a policy exiting normally with a successful lift.

## 4. See the result

The task panel shows progress, policies, verification and stop status. Use
**Open video**, **Policy source** and **Result / failure** to inspect the result.
If a recording is still writing, wait for task completion and try again. The
fallback cleanup status is separate from actor-initiated cleanup. `/log`
shows the session location. The session's `hardware-runs/` contains:

```text
policies/                         model-written source
*.jsonl                           observation/action/verification events
recordings/robo-mujoco/*.mp4        simulation recording
evidence/robo-mujoco/               observation evidence
```

The Viewer is a separate process. Closing its window does not stop the robot.
Use **Ctrl+Shift+X** for the independent stop path, and check the stop ACK. A task
can fail while cleanup succeeds; record both. Exiting Robo should reclaim its
simulator and Viewer processes. Logs and videos remain for inspection.

## Changing the simulated environment

The `/robot` menu selects devices; it is not a task selector. Use a matching
[configuration example](../examples/robo/) to change the simulator task. H1 is
enabled by default, while surface inspection has its own independent switch.
After changing the MCP environment, quit Robo and restart it so a new simulator
MCP process receives the settings. Device reconnect alone is insufficient.

Keep models, observations, controller and initial seeds fixed when comparing
capabilities. RGB-D actor inputs must not be replaced with simulator object truth.
Fixture specifications and privileged independent scoring are documented separately.

## Troubleshooting

| Symptom | Check |
|---|---|
| Missing MuJoCo/Robosuite | Run `uv sync --locked --extra simulator --no-dev`, then launch with `--no-sync`. |
| No robot / unsupported backend | Use `--legacy-harness`; check the MCP configuration and startup error. |
| No model response | Check the model ID, API style, credential environment name and upstream error. Never paste a key into an issue. |
| Output interrupted/filtered | Retain the error and logs. Incomplete calls are not dispatched; filtering is an upstream decision. |
| Window closed, task still running | Viewer closure is not cancellation; request stop and inspect ACK. |
| Query completed but `plane=null` | Completed does not mean measured. Guard status/null before consuming coordinates. |
| A setting seems unchanged | Restart the simulator MCP subprocess, then inspect its Manifest. |

See [the detailed runbook](robo-harness-local-runbook.md),
[CLI reference](cli-reference.md), and [project issues](https://github.com/AI4Anything-Lab/robo-harness/issues).

When reporting a problem, open **Result / failure**, note the source tag/commit,
model/API style and task/seed, and share only reviewed error excerpts through
[project issues](https://github.com/AI4Anything-Lab/robo-harness/issues).
Do not upload a complete session directory without reviewing it for private data.

If startup reports a missing API key, use the profile path and `VIBE_HOME` setup
command printed in that error. A `.robo` profile does not read credentials from
the default `.vibe/.env`. Keep the same profile when fixing configuration and
restarting Robo; do not share the key itself.
