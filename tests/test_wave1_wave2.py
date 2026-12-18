"""Comprehensive Wave 1 (Language Core) and Wave 2 (Stdlib) tests on C and NASM backends."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from src import compile_source, run_source
from src.frontend.diagnostics import format_diagnostic
from src.frontend.tokens import CoreCompilerError
from src.ir_safety.ownership_tracker import MemoryLeakError

BACKENDS = ["c", "nasm"]


class TestWave1RecordsChoicesMatch:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_record_fields_and_methods_high_and_low(self, backend: str) -> None:
        for mode in ("#HIGH", "#LOW"):
            src = (
                f"{mode}\n"
                "Record Counter:\n"
                "    Box Value\n"
                "    Action Add(Box Delta):\n"
                "        Self.Value = Self.Value + Delta\n"
                "    Action Get Returns Box:\n"
                "        Return Self.Value\n"
                "Action Main:\n"
                "    Counter C = Counter(10)\n"
                "    C.Add(5)\n"
                "    C.Value = C.Value + 2\n"
                "    Screen.Write(C.Get())\n"
            )
            proc = run_source(src, backend=backend)
            assert proc.returncode == 0, proc.stderr
            assert proc.stdout.strip() == "17"

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_choice_and_exhaustive_match(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Choice Msg:\n"
            "    Quit\n"
            "    Echo(Text Body)\n"
            "    Move(Box X, Box Y)\n"
            "Action Handle(Msg M) Returns Text:\n"
            "    Match M:\n"
            "        Case Msg.Quit:\n"
            "            Return \"quit\"\n"
            "        Case Msg.Echo(Body):\n"
            "            Return Body\n"
            "        Case Msg.Move(X, Y):\n"
            "            Return f\"{X},{Y}\"\n"
            "Action Main:\n"
            "    Screen.Write(Handle(Msg.Quit))\n"
            "    Screen.Write(Handle(Msg.Echo(\"hi\")))\n"
            "    Screen.Write(Handle(Msg.Move(3, 4)))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == ["quit", "hi", "3,4"]

    def test_non_exhaustive_match_rejected(self) -> None:
        src = (
            "#HIGH\n"
            "Choice Light:\n"
            "    Red\n"
            "    Green\n"
            "Action Main:\n"
            "    Light L = Light.Red\n"
            "    Match L:\n"
            "        Case Light.Red:\n"
            "            Screen.Write(\"stop\")\n"
        )
        with pytest.raises(CoreCompilerError, match="Non-exhaustive"):
            compile_source(src)


class TestWave1OptionResultAndDiagnostics:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_option_and_result_methods_and_match(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Option<Box> A = Some(42)\n"
            "    Option<Box> B = None\n"
            "    Screen.Write(A.IsSome())\n"
            "    Screen.Write(B.IsNone())\n"
            "    Screen.Write(A.Unwrap())\n"
            "    Screen.Write(B.UnwrapOr(99))\n"
            "    Match A:\n"
            "        Case Some(V):\n"
            "            Screen.Write(V)\n"
            "        Case None:\n"
            "            Screen.Write(0)\n"
            "    Result<Box, Text> R1 = Ok(7)\n"
            "    Result<Box, Text> R2 = Err(\"boom\")\n"
            "    Screen.Write(R1.IsOk())\n"
            "    Screen.Write(R2.IsErr())\n"
            "    Screen.Write(R1.Unwrap())\n"
            "    Screen.Write(R2.UnwrapErr())\n"
            "    Screen.Write(R2.UnwrapOr(-1))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "True",
            "True",
            "42",
            "99",
            "42",
            "True",
            "True",
            "7",
            "boom",
            "-1",
        ]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_option_none_unwrap_panics(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Option<Box> X = None\n"
            "    Screen.Write(X.Unwrap())\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode != 0
        assert "None" in proc.stderr

    def test_format_diagnostic_pretty_output(self) -> None:
        src = "#HIGH\nAction Main:\n    Box X = \"oops\"\n"
        with pytest.raises(CoreCompilerError) as exc_info:
            compile_source(src)
        rendered = format_diagnostic(exc_info.value, source_text=src)
        assert "error[" in rendered
        assert "-->" in rendered
        assert "^" in rendered


class TestWave1ForInBreakContinueAndFString:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_for_in_range_list_array_text_break_continue(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Box Total = 0\n"
            "    For I in Range(1, 10):\n"
            "        If I Is Equal To 2:\n"
            "            Continue\n"
            "        If I Is Equal To 5:\n"
            "            Break\n"
            "        Total = Total + I\n"
            "    Screen.Write(Total)\n"
            "    List<Text> Names = [\"a\", \"b\", \"c\"]\n"
            "    For N in Names:\n"
            "        Screen.Write(N)\n"
            "    Array<Box, 3> Nums = [10, 20, 30]\n"
            "    Box ArrSum = 0\n"
            "    For X in Nums:\n"
            "        ArrSum = ArrSum + X\n"
            "    Screen.Write(ArrSum)\n"
            "    For Ch in \"hi\":\n"
            "        Screen.Write(Ch)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == ["8", "a", "b", "c", "60", "h", "i"]

    def test_low_mode_leak_on_break_rejected_and_freed_allowed(self) -> None:
        leak_src = (
            "#LOW\n"
            "Action Main:\n"
            "    For I in Range(0, 3):\n"
            "        Pointer<mut Box> P = Allocate(Box)\n"
            "        Deref(P) = I\n"
            "        If I Is Equal To 1:\n"
            "            Break\n"
            "        Free(P)\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(leak_src)

        safe_src = (
            "#LOW\n"
            "Action Main:\n"
            "    For I in Range(0, 3):\n"
            "        Pointer<mut Box> P = Allocate(Box)\n"
            "        Deref(P) = I\n"
            "        If I Is Equal To 1:\n"
            "            Free(P)\n"
            "            Break\n"
            "        Free(P)\n"
        )
        proc = run_source(safe_src, backend="c")
        assert proc.returncode == 0, proc.stderr

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_fstring_and_literal_string(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Box X = 5\n"
            "    Float Y = 2.5\n"
            "    Truth OkFlag = True\n"
            "    Screen.Write(f\"x={X} sum={X + 2} y={Y} ok={OkFlag}\")\n"
            "    Screen.Write(\"literal {X} stays literal\")\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "x=5 sum=7 y=2.5 ok=True",
            "literal {X} stays literal",
        ]


class TestWave2Stdlib:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_math_text_list_map_json_random_time(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Screen.Write(Math.Abs(-12))\n"
            "    Screen.Write(Math.Min(8, 3))\n"
            "    Screen.Write(Math.Max(8, 3))\n"
            "    Screen.Write(Math.Sqrt(25.0))\n"
            "    Screen.Write(Math.Pow(2.0, 3.0))\n"
            "    Screen.Write(Math.Clamp(15.0, 0.0, 10.0))\n"
            "    Text T = Text.Trim(\"  Hello World  \")\n"
            "    Screen.Write(Text.Upper(T))\n"
            "    Screen.Write(Text.Lower(T))\n"
            "    Screen.Write(Text.Replace(T, \"World\", \"CORE\"))\n"
            "    Screen.Write(Text.StartsWith(T, \"Hello\"))\n"
            "    Screen.Write(Text.EndsWith(T, \"World\"))\n"
            "    Screen.Write(Text.Find(T, \"World\"))\n"
            "    List<Text> Parts = Text.Split(\"a,b,c\", \",\")\n"
            "    Screen.Write(Text.Join(Parts, \"-\"))\n"
            "    List<Box> Nums = [30, 10, 20]\n"
            "    Screen.Write(Nums.Contains(10))\n"
            "    Nums.Sort()\n"
            "    Nums.Reverse()\n"
            "    Box Removed = Nums.RemoveAt(1)\n"
            "    Screen.Write(Removed)\n"
            "    Screen.Write(Nums.Length())\n"
            "    Nums.Clear()\n"
            "    Screen.Write(Nums.Length())\n"
            "    Map<Text, Text> M = {\"k\": \"v\"}\n"
            "    List<Text> Ks = M.Keys()\n"
            "    Screen.Write(Ks.Length())\n"
            "    M.Clear()\n"
            "    Screen.Write(M.Length())\n"
            "    Result<Map<Text, Text>, Text> JR = Json.ParseObject(\"{\\\"a\\\":\\\"1\\\"}\")\n"
            "    Screen.Write(JR.IsOk())\n"
            "    Option<Text> JOpt = Json.Get(\"{\\\"a\\\":\\\"1\\\"}\", \"a\")\n"
            "    Screen.Write(JOpt.Unwrap())\n"
            "    Option<Text> JMiss = Json.Get(\"{\\\"a\\\":\\\"1\\\"}\", \"missing\")\n"
            "    Screen.Write(JMiss.IsNone())\n"
            "    Random.Seed(123)\n"
            "    Box R1 = Random.Int(1, 1000)\n"
            "    Random.Seed(123)\n"
            "    Box R2 = Random.Int(1, 1000)\n"
            "    Screen.Write(R1 Is Equal To R2)\n"
            "    Box T0 = Time.NowMs()\n"
            "    Time.SleepMs(5)\n"
            "    Box T1 = Time.NowMs()\n"
            "    Screen.Write(T1 Is At Least T0)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "12",
            "3",
            "8",
            "5",
            "8",
            "10",
            "HELLO WORLD",
            "hello world",
            "Hello CORE",
            "True",
            "True",
            "6",
            "a-b-c",
            "True",
            "20",
            "2",
            "0",
            "1",
            "0",
            "True",
            "1",
            "True",
            "True",
            "True",
        ]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_sys_and_dir_stdlib(self, backend: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CORE_TEST_ENV", "hello_env")
        sub_dir = tmp_path / "sub"
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    List<Text> Args = Sys.Args()\n"
            "    Screen.Write(Args.Length())\n"
            "    Screen.Write(Args[1])\n"
            "    Option<Text> EnvFound = Sys.Env(\"CORE_TEST_ENV\")\n"
            "    Screen.Write(EnvFound.Unwrap())\n"
            "    Option<Text> EnvMiss = Sys.Env(\"CORE_DEFINITELY_MISSING_XYZ\")\n"
            "    Screen.Write(EnvMiss.IsNone())\n"
            "    Screen.Write(Sys.Exec(\"true\"))\n"
            f"    Text D = \"{sub_dir.as_posix()}\"\n"
            "    Screen.Write(Dir.Exists(D))\n"
            "    Screen.Write(Dir.Create(D))\n"
            "    Screen.Write(Dir.Exists(D))\n"
            f"    File.Write(\"{(sub_dir / 'note.txt').as_posix()}\", \"ok\")\n"
            "    List<Text> Entries = Dir.List(D)\n"
            "    Screen.Write(Entries.Contains(\"note.txt\"))\n"
        )
        proc = run_source(src, backend=backend, args=["arg_one"])
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "2",
            "arg_one",
            "hello_env",
            "True",
            "0",
            "False",
            "True",
            "True",
            "True",
        ]
