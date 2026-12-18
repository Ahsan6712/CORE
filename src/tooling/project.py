"""Project manifest (`core.toml`) discovery and `corec init` scaffolding."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

BackendKind = Literal["c", "nasm"]


@dataclass(frozen=True, slots=True)
class CoreProjectConfig:
    """Parsed `core.toml` manifest configuration."""

    root: Path
    name: str
    version: str
    mode: str
    entry: Path
    backend: BackendKind
    opt: str


def find_project_config(start_dir: Path | None = None) -> CoreProjectConfig | None:
    """Walk up from `start_dir` (default cwd) to find and parse `core.toml`."""
    cur = (start_dir or Path.cwd()).resolve()
    for candidate_dir in (cur, *cur.parents):
        manifest = candidate_dir / "core.toml"
        if manifest.is_file():
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
            pkg = data.get("package", {})
            build = data.get("build", {})
            name = str(pkg.get("name", candidate_dir.name))
            version = str(pkg.get("version", "0.1.0"))
            mode = str(pkg.get("mode", "HIGH")).upper()
            entry_rel = str(pkg.get("entry", "src/main.core"))
            backend_raw = str(build.get("backend", "c")).lower()
            backend: BackendKind = "nasm" if backend_raw == "nasm" else "c"
            opt = str(build.get("opt", "O3"))
            return CoreProjectConfig(
                root=candidate_dir,
                name=name,
                version=version,
                mode=mode,
                entry=(candidate_dir / entry_rel).resolve(),
                backend=backend,
                opt=opt,
            )
    return None


def init_project(target_dir: Path, *, name: str | None = None, mode: str = "HIGH") -> Path:
    """Create a new CORE project scaffold (`core.toml`, `src/main.core`, `tests/basic_test.core`)."""
    root = Path(target_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    pkg_name = name or root.name
    norm_mode = "LOW" if mode.upper() == "LOW" else "HIGH"

    manifest_path = root / "core.toml"
    manifest_path.write_text(
        f'[package]\nname = "{pkg_name}"\nversion = "0.1.0"\nmode = "{norm_mode}"\nentry = "src/main.core"\n\n[build]\nbackend = "c"\nopt = "O3"\n',
        encoding="utf-8",
    )

    src_dir = root / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "main.core").write_text(
        f'#{norm_mode}\n\nRecord Greeter:\n    Text Name\n    Action Greet Returns Text:\n        Return f"Hello from {{Self.Name}}!"\n\nGreeter G = Greeter("{pkg_name}")\nScreen.Write(G.Greet())\n\nTest "greeter works":\n    Greeter G = Greeter("CORE")\n    AssertEqual(G.Greet(), "Hello from CORE!")\n',
        encoding="utf-8",
    )

    tests_dir = root / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "basic_test.core").write_text(
        f'#{norm_mode}\n\nTest "basic math":\n    AssertEqual(2 + 2, 4)\n    Assert(10 Is Greater Than 3)\n',
        encoding="utf-8",
    )
    return root
