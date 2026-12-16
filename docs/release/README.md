# Source preview release process

Robo's initial release is a source-based developer preview for Apple Silicon Mac
and MuJoCo/Robosuite Panda using the Legacy CLI. Robo tags use `robo-vX.Y.Z`.
The inherited Python distribution remains `mistral-vibe` for compatibility; a
Robo source tag, not that upstream package version alone, identifies the release.
Do not publish this fork to the upstream PyPI name.

For the self-contained macOS build, follow the [Mac release guide](mac.md).
It adds a simulator check on the extracted app and a separate notarization
step for public downloads.

## Release gates

1. Preserve uncommitted changes, then organize the candidate into reviewed commits.
2. From an isolated checkout and fresh virtual environment, follow
   [getting started](../getting-started.md); retain install and CLI startup logs.
3. Run full regression, Pyright, Ruff, formatting and pre-commit on the candidate.
   Keep test failures visible; do not turn automatic reruns into the pass gate.
4. Exercise a small fixed real CLI acceptance with a natural task and no supplied
   policy. Record model/API style, seed, H1/surface settings, source version,
   verification, actor cleanup, fallback, requests, token fields and recording.
5. Verify original media/policy hashes and public documentation links.
6. Tag the accepted commit, publish a prerelease with supported scope and known
   limits, and link it from the README/showcase. If a gate fails, retain the
   candidate and failure evidence; do not label it an accepted release.

Record actual results in the release notes, not forecasts. Historical recordings
must retain their historical version labels. Changing models or protocols requires
a new baseline.

## Linux CI environment

Headless hosted runners have no GPU/display by default. Install Mesa OSMesa and
set `MUJOCO_GL=osmesa` and `PYOPENGL_PLATFORM=osmesa` before importing MuJoCo,
Robosuite or PyOpenGL. This is a test renderer setting, not a change to the Mac
controller or actor contract. The CI render preflight should fail clearly before
the suite if software rendering cannot initialize.

Fresh-wheel installation exercises packaging in a new environment. It may reuse
the package download cache; a fresh environment does not require redownloading
all dependencies on every test. Network acquisition and CLI behavior should have
separate diagnostics.

## Release record

Each release should include:

- Commit/tag and optional candidate file hashes.
- Exact checks and pass/fail/skip counts.
- Clean-install result and tested platform.
- Real CLI acceptance and links to policies/recordings/results.
- Known issues and upstream/model limitations.
- Installation/update and rollback instructions.

[Evidence ledger](evidence.md) distinguishes previous development evidence from
release acceptance.

## Rollback

For a fresh installation, clone the previous accepted tag into a separate
directory, install its locked dependencies and use its own configuration. For an
existing checkout, preserve local changes first; use an explicit revert for a
shared branch. Never reset/clean a user's work to make a release appear tidy.
A capability rollback selects its previous version; it must not edit the
hash-pinned H1 original.
