"""Comprehensive tests for all 5 universal pillars:
1. Python ecosystem (`Py.Eval`/`Py.Exec` + `--python-ext` CPython extension `.so`)
2. Rust features (`Async`/`Await` + `Task<T>`, `Dyn <Contract>` vtables, `LifetimeEscapeError`, `corec pkg`)
3. C/C++ interop (`Include`, `CInline`, `--cpp` with C++17 `std::vector`)
4. Assembly x86-64 (`Section`, `asm-bin` 512-byte 16-bit boot sector, `--asm` linking)
5. Objective-C / macOS Foundation (`ObjC.NSString`, `ObjC.Sel`, `ObjC.Msg0`, `ObjC.ToText`)
"""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path

import pytest

from src import build_file, compile_source, run_source
from src.ir_safety.ownership_tracker import LifetimeEscapeError
from src.tooling import init_project, pkg_add_python, pkg_add_rust, pkg_list


def test_python_eval_and_exec() -> None:
    src = """#HIGH
Truth ok = Py.Exec("x = 20 + 22")
Text val = Py.Eval("str(x * 2)")
show(f"{ok}|{val}")
"""
    proc = run_source(src, backend="c")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "True|84"


def test_python_extension_module_in_process(tmp_path: Path) -> None:
    src = tmp_path / "core_py_demo.core"
    src.write_text(
        """#LOW

Export Action core_mul(Box a, Box b) Returns Box:
    Return a * b

Export Action core_hi(Text name) Returns Text:
    Return f"hi {name}"
""",
        encoding="utf-8",
    )
    so_path = tmp_path / "core_py_demo.so"
    build_file(src, so_path, python_ext_name="core_py_demo")
    assert so_path.exists()

    py_check = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                f"import sys; sys.path.insert(0, {str(tmp_path)!r}); "
                "import core_py_demo; "
                "assert core_py_demo.core_mul(6, 7) == 42; "
                "assert core_py_demo.core_hi('CORE') == 'hi CORE'; "
                "print('PYEXT_OK')"
            ),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert py_check.stdout.strip() == "PYEXT_OK"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_async_await_tasks(backend: str) -> None:
    src = """#HIGH

Async Action Compute(Box x) Returns Box:
    Return x * x + 1

Async Action Greet(Text who) Returns Text:
    Return f"hello {who}"

Task<Box> t1 = Compute(6)
Task<Text> t2 = Greet("async")
Box n = Await t1
Text s = Await t2
show(f"{n}|{s}")
"""
    proc = run_source(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "37|hello async"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_dyn_contract_dynamic_dispatch(backend: str) -> None:
    src = """#HIGH

Contract Labeler:
    Action Label Returns Text

Record User Follows Labeler:
    Text Name
    Action Label Returns Text:
        Return f"user:{Self.Name}"

Record Bot Follows Labeler:
    Box Id
    Action Label Returns Text:
        Return f"bot:{Self.Id}"

Action PrintLabel(Dyn Labeler item):
    show(item.Label())

List<Dyn Labeler> items = [User("Ada"), Bot(7)]
For it in items:
    PrintLabel(it)
"""
    proc = run_source(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().splitlines() == ["user:Ada", "bot:7"]


def test_borrow_lifetime_escape_rejected() -> None:
    src = """#LOW
Action Bad Returns Pointer<Box>:
    Box x = 10
    Pointer<Box> p = Ref(x)
    Return p
"""
    with pytest.raises(LifetimeEscapeError):
        compile_source(src)


def test_pkg_manifest_management(tmp_path: Path) -> None:
    root = init_project(tmp_path / "pkg_demo", name="pkg_demo")
    pkg_add_python("numpy>=2.0", project_dir=root, install=False)
    pkg_add_rust("serde", project_dir=root)
    deps = pkg_list(root)
    assert deps["python"]["numpy"] == "numpy>=2.0"
    assert deps["rust"]["serde"] == "serde"


def test_cpp17_include_and_cinline_stl(tmp_path: Path) -> None:
    src = tmp_path / "cpp_demo.core"
    src.write_text(
        """#LOW
Include <vector>
Include <numeric>

CInline "static int64_t cpp_sum(int64_t n) { std::vector<int64_t> v(n); std::iota(v.begin(), v.end(), 1); return std::accumulate(v.begin(), v.end(), int64_t{0}); }"

Box total = CInline<Box>("cpp_sum(10)")
show(total)
""",
        encoding="utf-8",
    )
    bin_path = tmp_path / "cpp_demo"
    build_file(src, bin_path, cpp=True)
    proc = subprocess.run([str(bin_path)], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "55"


def test_asm_flat_bin_boot_sector_and_section(tmp_path: Path) -> None:
    # 1. Assemble a real 16-bit MBR boot sector (exact 512 bytes, 0xAA55 signature)
    boot_asm = tmp_path / "boot.asm"
    boot_asm.write_text(
        """bits 16
org 0x7c00
start:
    cli
    hlt
    jmp start
times 510-($-$$) db 0
dw 0xAA55
""",
        encoding="utf-8",
    )
    boot_bin = tmp_path / "boot.bin"
    from src.cli import main as cli_main

    rc = cli_main(["asm-bin", str(boot_asm), "-o", str(boot_bin)])
    assert rc == 0
    raw = boot_bin.read_bytes()
    assert len(raw) == 512
    assert raw[-2:] == b"\x55\xaa"

    # 2. Verify custom Section placement on a freestanding object
    sec_src = tmp_path / "sec_kernel.core"
    sec_src.write_text(
        """#LOW
Section "__TEXT,__boot" Export Action boot_entry():
    Insert "nop"
""",
        encoding="utf-8",
    )
    sec_obj = tmp_path / "sec_kernel.o"
    target = None if platform.system() == "Darwin" else "x86_64-elf"
    build_file(sec_src, sec_obj, freestanding=True, target_kind="object", target=target)
    nm_proc = subprocess.run(["nm", str(sec_obj)], capture_output=True, text=True, check=True)
    assert "boot_entry" in nm_proc.stdout


@pytest.mark.skipif(platform.system() != "Darwin", reason="macOS Foundation/ObjC test")
def test_objc_foundation_nsstring_bridge(tmp_path: Path) -> None:
    src = tmp_path / "objc_ns.core"
    src.write_text(
        """#LOW
Pointer<Byte> s = ObjC.NSString("Hello from CORE!")
Pointer<Byte> sel = ObjC.Sel("uppercaseString")
Pointer<Byte> up = ObjC.Msg0(s, sel)
Text result = ObjC.ToText(up)
show(result)
""",
        encoding="utf-8",
    )
    bin_path = tmp_path / "objc_ns"
    build_file(src, bin_path)
    proc = subprocess.run([str(bin_path)], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "HELLO FROM CORE!"


def test_raw_asm_stub_link(tmp_path: Path) -> None:
    if platform.system() != "Darwin":
        pytest.skip("Darwin macho64 x86_64 link check")
    stub = tmp_path / "stub.asm"
    stub.write_text(
        """bits 64
default rel
global _asm_magic_add
section .text
_asm_magic_add:
    lea rax, [rdi + rsi]
    ret
""",
        encoding="utf-8",
    )
    src = tmp_path / "use_stub.core"
    src.write_text(
        """#LOW
Box res = 0
CallExternal "libc" Function "asm_magic_add" Convention cdecl With (19, 23) Into res
show(res)
""",
        encoding="utf-8",
    )
    bin_path = tmp_path / "use_stub"
    build_file(src, bin_path, target="x86_64-apple-darwin", extra_asm_files=[str(stub)])
    proc = subprocess.run([str(bin_path)], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "42"
