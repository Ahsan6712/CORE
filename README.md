# CORE

**One language. Two levels. Native speed.**

**CORE** is a dual-level, statically verified, compiled programming language that unifies **readable high-level scripting (`#HIGH`)** with **systems-level control and C-ABI interoperability (`#LOW`)** — compiling directly to native executables, shared libraries (`.dylib` / `.so`), or object files (`.o`) via **C11/Clang (`-O3`)** and **NASM x86-64**.

```text
#HIGH
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']     # 1718.36 aed
```

---

## Why CORE?

Most projects split across three languages: Python for scripts, Rust for safety and performance, and C for ABI exports and OS hooks. **CORE lets you choose your abstraction level per file** with a single header:

| Mode | Built for | What you get |
| :--- | :--- | :--- |
| **`#HIGH`** | Apps, scripts, CLI tools, automation | Top-level execution (no `Action Main:` needed), natural unit-aware math, overflow- and bounds-checked operations, deterministic ARC memory management, zero pointer unsafety. |
| **`#LOW`** | Engines, shared libraries, FFI, OS tooling | Unchecked native math, manual `Alloc`/`Free` (compile-time leak/double-free/use-after-free checked), `CStruct`/`CUnion`, pointers, bitwise ops, threads, inline asm, `Export Action`, `Constructor Action`, `FnPtr`, and C-ABI/framework linking. |

Both modes share the same indentation-based syntax, type system, toolchain (`corec`), and standard library — and `#HIGH` files can `Import` `#LOW` modules directly.

---

## Features

- **Dual Native Backends**: Compiles to optimized **C11/Clang (`-O3`)** and **x86-64 NASM** assembly (`macho64` / `elf64`).
- **Deterministic ARC Memory Management**: Atomic reference counting (`CoreArcHeader`) across `Text`, `List`, `Array`, `Map`, `Record`, `Choice`, `Option`, `Result`, `JsonValue`, `Mutex`, `Channel`, and `Fn` closures — inspectable at runtime with `Mem.LiveObjects()`.
- **Natural & Unit-Aware Syntax**:
  - Top-level scripts without `Action Main:` boilerplate.
  - `name is expr` and `expr is name` bindings with type inference and mixed `Box` → `Float` promotion.
  - Word math (`plus`, `minus`, `times`, `divided by`), compound assignments (`+=`, `-=`, `*=`, `/=`), `elif`, lowercase English comparisons, and `==` / `!=` / `<=` / `>=`.
  - Compile-time dimensional unit checking (`'km'`, `'per km'`, `'km/h'`, `'m*s'`) and display-unit formatting (`show:[total_cost'aed']`, `show("Total:", total_cost, "aed")`).
- **Modern Type System**: `Record` (with `Self` methods and `Contract` conformance), tagged `Choice` enums, exhaustive `Match`/`Case`/`Default`, generics, `Option<T>`, `Result<T, E>`, `Try` error propagation, and storable first-class capturing closures (`Fn(...) Returns ...`).
- **Batteries-Included Runtime**:
  - Recursive **`JsonValue`** parser and builder (`Json.Parse`, `.Get()`, `.At()`, `.Set()`, `.Push()`, `.Stringify()`).
  - **POSIX `Regex`** (`IsMatch`, `Find`, `FindAll`, `Replace`).
  - Thread-safe **`Mutex<T>`** and **`Channel<T>`** backed by `pthread_mutex_t` / `pthread_cond_t`.
  - Binary & text file I/O (`File.ReadBytes`, `File.WriteBytes`), `Screen.ReadAll()`, `Sys.ExecOutput`, `Sys.ExecReplace`, `Dir.IsDir`, `Dir.Walk`, TCP/HTTP sockets, and `Net.HttpsGet`.
- **C-ABI & Systems Interop (`#LOW`)**:
  - `corec build --shared` (`.dylib` / `.so`) and `--object` (`.o`) without `main()`.
  - `Export Action` (unmangled default-visibility C symbols) and `Constructor Action` (`__attribute__((constructor))`).
  - `CallExternal` auto-linking and `--link` support (including macOS frameworks like `AppKit`, `Foundation`, `WebKit`).
  - `FnPtr(ActionName)` raw C callbacks, `Text.ToCString()`, and `CString.ToText()`.
- **Built-in Developer Toolchain (`corec`)**:
  - `corec init`, `corec check`, `corec run`, `corec build`, `corec test`, `corec fmt`, `corec repl`, `corec lsp` (JSON-RPC 2.0 Language Server over stdio).

---

## Download & Install

Requires **Python 3.12+** and **Clang** (Xcode CLT on macOS or LLVM on Linux). **NASM** is optional for the x86-64 assembly backend.

### One-line install (recommended)

**macOS / Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.ps1 | iex
```

**Direct download:** Grab the latest packaged release archive from **[GitHub Releases](https://github.com/Ahsan6712/CORE/releases)**.

### Install from source

```bash
git clone https://github.com/Ahsan6712/CORE.git
cd CORE
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

### Verify your install

```bash
corec run examples/production_showcase.core
corec run examples/production_showcase.core --backend nasm
corec test examples/production_showcase.core
```

---

## Dual-Mode Example

**`fast_engine.core` (`#LOW`)**
```text
#LOW
Action FastSumRange(Box Count) Returns Box:
    Pointer<mut Box> Buf = AllocArray(Box, Count)
    Loop Count Times as i:
        Buf[i] = (i + 1) * (i + 1)
    Box Total = 0
    Loop Count Times as i:
        Total = Total + Buf[i]
    Free(Buf)
    Return Total
```

**`app.core` (`#HIGH`)**
```text
#HIGH
Import "fast_engine.core" as Engine

Box Sum = Engine.FastSumRange(5)
show("Sum of squares:", Sum)
```

---

## CLI Reference

```bash
corec init [dir] [--mode HIGH|LOW]                      # Scaffold core.toml, src/, tests/
corec check [file.core]                                 # Parse, type-check, and verify safety
corec run [file.core] [--backend c|nasm] [-- args...]   # Compile and run natively
corec build [file.core] -o <out> [--shared | --object] [--link <lib>]
corec test [target] [--backend c|nasm] [--filter SUBSTR]
corec fmt [target] [--check]                            # Format .core files
corec repl [--mode HIGH|LOW] [--backend c|nasm]         # Interactive native REPL
corec lsp                                               # JSON-RPC 2.0 Language Server
corec emit-c <file.core> [-o out.c]                     # Inspect emitted C11
corec emit-nasm <file.core> [-o out.asm]                # Inspect emitted NASM x86-64
```

---

## Documentation

- **[CORE.md](CORE.md)** — Complete concise language & CLI guide (optimized for both humans and AI agents).
- **[docs/01_core_user_grammar.md](docs/01_core_user_grammar.md)** — Grammar and standard library reference.
- **[docs/02_ownership_model.md](docs/02_ownership_model.md)** — Ownership, borrowing, and `#LOW` safety verification model.
- **[examples/](examples/)** — Runnable `#HIGH` and `#LOW` example programs, including [examples/production_showcase.core](examples/production_showcase.core).
