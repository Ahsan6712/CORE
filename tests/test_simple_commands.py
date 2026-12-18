"""Tests for all simplified, easy-to-remember CORE commands across #HIGH/#LOW and C/NASM."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import run_source

BACKENDS = ["c", "nasm"]


class TestSimpleCommandsHigh:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_io_conversions_math_text_list_map_json(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Text Name = Ask()\n"
            "    Show(f\"Hi {Name}\")\n"
            "    Box N = Int(\"42\")\n"
            "    Float F = Float(N)\n"
            "    Show(f\"{Str(N)}:{F}\")\n"
            "    Show(Abs(-7))\n"
            "    Show(Sqrt(16.0))\n"
            "    Show(Min(9, 4))\n"
            "    Show(Max(9, 4))\n"
            "    Show(Clamp(15.0, 0.0, 10.0))\n"
            "    Text S = \"  hello,core  \".Trim().Upper()\n"
            "    Show(S.Starts(\"HELLO\"))\n"
            "    Show(S.Ends(\"CORE\"))\n"
            "    Show(S.Has(\"LO\"))\n"
            "    List<Text> Parts = S.Split(\",\")\n"
            "    Show(Join(Parts, \"-\"))\n"
            "    Show(Len(Parts))\n"
            "    List<Box> Nums = [10, 20, 30]\n"
            "    Show(Nums.Has(20))\n"
            "    Box Dropped = Nums.Drop(1)\n"
            "    Show(Dropped)\n"
            "    Show(Nums.Len())\n"
            "    Map<Text, Text> M = ParseJson(\"{\\\"a\\\":\\\"1\\\"}\").Get()\n"
            "    Show(M.Get(\"a\"))\n"
            "    Show(JsonGet(\"{\\\"a\\\":\\\"1\\\"}\", \"a\").Or(\"none\"))\n"
            "    Show(JsonGet(\"{\\\"a\\\":\\\"1\\\"}\", \"missing\").IsEmpty())\n"
            "    Seed(7)\n"
            "    Box R1 = RandInt(1, 100)\n"
            "    Seed(7)\n"
            "    Box R2 = RandInt(1, 100)\n"
            "    Check(R1 Is Equal To R2)\n"
            "    Same(2 + 2, 4)\n"
            "    Box T0 = Now()\n"
            "    Sleep(2)\n"
            "    Check(Now() Is At Least T0)\n"
        )
        proc = run_source(src, backend=backend, stdin_data="Ahsan\n")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "Hi Ahsan",
            "42:42",
            "7",
            "4",
            "4",
            "9",
            "10",
            "True",
            "True",
            "True",
            "HELLO-CORE",
            "2",
            "True",
            "20",
            "2",
            "1",
            "1",
            "True",
        ]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_files_dirs_sys_and_option_result_aliases(self, backend: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("CORE_SIMPLE_ENV", "yes")
        d = tmp_path / "box"
        f = d / "msg.txt"
        src = (
            "#HIGH\n"
            "Action Main:\n"
            f"    Text D = \"{d.as_posix()}\"\n"
            f"    Text F = \"{f.as_posix()}\"\n"
            "    Check(MakeDir(D))\n"
            "    Check(HasDir(D))\n"
            "    WriteFile(F, \"hello\")\n"
            "    AppendFile(F, \" world\")\n"
            "    Check(HasFile(F))\n"
            "    Same(ReadFile(F), \"hello world\")\n"
            "    List<Text> Entries = ListDir(D)\n"
            "    Check(Entries.Has(\"msg.txt\"))\n"
            "    Check(DeleteFile(F))\n"
            "    Option<Box> A = Some(5)\n"
            "    Option<Box> B = None\n"
            "    Check(A.HasValue())\n"
            "    Check(B.IsEmpty())\n"
            "    Same(A.Get(), 5)\n"
            "    Same(B.Or(99), 99)\n"
            "    Result<Box, Text> E = Err(\"bad\")\n"
            "    Same(E.GetErr(), \"bad\")\n"
            "    Same(E.Or(0), 0)\n"
            "    Same(Env(\"CORE_SIMPLE_ENV\").Get(), \"yes\")\n"
            "    Same(Args()[1], \"arg1\")\n"
            "    Same(RunCmd(\"true\"), 0)\n"
            "    Show(\"ok\")\n"
        )
        proc = run_source(src, backend=backend, args=["arg1"])
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "ok"


class TestSimpleCommandsLow:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_low_aliases_alloc_ref_val_sizeof_spawn_wait(self, backend: str) -> None:
        src = (
            "#LOW\n"
            "Action Worker(Box X):\n"
            "    Show(X)\n"
            "Action Main:\n"
            "    Box Local = 10\n"
            "    If True:\n"
            "        Pointer<mut Box> LP = MutRef(Local)\n"
            "        Val(LP) = 25\n"
            "    Same(Local, 25)\n"
            "    Pointer<mut Box> P = Alloc(Box)\n"
            "    Val(P) = 77\n"
            "    Same(Val(P), 77)\n"
            "    Free(P)\n"
            "    Same(SizeOf(Box), 8)\n"
            "    Spawn Worker(12) as W1\n"
            "    Wait W1\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "12"
