"""CORE-Conversion Compiler pipeline package."""

from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from src.codegen.c_backend import C11Backend
from src.codegen.nasm_x86_64 import NasmFormat, NasmX8664Emitter
from src.frontend.ast_nodes import Program
from src.frontend.module_loader import LoadedUnit, ModuleLoader
from src.frontend.tokens import CoreMode, Token
from src.ir_safety.ir_nodes import IRModule
from src.ir_safety.lowering import ASTLowerer
from src.ir_safety.ownership_tracker import OwnershipTracker, VerificationReport

BackendKind = Literal["c", "nasm"]


@dataclass(frozen=True, slots=True)
class CompilationResult:
    """Artifacts produced by a full CORE compiler pipeline run."""

    mode: CoreMode
    units: list[LoadedUnit]
    tokens: list[Token]
    ast: Program
    ir_module: IRModule
    verification: VerificationReport
    c_code: str
    nasm_code: str


def _compile_units(
    units: list[LoadedUnit],
    *,
    nasm_format: NasmFormat | None = None,
    test_mode: bool = False,
    emit_main: bool = True,
    freestanding: bool = False,
) -> CompilationResult:
    ir_module = ASTLowerer().lower_units(units, test_mode=test_mode)
    verification = OwnershipTracker().verify(ir_module)
    c_code = C11Backend().emit(ir_module, emit_main=emit_main, freestanding=freestanding)
    nasm_code = NasmX8664Emitter().emit(ir_module, fmt=nasm_format)
    root = units[-1]
    return CompilationResult(
        mode=root.program.mode,
        units=units,
        tokens=[],
        ast=root.program,
        ir_module=ir_module,
        verification=verification,
        c_code=c_code,
        nasm_code=nasm_code,
    )


def compile_source(
    source: str,
    filename: str = "<memory>",
    *,
    base_dir: Path | None = None,
    nasm_format: NasmFormat | None = None,
    test_mode: bool = False,
    emit_main: bool = True,
    freestanding: bool = False,
) -> CompilationResult:
    """Compile CORE source text (plus any Imports) through all compiler stages."""
    units = ModuleLoader().load_source(source, filename=filename, base_dir=base_dir)
    return _compile_units(units, nasm_format=nasm_format, test_mode=test_mode, emit_main=emit_main, freestanding=freestanding)


def compile_file(
    path: str | Path,
    *,
    nasm_format: NasmFormat | None = None,
    test_mode: bool = False,
    emit_main: bool = True,
    freestanding: bool = False,
) -> CompilationResult:
    """Read and compile a .core entry file (and its Imports) from disk."""
    units = ModuleLoader().load_file(Path(path))
    return _compile_units(units, nasm_format=nasm_format, test_mode=test_mode, emit_main=emit_main, freestanding=freestanding)


def build_file(
    path: str | Path,
    output_path: str | Path,
    opt_level: str = "O3",
    backend: BackendKind = "c",
    nasm_format: NasmFormat | None = None,
    target_kind: Literal["exe", "shared", "object"] = "exe",
    links: list[str] | None = None,
    freestanding: bool = False,
    target: str | None = None,
    linker_script: str | None = None,
) -> Path:
    """Compile a .core file to a native executable, shared library, or object file."""
    emit_main = target_kind == "exe" and not freestanding
    res = compile_file(path, nasm_format=nasm_format, emit_main=emit_main, freestanding=freestanding)
    if backend == "nasm":
        return NasmX8664Emitter().build_native(res.nasm_code, Path(output_path), fmt=nasm_format)
    return C11Backend().build_native(
        res.c_code,
        Path(output_path),
        opt_level=opt_level,
        target_kind=target_kind,
        links=links,
        freestanding=freestanding,
        target=target,
        linker_script=linker_script,
    )


def run_source(
    source: str,
    opt_level: str = "O3",
    backend: BackendKind = "c",
    stdin_data: str | None = None,
    base_dir: Path | None = None,
    args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Compile CORE source text to a temporary native binary and execute it."""
    res = compile_source(source, base_dir=base_dir)
    with tempfile.TemporaryDirectory() as tmp_dir:
        bin_path = Path(tmp_dir) / "core_bin"
        if backend == "nasm":
            NasmX8664Emitter().build_native(res.nasm_code, bin_path)
        else:
            C11Backend().build_native(res.c_code, bin_path, opt_level=opt_level)
        return subprocess.run([str(bin_path), *(args or [])], input=stdin_data, capture_output=True, text=True)


def run_file(
    path: str | Path,
    opt_level: str = "O3",
    backend: BackendKind = "c",
    stdin_data: str | None = None,
    args: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Compile and execute a .core file natively."""
    file_path = Path(path)
    res = compile_file(file_path)
    with tempfile.TemporaryDirectory() as tmp_dir:
        bin_path = Path(tmp_dir) / file_path.stem
        if backend == "nasm":
            NasmX8664Emitter().build_native(res.nasm_code, bin_path)
        else:
            C11Backend().build_native(res.c_code, bin_path, opt_level=opt_level)
        return subprocess.run([str(bin_path), *(args or [])], input=stdin_data, capture_output=True, text=True)
