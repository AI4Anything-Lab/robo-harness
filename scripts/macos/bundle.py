"""Stage the locked Apple Silicon runtime without a developer-machine dependency."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from importlib import metadata
from pathlib import Path
import shutil
import subprocess
import sys

VERSION = "3.12"
MACH_MAGIC = {
    bytes.fromhex(x) for x in ("cffaedfe", "cafebabe", "cafebabf", "feedfacf")
}


def ignore(directory: str, names: list[str]) -> set[str]:
    base = Path(directory)
    skip = {
        name
        for name in names
        if name.endswith((".pyc", ".pyo", ".app", ".dSYM", ".nbc", ".nbi"))
    }
    skip.update({
        "__pycache__",
        ".DS_Store",
        "_virtualenv.py",
        "_virtualenv.pth",
        "pyvenv.cfg",
        "direct_url.json",
        "uv_cache.json",
    })
    if base.as_posix().endswith("numba/np/ufunc"):
        # The optional OpenMP backend requires a separate libomp installation.
        skip.update(name for name in names if name.startswith("omppool."))
    if base.name == "python3.12":
        skip.update({
            "site-packages",
            "test",
            "idlelib",
            "tkinter",
            "turtledemo",
            "ensurepip",
        })
    elif base.name == "lib-dynload":
        skip.update(name for name in names if name.startswith("_tkinter."))
    elif base.name == "site-packages":
        skip.add("PyObjCTest")
    elif base.as_posix().endswith("robosuite/models/assets"):
        skip.add("bullet_data")
    elif base.as_posix().endswith("robosuite/models/assets/robots"):
        skip.update(set(names) - {"panda"})
    elif base.as_posix().endswith("robosuite/models/assets/grippers"):
        skip.update(set(names) - {"panda_gripper.xml", "meshes"})
    elif base.as_posix().endswith("robosuite/models/assets/grippers/meshes"):
        skip.update(set(names) - {"panda_gripper"})
    elif base.as_posix().endswith("robosuite/models/assets/bases/meshes"):
        skip.update(set(names) - {"rethink_mount"})
    return skip


def binaries(root: Path) -> list[Path]:
    result = []
    for file in sorted(root.rglob("*")):
        if file.is_symlink():
            raise ValueError(f"Unexpected runtime symlink: {file}")
        if file.is_file():
            with file.open("rb") as stream:
                if stream.read(4) in MACH_MAGIC:
                    result.append(file)
    return result


def load_paths(paths: list[Path]) -> Iterator[tuple[Path, str, str]]:
    # Only load commands affect relocation. A wheel can legitimately give a
    # dylib an absolute install name (LC_ID_DYLIB) that is never loaded by path.
    for start in range(0, len(paths), 32):
        chunk = paths[start : start + 32]
        result = subprocess.run(
            ["otool", "-arch", "arm64", "-l", *chunk],
            check=True,
            capture_output=True,
            text=True,
        )
        found = set()
        command = ""
        file = None
        for line in result.stdout.splitlines():
            line = line.strip()
            if line.endswith(":") and Path(line[:-1]) in chunk:
                file = Path(line[:-1])
                found.add(file)
            elif line.startswith("cmd "):
                command = line.split()[1]
            elif command in {
                "LC_LOAD_DYLIB",
                "LC_LOAD_WEAK_DYLIB",
                "LC_REEXPORT_DYLIB",
                "LC_LOAD_UPWARD_DYLIB",
                "LC_LAZY_LOAD_DYLIB",
                "LC_RPATH",
            } and line.startswith(("name ", "path ")):
                if file is None:
                    raise ValueError("Unexpected otool output")
                yield file, command, line[5:].rsplit(" (offset ", 1)[0]
        if set(chunk) != found:
            raise ValueError(f"Missing arm64 load commands: {set(chunk) - found}")


def relocate(engine: Path, paths: list[Path]) -> None:
    for file, command, link in list(load_paths(paths)):
        if link == "/usr/lib" or link.startswith(("/usr/lib/", "/System/Library/")):
            continue
        if command == "LC_RPATH":
            if link.startswith("/"):
                subprocess.run(
                    ["install_name_tool", "-delete_rpath", link, file], check=True
                )
                continue
            if not link.startswith(("@loader_path", "@executable_path")):
                raise ValueError(f"Unexpected search path in {file}: {link}")
            continue
        if link.startswith("@rpath/") and Path(link).name.startswith("libmujoco."):
            # Both the Python extensions and plugins use the same bundled library.
            parent = "../" if file.parent.name == "plugin" else ""
            local = "@loader_path/" + parent + Path(link).name
            subprocess.run(
                ["install_name_tool", "-change", link, local, file], check=True
            )
            link = local
        resolved = Path(
            link.replace("@loader_path/", str(file.parent) + "/").replace(
                "@executable_path/", str(engine / "bin") + "/"
            )
        ).resolve()
        if not resolved.is_relative_to(engine.resolve()) or not resolved.is_file():
            raise ValueError(f"External runtime dependency in {file}: {link}")


def assemble(resources: Path, identity: str) -> None:
    engine = resources / "engine"
    stdlib = Path("lib") / f"python{VERSION}"
    packages = stdlib / "site-packages"
    base = Path(sys.base_prefix)
    source = Path(sys.prefix) / packages
    if sys.version_info[:2] != (3, 12) or not (source / "robosuite").is_dir():
        raise ValueError("Build with the locked robo-lab environment")
    (engine / "bin").mkdir(parents=True)
    python = f"bin/python{VERSION}"
    shutil.copy2(base / python, engine / python)
    shutil.copytree(base / stdlib, engine / stdlib, ignore=ignore)
    shutil.copytree(source, engine / packages, ignore=ignore)
    root = Path(__file__).resolve().parents[2]
    # Use only files tracked by this checkout. Exclude local profiles, generated
    # bytecode, secrets, untracked experiments and test recordings.
    files = (
        subprocess
        .check_output(["git", "ls-files", "-z", "--", "vibe"], cwd=root)
        .decode()
        .split("\0")
    )
    for name in filter(None, files):
        path = Path(name)
        if path.suffix not in {
            ".py",
            ".html",
            ".js",
            ".css",
            ".gz",
            ".json",
            ".txt",
            ".md",
            ".toml",
            ".yaml",
            ".jinja2",
        }:
            continue
        target = engine / packages / path
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(root / path, target)
    for name in ("NOTICE.md", "LICENSE"):
        shutil.copy2(root / name, resources / name)
    versions = sorted(
        f"{dist.name} {dist.version}"
        for dist in metadata.distributions(path=[str(source)])
    )
    (resources / "Dependencies.txt").write_text(
        f"CPython {sys.version.split()[0]} (python-build-standalone)\n"
        + "License texts are retained in engine/lib/python3.12 and the package metadata.\n"
        + "\n".join(versions)
        + "\n"
    )
    code = binaries(engine)
    if engine / python not in code:
        raise ValueError("Missing bundled interpreter")
    relocate(engine, code)
    for file in code:
        args = ["codesign", "--force", "--sign", identity]
        if identity != "-":
            args += ["--options", "runtime", "--timestamp"]
            if file == engine / python:
                args += [
                    "--entitlements",
                    str(root / "scripts/macos/Engine.entitlements"),
                ]
        subprocess.run(
            [*args, file], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
        )
    print(f"Bundled {len(versions)} distributions and signed {len(code)} native files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("resources", type=Path)
    parser.add_argument("--identity", default="-")
    options = parser.parse_args()
    assemble(options.resources, options.identity)
