"""Command-line interface (`corec`) for the CORE-Conversion Compiler."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src import build_file, compile_file, run_file
from src.codegen.nasm_x86_64 import NasmFormat
from src.frontend.diagnostics import format_diagnostic
from src.frontend.tokens import CoreCompilerError, CoreMode
from src.tooling import CoreLanguageServer, CoreRepl, find_project_config, format_path, init_project, run_core_tests


def _resolve_target(file_arg: Path | None) -> tuple[Path, str | None, str | None]:
    if file_arg is not None:
        return file_arg, None, None
    cfg = find_project_config()
    if cfg is not None:
        return cfg.entry, cfg.backend, cfg.opt
    raise SystemExit("No .core file specified and no core.toml found in current or parent directories.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="corec",
        description="CORE-Conversion Compiler CLI (#HIGH / #LOW dual-level language)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Type-check and verify a .core file (and its Imports)")
    p_check.add_argument("file", nargs="?", type=Path, default=None)

    p_emit_c = sub.add_parser("emit-c", help="Emit C11 source for a .core file")
    p_emit_c.add_argument("file", type=Path)
    p_emit_c.add_argument("-o", "--output", type=Path, default=None)
    p_emit_c.add_argument("--freestanding", action="store_true", help="Emit bare-metal C11 with no libc or runtime")

    p_emit_nasm = sub.add_parser("emit-nasm", help="Emit executable NASM x86-64 assembly for a .core file")
    p_emit_nasm.add_argument("file", type=Path)
    p_emit_nasm.add_argument("-o", "--output", type=Path, default=None)
    p_emit_nasm.add_argument("--format", choices=["macho64", "elf64"], default=None)

    p_build = sub.add_parser("build", help="Compile a .core file to a native binary, shared library, or object file")
    p_build.add_argument("file", nargs="?", type=Path, default=None)
    p_build.add_argument("-o", "--output", type=Path, default=None)
    p_build.add_argument("--opt", choices=["O0", "O2", "O3"], default=None)
    p_build.add_argument("--backend", choices=["c", "nasm"], default=None)
    p_build.add_argument("--shared", action="store_true", help="Build a shared library (.dylib / .so) without main()")
    p_build.add_argument("--object", action="store_true", help="Build a relocatable object file (.o) without main()")
    p_build.add_argument("--freestanding", action="store_true", help="Build bare-metal code with no libc/OS runtime")
    p_build.add_argument("--target", default=None, help="Cross-compilation target triple (e.g. x86_64-elf)")
    p_build.add_argument("--linker-script", default=None, help="Custom linker script path (-T linker.ld)")
    p_build.add_argument("--link", action="append", default=[], help="Extra library or macOS framework to link (e.g. objc, AppKit)")

    p_run = sub.add_parser("run", help="Compile and execute a .core file natively")
    p_run.add_argument("file", nargs="?", type=Path, default=None)
    p_run.add_argument("--opt", choices=["O0", "O2", "O3"], default=None)
    p_run.add_argument("--backend", choices=["c", "nasm"], default=None)
    p_run.add_argument("prog_args", nargs=argparse.REMAINDER)

    p_init = sub.add_parser("init", help="Scaffold a new CORE project (core.toml, src/main.core, tests/)")
    p_init.add_argument("directory", nargs="?", type=Path, default=Path("."))
    p_init.add_argument("--name", default=None)
    p_init.add_argument("--mode", choices=["HIGH", "LOW"], default="HIGH")

    p_test = sub.add_parser("test", help="Run embedded CORE Test \"...\" blocks")
    p_test.add_argument("target", nargs="?", type=Path, default=None)
    p_test.add_argument("--backend", choices=["c", "nasm"], default="c")
    p_test.add_argument("--opt", choices=["O0", "O2", "O3"], default="O3")
    p_test.add_argument("--filter", default=None)

    p_fmt = sub.add_parser("fmt", help="Format .core source files")
    p_fmt.add_argument("target", nargs="?", type=Path, default=Path("."))
    p_fmt.add_argument("--check", action="store_true")

    p_repl = sub.add_parser("repl", help="Start an interactive native CORE REPL")
    p_repl.add_argument("--mode", choices=["HIGH", "LOW"], default="HIGH")
    p_repl.add_argument("--backend", choices=["c", "nasm"], default="c")

    sub.add_parser("lsp", help="Start the CORE Language Server (JSON-RPC 2.0 over stdio)")

    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            target_file, _, _ = _resolve_target(args.file)
            res = compile_file(target_file)
            print(
                f"OK [#{res.mode.value}] {target_file} "
                f"({len(res.units)} module(s), {len(res.verification.verified_functions)} action(s) verified)"
            )
            return 0

        if args.command == "emit-c":
            res = compile_file(args.file, freestanding=args.freestanding, emit_main=not args.freestanding)
            if args.output:
                args.output.write_text(res.c_code, encoding="utf-8")
            else:
                print(res.c_code)
            return 0

        if args.command == "emit-nasm":
            fmt = NasmFormat(args.format) if args.format else None
            res = compile_file(args.file, nasm_format=fmt)
            if args.output:
                args.output.write_text(res.nasm_code, encoding="utf-8")
            else:
                print(res.nasm_code)
            return 0

        if args.command == "build":
            target_file, cfg_backend, cfg_opt = _resolve_target(args.file)
            backend = args.backend or cfg_backend or "c"
            opt = args.opt or cfg_opt or "O3"
            target_kind = "shared" if args.shared else ("object" if args.object else "exe")
            default_ext = ".dylib" if target_kind == "shared" else (".o" if target_kind == "object" else "")
            out = args.output or (target_file.with_suffix(default_ext) if default_ext else target_file.with_suffix(""))
            built = build_file(
                target_file,
                out,
                opt_level=opt,
                backend=backend,  # type: ignore[arg-type]
                target_kind=target_kind,  # type: ignore[arg-type]
                links=args.link or None,
                freestanding=args.freestanding,
                target=args.target,
                linker_script=args.linker_script,
            )
            print(f"Built {built} (backend={backend}, kind={target_kind}, freestanding={args.freestanding})")
            return 0

        if args.command == "run":
            target_file, cfg_backend, cfg_opt = _resolve_target(args.file)
            backend = args.backend or cfg_backend or "c"
            opt = args.opt or cfg_opt or "O3"
            extra = [a for a in args.prog_args if a != "--"]
            proc = run_file(target_file, opt_level=opt, backend=backend, args=extra or None)  # type: ignore[arg-type]
            if proc.stdout:
                sys.stdout.write(proc.stdout)
            if proc.stderr:
                sys.stderr.write(proc.stderr)
            return proc.returncode

        if args.command == "init":
            root = init_project(args.directory, name=args.name, mode=args.mode)
            print(f"Initialized CORE project at {root}")
            return 0

        if args.command == "test":
            _passed, failed = run_core_tests(
                args.target,
                backend=args.backend,
                opt_level=args.opt,
                filter_substr=args.filter,
            )
            return 0 if failed == 0 else 1

        if args.command == "fmt":
            checked, changed = format_path(args.target, check=args.check)
            if args.check:
                if changed:
                    print(f"{changed}/{checked} file(s) need formatting.")
                    return 1
                print(f"All {checked} file(s) are formatted.")
                return 0
            print(f"Formatted {changed}/{checked} file(s).")
            return 0

        if args.command == "repl":
            return CoreRepl(mode=CoreMode(args.mode), backend=args.backend).run_interactive()

        if args.command == "lsp":
            return CoreLanguageServer().run_stdio()
    except CoreCompilerError as exc:
        print(format_diagnostic(exc), file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
