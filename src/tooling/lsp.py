"""Language Server Protocol (LSP) implementation for CORE (`corec lsp`)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import unquote, urlparse

from src import compile_source
from src.frontend import ast_nodes as ast
from src.frontend.lexer import Lexer
from src.frontend.parser import Parser
from src.frontend.tokens import CoreCompilerError, SourceSpan
from src.tooling.formatter import format_core_source


_CORE_COMPLETION_ITEMS: list[tuple[str, int, str]] = [
    ("#HIGH", 14, "High-level managed mode"),
    ("#LOW", 14, "Low-level systems mode"),
    ("Action", 3, "Declare a function/action"),
    ("Record", 22, "Declare a product type / struct"),
    ("Choice", 13, "Declare a tagged sum type / enum"),
    ("Contract", 8, "Declare an interface / contract"),
    ("Give", 14, "Return a value from an Action"),
    ("Set", 14, "Assign or declare a variable"),
    ("Make", 14, "Mutate a variable"),
    ("Box", 25, "64-bit signed integer type"),
    ("Float", 25, "64-bit floating-point type"),
    ("Text", 25, "ARC-managed UTF-8 string"),
    ("Truth", 25, "Boolean type (True / False)"),
    ("Void", 25, "Unit return type"),
    ("JsonValue", 25, "Dynamic ARC-managed JSON tree"),
    ("List", 7, "Dynamic list List<T>"),
    ("Array", 7, "Fixed-size array Array<T, N>"),
    ("Map", 7, "Hash map Map<K, V>"),
    ("Option", 13, "Optional value Option<T>"),
    ("Result", 13, "Fallible result Result<T, E>"),
    ("Mutex", 7, "Thread-safe mutex Mutex<T>"),
    ("Channel", 7, "Thread-safe MPMC queue Channel<T>"),
    ("Fn", 3, "First-class closure type Fn(...) Returns ..."),
    ("Screen.Write", 3, "Print a value to stdout"),
    ("Json.Parse", 3, "Parse JSON string into Result<JsonValue, Text>"),
    ("Regex.IsMatch", 3, "POSIX regex match"),
    ("Mem.LiveObjects", 3, "Return count of live ARC objects"),
]


def _uri_to_path(uri: str) -> Path | None:
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    return Path(unquote(parsed.path))


def _span_to_lsp_range(span: SourceSpan | None) -> dict[str, dict[str, int]]:
    if span is None:
        return {
            "start": {"line": 0, "character": 0},
            "end": {"line": 0, "character": 1},
        }
    start_line = max(0, span.line - 1)
    start_col = max(0, span.column - 1)
    end_line = max(start_line, (span.end_line or span.line) - 1)
    end_col = max(start_col + 1, (span.end_column or (span.column + 1)) - 1)
    return {
        "start": {"line": start_line, "character": start_col},
        "end": {"line": end_line, "character": end_col},
    }


def _word_at_position(text: str, line: int, character: int) -> str:
    lines = text.splitlines()
    if line < 0 or line >= len(lines):
        return ""
    row = lines[line]
    if not row:
        return ""
    idx = min(max(0, character), len(row) - 1)
    if not (row[idx].isalnum() or row[idx] in "_#."):
        if idx > 0 and (row[idx - 1].isalnum() or row[idx - 1] in "_#."):
            idx -= 1
        else:
            return ""
    start = idx
    while start > 0 and (row[start - 1].isalnum() or row[start - 1] in "_#"):
        start -= 1
    end = idx + 1
    while end < len(row) and (row[end].isalnum() or row[end] == "_"):
        end += 1
    return row[start:end]


class CoreLanguageServer:
    """In-process and stdio JSON-RPC 2.0 Language Server for CORE."""

    def __init__(self) -> None:
        self.documents: dict[str, str] = {}
        self.shutdown_requested = False
        self.should_exit = False

    def _collect_diagnostics(self, uri: str, text: str) -> list[dict[str, Any]]:
        path = _uri_to_path(uri)
        filename = str(path) if path is not None else uri
        base_dir = path.parent if path is not None and path.parent.exists() else None
        try:
            compile_source(text, filename=filename, base_dir=base_dir)
            return []
        except CoreCompilerError as exc:
            return [
                {
                    "range": _span_to_lsp_range(exc.span),
                    "severity": 1,
                    "source": "corec",
                    "message": exc.message,
                }
            ]

    def _collect_symbols(self, text: str, uri: str) -> dict[str, tuple[str, SourceSpan]]:
        symbols: dict[str, tuple[str, SourceSpan]] = {}
        try:
            tokens = Lexer(text, uri).tokenize()
            program = Parser(tokens).parse_program()
        except CoreCompilerError:
            return symbols

        for item in program.items:
            if isinstance(item, ast.ActionDecl):
                params = ", ".join(p.name for p in item.params)
                sig = f"Action {item.name}({params})"
                if item.return_type is not None:
                    sig += f" Returns {getattr(item.return_type, 'name', 'Value')}"
                symbols[item.name] = (sig, item.span)
            elif isinstance(item, ast.RecordDecl):
                fields = ", ".join(f.name for f in item.fields)
                symbols[item.name] = (f"Record {item.name} {{ {fields} }}", item.span)
            elif isinstance(item, ast.ChoiceDecl):
                variants = ", ".join(v.name for v in item.variants)
                symbols[item.name] = (f"Choice {item.name} {{ {variants} }}", item.span)
            elif isinstance(item, ast.ContractDecl):
                symbols[item.name] = (f"Contract {item.name}", item.span)
            elif isinstance(item, ast.VarDecl):
                symbols[item.name] = (f"Set {item.name}", item.span)
        return symbols

    def handle_message(self, msg: dict[str, Any]) -> list[dict[str, Any]]:
        """Process a single JSON-RPC request/notification and return outgoing messages."""
        method = msg.get("method")
        msg_id = msg.get("id")
        params = msg.get("params") or {}
        out: list[dict[str, Any]] = []

        if method == "initialize":
            out.append(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "capabilities": {
                            "textDocumentSync": 1,
                            "hoverProvider": True,
                            "definitionProvider": True,
                            "completionProvider": {"triggerCharacters": [".", "<"]},
                            "documentFormattingProvider": True,
                        },
                        "serverInfo": {"name": "core-lsp", "version": "0.1.0"},
                    },
                }
            )
            return out

        if method == "initialized":
            return out

        if method == "shutdown":
            self.shutdown_requested = True
            out.append({"jsonrpc": "2.0", "id": msg_id, "result": None})
            return out

        if method == "exit":
            self.should_exit = True
            return out

        if method == "textDocument/didOpen":
            doc = params.get("textDocument") or {}
            uri = doc.get("uri", "")
            text = doc.get("text", "")
            self.documents[uri] = text
            out.append(
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/publishDiagnostics",
                    "params": {"uri": uri, "diagnostics": self._collect_diagnostics(uri, text)},
                }
            )
            return out

        if method == "textDocument/didChange":
            doc = params.get("textDocument") or {}
            uri = doc.get("uri", "")
            changes = params.get("contentChanges") or []
            if changes:
                text = changes[-1].get("text", "")
                self.documents[uri] = text
                out.append(
                    {
                        "jsonrpc": "2.0",
                        "method": "textDocument/publishDiagnostics",
                        "params": {"uri": uri, "diagnostics": self._collect_diagnostics(uri, text)},
                    }
                )
            return out

        if method == "textDocument/didSave":
            doc = params.get("textDocument") or {}
            uri = doc.get("uri", "")
            text = params.get("text")
            if text is not None:
                self.documents[uri] = text
            if uri in self.documents:
                out.append(
                    {
                        "jsonrpc": "2.0",
                        "method": "textDocument/publishDiagnostics",
                        "params": {"uri": uri, "diagnostics": self._collect_diagnostics(uri, self.documents[uri])},
                    }
                )
            return out

        if method == "textDocument/didClose":
            doc = params.get("textDocument") or {}
            uri = doc.get("uri", "")
            self.documents.pop(uri, None)
            out.append(
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/publishDiagnostics",
                    "params": {"uri": uri, "diagnostics": []},
                }
            )
            return out

        if method == "textDocument/hover":
            uri = (params.get("textDocument") or {}).get("uri", "")
            pos = params.get("position") or {}
            text = self.documents.get(uri, "")
            word = _word_at_position(text, int(pos.get("line", 0)), int(pos.get("character", 0)))
            symbols = self._collect_symbols(text, uri)
            result: dict[str, Any] | None = None
            if word in symbols:
                sig, _span = symbols[word]
                result = {"contents": {"kind": "markdown", "value": f"```core\n{sig}\n```"}}
            else:
                for kw, _kind, detail in _CORE_COMPLETION_ITEMS:
                    if kw == word:
                        result = {"contents": {"kind": "markdown", "value": f"**{kw}** — {detail}"}}
                        break
            out.append({"jsonrpc": "2.0", "id": msg_id, "result": result})
            return out

        if method == "textDocument/definition":
            uri = (params.get("textDocument") or {}).get("uri", "")
            pos = params.get("position") or {}
            text = self.documents.get(uri, "")
            word = _word_at_position(text, int(pos.get("line", 0)), int(pos.get("character", 0)))
            symbols = self._collect_symbols(text, uri)
            result_loc: dict[str, Any] | None = None
            if word in symbols:
                _sig, span = symbols[word]
                result_loc = {"uri": uri, "range": _span_to_lsp_range(span)}
            out.append({"jsonrpc": "2.0", "id": msg_id, "result": result_loc})
            return out

        if method == "textDocument/completion":
            uri = (params.get("textDocument") or {}).get("uri", "")
            text = self.documents.get(uri, "")
            items = [
                {"label": label, "kind": kind, "detail": detail}
                for label, kind, detail in _CORE_COMPLETION_ITEMS
            ]
            for name, (sig, _span) in self._collect_symbols(text, uri).items():
                items.append({"label": name, "kind": 6, "detail": sig})
            out.append({"jsonrpc": "2.0", "id": msg_id, "result": items})
            return out

        if method == "textDocument/formatting":
            uri = (params.get("textDocument") or {}).get("uri", "")
            text = self.documents.get(uri, "")
            try:
                formatted = format_core_source(text)
            except CoreCompilerError:
                formatted = text
            lines = text.splitlines(keepends=True)
            end_line = len(lines)
            end_char = 0 if not lines else len(lines[-1].rstrip("\r\n"))
            if lines and not lines[-1].endswith(("\n", "\r")):
                end_line = max(0, len(lines) - 1)
            edits = [
                {
                    "range": {
                        "start": {"line": 0, "character": 0},
                        "end": {"line": end_line, "character": end_char},
                    },
                    "newText": formatted,
                }
            ]
            out.append({"jsonrpc": "2.0", "id": msg_id, "result": edits})
            return out

        if msg_id is not None:
            out.append(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            )
        return out

    def run_stdio(self, stdin: BinaryIO | None = None, stdout: BinaryIO | None = None) -> int:
        """Run the LSP server over standard input/output."""
        in_stream = stdin or sys.stdin.buffer
        out_stream = stdout or sys.stdout.buffer

        while not self.should_exit:
            content_length: int | None = None
            while True:
                header_line = in_stream.readline()
                if not header_line:
                    return 0 if self.shutdown_requested else 1
                stripped = header_line.decode("utf-8", errors="replace").strip()
                if not stripped:
                    break
                if stripped.lower().startswith("content-length:"):
                    content_length = int(stripped.split(":", 1)[1].strip())

            if content_length is None or content_length < 0:
                continue

            body = in_stream.read(content_length)
            if not body:
                break
            msg = json.loads(body.decode("utf-8"))
            for resp in self.handle_message(msg):
                payload = json.dumps(resp).encode("utf-8")
                frame = f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
                out_stream.write(frame)
                out_stream.flush()

        return 0
