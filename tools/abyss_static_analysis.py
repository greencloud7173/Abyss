#!/usr/bin/env python3
"""Generate CLion's compilation database and run Abyss static analysis."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path


COMMON_FLAGS = [
    "-O2",
    "-fno-pic",
    "-fno-delete-null-pointer-checks",
    "-fno-vectorize",
    "-fno-slp-vectorize",
    "-nostdlib",
]


def kernel_sources(root: Path) -> list[Path]:
    sources = sorted(root.glob("test/*/src/*.c"))
    sources.extend(sorted(root.glob("tools/examples/*.c")))
    return sources


def analysis_flags(root: Path) -> list[str]:
    return [
        *COMMON_FLAGS,
        f"-I{root / 'tools'}",
        f"-I{root / 'test' / 'helpers'}",
    ]


def write_compile_database(
    root: Path, output: Path, compiler: Path
) -> None:
    """Write compile commands using the native Abyss compiler target."""
    entries: list[dict[str, str]] = []
    object_dir = output.resolve().parent / "ide"
    object_dir.mkdir(parents=True, exist_ok=True)

    for source in kernel_sources(root):
        relative = source.relative_to(root)
        object_name = "__".join(relative.parts[:-1]) + ".o"
        arguments = [
            str(compiler),
            "--target=abyss",
            *analysis_flags(root),
            "-c",
            str(source),
            "-o",
            str(object_dir / object_name),
        ]
        entries.append(
            {
                "directory": str(root),
                "file": str(source),
                "output": str(object_dir / object_name),
                "command": shlex.join(arguments),
            }
        )

    output.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(entries)} entries to {output}")


def run(command: list[str]) -> int:
    printable = shlex.join(command)
    print(f"+ {printable}", flush=True)
    return subprocess.run(command, check=False).returncode


def run_static_analysis(
    root: Path, clang: Path, clang_tidy: Path
) -> int:
    if not clang.is_file():
        print(f"error: Abyss clang not found: {clang}", file=sys.stderr)
        return 2
    if not clang_tidy.is_file():
        print(f"error: Abyss clang-tidy not found: {clang_tidy}", file=sys.stderr)
        return 2

    failures: list[str] = []
    for source in kernel_sources(root):
        relative = source.relative_to(root)
        syntax = run(
            [
                str(clang),
                "--target=abyss",
                *analysis_flags(root),
                "-Wall",
                "-Wextra",
                "-fsyntax-only",
                str(source),
            ]
        )
        if syntax != 0:
            failures.append(f"clang: {relative}")
            continue

        tidy = run(
            [
                str(clang_tidy),
                f"--config-file={root / '.clang-tidy'}",
                "--quiet",
                str(source),
                "--",
                "--target=abyss",
                *analysis_flags(root),
            ]
        )
        if tidy != 0:
            failures.append(f"clang-tidy: {relative}")

    if failures:
        print("Static analysis failed:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1

    print(f"Static analysis passed for {len(kernel_sources(root))} sources")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--clang", type=Path)
    parser.add_argument("--clang-tidy", type=Path)
    parser.add_argument("--compiler", type=Path)
    parser.add_argument("--compile-db", type=Path)
    parser.add_argument("--compile-db-only", action="store_true")
    args = parser.parse_args()

    root = args.root.resolve()
    if not kernel_sources(root):
        parser.error(f"no Abyss kernel sources found below {root}")

    if args.compile_db is not None:
        if args.compiler is None:
            parser.error("--compiler is required with --compile-db")
        write_compile_database(root, args.compile_db.resolve(), args.compiler)

    if args.compile_db_only:
        return 0

    if args.clang is None or args.clang_tidy is None:
        parser.error("--clang and --clang-tidy are required for analysis")
    return run_static_analysis(root, args.clang.resolve(), args.clang_tidy.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
