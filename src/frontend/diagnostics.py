"""Rust-style pretty error diagnostics for CORE compiler errors."""

from __future__ import annotations

from pathlib import Path

from src.frontend.tokens import CoreCompilerError


def _hint_for_error(exc: CoreCompilerError) -> str | None:
    cls = type(exc).__name__
    if cls == "ModeDirectiveError":
        return "start every .core file with '#HIGH' (managed/safe) or '#LOW' (systems/manual)"
    if cls == "ModeViolationError":
        return "change the file header from '#HIGH' to '#LOW' to use low-level systems features"
    if cls == "MemoryLeakError":
        return "call Free(ptr) before the scope exits or transfer ownership via Return ptr"
    if cls == "UseAfterFreeError":
        return "do not read, dereference, or return a pointer after Free(ptr)"
    if cls == "DoubleFreeError":
        return "ensure Free(ptr) is called at most once along every control-flow path"
    if cls == "UnjoinedWorkerError":
        return "call Join Worker_ID on every path before exiting the enclosing block"
    return None


def format_diagnostic(exc: CoreCompilerError, source_text: str | None = None) -> str:
    """Format a CoreCompilerError with source context, caret underline, and hints."""
    cls = type(exc).__name__
    span = exc.span
    if span is None:
        lines = [f"error[{cls}]: {exc.message}"]
        hint = _hint_for_error(exc)
        if hint:
            lines.append(f"  = help: {hint}")
        return "\n".join(lines)

    lines = [
        f"error[{cls}]: {exc.message}",
        f"  --> {span.filename}:{span.line}:{span.column}",
    ]

    text = source_text
    if text is None and span.filename not in ("<input>", "<memory>"):
        p = Path(span.filename)
        if p.exists():
            text = p.read_text(encoding="utf-8")

    if text is not None:
        src_lines = text.splitlines()
        if 1 <= span.line <= len(src_lines):
            src_line = src_lines[span.line - 1]
            line_no = str(span.line)
            pad = " " * len(line_no)
            col_offset = max(0, span.column - 1)
            caret_len = max(1, (span.end_column - span.column) if span.end_line == span.line else 1)
            lines.append(f"  {pad} |")
            lines.append(f"  {line_no} | {src_line}")
            lines.append(f"  {pad} | {' ' * col_offset}{'^' * caret_len}")

    hint = _hint_for_error(exc)
    if hint:
        lines.append(f"  = help: {hint}")
    return "\n".join(lines)
