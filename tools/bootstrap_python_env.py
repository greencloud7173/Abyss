#!/usr/bin/env python3
"""Create or refresh the project-local Python environment.

The virtual environment is deliberately not versioned: its launchers contain
absolute paths and its native wheels are platform-specific. This script is the
portable source of truth used after a fresh clone.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VENV = ROOT / ".venv"
DEFAULT_REQUIREMENTS = ROOT / "tools" / "requirements-dev.txt"
MIN_PYTHON = (3, 10)


def run(command: list[str]) -> None:
    print("+ " + shlex.join(command), flush=True)
    subprocess.run(command, check=True)


def venv_python(venv: Path) -> Path:
    if os.name == "nt":
        return venv / "Scripts" / "python.exe"
    return venv / "bin" / "python"


def ensure_venv(boot_python: Path, venv: Path, recreate: bool) -> Path:
    if sys.version_info < MIN_PYTHON:
        raise SystemExit(
            f"Python {MIN_PYTHON[0]}.{MIN_PYTHON[1]}+ is required, "
            f"found {platform.python_version()}"
        )

    python = venv_python(venv)
    if recreate and venv.exists():
        if not (venv / "pyvenv.cfg").is_file():
            raise SystemExit(f"refusing to replace non-venv directory: {venv}")
        shutil.rmtree(venv)

    if python.is_file() and (venv / "pyvenv.cfg").is_file():
        return python
    if venv.exists():
        raise SystemExit(
            f"{venv} exists but is not a usable virtual environment; "
            "rerun with --recreate"
        )

    venv.parent.mkdir(parents=True, exist_ok=True)
    run([str(boot_python), "-m", "venv", str(venv)])
    if not python.is_file():
        raise SystemExit(f"virtual environment creation failed: {python} not found")
    return python


def install_requirements(
    python: Path,
    requirements: Path,
    wheel_dir: Path | None,
) -> None:
    command = [
        str(python),
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-input",
    ]
    if wheel_dir is not None:
        command.extend(["--no-index", "--find-links", str(wheel_dir)])
    command.extend(["-r", str(requirements)])
    run(command)


def check_environment(python: Path) -> None:
    command = [
        str(python),
        "-c",
        (
            "import cocotb, cocotb_tools, pytest; "
            "from importlib.metadata import version; "
            "print('cocotb', version('cocotb')); "
            "print('pytest', version('pytest')); "
            "print('python', __import__('sys').version.split()[0])"
        ),
    ]
    run(command)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def export_wheels(
    boot_python: Path, requirements: Path, output_root: Path
) -> Path:
    py_tag = f"py{sys.version_info.major}{sys.version_info.minor}"
    system = platform.system().lower().replace(" ", "-")
    machine = platform.machine().lower().replace(" ", "-")
    bundle_name = f"abyss-python-env-{py_tag}-{system}-{machine}"
    bundle_dir = output_root / bundle_name
    bundle_dir.mkdir(parents=True, exist_ok=True)

    run(
        [
            str(boot_python),
            "-m",
            "pip",
            "download",
            "--disable-pip-version-check",
            "--only-binary=:all:",
            "--dest",
            str(bundle_dir),
            "-r",
            str(requirements),
        ]
    )

    wheels = sorted(bundle_dir.glob("*.whl"))
    if not wheels:
        raise SystemExit(f"pip downloaded no wheels into {bundle_dir}")
    manifest = {
        "bundle": bundle_name,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "requirements_sha256": sha256(requirements),
        "wheels": [
            {"file": wheel.name, "sha256": sha256(wheel)} for wheel in wheels
        ],
    }
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    archive = output_root / f"{bundle_name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(bundle_dir.iterdir()):
            if path.is_file():
                zf.write(path, path.name)
    print(f"Portable wheel archive: {archive}")
    print("The archive is specific to this Python minor version and platform.")
    return archive


def extract_wheel_archive(archive: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for member in zf.infolist():
            target = (destination / member.filename).resolve()
            if target != destination.resolve() and destination.resolve() not in target.parents:
                raise SystemExit(f"unsafe path in wheel archive: {member.filename}")
        zf.extractall(destination)
    if not list(destination.glob("*.whl")):
        raise SystemExit(f"wheel archive contains no wheels: {archive}")
    return destination


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--venv", type=Path, default=DEFAULT_VENV)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--requirements", type=Path, default=DEFAULT_REQUIREMENTS)
    parser.add_argument("--recreate", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--wheel-dir", type=Path)
    parser.add_argument("--wheel-archive", type=Path)
    parser.add_argument("--download-wheels", type=Path, metavar="OUTPUT_DIR")
    args = parser.parse_args()

    requirements = args.requirements.resolve()
    if not requirements.is_file():
        parser.error(f"requirements file not found: {requirements}")

    if args.download_wheels is not None:
        export_wheels(
            args.python.resolve(),
            requirements,
            args.download_wheels.resolve(),
        )
        return 0

    if args.wheel_dir is not None and args.wheel_archive is not None:
        parser.error("choose either --wheel-dir or --wheel-archive")

    with tempfile.TemporaryDirectory(prefix="abyss-wheels-") as temp:
        wheel_dir = args.wheel_dir
        if args.wheel_archive is not None:
            archive = args.wheel_archive.resolve()
            if not archive.is_file():
                parser.error(f"wheel archive not found: {archive}")
            wheel_dir = extract_wheel_archive(archive, Path(temp))
        elif wheel_dir is not None:
            wheel_dir = wheel_dir.resolve()

        python = ensure_venv(args.python.resolve(), args.venv.resolve(), args.recreate)
        install_requirements(python, requirements, wheel_dir)
        check_environment(python)

    if args.check:
        print(f"Environment ready: {args.venv.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
