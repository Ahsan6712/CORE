"""Interactive native-compiled REPL (`corec repl`) for CORE."""

from __future__ import annotations

import sys
from typing import TextIO

from src import BackendKind, compile_source, run_source
from src.frontend import ast_nodes as ast
from src.frontend.diagnostics import format_diagnostic
from src.frontend.lexer import Lexer
from src.frontend.parser import Parser
from src.frontend.tokens import CoreCompilerError, CoreMode

_REPL_SENTINEL = "__CORE_REPL_MARK__"


class CoreRepl:
    """Stateful CORE interactive evaluator compiling turns to native binaries."""

    def __init__(self, mode: CoreMode = CoreMode.HIGH, backend: BackendKind = "c") -> None:
        self.mode = mode
        self.backend: BackendKind = backend
        self.declarations: list[str] = []
        self.statements: list[str] = []

    def _build_program(self, decls: list[str], stmts: list[str], *, wrap_expr: str | None = None) -> str:
        lines: list[str] = [f"#{self.mode.value}", ""]
        lines.extend(decls)
        if decls:
            lines.append("")
        lines.append("Action Main:")
        for st in stmts:
            for sub in st.splitlines():
                lines.append(f"    {sub}")
        lines.append(f'    Screen.Write("{_REPL_SENTINEL}")')
        if wrap_expr is not None:
            lines.append(f"    Screen.Write({wrap_expr})")
        elif not stmts:
            lines.append("    Box __repl_noop = 0")
        lines.append("")
        return "\n".join(lines)

    def _classify_snippet(self, snippet: str) -> tuple[str, str]:
        """Return ('decl' | 'stmt' | 'expr', normalized_snippet)."""
        probe = f"#{self.mode.value}\n{snippet}\n"
        prog = Parser(Lexer(probe, filename="<repl>").tokenize()).parse_program()
        if len(prog.items) == 1:
            item = prog.items[0]
            if isinstance(item, (ast.ImportStmt, ast.ActionDecl, ast.RecordDecl, ast.ChoiceDecl, ast.ContractDecl, ast.CStructDecl, ast.CUnionDecl)):
                return "decl", snippet
            if isinstance(item, ast.ExprStmt) and not (isinstance(item.expr, ast.ActionCall) and item.expr.callee in ("Show", "show")):
                # Check if bare expression produces a non-void value (e.g. not Screen.Write)
                if not (isinstance(item.expr, ast.MethodCall) and isinstance(item.expr.receiver, ast.VarRef) and item.expr.receiver.name == "Screen" and item.expr.method == "Write"):
                    return "expr", snippet
        return "stmt", snippet

    def eval_snippet(self, snippet: str) -> tuple[bool, str]:
        """Evaluate a CORE snippet or `:` meta-command. Returns (should_continue, output)."""
        stripped = snippet.strip()
        if not stripped:
            return True, ""

        if stripped.startswith(":"):
            parts = stripped.split()
            cmd = parts[0].lower()
            if cmd in (":quit", ":q", ":exit"):
                return False, ""
            if cmd == ":help":
                return True, "Commands: :mode HIGH|LOW | :backend c|nasm | :show | :reset | :quit"
            if cmd == ":reset":
                self.declarations.clear()
                self.statements.clear()
                return True, "REPL state cleared."
            if cmd == ":show":
                return True, self._build_program(self.declarations, self.statements)
            if cmd == ":mode" and len(parts) == 2:
                val = parts[1].upper()
                if val in ("HIGH", "LOW"):
                    self.mode = CoreMode(val)
                    return True, f"Mode set to #{self.mode.value}"
                return True, "Usage: :mode HIGH|LOW"
            if cmd == ":backend" and len(parts) == 2:
                val = parts[1].lower()
                if val in ("c", "nasm"):
                    self.backend = val  # type: ignore[assignment]
                    return True, f"Backend set to {self.backend}"
                return True, "Usage: :backend c|nasm"
            return True, f"Unknown command: {stripped}"

        try:
            kind, norm = self._classify_snippet(stripped)
            if kind == "decl":
                cand_decls = [*self.declarations, norm]
                src = self._build_program(cand_decls, self.statements)
                compile_source(src, filename="<repl>")
                self.declarations = cand_decls
                return True, ""

            if kind == "expr":
                # Try wrapping in Screen.Write(...) first; fall back to statement if void
                src_expr = self._build_program(self.declarations, self.statements, wrap_expr=norm)
                try:
                    proc = run_source(src_expr, backend=self.backend)
                except CoreCompilerError:
                    cand_stmts = [*self.statements, norm]
                    src_stmt = self._build_program(self.declarations, cand_stmts)
                    proc = run_source(src_stmt, backend=self.backend)
                    if proc.returncode == 0:
                        self.statements = cand_stmts
                    return True, self._extract_after_sentinel(proc.stdout, proc.stderr, proc.returncode)
                return True, self._extract_after_sentinel(proc.stdout, proc.stderr, proc.returncode)

            cand_stmts = [*self.statements, norm]
            src = self._build_program(self.declarations, cand_stmts)
            proc = run_source(src, backend=self.backend)
            if proc.returncode == 0:
                self.statements = cand_stmts
            return True, self._extract_after_sentinel(proc.stdout, proc.stderr, proc.returncode)
        except CoreCompilerError as exc:
            return True, format_diagnostic(exc)

    def _extract_after_sentinel(self, stdout: str, stderr: str, returncode: int) -> str:
        if returncode != 0:
            return stderr.strip() or f"Exited with code {returncode}"
        marker = f"{_REPL_SENTINEL}\n"
        if marker in stdout:
            return stdout.split(marker, 1)[1].rstrip("\n")
        return stdout.rstrip("\n")

    def run_interactive(
        self,
        in_stream: TextIO | None = None,
        out_stream: TextIO | None = None,
    ) -> int:
        """Run an interactive REPL loop reading from `in_stream` and writing to `out_stream`."""
        inp = in_stream or sys.stdin
        out = out_stream or sys.stdout
        out.write(f"CORE REPL (#{self.mode.value}, backend={self.backend}). Type :help or :quit.\n")
        out.flush()

        buf: list[str] = []
        while True:
            prompt = "... " if buf else "core> "
            out.write(prompt)
            out.flush()
            raw = inp.readline()
            if raw == "":
                if buf:
                    cont, res = self.eval_snippet("\n".join(buf))
                    if res:
                        out.write(res + "\n")
                    buf.clear()
                break
            line = raw.rstrip("\r\n")
            if buf:
                if line.strip() == "":
                    cont, res = self.eval_snippet("\n".join(buf))
                    buf.clear()
                    if res:
                        out.write(res + "\n")
                    if not cont:
                        break
                else:
                    buf.append(line)
                continue
            if line.rstrip().endswith(":"):
                buf.append(line)
                continue
            cont, res = self.eval_snippet(line)
            if res:
                out.write(res + "\n")
            if not cont:
                break
        return 0
