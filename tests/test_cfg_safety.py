"""CFG Branch- & Loop-Aware Ownership, Heap, Worker, and Ergonomic Alias Tests."""

from __future__ import annotations

import pytest

from src import compile_source, run_source
from src.ir_safety.ownership_tracker import (
    DoubleFreeError,
    MemoryLeakError,
    UnjoinedWorkerError,
    UseAfterFreeError,
)

BACKENDS = ["c", "nasm"]


# ---------------------------------------------------------------------------
# 1. Branch-Balanced Heap Frees & Early-Return Paths
# ---------------------------------------------------------------------------


class TestCFGHeapBranching:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_free_in_both_if_and_else_branches_allowed_and_runs(self, backend: str) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Pointer<mut Box> Buf = Allocate(Box)\n"
            "    Deref(Buf) = 42\n"
            "    If Deref(Buf) Is Greater Than 10:\n"
            "        Screen.Write(Deref(Buf))\n"
            "        Free(Buf)\n"
            "    Else:\n"
            "        Free(Buf)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "42"

    def test_free_across_if_otherwise_else_allowed(self) -> None:
        src = (
            "#LOW\n"
            "Action Check(Box Mode) Returns Box:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Deref(P) = Mode\n"
            "    If Mode Is Equal To 1:\n"
            "        Free(P)\n"
            "        Return 1\n"
            "    Otherwise If Mode Is Equal To 2:\n"
            "        Free(P)\n"
            "        Return 2\n"
            "    Else:\n"
            "        Free(P)\n"
            "        Return 0\n"
        )
        res = compile_source(src)
        assert "Check" in res.verification.verified_functions

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_early_return_frees_and_fallthrough_uses_and_frees_runs(self, backend: str) -> None:
        src = (
            "#LOW\n"
            "Action Process(Box Flag) Returns Box:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Deref(P) = 99\n"
            "    If Flag Is Equal To 1:\n"
            "        Free(P)\n"
            "        Return -1\n"
            "    Box Val = Deref(P)\n"
            "    Free(P)\n"
            "    Return Val\n"
            "Action Main:\n"
            "    Screen.Write(Process(1))\n"
            "    Screen.Write(Process(0))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == ["-1", "99"]

    def test_conditional_leak_if_without_else_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad(Truth Cond):\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    If Cond:\n"
            "        Free(P)\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(src)

    def test_conditional_leak_if_frees_else_does_not_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad(Truth Cond):\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    If Cond:\n"
            "        Free(P)\n"
            "    Else:\n"
            "        Deref(P) = 5\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(src)

    def test_use_after_conditional_free_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad(Truth Cond):\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    If Cond:\n"
            "        Free(P)\n"
            "    Deref(P) = 7\n"
            "    Free(P)\n"
        )
        with pytest.raises(UseAfterFreeError):
            compile_source(src)

    def test_double_free_after_conditional_free_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad(Truth Cond):\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    If Cond:\n"
            "        Free(P)\n"
            "    Free(P)\n"
        )
        with pytest.raises(DoubleFreeError):
            compile_source(src)


# ---------------------------------------------------------------------------
# 2. Loop Back-Edge Verification & Pointer Reallocation
# ---------------------------------------------------------------------------


class TestCFGHeapLoops:
    def test_loop_times_double_free_of_outer_pointer_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Loop 3 Times:\n"
            "        Free(P)\n"
        )
        with pytest.raises(DoubleFreeError):
            compile_source(src)

    def test_while_loop_double_free_of_outer_pointer_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Bad:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Box N = 2\n"
            "    While N Is Greater Than 0:\n"
            "        Free(P)\n"
            "        N = N - 1\n"
        )
        with pytest.raises(DoubleFreeError):
            compile_source(src)

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_per_iteration_alloc_and_free_in_loops_allowed_and_runs(self, backend: str) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Box Sum = 0\n"
            "    Loop 3 Times as i:\n"
            "        Pointer<mut Box> Tmp = Allocate(Box)\n"
            "        Deref(Tmp) = i + 1\n"
            "        Sum = Sum + Deref(Tmp)\n"
            "        Free(Tmp)\n"
            "    Box K = 2\n"
            "    While K Is Greater Than 0:\n"
            "        Pointer<mut Box> Tmp2 = Allocate(Box)\n"
            "        Deref(Tmp2) = 10\n"
            "        Sum = Sum + Deref(Tmp2)\n"
            "        Free(Tmp2)\n"
            "        K = K - 1\n"
            "    Screen.Write(Sum)\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "26"

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_overwrite_unfreed_heap_pointer_rejected_and_realloc_after_free_allowed(self, backend: str) -> None:
        bad = (
            "#LOW\n"
            "Action Bad:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    P = Allocate(Box)\n"
            "    Free(P)\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(bad)

        good = (
            "#LOW\n"
            "Action Main:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Deref(P) = 11\n"
            "    Free(P)\n"
            "    P = Allocate(Box)\n"
            "    Deref(P) = 22\n"
            "    Screen.Write(Deref(P))\n"
            "    Free(P)\n"
        )
        proc = run_source(good, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "22"


# ---------------------------------------------------------------------------
# 3. Branch-Aware Workers, Disjoint Borrows & Ergonomic Aliases
# ---------------------------------------------------------------------------


class TestCFGWorkersAndAliases:
    def test_branch_asymmetric_worker_join_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Ping:\n"
            "    Screen.Write(\"ping\")\n"
            "Action Bad(Truth Cond):\n"
            "    Start Action Ping as W1\n"
            "    If Cond:\n"
            "        Join W1\n"
        )
        with pytest.raises(UnjoinedWorkerError):
            compile_source(src)

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_balanced_worker_join_in_if_and_else_allowed_and_runs(self, backend: str) -> None:
        src = (
            "#LOW\n"
            "Action Ping:\n"
            "    Screen.Write(\"ping\")\n"
            "Action Main:\n"
            "    Start Action Ping as W1\n"
            "    If True:\n"
            "        Join W1\n"
            "    Else:\n"
            "        Join W1\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "ping"

    def test_disjoint_if_else_mut_borrows_allowed(self) -> None:
        src = (
            "#LOW\n"
            "Action Test(Truth Cond):\n"
            "    Box X = 1\n"
            "    If Cond:\n"
            "        Pointer<mut Box> P1 = AddressOfMut(X)\n"
            "        Deref(P1) = 10\n"
            "    Else:\n"
            "        Pointer<mut Box> P2 = AddressOfMut(X)\n"
            "        Deref(P2) = 20\n"
        )
        res = compile_source(src)
        assert "Test" in res.verification.verified_functions

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_float64_and_screen_read_aliases_run(self, backend: str) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Float64 Rate = 2.5\n"
            "    Text Name = Screen.Read(\"Who: \")\n"
            "    Screen.Write(Name)\n"
            "    Screen.Write(Rate * 2.0)\n"
        )
        proc = run_source(src, backend=backend, stdin_data="CORE\n")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout == "Who: CORE\n5\n"
