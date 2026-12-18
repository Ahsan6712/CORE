"""Comprehensive Wave 3 (Tooling) & Wave 4 (Generics, Contracts, Try, Lambdas, Chaining) tests."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from src import compile_source, run_source
from src.cli import main as cli_main
from src.frontend.tokens import CoreCompilerError, CoreMode
from src.ir_safety.ownership_tracker import MemoryLeakError
from src.tooling import CoreRepl, format_core_source, init_project, run_core_tests

BACKENDS = ["c", "nasm"]


class TestWave4ChainingAndTry:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_method_chaining_on_text_json_sys_and_records(self, backend: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CORE_CHAIN_ENV", "chain_ok")
        src = (
            "#HIGH\n"
            "Record Builder:\n"
            "    Box Value\n"
            "    Action Add(Box D) Returns Builder:\n"
            "        Return Builder(Self.Value + D)\n"
            "    Action Get Returns Box:\n"
            "        Return Self.Value\n"
            "Action Main:\n"
            "    List<Text> Parts = \"  core,rust,python  \".Trim().Upper().Split(\",\")\n"
            "    Screen.Write(Text.Join(Parts, \"-\"))\n"
            "    Screen.Write(Json.Get(\"{\\\"k\\\":\\\"v\\\"}\", \"k\").Unwrap())\n"
            "    Screen.Write(Sys.Env(\"CORE_CHAIN_ENV\").Unwrap())\n"
            "    Box Final = Builder(10).Add(5).Add(7).Get()\n"
            "    Screen.Write(Final)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == ["CORE-RUST-PYTHON", "v", "chain_ok", "22"]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_try_on_result_and_option(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action CheckPos(Box X) Returns Result<Box, Text>:\n"
            "    If X Is At Most 0:\n"
            "        Return Err(\"non-positive\")\n"
            "    Return Ok(X)\n"
            "Action AddPos(Box A, Box B) Returns Result<Box, Text>:\n"
            "    Box X = Try CheckPos(A)\n"
            "    Box Y = Try CheckPos(B)\n"
            "    Return Ok(X + Y)\n"
            "Action MaybeDouble(Option<Box> V) Returns Option<Box>:\n"
            "    Box N = Try V\n"
            "    Return Some(N * 2)\n"
            "Action Main:\n"
            "    Screen.Write(AddPos(3, 4).Unwrap())\n"
            "    Screen.Write(AddPos(3, -1).UnwrapErr())\n"
            "    Screen.Write(MaybeDouble(Some(9)).Unwrap())\n"
            "    Option<Box> Empty = None\n"
            "    Screen.Write(MaybeDouble(Empty).IsNone())\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == ["7", "non-positive", "18", "True"]

    def test_try_incompatible_return_type_and_low_leak_rejected(self) -> None:
        bad_ret = (
            "#HIGH\n"
            "Action Helper Returns Result<Box, Text>:\n"
            "    Return Err(\"bad\")\n"
            "Action Main Returns Box:\n"
            "    Box V = Try Helper()\n"
            "    Return V\n"
        )
        with pytest.raises(CoreCompilerError, match="Result"):
            compile_source(bad_ret)

        leak_src = (
            "#LOW\n"
            "Action Helper Returns Result<Box, Text>:\n"
            "    Return Err(\"oops\")\n"
            "Action Run Returns Result<Box, Text>:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Box V = Try Helper()\n"
            "    Free(P)\n"
            "    Return Ok(V)\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(leak_src)


class TestWave4GenericsAndContracts:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_generic_action_record_choice_high_and_low(self, backend: str) -> None:
        for mode in ("#HIGH", "#LOW"):
            src = (
                f"{mode}\n"
                "Record Pair<A, B>:\n"
                "    A First\n"
                "    B Second\n"
                "    Action GetFirst Returns A:\n"
                "        Return Self.First\n"
                "Choice Either<L, R>:\n"
                "    Left(L Val)\n"
                "    Right(R Val)\n"
                "Action Identity<T>(T X) Returns T:\n"
                "    Return X\n"
                "Action Main:\n"
                "    Box N = Identity(42)\n"
                "    Text S = Identity<Text>(\"hi\")\n"
                "    Pair<Text, Box> P = Pair(\"age\", 30)\n"
                "    Either<Box, Text> E = Either<Box, Text>.Right(\"ok\")\n"
                "    Match E:\n"
                "        Case Either.Left(L):\n"
                "            Screen.Write(L)\n"
                "        Case Either.Right(R):\n"
                "            Screen.Write(f\"{N}:{S}:{P.GetFirst()}:{P.Second}:{R}\")\n"
            )
            proc = run_source(src, backend=backend)
            assert proc.returncode == 0, proc.stderr
            assert proc.stdout.strip() == "42:hi:age:30:ok"

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_contracts_and_bounded_generics(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Contract Printable:\n"
            "    Action Label Returns Text\n"
            "Record Item Follows Printable:\n"
            "    Text Name\n"
            "    Action Label Returns Text:\n"
            "        Return f\"[{Self.Name}]\"\n"
            "Action Render<T Follows Printable>(T X) Returns Text:\n"
            "    Return X.Label()\n"
            "Action Main:\n"
            "    Item I = Item(\"CORE\")\n"
            "    Screen.Write(Render(I))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "[CORE]"

    def test_contract_missing_method_and_bound_violation_rejected(self) -> None:
        missing_method = (
            "#HIGH\n"
            "Contract Printable:\n"
            "    Action Label Returns Text\n"
            "Record Bad Follows Printable:\n"
            "    Box X\n"
            "Action Main:\n"
            "    Bad B = Bad(1)\n"
        )
        with pytest.raises(CoreCompilerError, match="does not implement"):
            compile_source(missing_method)

        bad_bound = (
            "#HIGH\n"
            "Contract Printable:\n"
            "    Action Label Returns Text\n"
            "Record Plain:\n"
            "    Box X\n"
            "Action Render<T Follows Printable>(T X) Returns Text:\n"
            "    Return X.Label()\n"
            "Action Main:\n"
            "    Plain P = Plain(1)\n"
            "    Screen.Write(Render(P))\n"
        )
        with pytest.raises(CoreCompilerError, match="does not satisfy Contract bound"):
            compile_source(bad_bound)


class TestWave4LambdasAndCombinators:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_lambdas_capture_and_list_combinators(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action IsEven(Box X) Returns Truth:\n"
            "    Return (X % 2) Is Equal To 0\n"
            "Action Main:\n"
            "    Box Factor = 3\n"
            "    List<Box> Nums = [1, 2, 3, 4]\n"
            "    List<Box> Evens = Nums.Filter(IsEven)\n"
            "    List<Box> Scaled = Evens.Map(Fn(Box X) => X * Factor)\n"
            "    Box Sum = Scaled.Reduce(0, Fn(Acc, X) => Acc + X)\n"
            "    Screen.Write(Sum)\n"
            "    Screen.Write(Nums.Any(Fn(X) => X Is Equal To 3))\n"
            "    Screen.Write(Nums.All(Fn(X) => X Is Greater Than 0))\n"
            "    Screen.Write(Nums.All(Fn(X) => X Is Greater Than 2))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == ["18", "True", "True", "False"]


class TestWave3Tooling:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_embedded_test_runner_pass_fail_and_filter(self, backend: str, tmp_path: Path) -> None:
        test_file = tmp_path / "suite.core"
        test_file.write_text(
            "#HIGH\n"
            "Test \"alpha passes\":\n"
            "    AssertEqual(2 + 3, 5)\n"
            "    Assert(True)\n"
            "Test \"beta fails\":\n"
            "    AssertEqual(1, 2)\n",
            encoding="utf-8",
        )
        buf_all = io.StringIO()
        passed, failed = run_core_tests(test_file, backend=backend, out_stream=buf_all)
        assert (passed, failed) == (1, 1)
        assert "alpha passes ... ok" in buf_all.getvalue()
        assert "beta fails ... FAILED" in buf_all.getvalue()

        buf_filt = io.StringIO()
        passed_f, failed_f = run_core_tests(test_file, backend=backend, filter_substr="alpha", out_stream=buf_filt)
        assert (passed_f, failed_f) == (1, 0)

    def test_init_project_fmt_and_cli_manifest_commands(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        proj = tmp_path / "my_app"
        init_project(proj, name="my_app", mode="HIGH")
        assert (proj / "core.toml").is_file()
        assert (proj / "src" / "main.core").is_file()

        monkeypatch.chdir(proj)
        assert cli_main(["check"]) == 0
        assert cli_main(["run"]) == 0
        assert cli_main(["test"]) == 0

        messy = "#high\n\nAction Main:   \n  Box X = 1\n\n\n  Screen.Write(X)\n"
        formatted = format_core_source(messy)
        assert formatted == "#HIGH\n\nAction Main:\n    Box X = 1\n\n    Screen.Write(X)\n"
        assert cli_main(["fmt", "--check"]) == 0

    def test_repl_stateful_turns_and_error_recovery(self) -> None:
        repl = CoreRepl(mode=CoreMode.HIGH, backend="c")
        cont, out1 = repl.eval_snippet("Box X = 10")
        assert cont and out1 == ""
        cont, out2 = repl.eval_snippet("X + 5")
        assert cont and out2 == "15"
        cont, out3 = repl.eval_snippet("Box Bad = \"nope\"")
        assert cont and "error[" in out3
        cont, out4 = repl.eval_snippet("X * 2")
        assert cont and out4 == "20"
        cont, out5 = repl.eval_snippet(":quit")
        assert not cont and out5 == ""
