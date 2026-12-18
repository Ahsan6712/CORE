"""Source code formatter (`corec fmt`) for `.core` files."""

from __future__ import annotations

from pathlib import Path

from src.frontend.lexer import Lexer
from src.frontend.parser import Parser
from src.frontend.tokens import CoreCompilerError


def format_core_source(source: str) -> str:
    """Normalize indentation (4 spaces), `#HIGH`/`#LOW` header, trailing whitespace, and blank lines."""
    norm = source.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = norm.split("\n")

    indent_stack: list[int] = [0]
    out_lines: list[str] = []
    blank_streak = 0
    seen_header = False

    for line in raw_lines:
        stripped_right = line.rstrip()
        if not stripped_right.strip():
            if out_lines and blank_streak == 0:
                out_lines.append("")
            blank_streak += 1
            continue

        blank_streak = 0
        leading = len(stripped_right) - len(stripped_right.lstrip(" "))
        content = stripped_right.lstrip(" ")

        if not seen_header and content.lower() in ("#high", "#low"):
            content = content.upper()
            seen_header = True
            leading = 0

        if leading > indent_stack[-1]:
            indent_stack.append(leading)
        elif leading < indent_stack[-1]:
            while len(indent_stack) > 1 and indent_stack[-1] > leading:
                indent_stack.pop()
            if indent_stack[-1] != leading:
                indent_stack.append(leading)

        level = len(indent_stack) - 1
        out_lines.append(("    " * level) + content)

    while out_lines and out_lines[-1] == "":
        out_lines.pop()

    formatted = "\n".join(out_lines) + ("\n" if out_lines else "")

    # Safety: if original source parses, ensure formatted output also parses cleanly
    try:
        Parser(Lexer(source).tokenize()).parse_program()
    except CoreCompilerError:
        return formatted

    Parser(Lexer(formatted).tokenize()).parse_program()
    return formatted


def format_path(target: Path, *, check: bool = False) -> tuple[int, int]:
    """Format a `.core` file or all `.core` files under a directory. Returns (checked, changed)."""
    target = Path(target)
    if target.is_file():
        files = [target]
    elif target.is_dir():
        files = sorted(target.rglob("*.core"))
    else:
        raise FileNotFoundError(f"Path not found: {target}")

    checked = 0
    changed = 0
    for f in files:
        checked += 1
        orig = f.read_text(encoding="utf-8")
        fmt = format_core_source(orig)
        if fmt != orig:
            changed += 1
            if not check:
                f.write_text(fmt, encoding="utf-8")
    return checked, changed
