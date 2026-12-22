"""Build a tested local Mac candidate or notarize and publish a GitHub prerelease."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import file_digest
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

ROOT = Path(__file__).resolve().parents[2]
REPO = "AI4Anything-Lab/robo-harness"
SYSTEM = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"}
_MAX_STOP_ACK_MS = 1500
_MAX_PLACEMENT_ERROR_MM = 25


def read(*args: str) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def signing_identity() -> str:
    identities = read("security", "find-identity", "-v", "-p", "codesigning")
    names = re.findall(r'"(Developer ID Application: [^"]+)"', identities)
    chosen = os.getenv("ROBO_SIGN_IDENTITY") or (names[0] if len(names) == 1 else "")
    if chosen not in names:
        raise SystemExit(
            "Select a valid Developer ID Application certificate with ROBO_SIGN_IDENTITY."
        )
    return chosen


def check_publication(commit: str, tag: str) -> None:
    if not shutil.which("gh"):
        raise SystemExit("Install GitHub CLI and run gh auth login.")
    remote = read("gh", "api", f"repos/{REPO}/commits/main", "--jq", ".sha")
    if remote != commit:
        raise SystemExit("Publish only the commit currently on the Robo main branch.")
    if read("gh", "api", f"repos/{REPO}", "--jq", ".permissions.push") != "true":
        raise SystemExit("GitHub write access to Robo is required.")
    tags = read(
        "gh", "api", f"repos/{REPO}/git/matching-refs/tags/{tag}", "--jq", ".[].ref"
    )
    if f"refs/tags/{tag}" in tags.splitlines():
        raise SystemExit(f"{tag} already exists. Choose a new version.")
    checks = json.loads(
        read("gh", "api", f"repos/{REPO}/commits/{commit}/check-runs?per_page=100")
    )
    good = {
        c["name"]
        for c in checks["check_runs"]
        if c["conclusion"] == "success" and c["app"]["slug"] == "github-actions"
    }
    missing = {"Pre-commit", "Tests", "Snapshot Tests"} - good
    if missing:
        raise SystemExit(
            "Required checks pending or failed: " + ", ".join(sorted(missing))
        )


def verify_app(app: Path, *, signed: bool) -> str:
    def verify() -> None:
        subprocess.run(["codesign", "--verify", "--strict", "--deep", app], check=True)

    verify()
    if signed:
        subprocess.run(["xcrun", "stapler", "validate", app], check=True)
        subprocess.run(
            ["spctl", "--assess", "--type", "execute", "-v", app], check=True
        )
    smoke = subprocess.run(
        [app / "Contents/MacOS/Robo", "--smoke-test"],
        cwd=app.parent,
        env=SYSTEM,
        text=True,
        stdout=subprocess.PIPE,
        timeout=180,
    )
    print(smoke.stdout, flush=True)
    smoke.check_returncode()
    outcome = re.search(
        r"^Robo validation passed stop_ms=(?P<stop>\d+) place_error_mm=(?P<error>\d+\.\d+) stages=2$",
        smoke.stdout,
        re.MULTILINE,
    )
    if (
        outcome is None
        or int(outcome["stop"]) > _MAX_STOP_ACK_MS
        or float(outcome["error"]) >= _MAX_PLACEMENT_ERROR_MM
    ):
        raise SystemExit("Missing simulator verification. No package released.")
    verify()
    return outcome.group()


def archive(app: Path, dest: Path) -> None:
    subprocess.run(
        ["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, dest], check=True
    )


def notarize(app: Path, folder: Path, profile: str) -> None:
    identity = subprocess.check_output(
        ["codesign", "-dv", "--verbose=4", app], stderr=subprocess.STDOUT, text=True
    )
    if (
        "Authority=Developer ID Application:" not in identity
        or "runtime" not in identity
    ):
        raise SystemExit("Expected hardened Developer ID signature.")
    submission = folder / "submission.zip"
    archive(app, submission)
    result = subprocess.check_output(
        [
            "xcrun",
            "notarytool",
            "submit",
            submission,
            "--keychain-profile",
            profile,
            "--wait",
            "--timeout",
            "30m",
            "--output-format",
            "json",
        ],
        text=True,
    )
    stamp = json.loads(result)
    if stamp.get("status") != "Accepted":
        raise SystemExit(
            f"Notarization was not accepted. Check submission {stamp.get('id')}."
        )
    subprocess.run(["xcrun", "stapler", "staple", app], check=True)


def regression(src: Path, work: Path) -> None:
    print("Running simulator, UI and speech regression tests", flush=True)
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(work / "qa-env"))
    env.pop("VIRTUAL_ENV", None)
    subprocess.run(
        [
            "uv",
            "sync",
            "--locked",
            "--compile-bytecode",
            "--all-extras",
            "--python",
            "3.12.14",
        ],
        cwd=src,
        env=env,
        check=True,
    )
    # Check native imports and real RGB rendering before time-bounded MCP
    # connections. The extracted app is tested separately with a cold cache.
    subprocess.run(
        ["uv", "run", "--no-sync", "python", "scripts/ci/check-simulator-renderer.py"],
        env=env,
        cwd=src,
        check=True,
    )
    subprocess.run(
        ["uv", "run", "--no-sync", "python", "-c", "import robosuite"],
        env=env,
        cwd=src,
        check=True,
    )
    subprocess.run(
        [
            "uv",
            "run",
            "--no-sync",
            "pytest",
            "tests/cli/robo",
            "tests/hardware_sim",
            "-n",
            "2",
            "--timeout=60",
            "-o",
            "addopts=-p pytest_vibe --import-mode=importlib",
            "-q",
            "-rf",
            "--tb=short",
        ],
        env=env,
        cwd=src,
        check=True,
    )
    subprocess.run(
        ["node", "--test", *sorted((src / "tests/cli/robo").glob("*.test.cjs"))],
        cwd=src,
        check=True,
    )
    gate = work / "speech-gate"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "scripts/macos/Dictation.swift",
            "tests/cli/robo/SpeechGateTests.swift",
            "-o",
            gate,
        ],
        cwd=src,
        check=True,
    )
    subprocess.run([gate], check=True)
    credentials = work / "astra-store-tests"
    subprocess.run(
        [
            "swiftc",
            "-swift-version",
            "5",
            "scripts/macos/AstraStore.swift",
            "tests/cli/robo/AstraStoreTests.swift",
            "-o",
            credentials,
        ],
        cwd=src,
        check=True,
    )
    subprocess.run([credentials], check=True)


@dataclass(frozen=True)
class Build:
    commit: str
    dirty: bool
    version: str
    number: str
    signed: bool

    @property
    def tag(self) -> str:
        return f"robo-v{self.version}"

    @property
    def name(self) -> str:
        suffix = "" if self.signed else "-local"
        return f"Robo-{self.version}-macOS-arm64{suffix}"


def options() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--signed",
        action="store_true",
        help="Notarize using a configured Apple profile",
    )
    mode.add_argument(
        "--publish",
        action="store_true",
        help="Notarize and publish a GitHub prerelease",
    )
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.uname().machine != "arm64":
        raise SystemExit("An Apple Silicon Mac is required.")
    return args


def signer(signed: bool) -> tuple[str, str]:
    identity = signing_identity() if signed else "-"
    profile = os.getenv("ROBO_NOTARY_PROFILE", "robo-notary")
    if signed:
        subprocess.run(
            ["xcrun", "notarytool", "history", "--keychain-profile", profile],
            stdout=subprocess.DEVNULL,
            check=True,
        )
    return identity, profile


def describe(signed: bool) -> Build:
    commit = read("git", "rev-parse", "HEAD")
    dirty = bool(read("git", "status", "--porcelain", "--untracked-files=no"))
    if dirty and signed:
        raise SystemExit("Commit tracked changes before signing.")
    info = plistlib.loads((ROOT / "scripts/macos/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    if re.fullmatch(r"\d+\.\d+\.\d+", version) is None:
        raise SystemExit("Expected a three-part app version.")
    return Build(commit, dirty, version, info["CFBundleVersion"], signed)


def checkout(work: Path, build: Build) -> Path:
    src = ROOT
    if not build.dirty:
        src = work / "source"
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--local",
                "--no-hardlinks",
                "--no-checkout",
                ROOT,
                src,
            ],
            check=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", "--detach", build.commit],
            cwd=src,
            check=True,
        )
    return src


def make_archive(work: Path, build: Build) -> tuple[Path, str]:
    identity, profile = signer(build.signed)
    src = checkout(work, build)
    regression(src, work)
    app = work / "Robo.app"
    subprocess.run(
        [src / "scripts/macos/build.sh", app],
        cwd=src,
        env={
            **{key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"},
            "ROBO_SIGN_IDENTITY": identity,
        },
        check=True,
    )
    if build.signed:
        verify_app(app, signed=False)
        notarize(app, work, profile)
    package = work / f"{build.name}.zip"
    archive(app, package)
    moved = work / "全新安装 New Mac"
    moved.mkdir()
    subprocess.run(["ditto", "-x", "-k", package, moved], check=True)
    verdict = verify_app(moved / "Robo.app", signed=build.signed)
    return package, verdict


def record(
    output: Path, build: Build, package: Path, verdict: str
) -> tuple[Path, Path]:
    with package.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    ready = Path(mkdtemp(prefix=build.name + "-", dir=output))
    target = ready / package.name
    checksum = ready / (target.name + ".sha256")
    checksum.write_text(f"{digest}  {target.name}\n")
    package.rename(target)
    subprocess.run(["shasum", "-a", "256", "-c", checksum.name], check=True, cwd=ready)
    receipt = {
        "version": build.version,
        "build": build.number,
        "commit": build.commit,
        "tracked_changes": build.dirty,
        "notarized": build.signed,
        "sha256": digest,
        "verification": verdict,
    }
    (ready / "validation.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return target, checksum


def publish(build: Build, target: Path, checksum: Path) -> None:
    if not build.signed or build.dirty:
        raise SystemExit("A clean notarized build is required.")
    if read("git", "rev-parse", "HEAD") != build.commit or read(
        "git", "status", "--porcelain", "--untracked-files=no"
    ):
        raise SystemExit("Checkout changed during release.")
    check_publication(build.commit, build.tag)
    subprocess.run(
        [
            "gh",
            "release",
            "create",
            build.tag,
            target,
            checksum,
            "--repo",
            REPO,
            "--target",
            build.commit,
            "--title",
            f"Robo {build.version} for Apple Silicon",
            "--prerelease",
            "--notes-file",
            ROOT / "docs/release/mac-notes.md",
        ],
        check=True,
    )


def main() -> None:
    args = options()
    build = describe(args.signed or args.publish)
    if args.publish:
        check_publication(build.commit, build.tag)
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".robo-", dir=output) as folder:
        work = Path(folder)
        package, verdict = make_archive(work, build)
        target, checksum = record(output, build, package, verdict)
    print(f"Verified package: {target}", flush=True)
    if args.publish:
        publish(build, target, checksum)
    elif sys.stdout.isatty():
        subprocess.run(["open", "-R", target], check=False)


if __name__ == "__main__":
    main()
