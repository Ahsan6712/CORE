"""CORE Compiler Verification Suite: #HIGH / #LOW Mode, Safety, & Native Execution."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from src import compile_file, compile_source, run_file, run_source
from src.frontend.lexer import Lexer, LexerError
from src.frontend.parser import ModeDirectiveError
from src.frontend.tokens import CallingConvention, CoreMode, TokenType
from src.ir_safety import ir_nodes as ir
from src.ir_safety.lowering import ModeViolationError
from src.ir_safety.ownership_tracker import (
    BorrowConflictError,
    ConcurrencyHazardError,
    DoubleFreeError,
    InvalidFreeError,
    LifetimeEscapeError,
    MemoryLeakError,
    ProtectedRegisterClobberError,
    UndeclaredClobberError,
    UnjoinedWorkerError,
    UseAfterFreeError,
)


# ---------------------------------------------------------------------------
# 1. File-Level #HIGH / #LOW Attribute & Comment Coexistence
# ---------------------------------------------------------------------------


class TestModeAttributes:
    def test_high_and_low_case_insensitive_directives(self) -> None:
        res_high = compile_source("#high\nBox X = 1\n")
        res_low = compile_source("#low\nBox X = 1\n")
        assert res_high.mode == CoreMode.HIGH
        assert res_low.mode == CoreMode.LOW

    def test_hash_comments_coexist_with_mode_attribute(self) -> None:
        src = (
            "#HIGH\n"
            "# This is a normal comment\n"
            "# high level comment with space\n"
            "#highlight should also be a comment\n"
            "Action Main:\n"
            "    Box X = 5  # inline comment\n"
            "    Screen.Write(X)\n"
        )
        res = compile_source(src)
        assert res.mode == CoreMode.HIGH

    def test_missing_mode_attribute_defaults_to_high(self) -> None:
        res = compile_source("Action Main:\n    Box X = 1\n")
        assert res.mode == CoreMode.HIGH

    def test_mid_file_mode_attribute_rejected(self) -> None:
        src = "#HIGH\nAction Main:\n    #LOW\n    Box X = 1\n"
        with pytest.raises(ModeDirectiveError):
            compile_source(src)


# ---------------------------------------------------------------------------
# 2. Lexer & Significant Whitespace
# ---------------------------------------------------------------------------


class TestLexer:
    def test_nested_indent_dedent_and_eof_flush(self) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Box X = 1\n"
            "    If X Is Greater Than 0:\n"
            "        Screen.Write(\"hi\")\n"
        )
        tokens = Lexer(src).tokenize()
        types = [t.type for t in tokens]
        assert types.count(TokenType.INDENT) == 2
        assert types.count(TokenType.DEDENT) == 2
        assert types[-1] == TokenType.EOF

    def test_multi_word_relational_operator_coalescing(self) -> None:
        src = "#HIGH\nIf A Is Greater Than Or Equal To B:\n    Screen.Write(\"yes\")\n"
        tokens = Lexer(src).tokenize()
        assert any(t.type == TokenType.IS_AT_LEAST for t in tokens)

    def test_tab_in_indentation_raises_lexer_error(self) -> None:
        with pytest.raises(LexerError):
            Lexer("#HIGH\nAction Main:\n\tBox X = 1\n").tokenize()

    def test_misaligned_dedent_raises_lexer_error(self) -> None:
        with pytest.raises(LexerError):
            Lexer("#HIGH\nAction Main:\n    Box X = 1\n  Box Y = 2\n").tokenize()


# ---------------------------------------------------------------------------
# 3. #HIGH Mode Safety & #LOW Feature Gating
# ---------------------------------------------------------------------------


class TestHighMode:
    def test_checked_arith_and_text_ops_in_high_mode(self) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Box A = 10 + 5\n"
            "    Text Msg = \"Hi \" + \"CORE\"\n"
            "    Box L = Text.Length(Msg)\n"
            "    Text Ch = Msg[0]\n"
            "    Screen.Write(Ch)\n"
        )
        res = compile_source(src)
        main_fn = next(f for f in res.ir_module.functions if f.name == "Main")
        assert any(isinstance(i, ir.IRCheckedArith) and i.overflow_checked for i in main_fn.instructions)
        assert any(isinstance(i, ir.IRTextConcat) for i in main_fn.instructions)
        assert any(isinstance(i, ir.IRTextLen) for i in main_fn.instructions)
        assert any(isinstance(i, ir.IRBoundsCheck) for i in main_fn.instructions)

    @pytest.mark.parametrize(
        "low_snippet",
        [
            "Pointer<Box> P = AddressOf(X)\n",
            "Pointer<mut Box> P = Allocate(Box)\n",
            "Box S = ByteSizeOf(Box)\n",
            "Box R = X BitAnd 1\n",
            "Insert \"nop\"\n",
            "CallExternal \"libc\" Function \"puts\" With (\"hi\")\n",
            "Byte B = 1\n",
        ],
    )
    def test_low_features_rejected_in_high_mode(self, low_snippet: str) -> None:
        src = f"#HIGH\nAction Main:\n    Box X = 1\n    {low_snippet}"
        with pytest.raises(ModeViolationError):
            compile_source(src)

    def test_cstruct_rejected_in_high_mode(self) -> None:
        src = "#HIGH\nCStruct Pair:\n    Box A\n"
        with pytest.raises(ModeViolationError):
            compile_source(src)


# ---------------------------------------------------------------------------
# 4. #LOW Mode: Borrows, Lifetimes, Manual Heap Memory, Concurrency, Asm, FFI
# ---------------------------------------------------------------------------


class TestLowModeSafety:
    def test_unchecked_arith_in_low_mode(self) -> None:
        src = "#LOW\nAction Main:\n    Box X = 1 + 2\n"
        res = compile_source(src)
        main_fn = next(f for f in res.ir_module.functions if f.name == "Main")
        arith = [i for i in main_fn.instructions if isinstance(i, ir.IRCheckedArith)]
        assert arith and all(not a.overflow_checked for a in arith)

    def test_mutation_while_shared_borrowed_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Box Counter = 10\n"
            "    Pointer<Box> P1 = AddressOf(Counter)\n"
            "    Counter = 20\n"
        )
        with pytest.raises(BorrowConflictError):
            compile_source(src)

    def test_inner_scope_pointer_escape_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Box Outer = 1\n"
            "    Pointer<Box> OuterPtr = AddressOf(Outer)\n"
            "    If True:\n"
            "        Box Inner = 99\n"
            "        Pointer<Box> InnerPtr = AddressOf(Inner)\n"
            "        OuterPtr = InnerPtr\n"
        )
        with pytest.raises(LifetimeEscapeError):
            compile_source(src)

    def test_heap_leak_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Pointer<mut Box> Buf = AllocateArray(Box, 4)\n"
            "    Buf[0] = 1\n"
        )
        with pytest.raises(MemoryLeakError):
            compile_source(src)

    def test_double_free_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Free(P)\n"
            "    Free(P)\n"
        )
        with pytest.raises(DoubleFreeError):
            compile_source(src)

    def test_use_after_free_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Pointer<mut Box> P = Allocate(Box)\n"
            "    Free(P)\n"
            "    Deref(P) = 42\n"
        )
        with pytest.raises(UseAfterFreeError):
            compile_source(src)

    def test_free_stack_pointer_rejected(self) -> None:
        src = (
            "#LOW\n"
            "Action Main:\n"
            "    Box X = 5\n"
            "    Pointer<mut Box> P = AddressOfMut(X)\n"
            "    Free(P)\n"
        )
        with pytest.raises(InvalidFreeError):
            compile_source(src)

    def test_heap_ownership_transfer_via_return_allowed(self) -> None:
        src = (
            "#LOW\n"
            "Action MakeBuf Returns Pointer<mut Box>:\n"
            "    Pointer<mut Box> Buf = AllocateArray(Box, 2)\n"
            "    Buf[0] = 7\n"
            "    Return Buf\n"
        )
        res = compile_source(src)
        assert "MakeBuf" in res.verification.verified_functions

    def test_missing_join_and_concurrent_mut_hazard_rejected(self) -> None:
        src_unjoined = (
            "#LOW\n"
            "Action Ping:\n"
            "    Screen.Write(\"ping\")\n"
            "Action Main:\n"
            "    Start Action Ping as W1\n"
        )
        with pytest.raises(UnjoinedWorkerError):
            compile_source(src_unjoined)

        src_hazard = (
            "#LOW\n"
            "Action MutTask(Pointer<mut Box> Target):\n"
            "    Deref(Target) = 42\n"
            "Action Main:\n"
            "    Box SharedVal = 0\n"
            "    Start Action MutTask(AddressOfMut(SharedVal)) as W1\n"
            "    Start Action MutTask(AddressOfMut(SharedVal)) as W2\n"
            "    Join W1\n"
            "    Join W2\n"
        )
        with pytest.raises(ConcurrencyHazardError):
            compile_source(src_hazard)

    def test_asm_clobbers_x86_and_arm64(self) -> None:
        with pytest.raises(ProtectedRegisterClobberError):
            compile_source("#LOW\nAction Main:\n    Insert \"mov rsp, 0\"\n")
        with pytest.raises(ProtectedRegisterClobberError):
            compile_source("#LOW\nAction Main:\n    Insert \"mov sp, x0\"\n")
        with pytest.raises(UndeclaredClobberError):
            compile_source("#LOW\nAction Main:\n    Insert \"mov rbx, 1\"\n")
        with pytest.raises(UndeclaredClobberError):
            compile_source("#LOW\nAction Main:\n    Insert \"mov x19, #1\"\n")

        res = compile_source("#LOW\nAction Main:\n    Insert \"mov r12d, 7\" Clobbers [\"r12\"]\n")
        assert list(res.verification.resolved_asm_clobbers.values()) == [("r12",)]

    def test_cstruct_and_cunion_alignment_and_ffi_conventions(self) -> None:
        src = (
            "#LOW\n"
            "CStruct PaddedPacket:\n"
            "    Int8 Tag\n"
            "    Int64 Payload\n"
            "    Int8 Footer\n"
            "CUnion Overlay:\n"
            "    Int32 Half\n"
            "    Int64 Full\n"
            "Action Main:\n"
            "    CallExternal \"libc\" Function \"puts\" Convention cdecl With (\"a\")\n"
            "    CallExternal \"kernel32\" Function \"Sleep\" Convention stdcall With (10)\n"
            "    CallExternal \"sys\" Function \"FastCall\" Convention fastcall With (1, 2)\n"
        )
        res = compile_source(src)
        pkt = res.ir_module.structs["PaddedPacket"]
        assert pkt.byte_size == 24
        assert pkt.alignment == 8
        uni = res.ir_module.unions["Overlay"]
        assert uni.byte_size == 8
        main_fn = next(f for f in res.ir_module.functions if f.name == "Main")
        calls = [i for i in main_fn.instructions if isinstance(i, ir.IRCallExternal)]
        assert [c.convention for c in calls] == [
            CallingConvention.CDECL,
            CallingConvention.STDCALL,
            CallingConvention.FASTCALL,
        ]


# ---------------------------------------------------------------------------
# 5. Live Native Execution Tests (C11 + Clang -O3) & corec CLI
# ---------------------------------------------------------------------------


class TestNativeExecution:
    def test_run_high_hello_example(self) -> None:
        ex_path = Path(__file__).resolve().parent.parent / "examples" / "high_hello.core"
        proc = run_file(ex_path)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == [
            "Hello, CORE!",
            "12",
            "H",
            "Total exceeds 40",
            "0",
            "1",
            "2",
            "2",
            "1",
        ]

    def test_run_low_systems_example(self) -> None:
        ex_path = Path(__file__).resolve().parent.parent / "examples" / "low_systems.core"
        proc = run_file(ex_path)
        assert proc.returncode == 0, proc.stderr
        lines = proc.stdout.splitlines()
        assert lines[:4] == ["16", "300", "12", "7"]
        assert "Worker pulse executed" in lines
        assert "FFI bridge ready" in lines

    def test_high_mode_runtime_overflow_trap(self) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Box MaxVal = 9223372036854775807\n"
            "    Box Boom = MaxVal + 1\n"
            "    Screen.Write(Boom)\n"
        )
        proc = run_source(src)
        assert proc.returncode != 0
        assert "overflow" in proc.stderr.lower()

    def test_high_mode_runtime_bounds_trap(self) -> None:
        src = (
            "#HIGH\n"
            "Action Main:\n"
            "    Text S = \"abc\"\n"
            "    Text Bad = S[99]\n"
            "    Screen.Write(Bad)\n"
        )
        proc = run_source(src)
        assert proc.returncode != 0
        assert "bounds" in proc.stderr.lower()

    def test_corec_cli_check_and_run(self) -> None:
        root = Path(__file__).resolve().parent.parent
        corec_bin = str(Path(sys.executable).parent / "corec")
        proc_check = subprocess.run(
            [corec_bin, "check", "examples/high_hello.core"],
            cwd=root,
            capture_output=True,
            text=True,
        )
        assert proc_check.returncode == 0
        assert "[#HIGH]" in proc_check.stdout

        proc_run = subprocess.run(
            [corec_bin, "run", "examples/low_systems.core"],
            cwd=root,
            capture_output=True,
            text=True,
        )
        assert proc_run.returncode == 0
        assert "300" in proc_run.stdout
