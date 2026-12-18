"""Tests for CORE easy-mode ergonomics: default #HIGH, Let/Var, symbol ops, compound assign, one-liners, slicing, Print, Pass, Def."""

from __future__ import annotations

import pytest

from src import compile_source, run_source
from src.frontend.tokens import CoreMode

BACKENDS = ["c", "nasm"]


class TestEasyMode:
    @pytest.mark.parametrize("backend", BACKENDS)
    def test_no_header_let_symbols_compound_and_print(self, backend: str) -> None:
        src = (
            "def double(Box x) returns Box => x * 2\n"
            "Action Main:\n"
            "    let a = 10\n"
            "    var b = 3\n"
            "    a += 5\n"
            "    b *= 2\n"
            "    a %= 4\n"
            "    if a < 10 && b > 5:\n"
            "        print(a, b, double(b))\n"
            "    elif a == 99 || !False:\n"
            "        pass\n"
            "    let s = 'hello world'\n"
            "    show(s[:5], s[6:], s[0:5])\n"
            "    let name = input()\n"
            "    show('hi', name)\n"
        )
        res = compile_source(src)
        assert res.mode == CoreMode.HIGH
        proc = run_source(src, backend=backend, stdin_data="Ahsan\n")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip().splitlines() == [
            "3 6 12",
            "hello world hello",
            "hi Ahsan",
        ]

    @pytest.mark.parametrize("backend", BACKENDS)
    def test_less_than_vs_generic_call_disambiguation(self, backend: str) -> None:
        src = (
            "Action Id<T>(T x) returns T => x\n"
            "let n = 5\n"
            "if n < 10 && n > 1:\n"
            "    show(Id<Box>(n))\n"
        )
        proc = run_source(src, backend=backend)
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.strip() == "5"
