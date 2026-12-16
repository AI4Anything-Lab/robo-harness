# Robo for Apple Silicon

Use a Git checkout on macOS 14 or later. Install Xcode Command Line Tools,
uv 0.12.15 or newer and Node.js 22 or later. Run from a logged-in desktop so the WebKit test
can render the 3D view. The first build downloads a managed Python and the
dependencies pinned by `uv.lock`. Leave several GB free for the temporary
test environment, app and archive.

## Local candidate

Double-click [Release.command](../../scripts/macos/Release.command) in Finder.
The terminal equivalent is `scripts/macos/Release.command`. Pass
`--out /path/to/folder` to change the output directory. With a clean checkout
the script builds the exact commit in a temporary clone. With local tracked
changes it tests the checkout and flags those changes in `validation.json`.

1. Run the Robo CLI and simulation tests, JavaScript tests and Swift speech tests.
2. Bundle the interpreter, dependencies, assets, license texts and application
   source. Sign the native files and verify the app.
3. Extract the ZIP under a new path with spaces and Chinese characters.
   Launch with a system-only PATH. Open voice settings, start motion, require
   an acknowledged stop, reset, pick the green 3D target and verify hover.
4. Recheck the app signature after quitting. Write the ZIP, SHA-256 file
   and verification record under `dist/`. Finder reveals the ZIP.

The `-local.zip` file uses an ad hoc signature for local verification.
Use the notarized build for downloads. For manual verification, open the
output directory and run `shasum -a 256 -c *.zip.sha256`. To upgrade, quit
Robo, move the existing app to a backup folder and copy the new app into
Applications. Restore the backup to roll back. Leave the task library at
`~/Library/Application Support/Robo/Tasks` in place.

## Notarization and public prerelease

Configure the following once on the publishing Mac.

- Install a Developer ID Application certificate with its private key in
  Keychain. If several are available, set `ROBO_SIGN_IDENTITY` to the full
  identity name in the shell used to start the script.
- Install Xcode's notarization tools. Run
  `xcrun notarytool store-credentials robo-notary` interactively. Use
  `ROBO_NOTARY_PROFILE` to select another stored profile.
- For GitHub publication, install GitHub CLI and run `gh auth login` with
  write access to AI4Anything-Lab/robo-harness. Review the
  [release notes](mac-notes.md) and [release gates](README.md#release-gates).
  Commit the intended version and build in `scripts/macos/Info.plist`.

Run `scripts/macos/Release.command --signed` to produce a signed and
notarized ZIP without creating a GitHub release. It verifies the Developer
ID signature, submits to Apple, staples the accepted ticket, repacks, then
requires a valid ticket, Gatekeeper assessment and working extracted app.

Double-click [Publish.command](../../scripts/macos/Publish.command) only to
publish a **public GitHub prerelease**. This runs
`scripts/macos/Release.command --publish`. The checkout must match the
current Robo main commit. Pre-commit, Tests and Snapshot Tests must have
succeeded for that commit, and its `robo-vX.Y.Z` tag must be available.
A successful run uploads the notarized ZIP and its SHA-256 file.
A failure stops the process. Check the terminal and any existing GitHub
draft before retrying. This process never overwrites an existing tag.

The automatic check uses the local simulator. Before promoting a release,
test image planning with a real model and try speech through an authorized
microphone on a second Mac. Check first launch, a spoken interruption,
task history and replay on that Mac.
