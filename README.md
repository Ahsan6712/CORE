# CORE

**Reads like English. Easy to learn. Compiles to native speed.**

**CORE** is a beginner-friendly programming language designed so anyone can write real programs in minutes — with zero boilerplate, plain-English math, and helpful compiler checks. And when you're ready to go deeper, flip `#HIGH` to `#LOW` to unlock full systems-level control, C-ABI libraries, and native **C11 (`-O3`)** or **NASM x86-64** speed.

```text
#HIGH
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']     # 1718.36 aed
```

---

## Learn CORE in 60 Seconds

No `int main()`. No semicolons. No cryptic symbols required.

```text
#HIGH

# 1. Variables & plain-English math
price is 25
quantity is 4
price times quantity is total
show("Total:", total)

# 2. Decisions
if total is at least 100:
    show("Discount unlocked!")
elif total is greater than 50:
    show("Almost there!")
else:
    show("Keep shopping!")

# 3. Loops
Loop 3 Times as i:
    show("Step", i)

# 4. Reusable functions (Actions)
Action greet(Text name) Returns Text:
    Return f"Welcome, {name}!"

show(greet("Ada"))
```

*(Prefer symbolic operators? `==`, `!=`, `<=`, `>=`, `+=`, `-=`, `*=`, `/=` all work too.)*

---

## Start Simple, Grow as Deep as You Need

Most people have to switch languages when a project outgrows beginner scripts. **CORE lets you stay in one language** by choosing your level at the top of any file:

| Mode | Built for | What you get |
| :--- | :--- | :--- |
| **`#HIGH`** | Beginners, scripts, apps, automation | Plain-English syntax, top-level execution (no `Action Main:`), built-in unit checking, automatic memory management (ARC), and friendly safety checks. |
| **`#LOW`** | Performance engines, libraries, OS tooling | Unchecked native math, manual `Alloc`/`Free` (compile-time leak/double-free/use-after-free checked), pointers, `CStruct`/`CUnion`, threads, inline asm, `Export Action`, `Constructor Action`, `FnPtr`, and C-ABI/framework linking. |

Both modes share the same clean indentation-based syntax, type system, and `corec` toolchain — and `#HIGH` files can `Import` `#LOW` modules directly.

---

## Features

- **Dual Native Backends**: Compiles to optimized **C11/Clang (`-O3`)** and **x86-64 NASM** assembly (`macho64` / `elf64`).
- **Deterministic ARC Memory Management**: Atomic reference counting (`CoreArcHeader`) across `Text`, `List`, `Array`, `Map`, `Record`, `Choice`, `Option`, `Result`, `JsonValue`, `Mutex`, `Channel`, and `Fn` closures — inspectable at runtime with `Mem.LiveObjects()`.
- **Natural & Unit-Aware Syntax**:
  - Top-level scripts without `Action Main:` boilerplate.
  - `name is expr` and `expr is name` bindings with type inference and mixed `Box` → `Float` promotion.
  - Word math (`plus`, `minus`, `times`, `divided by`), compound assignments (`+=`, `-=`, `*=`, `/=`), `elif`, lowercase English comparisons, and `==` / `!=` / `<=` / `>=`.
  - Compile-time dimensional unit checking (`'km'`, `'per km'`, `'km/h'`, `'m*s'`) and display-unit formatting (`show:[total_cost'aed']`, `show("Total:", total_cost, "aed")`).
- **Modern Type System & Concurrency**: `Record` (with `Self` methods and `Contract` conformance), **`Dyn <Contract>`** runtime vtable dynamic dispatch, tagged `Choice` enums, exhaustive `Match`/`Case`/`Default`, generics, `Option<T>`, `Result<T, E>`, `Try` error propagation, **`Async Action` / `Task<T>` / `Await`**, and storable first-class capturing closures (`Fn(...) Returns ...`).
- **Python, Rust, C/C++17 & Objective-C Interop**:
  - **Python**: `Py.Eval` / `Py.Exec`, `Import Python lib[...]`, and `corec build --python-ext <name>` to emit in-process importable CPython `.so` extensions.
  - **Rust & Packages**: `Import Rust lib[...]` and unified `corec pkg add <python|rust> <pkg>` / `corec pkg list` in `core.toml`.
  - **C & C++17**: `Include <header>`, `CInline "..."`, `CInline<T>("expr")`, and `corec build --cpp` (`clang++ -std=c++17` with full STL/classes/templates).
  - **Objective-C / macOS**: Built-in `ObjC.Class`, `ObjC.Sel`, `ObjC.NSString`, `ObjC.ToText`, `ObjC.Msg0/1/2`, and `ObjC.AddMethod` (typed ARM64-safe `objc_msgSend`, auto-links `-lobjc -framework Foundation`).
- **Batteries-Included Runtime**:
  - Recursive **`JsonValue`** parser and builder (`Json.Parse`, `.Get()`, `.At()`, `.Set()`, `.Push()`, `.Stringify()`).
  - **POSIX `Regex`** (`IsMatch`, `Find`, `FindAll`, `Replace`).
  - Thread-safe **`Mutex<T>`** and **`Channel<T>`** backed by `pthread_mutex_t` / `pthread_cond_t`.
  - Binary & text file I/O (`File.ReadBytes`, `File.WriteBytes`), `Screen.ReadAll()`, `Sys.ExecOutput`, `Sys.ExecReplace`, `Dir.IsDir`, `Dir.Walk`, TCP/HTTP sockets, and `Net.HttpsGet`.
- **Bare-Metal & OS Development (`#LOW`)**:
  - `corec build --freestanding --object` compiles with zero `libc`/OS runtime (`-ffreestanding -fno-stack-protector -fno-builtin`, ARC disabled).
  - `VolatileRead(ptr)` / `VolatileWrite(ptr, val)`, `0x`/`0b` literals, `Section "..."` placement, `--asm stub.asm` linking, `corec asm-bin` (flat 512-byte 16-bit boot sectors), `--target <triple>`, and `--linker-script <linker.ld>`.
  - See [examples/bare_metal_kernel.core](examples/bare_metal_kernel.core).
- **C-ABI & Systems Interop (`#LOW`)**:
  - `corec build --shared` (`.dylib` / `.so`) and `--object` (`.o`) without `main()`.
  - `Export Action` (unmangled default-visibility C symbols) and `Constructor Action` (`__attribute__((constructor))`).
  - `CallExternal` auto-linking and `--link` support (including macOS frameworks like `AppKit`, `Foundation`, `WebKit`).
  - `FnPtr(ActionName)` raw C callbacks, `Text.ToCString()`, and `CString.ToText()`.
- **Built-in Developer Toolchain (`corec`)**:
  - `corec init`, `corec check`, `corec run`, `corec build`, `corec test`, `corec fmt`, `corec repl`, `corec lsp` (JSON-RPC 2.0 Language Server over stdio).

---

## Download & Install

On **macOS (Apple Silicon)**, `corec` is shipped as a **standalone single-file binary** — **no Python installation required.** (Other platforms fall back to source install automatically.)

### One-line install (recommended)

**macOS / Linux:**
```bash
curl -fsSL https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.sh | sh
```

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.ps1 | iex
```

**Direct standalone binary download:** Grab `corec-macos-arm64` (or the source archive) from **[GitHub Releases](https://github.com/Ahsan6712/CORE/releases/tag/v0.2.0)**.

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
