"""Multi-file Import resolver with circular-import and diamond-deduplication checks."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.frontend import ast_nodes as ast
from src.frontend.lexer import Lexer
from src.frontend.parser import Parser
from src.frontend.tokens import CoreCompilerError, SourceSpan


class CoreImportError(CoreCompilerError):
    """Raised on missing, unreadable, or circular Import paths."""


@dataclass(frozen=True, slots=True)
class LoadedUnit:
    """Single parsed .core compilation unit with resolved import edges."""

    path: Path
    name: str
    program: ast.Program
    imports: tuple[tuple[Path, str | None], ...]
    is_root: bool = False


class ModuleLoader:
    """Loads an entry .core file (or source) and all transitive Imports in topological order."""

    def load_file(self, entry_path: Path) -> list[LoadedUnit]:
        root = entry_path.resolve()
        if not root.exists():
            raise CoreImportError(f"Entry file not found: {entry_path}")
        source = root.read_text(encoding="utf-8")
        return self.load_source(source, filename=str(root), base_dir=root.parent, root_path=root)

    def load_source(
        self,
        source: str,
        filename: str = "<memory>",
        base_dir: Path | None = None,
        root_path: Path | None = None,
    ) -> list[LoadedUnit]:
        resolved_root = (root_path or Path(filename)).resolve() if root_path else Path(filename)
        search_dir = base_dir if base_dir is not None else Path.cwd()

        visited: dict[Path, LoadedUnit] = {}
        visiting: list[Path] = []
        ordered: list[LoadedUnit] = []

        def resolve_import_path(raw: str, parent_dir: Path, span: SourceSpan) -> Path:
            rel = Path(raw)
            if rel.suffix != ".core":
                rel = rel.with_suffix(".core")
            candidate = (parent_dir / rel).resolve()
            if not candidate.exists():
                raise CoreImportError(f"Imported module '{raw}' not found at {candidate}", span)
            return candidate

        def visit_unit(
            unit_path: Path,
            unit_source: str,
            unit_filename: str,
            unit_dir: Path,
            *,
            is_root: bool,
        ) -> LoadedUnit:
            if unit_path in visited:
                return visited[unit_path]
            if unit_path in visiting:
                cycle = " -> ".join(p.name for p in [*visiting, unit_path])
                raise CoreImportError(f"Circular Import detected: {cycle}")

            visiting.append(unit_path)
            tokens = Lexer(unit_source, filename=unit_filename).tokenize()
            program = Parser(tokens).parse_program()

            resolved_imports: list[tuple[Path, str | None]] = []
            for item in program.items:
                if isinstance(item, ast.ImportStmt):
                    dep_path = resolve_import_path(item.path, unit_dir, item.span)
                    if dep_path == unit_path:
                        raise CoreImportError(f"Module '{unit_path.name}' cannot import itself", item.span)
                    dep_source = dep_path.read_text(encoding="utf-8")
                    visit_unit(dep_path, dep_source, str(dep_path), dep_path.parent, is_root=False)
                    resolved_imports.append((dep_path, item.alias))

            visiting.pop()
            unit = LoadedUnit(
                path=unit_path,
                name=unit_path.stem,
                program=program,
                imports=tuple(resolved_imports),
                is_root=is_root,
            )
            visited[unit_path] = unit
            ordered.append(unit)
            return unit

        visit_unit(resolved_root, source, filename, search_dir, is_root=True)
        return ordered
