# Contributing to Robo Harness

Robo is maintained by [AI4Anything-Lab](https://github.com/AI4Anything-Lab).
Bug reports, documentation fixes and focused pull requests are welcome at
[robo-harness](https://github.com/AI4Anything-Lab/robo-harness). Discuss larger
changes in an issue before implementing them.

## First contribution

Open the [3D lab](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=en).
Can you spot the first frame where the red cube wobbles? A timestamp and a
short explanation make a useful report. **Share moment** copies a link to
the exact view on the published site.

For a code change, try the [134-cycle challenge](docs/release-lab.md#first-contribution).
The [release grid](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&lang=en&mode=both&panel=tune)
includes a command for every recorded setting. A single counterexample with a
matched baseline and a reproducible seed is useful even if the candidate fails.
The [earlier settling example](docs/offline-lab.md#first-challenge) includes a
worked solution and several failures. Start from `main` and identify the
base revision in your contribution.

For a policy change, use `robo compare --baseline` to keep the reference
fixed. Paste the reviewed `comparison.md` into a pull request or an
[experiment report](https://github.com/AI4Anything-Lab/robo-harness/issues/new).
Include the source files, simulator versions, revision, failed and incomplete
pairs, and which seeds informed your design. Keep new evaluation seeds separate.

For a quick regression check, run `./robo bench smoke --no-video`.
For a Stack change, run `./robo bench stack --policy stack=your.py`.
Include the reviewed `bench.md` and the matching policy revision. Keep missing
or interrupted episodes in the denominator. [Suite definitions and a sample
report](docs/offline-lab.md#run-a-suite) describe how to check the evidence.

## Development

For changes to the 3D player, see the [build and browser test](docs/offline-lab.md#build-the-viewer).
The checked-in bundle lets end users run comparisons without Node.

Use Python 3.12+ and uv. Read [AGENTS.md](AGENTS.md) and the relevant
[architecture decision](docs/adr/) before changing runtime behavior.

```sh
uv sync --locked --extra simulator
uv run --no-sync pytest -n 4
uv run --no-sync pyright
uv run --no-sync ruff check .
uv run --no-sync ruff format --check .
uv run --no-sync pre-commit run --all-files
```

Run focused tests while working; run the full suite for the final candidate.
The simulator extra is needed for physics tests. Linux headless CI also needs
OSMesa; see the [release process](docs/release/README.md). Tests use fake model
backends unless explicitly documented otherwise. Do not initiate paid model runs
or real-hardware actions as part of an ordinary test run.

## Changes and evidence

- State the problem, resulting behavior, checks run and remaining limitations.
- Keep tool/observation contracts, builtin skill documentation and tests aligned.
- Preserve leases, arming, cancellation, stop ACK and independent verification.
- Keep camera input separate from privileged simulator grading.
- Preserve original model policies, frozen capability assets and failed trials.
  Put adaptations and new candidates in separate versions.
- Distinguish task success, control convergence, autonomous cleanup and fallback.
  A smoke sample is not a statistically established success-rate improvement.
- Never commit credentials, private endpoints, personal paths or raw sensitive
  sessions. Publish only reviewed evidence and identify omissions.

Robo uses the Apache-2.0 license and retains Mistral Vibe's upstream notices.
Do not remove attribution when modifying inherited files. See [NOTICE.md](NOTICE.md).

## Reporting problems

Include the Git commit/tag, OS, install command, model/provider API style
(without secrets), task/seed, expected/actual behavior and relevant redacted logs.
Report security-sensitive issues using [SECURITY.md](SECURITY.md), not public
payloads. Upstream Mistral support does not maintain this fork.
