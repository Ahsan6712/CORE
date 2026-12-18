"""Verification Suite for Float, Collections, I/O, Multi-File Import, and Real NASM x86-64 Backend."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from src import compile_file, compile_source, run_file, run_source
from src.codegen.nasm_x86_64 import NasmFormat
from src.frontend.module_loader import CoreImportError
from src.ir_safety.lowering import ModeViolationError, TypeCheckError

BACKENDS = ["c", "nasm"]


# ---------------------------------------------------------------------------
# 1. Float Type & Conversions (Both Backends)
# ---------------------------------------------------------------------------


class TestFloatAndConvert:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_float_arithmetic_comparisons_and_conversions(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Float A = 3.5\n"
            "    Float B = 1.25\n"
            "    Float Sum = A + B\n"
            "    Float Diff = A - B\n"
            "    Float Prod = A * B\n"
            "    Float Quot = A / B\n"
            "    Float Neg = -B\n"
            "    Screen.Write(Sum)\n"
            "    Screen.Write(Diff)\n"
            "    Screen.Write(Prod)\n"
            "    Screen.Write(Quot)\n"
            "    Screen.Write(Neg)\n"
            "    If Sum Is Greater Than 4.0:\n"
            "        Screen.Write(\"gt\")\n"
            "    Box AsInt = Convert.ToBox(3.9)\n"
            "    Float FromInt = Convert.ToFloat(7)\n"
            "    Float FromTxt = Convert.ToFloat(\"2.5\")\n"
            "    Text AsTxt = Convert.ToText(1.5)\n"
            "    Screen.Write(AsInt)\n"
            "    Screen.Write(FromInt)\n"
            "    Screen.Write(FromTxt)\n"
            "    Screen.Write(AsTxt)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == [
            "4.75",
            "2.25",
            "4.375",
            "2.8",
            "-1.25",
            "gt",
            "3",
            "7",
            "2.5",
            "1.5",
        ]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_high_mode_float_div_by_zero_panics(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Float X = 10.0 / 0.0\n"
            "    Screen.Write(X)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode != 0
        assert "division by zero" in proc.stderr.lower()


# ---------------------------------------------------------------------------
# 2. #HIGH Collections: List<T>, Map<K, V>, Array<T, N>
# ---------------------------------------------------------------------------


class TestCollections:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_list_map_array_operations(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    List<Box> Nums = []\n"
            "    Nums.Push(10)\n"
            "    Nums.Push(20)\n"
            "    Nums[1] = 25\n"
            "    Box Popped = Nums.Pop()\n"
            "    Screen.Write(Popped)\n"
            "    Screen.Write(Nums.Length())\n"
            "    Screen.Write(Nums[0])\n"
            "    Array<Text, 2> Pair = [\"left\", \"right\"]\n"
            "    Pair[0] = \"updated\"\n"
            "    Screen.Write(Pair.Length())\n"
            "    Screen.Write(Pair[0])\n"
            "    Map<Text, Float> Weights = {\"iron\": 7.87}\n"
            "    Weights.Set(\"gold\", 19.3)\n"
            "    Screen.Write(Weights[\"gold\"])\n"
            "    Screen.Write(Weights.Has(\"iron\"))\n"
            "    Screen.Write(Weights.Remove(\"iron\"))\n"
            "    Screen.Write(Weights.Has(\"iron\"))\n"
            "    Screen.Write(Weights.Length())\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == [
            "25",
            "1",
            "10",
            "2",
            "updated",
            "19.3",
            "True",
            "True",
            "False",
            "1",
        ]

    def test_array_literal_length_mismatch_rejected(self) -> None:
        src = "#HIGH\nAction Main:\n    Array<Box, 3> Bad = [1, 2]\n"
        with pytest.raises(TypeCheckError):
            compile_source(src)

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_list_bounds_and_map_missing_key_panics(self, backend: str) -> None:
        src_list = "#HIGH\nAction Main:\n    List<Box> L = [1]\n    Screen.Write(L[5])\n"
        p_list = run_source(src_list, backend=backend)
        assert p_list.returncode != 0
        assert "bounds" in p_list.stderr.lower()

        src_map = "#HIGH\nAction Main:\n    Map<Text, Box> M = {\"a\": 1}\n    Screen.Write(M[\"missing\"])\n"
        p_map = run_source(src_map, backend=backend)
        assert p_map.returncode != 0
        assert "not found" in p_map.stderr.lower()


# ---------------------------------------------------------------------------
# 3. Stdin, File I/O, and Loopback TCP / HTTP Networking
# ---------------------------------------------------------------------------


class TestIOAndNetworking:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_stdin_readline(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Text Name = Input.ReadLine(\"Name: \")\n"
            "    Screen.Write(\"Hi \" + Name)\n"
        )
        proc = run_source(src, backend=backend, stdin_data="Ahsan\n")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == "Name: Hi Ahsan\n"

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_file_io_lifecycle(self, tmp_path: Path, backend: str) -> None:
        target = tmp_path / "sample.txt"
        src = (
            "#HIGH\n"
            "Action Main:\n"
            f"    Text P = \"{target.as_posix()}\"\n"
            "    Truth Wrote = File.Write(P, \"line1\\n\")\n"
            "    Truth Appended = File.Append(P, \"line2\")\n"
            "    Truth Ex1 = File.Exists(P)\n"
            "    Text Content = File.Read(P)\n"
            "    Truth Deleted = File.Delete(P)\n"
            "    Truth Ex2 = File.Exists(P)\n"
            "    Screen.Write(Wrote)\n"
            "    Screen.Write(Appended)\n"
            "    Screen.Write(Ex1)\n"
            "    Screen.Write(Text.Contains(Content, \"line2\"))\n"
            "    Screen.Write(Deleted)\n"
            "    Screen.Write(Ex2)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == ["True", "True", "True", "True", "True", "False"]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_loopback_tcp_and_http_get(self, backend: str) -> None:
        # Spawn a #LOW server thread on ephemeral port 0, test TcpConnect/Send/Receive AND Net.HttpGet!
        src = (
            "#LOW\n"
            "Action HttpServer(Box ServerFd):\n"
            "    Box Client = Net.TcpAccept(ServerFd)\n"
            "    Text Req = Net.Receive(Client, 512)\n"
            "    Net.Send(Client, \"HTTP/1.1 200 OK\\r\\nContent-Length: 4\\r\\n\\r\\nPONG\")\n"
            "    Net.Close(Client)\n"
            "Action Main:\n"
            "    Box Srv = Net.TcpListen(\"127.0.0.1\", 0)\n"
            "    Box Port = Net.LocalPort(Srv)\n"
            "    Start Action HttpServer(Srv) as SrvWorker\n"
            "    Text Resp = Net.HttpGet(\"127.0.0.1\", Port, \"/ping\")\n"
            "    Join SrvWorker\n"
            "    Net.Close(Srv)\n"
            "    Screen.Write(Text.Contains(Resp, \"200 OK\"))\n"
            "    Screen.Write(Text.Contains(Resp, \"PONG\"))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == ["True", "True"]


# ---------------------------------------------------------------------------
# 4. Multi-File Import System & Cross-Mode Safety
# ---------------------------------------------------------------------------


class TestMultiFileImport:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_unqualified_and_aliased_imports_and_diamond_dedup(self, tmp_path: Path, backend: str) -> None:
        base = tmp_path / "base.core"
        base.write_text("#HIGH\nAction Double(Box N) Returns Box:\n    Return N * 2\n", encoding="utf-8")

        left = tmp_path / "left.core"
        left.write_text("#HIGH\nImport \"base.core\"\nAction LeftVal(Box N) Returns Box:\n    Return Double(N) + 1\n", encoding="utf-8")

        right = tmp_path / "right.core"
        right.write_text("#HIGH\nImport \"base.core\"\nAction RightVal(Box N) Returns Box:\n    Return Double(N) + 2\n", encoding="utf-8")

        app = tmp_path / "app.core"
        app.write_text(
            "#HIGH\n"
            "Import \"left.core\"\n"
            "Import \"right.core\" as R\n"
            "Action Main:\n"
            "    Screen.Write(LeftVal(5))\n"
            "    Screen.Write(R.RightVal(5))\n",
            encoding="utf-8",
        )
        proc = run_file(app, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == ["11", "12"]

    def test_high_rejected_from_calling_low_unsafe_pointer_api(self, tmp_path: Path) -> None:
        low_mod = tmp_path / "unsafe_mod.core"
        low_mod.write_text(
            "#LOW\nAction AllocOne Returns Pointer<mut Box>:\n    Pointer<mut Box> P = Allocate(Box)\n    Return P\n",
            encoding="utf-8",
        )
        app = tmp_path / "app.core"
        app.write_text("#HIGH\nImport \"unsafe_mod.core\"\nAction Main:\n    AllocOne()\n", encoding="utf-8")
        with pytest.raises(ModeViolationError):
            compile_file(app)

    def test_circular_and_missing_imports_rejected(self, tmp_path: Path) -> None:
        a = tmp_path / "a.core"
        b = tmp_path / "b.core"
        a.write_text("#HIGH\nImport \"b.core\"\nAction Main:\n    Screen.Write(1)\n", encoding="utf-8")
        b.write_text("#HIGH\nImport \"a.core\"\nAction Helper:\n    Screen.Write(2)\n", encoding="utf-8")
        with pytest.raises(CoreImportError):
            compile_file(a)

        missing = tmp_path / "m.core"
        missing.write_text("#HIGH\nImport \"does_not_exist.core\"\nAction Main:\n    Screen.Write(1)\n", encoding="utf-8")
        with pytest.raises(CoreImportError):
            compile_file(missing)


# ---------------------------------------------------------------------------
# 5. Real Executable NASM x86-64 Backend Verification
# ---------------------------------------------------------------------------


class TestRealNasmBackend:
    def test_nasm_contains_zero_stubs_and_assembles_elf64(self, tmp_path: Path) -> None:
        ex_dir = Path(__file__).resolve().parent.parent / "examples"
        res = compile_file(ex_dir / "everyday_app.core", nasm_format=NasmFormat.ELF64)
        assert "[NASM STUB]" not in res.nasm_code
        assert "[PHASE-1 STUB]" not in res.nasm_code

        nasm_bin = shutil.which("nasm") or str(Path.home() / ".local" / "bin" / "nasm")
        asm_path = tmp_path / "everyday_elf.asm"
        obj_path = tmp_path / "everyday_elf.o"
        asm_path.write_text(res.nasm_code, encoding="utf-8")
        proc = subprocess.run([nasm_bin, "-f", "elf64", str(asm_path), "-o", str(obj_path)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stderr
        assert obj_path.exists()

    @pytest.mark.parametrize("example_name", ["high_hello.core", "low_systems.core", "everyday_app.core"])
    def test_nasm_and_c_backends_produce_identical_output(self, example_name: str) -> None:
        ex_path = Path(__file__).resolve().parent.parent / "examples" / example_name
        p_c = run_file(ex_path, backend="c")
        p_nasm = run_file(ex_path, backend="nasm")
        assert p_c.returncode == 0, p_c.stderr
        assert p_nasm.returncode == 0, p_nasm.stderr
        if example_name == "low_systems.core":
            assert sorted(p_c.stdout.splitlines()) == sorted(p_nasm.stdout.splitlines())
        else:
            assert p_c.stdout == p_nasm.stdout
