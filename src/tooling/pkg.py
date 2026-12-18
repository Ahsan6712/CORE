"""Unified package manager (`corec pkg`) bridging Python (pip) and Rust (Cargo) ecosystems."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path


def _manifest_path(project_dir: Path | None = None) -> Path:
    root = (project_dir or Path.cwd()).resolve()
    return root / "core.toml"


def _read_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _append_dep(path: Path, section: str, name: str, spec: str) -> None:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    header = f"[dependencies.{section}]"
    entry = f'{name} = "{spec}"'
    if header in text:
        lines = text.splitlines()
        out: list[str] = []
        in_sec = False
        replaced = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                if in_sec and not replaced:
                    out.append(entry)
                    replaced = True
                in_sec = stripped == header
                out.append(line)
            elif in_sec and stripped.split("=", 1)[0].strip() == name:
                out.append(entry)
                replaced = True
            else:
                out.append(line)
        if in_sec and not replaced:
            out.append(entry)
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
    else:
        sep = "\n" if text and not text.endswith("\n") else ""
        path.write_text(f"{text}{sep}\n{header}\n{entry}\n", encoding="utf-8")


def pkg_add_python(package: str, project_dir: Path | None = None, *, install: bool = True) -> None:
    """Install a Python package via pip and record it in core.toml."""
    if install:
        proc = subprocess.run([sys.executable, "-m", "pip", "install", package], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"pip install '{package}' failed:\n{proc.stderr}")
    mpath = _manifest_path(project_dir)
    if mpath.is_file():
        pkg_key = package.split("==")[0].split(">=")[0].split("[")[0].strip()
        _append_dep(mpath, "python", pkg_key, package)


def pkg_add_rust(crate: str, project_dir: Path | None = None) -> None:
    """Record a Rust crate or local Cargo crate path in core.toml and build if local."""
    p = Path(crate)
    if p.is_dir() and (p / "Cargo.toml").exists():
        proc = subprocess.run(["cargo", "build", "--release"], cwd=p, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"cargo build failed for '{p}':\n{proc.stderr}")
        dep_name = p.name
        dep_spec = str(p.resolve())
    else:
        dep_name = crate.split("@", 1)[0].strip()
        dep_spec = crate
    mpath = _manifest_path(project_dir)
    if mpath.is_file():
        _append_dep(mpath, "rust", dep_name, dep_spec)


def pkg_list(project_dir: Path | None = None) -> dict[str, dict[str, str]]:
    """Return configured Python and Rust dependencies from core.toml."""
    data = _read_manifest(_manifest_path(project_dir))
    deps = data.get("dependencies")
    if not isinstance(deps, dict):
        return {"python": {}, "rust": {}}
    py = deps.get("python") if isinstance(deps.get("python"), dict) else {}
    rs = deps.get("rust") if isinstance(deps.get("rust"), dict) else {}
    return {
        "python": {str(k): str(v) for k, v in py.items()},
        "rust": {str(k): str(v) for k, v in rs.items()},
    }
