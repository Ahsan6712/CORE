"""Developer tooling for CORE: project manifests, formatter, test runner, and REPL."""

from __future__ import annotations

from src.tooling.formatter import format_core_source, format_path
from src.tooling.lsp import CoreLanguageServer
from src.tooling.pkg import pkg_add_python, pkg_add_rust, pkg_list
from src.tooling.project import CoreProjectConfig, find_project_config, init_project
from src.tooling.repl import CoreRepl
from src.tooling.test_runner import CoreTestCaseResult, run_core_tests

__all__ = [
    "CoreLanguageServer",
    "CoreProjectConfig",
    "CoreRepl",
    "CoreTestCaseResult",
    "find_project_config",
    "format_core_source",
    "format_path",
    "init_project",
    "pkg_add_python",
    "pkg_add_rust",
    "pkg_list",
    "run_core_tests",
]
