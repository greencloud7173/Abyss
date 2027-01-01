#!/usr/bin/env python3
"""Run one cocotb Verilator test and propagate its xUnit result."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from cocotb_tools.config import pygpi_entry_point
from find_libpython import find_libpython


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--simulator", type=Path, required=True)
    parser.add_argument("--case", required=True)
    parser.add_argument("--binary-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--objcopy", type=Path, required=True)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()

    results_file = args.output_dir.resolve() / "results.xml"
    results_file.unlink(missing_ok=True)
    env = os.environ.copy()
    env.update(
        {
            "COCOTB_TEST_MODULES": f"test.{args.case}.test_{args.case}",
            "COCOTB_TOPLEVEL": "gpu",
            "COCOTB_RESULTS_FILE": str(results_file),
            "PYTHONPATH": os.pathsep.join(
                filter(None, [str(ROOT), env.get("PYTHONPATH")])
            ),
            "PYGPI_PYTHON_BIN": sys.executable,
            "GPI_USERS": f"{find_libpython()};{pygpi_entry_point()}",
            "LLVM_OBJCOPY": str(args.objcopy.resolve()),
            "ABYSS_TEST_BINARY_DIR": str(args.binary_dir.resolve()),
            "ABYSS_TEST_OUTPUT_DIR": str(args.output_dir.resolve()),
            "ABYSS_TEST_LOG_DIR": str(
                (args.output_dir.resolve() / "logs")
            ),
            "ABYSS_PROFILE": "1" if args.profile else "0",
        }
    )
    completed = subprocess.run(
        [str(args.simulator.resolve())],
        cwd=ROOT,
        env=env,
        check=False,
    )
    if completed.returncode != 0:
        return completed.returncode
    if not results_file.is_file():
        print(f"cocotb results file not found: {results_file}", file=sys.stderr)
        return 2

    root = ET.parse(results_file).getroot()
    failed = list(root.findall(".//failure")) + list(root.findall(".//error"))
    cases = list(root.findall(".//testcase"))
    if not cases:
        print("cocotb reported no test cases", file=sys.stderr)
        return 2
    if failed:
        print(f"cocotb reported {len(failed)} failed test(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
