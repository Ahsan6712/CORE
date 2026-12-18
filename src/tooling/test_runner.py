"""Built-in native test runner (`corec test`) for embedded `Test "..."` blocks."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from src import BackendKind, compile_file
from src.codegen.c_backend import C11Backend
from src.codegen.nasm_x86_64 import NasmX8664Emitter
from src.tooling.project import find_project_config


@dataclass(frozen=True, slots=True)
class CoreTestCaseResult:
    """Result of executing a single CORE `Test "..."` case."""

    file: Path
    name: str
    passed: bool
    stderr: str
    duration_ms: float


def _discover_test_files(target: Path | None) -> list[Path]:
    if target is None:
        cfg = find_project_config()
        if cfg is not None:
            files = sorted(cfg.root.rglob("*.core"))
            return files
        target = Path.cwd()

    target = Path(target)
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(target.rglob("*.core"))
    raise FileNotFoundError(f"Test target not found: {target}")


def run_core_tests(
    target: Path | None = None,
    *,
    backend: BackendKind = "c",
    opt_level: str = "O3",
    filter_substr: str | None = None,
    out_stream: TextIO | None = None,
) -> tuple[int, int]:
    """Compile and run all CORE `Test "..."` blocks. Returns (passed_count, failed_count)."""
    out = out_stream or sys.stdout
    files = _discover_test_files(target)

    passed = 0
    failed = 0
    results: list[CoreTestCaseResult] = []

    for f_path in files:
        res = compile_file(f_path, test_mode=True)
        test_names = res.ir_module.test_names
        if not test_names:
            continue

        selected = [
            (idx, name)
            for idx, name in enumerate(test_names)
            if filter_substr is None or filter_substr in name
        ]
        if not selected:
            continue

        with tempfile.TemporaryDirectory() as tmp_dir:
            bin_path = Path(tmp_dir) / f"{f_path.stem}_tests"
            if backend == "nasm":
                NasmX8664Emitter().build_native(res.nasm_code, bin_path)
            else:
                C11Backend().build_native(res.c_code, bin_path, opt_level=opt_level)

            for idx, name in selected:
                t0 = time.perf_counter()
                proc = subprocess.run([str(bin_path), str(idx)], capture_output=True, text=True)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                ok = proc.returncode == 0
                if ok:
                    passed += 1
                    out.write(f"test {f_path.name}::{name} ... ok ({dt_ms:.1f} ms)\n")
                else:
                    failed += 1
                    out.write(f"test {f_path.name}::{name} ... FAILED ({dt_ms:.1f} ms)\n")
                    if proc.stderr.strip():
                        out.write(f"  stderr: {proc.stderr.strip()}\n")
                results.append(CoreTestCaseResult(file=f_path, name=name, passed=ok, stderr=proc.stderr, duration_ms=dt_ms))

    out.write(f"\ntest result: {'ok' if failed == 0 else 'FAILED'}. {passed} passed; {failed} failed\n")
    out.flush()
    return passed, failed
