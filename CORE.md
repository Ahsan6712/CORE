# CORE — The Complete Master Manual (`CORE.md`)

> **Reads like English. Easy to learn. Compiles to native `-O3` speed. Safe from script to kernel.**
>
> This document is the single, complete, authoritative reference for **CORE** — designed to be usable for **anything**: learning from zero, teaching a class or workshop, writing everyday scripts and web/CLI tools, building `#LOW` systems engines and OS kernels, integrating with Python/Rust/C/C++/Objective-C/Assembly, operating as an AI coding agent, shipping production binaries, and diagnosing every possible compile-time or runtime error.

---

## Table of Contents

1. [What Is CORE? (Philosophy & Design)](#1-what-is-core-philosophy--design)
2. [Installation, Requirements & Setup Verification](#2-installation-requirements--setup-verification)
3. [Complete `corec` CLI & `core.toml` Reference](#3-complete-corec-cli--coretoml-reference)
4. [Dual-Mode Model: `#HIGH`, `#LOW` & Freestanding](#4-dual-mode-model-high-low--freestanding)
5. [How to Learn & Teach CORE (8-Lesson Curriculum)](#5-how-to-learn--teach-core-8-lesson-curriculum)
6. [Complete Language Syntax Reference](#6-complete-language-syntax-reference)
   - [6.1 Structure, Header, Comments & Indentation](#61-structure-header-comments--indentation)
   - [6.2 Literals: Numbers, Strings, `f"..."` & Booleans](#62-literals-numbers-strings-f-and-booleans)
   - [6.3 Variables, Bindings & Type Inference](#63-variables-bindings--type-inference)
   - [6.4 Dimensional Units & Display Formatting](#64-dimensional-units--display-formatting)
   - [6.5 Complete Type System Reference](#65-complete-type-system-reference)
   - [6.6 Operators & Precedence (English + Symbolic)](#66-operators--precedence-english--symbolic)
   - [6.7 Control Flow, Loops & Pattern Matching](#67-control-flow-loops--pattern-matching)
   - [6.8 Functions (`Action`, `Def`, One-Liners, `Async`, `Export`, `Constructor`)](#68-functions-action-def-one-liners-async-export-constructor)
   - [6.9 `Record`, `Choice`, Generics & `Contract` (`Follows`, `Dyn`)](#69-record-choice-generics--contract-follows-dyn)
   - [6.10 Error Handling: `Option<T>`, `Result<T, E>` & `Try`](#610-error-handling-optiont-resultt-e--try)
   - [6.11 First-Class Closures, Lambdas & Functional Combinators](#611-first-class-closures-lambdas--functional-combinators)
   - [6.12 Indexing & Python-Style Slicing](#612-indexing--python-style-slicing)
   - [6.13 Multi-File Modules (`Import`)](#613-multi-file-modules-import)
   - [6.14 Embedded Testing (`Test`, `Assert`/`Check`, `AssertEqual`/`Same`)](#614-embedded-testing-test-assertcheck-assertequalsame)
   - [6.15 Complete Keyword Reference (Case-Sensitive & Case-Insensitive)](#615-complete-keyword-reference-case-sensitive--case-insensitive)
7. [Complete Standard Library & Built-in API Reference](#7-complete-standard-library--built-in-api-reference)
   - [7.1 Simplified One-Word Commands Master Map](#71-simplified-one-word-commands-master-map)
   - [7.2 Output & Input (`Show`, `Print`, `Ask`, `Input`, `Screen`)](#72-output--input-show-print-ask-input-screen)
   - [7.3 Conversions & Length (`Int`, `Float`, `Str`, `Len`, `Convert`)](#73-conversions--length-int-float-str-len-convert)
   - [7.4 `Math` & Dimensional Constants](#74-math--dimensional-constants)
   - [7.5 `Text` (Namespace + Instance Methods + `CString`)](#75-text-namespace--instance-methods--cstring)
   - [7.6 `List<T>`, `Array<T, N>` & `Map<K, V>`](#76-listt-arrayt-n--mapk-v)
   - [7.7 `Json` & Recursive `JsonValue` Trees](#77-json--recursive-jsonvalue-trees)
   - [7.8 `Regex` (POSIX Extended Regular Expressions)](#78-regex-posix-extended-regular-expressions)
   - [7.9 `File` (Text & Binary I/O)](#79-file-text--binary-io)
   - [7.10 `Dir` (Filesystem Directories & Recursive Walk)](#710-dir-filesystem-directories--recursive-walk)
   - [7.11 `Net` (TCP Sockets, HTTP & HTTPS)](#711-net-tcp-sockets-http--https)
   - [7.12 `Time` & `Random`](#712-time--random)
   - [7.13 `Sys` (Args, Env, Exit, Exec, ExecOutput, ExecReplace)](#713-sys-args-env-exit-exec-execoutput-execreplace)
   - [7.14 Concurrency (`Mutex<T>`, `Channel<T>`, `Task<T>`, `Spawn`/`Wait`)](#714-concurrency-mutext-channelt-taskt-spawnwait)
   - [7.15 Memory Management & Deterministic ARC (`Mem.LiveObjects()`)](#715-memory-management--deterministic-arc-memliveobjects)
8. [Complete `#LOW` Systems, Bare-Metal & Polyglot Interop Reference](#8-complete-low-systems-bare-metal--ffi-reference)
   - [8.1 Fixed-Width Types, `CStruct`, `CUnion` & `SizeOf`](#81-fixed-width-types-cstruct-cunion--sizeof)
   - [8.2 Manual Heap Memory (`Alloc`, `AllocArray`, `Free`)](#82-manual-heap-memory-alloc-allocarray-free)
   - [8.3 Stack Pointers & Borrowing (`Ref`, `MutRef`, `Val`/`Deref`)](#83-stack-pointers--borrowing-ref-mutref-valderef)
   - [8.4 CFG Static Safety Verifier (Exact Lattices & Rules)](#84-cfg-static-safety-verifier-exact-lattices--rules)
   - [8.5 Bitwise Operators](#85-bitwise-operators)
   - [8.6 Inline Assembly (`Asm` / `Insert` & Clobber Rules)](#86-inline-assembly-asm--insert--clobber-rules)
   - [8.7 C ABI Exports, Constructors, `FnPtr` & Shared Libraries](#87-c-abi-exports-constructors-fnptr--shared-libraries)
   - [8.8 Bare-Metal & OS Kernel Development (`--freestanding`, MMIO, `Section`, `asm-bin`)](#88-bare-metal--os-kernel-development---freestanding-mmio-section-asm-bin)
   - [8.9 C & C++17 Interop (`Include`, `CInline`, `--cpp`, `CallExternal`, `Extern`)](#89-c--c17-interop-include-cinline---cpp-callexternal-extern)
   - [8.10 Python Ecosystem Interop (`Import Python`, `Py.Eval`, `Py.Exec`, `--python-ext`)](#810-python-ecosystem-interop-import-python-pyeval-pyexec---python-ext)
   - [8.11 Rust Ecosystem Interop (`Import Rust`, `corec pkg add rust`)](#811-rust-ecosystem-interop-import-rust-corec-pkg-add-rust)
   - [8.12 Objective-C & macOS Foundation Bridge (`ObjC.*`, `--link`)](#812-objective-c--macos-foundation-bridge-objc---link)
9. [What to Do When Things Go Right (Workflows & Shipping Playbook)](#9-what-to-do-when-things-go-right-workflows--shipping-playbook)
10. [What to Do When Things Go Wrong (Complete Diagnostic & Panic Playbook)](#10-what-to-do-when-things-go-wrong-complete-diagnostic--panic-playbook)
    - [10.1 Reading CORE Error Messages](#101-reading-core-error-messages)
    - [10.2 Every Compile-Time Error Class & Fix](#102-every-compile-time-error-class--fix)
    - [10.3 Every Runtime Panic Message & Fix](#103-every-runtime-panic-message--fix)
    - [10.4 Toolchain, Linker, NASM, Interop & Platform Troubleshooting](#104-toolchain-linker-nasm-interop--platform-troubleshooting)
11. [Language Server (`corec lsp`) & Interactive REPL (`corec repl`)](#11-language-server-corec-lsp--interactive-repl-corec-repl)
12. [Compiler Architecture & Contributor Guide](#12-compiler-architecture--contributor-guide)
13. [Cookbook: Complete Ready-to-Run Patterns](#13-cookbook-complete-ready-to-run-patterns)
14. [AI Agent Operating Rules & Strict Conventions](#14-ai-agent-operating-rules--strict-conventions)
15. [One-Page Quick-Reference Cheat Sheet](#15-one-page-quick-reference-cheat-sheet)

---

## 1. What Is CORE? (Philosophy & Design)

**CORE** is a dual-level, statically typed, natively compiled programming language built around one promise: **you should never have to throw away your language when a project grows.**

Most developers are forced to split across two worlds:
- Easy, readable scripting languages (Python, JS) that are slow or lack systems control.
- Fast, low-level systems languages (C, C++, Rust, Assembly) that are verbose and intimidating for beginners.

**CORE unifies both worlds in one syntax and one compiler (`corec`)**:
- **Start in 1 line** with `#HIGH` (which is even the **default** if you omit the header!): `print("Hello, world!")`.
- **Write naturally OR concisely**: `range times fuel_cost is total_cost` and `show:[total_cost'aed']` work right alongside `let x = 10`, `x += 5`, `if x < 20 && y != 0:`, and `def double(Box x) returns Box => x * 2`.
- **Use modern, safe abstractions**: `Record`, `Choice` (tagged enums), exhaustive `Match`/`Case`/`Default`, `Option<T>`, `Result<T, E>`, `Try` propagation, monomorphized generics, `Contract`/`Follows` bounds, `Dyn <Contract>` trait-object vtables, first-class capturing closures (`Fn(...) Returns ...`), `Async`/`Await` `Task<T>`, recursive `JsonValue`, POSIX `Regex`, thread-safe `Mutex<T>`, and `Channel<T>`.
- **Automatic deterministic memory**: Every heap-managed object in both `#HIGH` and `#LOW` (`Text`, `List`, `Array`, `Map`, `Record`, `Choice`, `Option`, `Result`, `JsonValue`, `Mutex`, `Channel`, closures) uses **Atomic Reference Counting (ARC)** — no stop-the-world GC pauses, and leak-free by default (`Mem.LiveObjects()` verifies live counts).
- **Flip to `#LOW` when you need raw control**: Fixed-width integers, `CStruct`/`CUnion`, `Alloc`/`Free` (statically verified by a **Basic-Block CFG dataflow solver** for leaks, double-free, use-after-free, invalid free, and lifetime escapes), stack borrows (`Ref`/`MutRef`/`Val`), bitwise ops, inline x86-64/ARM64 assembly (`Asm`/`Insert`), MMIO volatile reads/writes, freestanding bare-metal kernel builds (`--freestanding`), shared libraries (`--shared`), CPython extensions (`--python-ext`), and direct interop with **Python**, **Rust**, **C**, **C++17**, **Assembly**, and **Objective-C**.
- **Two real native backends**:
  - `--backend c` (default): Emits portable C11 compiled with `clang -std=c11 -O3 -pthread -lm` (native arm64 on Apple Silicon, native x86_64/arm64 on Linux).
  - `--backend nasm`: Emits executable System V AMD64 **NASM** assembly (`macho64` on macOS, `elf64` on Linux) linked against CORE's shared C11 runtime.

---

## 2. Installation, Requirements & Setup Verification

### Prerequisites
- **macOS (Apple Silicon)**: **No Python required** — `install.sh` downloads the standalone single-file `corec-macos-arm64` binary (`v0.2.0`).
- **Python 3.12+** (only needed on other platforms without a prebuilt binary, or for compiler development; the local repo `.venv` uses Python 3.15.3 with `pytest` installed).
- **Clang** (recommended — Xcode Command Line Tools on macOS: `xcode-select --install`, or `clang` package on Linux).
- **NASM** (optional — only needed for `--backend nasm`, `corec emit-nasm`, `corec asm-bin`, or `--asm`).
- **Cargo / Rust** (optional — only needed when importing local Rust Cargo crates).

### One-Line Install
- **macOS / Linux**:
  ```bash
  curl -fsSL https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.sh | sh
  ```
  On macOS `arm64`, downloads the standalone `corec-macos-arm64` binary directly into `$HOME/.local/bin/corec` (no Python, `venv`, `pip`, or `git` required). On other platforms, installs from source into `$HOME/.core` (`CORE_HOME`) and links `corec` into `$HOME/.local/bin` (`CORE_BIN_DIR`).
- **Direct Download**: Grab `corec-macos-arm64` or `core-0.2.0.tar.gz` from [GitHub Releases (`v0.2.0`)](https://github.com/Ahsan6712/CORE/releases/tag/v0.2.0).
- **Windows (PowerShell)**: `irm https://raw.githubusercontent.com/Ahsan6712/CORE/main/install.ps1 | iex`

### Installing From Source (Local Repo Development)
```bash
cd /path/to/CORE/core-compiler
python3 -m venv .venv
.venv/bin/pip install -e .
```
If `corec` is not on your `PATH`, invoke `.venv/bin/corec` directly (or add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zshrc` / `~/.bashrc`).

### Verifying Your Installation
```bash
corec --help
corec run examples/production_showcase.core
corec run examples/advanced_showcase.core
corec test examples/advanced_showcase.core
.venv/bin/pytest -v tests/
```
When everything is healthy:
- Every showcase prints its expected output and exits `0`.
- `corec test` reports `test result: ok. N passed; 0 failed`.
- `pytest` passes all 9 test suites (`test_cfg_safety.py`, `test_easy_mode.py`, `test_everyday_and_nasm.py`, `test_mvc_suite.py`, `test_production_wave.py`, `test_simple_commands.py`, `test_universal_pillars.py`, `test_wave1_wave2.py`, `test_wave3_wave4.py` — **159 passed** on both `c` and `nasm`).

---

## 3. Complete `corec` CLI & `core.toml` Reference

### 3.1 All `corec` Subcommands

| Command | Syntax | Purpose |
| :--- | :--- | :--- |
| **`init`** | `corec init [dir] [--name NAME] [--mode HIGH\|LOW]` | Scaffolds `core.toml`, `src/main.core`, and `tests/basic_test.core`. |
| **`check`** | `corec check [file]` | Lexes, parses, lowers to IR, type-checks, checks units/contracts/exhaustiveness, and runs the CFG safety verifier. Prints `OK [#MODE] file (N module(s), M action(s) verified)`. |
| **`run`** | `corec run [file] [--opt O0\|O2\|O3] [--backend c\|nasm] [-- args...]` | Compiles to a temp native binary and executes it, forwarding stdout/stderr, exit code, and trailing CLI arguments to `Args()`/`Sys.Args()`. |
| **`build`** | `corec build [file] [-o OUT] [flags...]` | Builds a standalone native executable, shared library, object file, freestanding kernel module, or CPython extension. |
| **`test`** | `corec test [target] [--backend c\|nasm] [--opt O0\|O2\|O3] [--filter SUBSTR]` | Compiles and runs embedded `Test "name":` blocks natively in isolated per-test invocations. |
| **`fmt`** | `corec fmt [target] [--check]` | Formats `.core` files to canonical 4-space indentation, uppercase `#HIGH`/`#LOW` header, max 1 blank line, single trailing newline. Verifies formatted output still parses! `--check` exits `1` if changes are needed (great for CI). |
| **`repl`** | `corec repl [--mode HIGH\|LOW] [--backend c\|nasm]` | Starts a stateful native-compiled interactive REPL with multi-line block support. |
| **`lsp`** | `corec lsp` | Starts the CORE JSON-RPC 2.0 Language Server over stdio. |
| **`emit-c`** | `corec emit-c <file> [-o out.c] [--freestanding]` | Emits generated C11 source to stdout or a file (use `--freestanding` for zero-libc bare-metal C11). |
| **`emit-nasm`** | `corec emit-nasm <file> [-o out.asm] [--format macho64\|elf64]` | Emits executable x86-64 NASM assembly. |
| **`asm-bin`** | `corec asm-bin <file.asm> -o <out.bin>` | Assembles a raw flat binary with `nasm -f bin` (e.g., a 512-byte 16-bit MBR boot sector). |
| **`pkg`** | `corec pkg add python\|rust <pkg>` / `corec pkg list` | Installs/builds and records Python (`pip`) and Rust (`cargo`) dependencies in `core.toml`. |

### 3.2 All `corec build` Flags

| Flag | Default | Description |
| :--- | :--- | :--- |
| `-o`, `--output` | `<stem>` / `.dylib` / `.so` / `.o` | Output file path. |
| `--opt` | `O3` (or `core.toml`) | Optimization level: `O0`, `O2`, or `O3`. |
| `--backend` | `c` (or `core.toml`) | `c` (portable C11/Clang) or `nasm` (System V AMD64 NASM). |
| `--shared` | off | Build a shared library (`.dylib` on macOS, `.so` on Linux) without `main()`. |
| `--object` | off | Build a relocatable object file (`.o`) without `main()`. |
| `--freestanding` | off | Build bare-metal code with **no libc, no OS runtime, no ARC** (`-ffreestanding -fno-stack-protector -fno-builtin`). |
| `--target <triple>` | host | Cross-compilation target triple (e.g., `x86_64-elf`, `x86_64-apple-darwin`). |
| `--linker-script <path>` | none | Custom linker script passed as `-T <path>`. |
| `--link <lib>` | none | Repeatable flag to link extra libraries or macOS frameworks (e.g., `--link objc --link AppKit`). |
| `--cpp` | off | Compile with `clang++ -std=c++17` for C++ headers/STL interop (`Include <vector>`, `CInline`). |
| `--python-ext <name>` | none | Build an importable CPython C-extension `.so` named `<name>` exporting every `Export Action`. |
| `--asm <file.asm>` | none | Repeatable flag to assemble and link raw NASM `.asm` stub/boot files with the build. |

### 3.3 `core.toml` Project Manifest Schema

Running `corec init my_app --mode HIGH` creates:
```
my_app/
├── core.toml
├── src/
│   └── main.core
└── tests/
    └── basic_test.core
```

Example `core.toml`:
```toml
[package]
name = "my_app"
version = "0.1.0"
mode = "HIGH"            # "HIGH" or "LOW"
entry = "src/main.core"

[build]
backend = "c"            # "c" or "nasm"
opt = "O3"               # "O0", "O2", or "O3"

[dependencies.python]
numpy = "numpy>=2.0"

[dependencies.rust]
serde = "serde"
```

When you are anywhere inside a directory tree containing `core.toml`, you can omit the filename:
```bash
corec check      # checks entry from core.toml
corec run        # builds & runs entry with configured backend & opt
corec build      # builds entry with configured backend & opt
corec test       # discovers and runs all *.core files under project root
```

---

## 4. Dual-Mode Model: `#HIGH`, `#LOW` & Freestanding

Every `.core` compilation unit has a file-level mode:
- **`#HIGH`** (**default** if no directive is written at the top of the file).
- **`#LOW`** (explicit `#LOW` on the first non-empty line, case-insensitive).
- **Mid-file or duplicate** `#HIGH`/`#LOW` directives are always rejected (`ModeDirectiveError`).
- `#` followed by a space or non-directive word (e.g., `# note`, `# high level comment`, `#highlight`) is always a normal comment.

| Capability | `#HIGH` (Default) | `#LOW` | `--freestanding` (`#LOW`) |
| :--- | :--- | :--- | :--- |
| Indentation & core syntax | 4-space, English + symbolic | Identical | Identical |
| Top-level script execution | Yes (no `Action Main:` needed) | Yes | No `main()` (use `Export Action`) |
| Integer math (`Box`) | Hardware overflow-checked (traps) | Unchecked native 64-bit | Unchecked native |
| Float math (`Float`) | Div-by-zero trapped | Unchecked IEEE-754 | Raw C float |
| `Text`/`List`/`Array` indexing | Bounds-checked (traps) | Unchecked / fast | No managed runtime |
| Memory management | Automatic ARC | Automatic ARC for managed types + manual `Alloc`/`Free` CFG-checked | Zero runtime / zero ARC |
| `Record`, `Choice`, `Match`, Generics, `Contract`, `Dyn`, `Option`, `Result`, `Try` | Yes | Yes | Static / C-compatible subset |
| `JsonValue`, `Regex`, `Mutex`, `Channel`, `File`, `Dir`, `Net`, `Sys`, `Time`, `Random`, `Py` | Yes | Yes | No (no OS/libc) |
| `Byte`, `Int8`..`Int64`, `UInt8`..`UInt64`, `CString` | Rejected (`ModeViolationError`) | Allowed | Allowed |
| `Pointer<T>`, `Pointer<mut T>`, `Ref`, `MutRef`, `Val`/`Deref` | Rejected | Allowed (CFG-verified) | Allowed (CFG-verified) |
| `Alloc`, `AllocArray`, `Free`, `CStruct`, `CUnion`, `SizeOf` | Rejected | Allowed (CFG-verified) | `CStruct`/`CUnion`/`SizeOf` |
| Bitwise (`BitAnd`, `BitOr`, `BitXor`, `ShiftLeft`, `ShiftRight`) | Rejected | Allowed | Allowed |
| `Spawn`/`Wait` (`Start Action`/`Join`) | Rejected | Allowed (CFG-verified) | No (no pthreads) |
| `Asm`/`Insert`, `Section`, `VolatileRead`/`VolatileWrite` | Rejected | Allowed (clobber-checked) | Allowed (clobber-checked) |
| `CallExternal`/`Extern`, `ObjC.*`, `Sys.ExecReplace`, `Text.ToCString` | Rejected | Allowed | Manual external symbols only |

### Cross-Mode Imports
A `#HIGH` file **can** `Import` a `#LOW` module to accelerate hot loops or wrap low-level hardware/FFI logic — **as long as** the called `#LOW` `Action`'s parameters and return type are `#HIGH`-safe (no raw `Pointer<T>`, `CStruct`, etc. leaking across the boundary).

---

## 5. How to Learn & Teach CORE (8-Lesson Curriculum)

Whether you are learning programming for the first time, coming from Python/JS/Rust/C, or teaching students in a classroom or workshop, follow this progressive 8-lesson track.

### Mental-Model Bridges (Coming From Other Languages)
- **From Python**: CORE looks almost identical — indentation blocks, `if`/`elif`/`else`, `for x in items:`, `f"{x}"`, `print(...)`, `input()`, `let x = 10`, `def f(Box x) returns Box => x * 2`, `s[:5]`, `pass`. Key differences: CORE compiles to native machine code, variables stay statically typed (inferred by `let`/`is` or explicitly written), and every `Action` parameter has a type.
- **From JavaScript / TypeScript**: `let`/`var`, `==`/`!=`/`<=`/`>=`/`&&`/`||`/`!`, `+=`/`-=`, arrow lambdas `Fn(x) => x * 2`, method chaining `" hi ".Trim().Upper()`, `async`/`await`, `Json.Parse`. Key difference: no `null`/`undefined` crashes — use `Option<T>` (`Some`/`None`) and `Result<T, E>` (`Ok`/`Err`).
- **From Rust**: `Record` ≈ `struct`, `Choice` ≈ `enum`, `Contract` + `Follows` ≈ `trait` + `impl`, `Dyn Contract` ≈ `dyn Trait`, `Match` is exhaustive, `Option<T>`/`Result<T, E>` + `Try` ≈ `?`, generics are monomorphized, and `#LOW` enforces aliasing-XOR-mutability, lifetime dominance, and leak/double-free/use-after-free checks via CFG dataflow analysis. Key difference: `#HIGH` gives you ARC + effortless Python-like ergonomics with no borrow-checker fights.
- **From C / C++**: Flip to `#LOW` for `CStruct`/`CUnion`, fixed-width ints, `Alloc`/`Free`, pointers, `BitAnd`/`ShiftLeft`, `Asm`/`Insert`, `Include <vector>`, `CInline`, `--cpp`, `--shared`, `--object`, `Export Action`, `Constructor Action`, and `VolatileRead`/`VolatileWrite`. Key difference: the compiler catches memory leaks, double-frees, use-after-frees, dangling stack pointers, and undeclared asm clobbers at compile time.

### 8-Lesson Progressive Curriculum

#### Lesson 1 — Hello World, Output & Math (5 minutes)
**Concept**: Zero boilerplate, top-level execution, comments, strings, arithmetic.
```text
# No header needed — defaults to #HIGH!
print("Hello, CORE!")
let apples = 5
let price = 3
let total = apples * price
show("Total cost:", total)
```
**Exercise**: Ask the user for their name with `let name = input("Name: ")` and print `f"Hi {name}, your total is {total}"`.

#### Lesson 2 — Natural Bindings & Dimensional Units (10 minutes)
**Concept**: Plain-English math and catching unit bugs before the program even runs.
```text
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']     # 1718.36 aed
```
**Teaching point**: Show students what happens when you write `[10 'km'] plus [5 's']` — the compiler rejects it with `Incompatible units`! This teaches dimensional correctness immediately.

#### Lesson 3 — Decisions & Loops (15 minutes)
**Concept**: `if`/`elif`/`else`, comparisons, `for..in`, `Range`, `while`, `loop N times`, `break`, `continue`.
```text
let score = 85
if score >= 90:
    print("A")
elif score >= 80:
    print("B")
else:
    print("C")

let sum = 0
for i in Range(1, 11):
    if i == 5:
        continue
    sum += i
show("Sum skipping 5:", sum)
```
**Exercise**: Write FizzBuzz for `Range(1, 31)` using `i % 3 == 0` and `i % 5 == 0`.

#### Lesson 4 — Functions (`Action` / `Def`), Strings & Collections (20 minutes)
**Concept**: Reusable functions, one-line arrows, `List`, `Map`, `Array`, slicing, chaining.
```text
def square(Box x) returns Box => x * x

let tags = "  core,rust,python  ".Trim().Upper().Split(",")
show(Join(tags, " | "))
show(tags[0], tags.Len())

let nums = [1, 2, 3, 4, 5]
let doubled = nums.Filter(Fn(x) => x > 2).Map(square)
show("Sum:", doubled.Reduce(0, Fn(acc, x) => acc + x))
```
**Exercise**: Count word frequencies in a sentence using `Map<Text, Box>`.

#### Lesson 5 — Modeling Data & Eliminating Null Crashes (25 minutes)
**Concept**: `Record`, `Choice`, exhaustive `Match`, `Option<T>`, `Result<T, E>`, `Try`.
```text
Record Player:
    Text Name
    Box Score
    Action AddPoints(Box pts):
        Self.Score += pts

Choice GameEvent:
    Scored(Box Points)
    Reset
    Quit

Action SafeDivide(Box a, Box b) returns Result<Box, Text>:
    if b == 0:
        return Err("cannot divide by zero")
    return Ok(a / b)

Action DoubleDiv(Box a, Box b) returns Result<Box, Text>:
    let q = Try SafeDivide(a, b)
    return Ok(q * 2)

let p = Player("Ada", 0)
p.AddPoints(10)
show(p.Score)                    # 10

let ev = GameEvent.Scored(5)
Match ev:
    Case GameEvent.Scored(pts):
        show(f"Scored {pts}")    # Scored 5
    Case GameEvent.Reset:
        show("Reset")
    Case GameEvent.Quit:
        show("Quit")

show(DoubleDiv(20, 4).Get())     # 10
show(DoubleDiv(20, 0).IsErr())   # True
```
**Teaching point**: Delete one `Case` from a `Match` on `GameEvent` and run `corec check` — demonstrate compile-time exhaustiveness checking!

#### Lesson 6 — Generics, Contracts, Closures & Async (30 minutes)
**Concept**: Writing reusable, type-safe abstractions and tests.
```text
Contract Printable:
    Action Label returns Text

Record Tag Follows Printable:
    Text Name
    Action Label returns Text => f"#{Self.Name}"

Action PrintAll<T Follows Printable>(List<T> items):
    for item in items:
        show(item.Label())

Test "printable tag":
    let t = Tag("core")
    Same(t.Label(), "#core")
    Check(t.Label().StartsWith("#"))
```
Run with `corec test` (and if you combine this with Lesson 5's `DoubleDiv`, add `Same(DoubleDiv(20, 4).Get(), 10)` and `Check(DoubleDiv(20, 0).IsErr())`).

#### Lesson 7 — Real-World Apps: JSON, Regex, Files, HTTP & Concurrency (30 minutes)
**Concept**: Parsing API payloads with `Json.Parse`, extracting fields with `Regex`, reading/writing files, fetching `Net.HttpsGet`, coordinating threads via `Mutex<T>` and `Channel<T>`. (See `examples/production_showcase.core`.)

#### Lesson 8 — Flipping to `#LOW`: Systems, Memory Safety, FFI & Bare Metal (45 minutes)
**Concept**: Introduce `#LOW`, `Alloc`/`Free`, `Ref`/`MutRef`/`Val`, `CStruct`/`SizeOf`, `Spawn`/`Wait`, `Asm`/`Insert`, `Export Action`, `--freestanding`, and dual-mode `Import` (`examples/fast_engine.core` + `examples/bare_metal_kernel.core`).
**Teaching point**: Intentionally omit `Free(p)`, call `Free(p)` twice, or return `Ref(local)` — let students see the CFG verifier catch real systems bugs before the binary even runs!

### Instructor Tips
- **Start in `corec repl`** for live demos — students can type `let x = 10`, then `x + 5`, see `15` instantly, and experiment with errors safely (REPL rolls back failed snippets).
- **Use `corec check` early and often** so students learn to read Rust-style diagnostics (`error[TypeCheckError]`, caret underlines, `= help:` hints).
- **Keep one language all semester**: Use `#HIGH` for CS1 (algorithms, data structures, CLI apps) and `#LOW` for CS2/Systems (pointers, memory management, concurrency, OS labs).

---

## 6. Complete Language Syntax Reference

### 6.1 Structure, Header, Comments & Indentation
- Optional first-line mode header: `#HIGH` or `#LOW` (case-insensitive, no space after `#`, nothing else on the line). Omitting it defaults to `#HIGH`.
- Single-line comments start with `#` (e.g., `# this is a comment`, `Box x = 5  # inline`).
- Blocks are introduced by `:` and indented consistently with spaces (**4 spaces canonical**; tabs raise `LexerError`).
- Blank lines are ignored outside indentation rules.
- Top-level statements execute in order inside an implicit `__core_main` entry point when `Action Main:` is absent. If `Action Main:` exists, it is the program entry point.

### 6.2 Literals: Numbers, Strings, `f"..."` & Booleans
- **Integers (`Box`)**:
  - Decimal: `0`, `42`, `1_000_000` (underscores ignored)
  - Hexadecimal: `0xFF`, `0x0F43`, `0xDEAD_BEEF`
  - Binary: `0b1010_0101`, `0B11`
- **Floats (`Float`)**:
  - Standard: `3.14`, `0.5`, `1_234.567_8`
  - Scientific: `1e5`, `2.5e-3`, `6.022E23`
- **Strings (`Text`)**:
  - Both double-quoted `"..."` and single-quoted `'...'` work.
  - Plain strings are **100% literal** (`"literal {x}"` does NOT interpolate).
  - Escape sequences supported: `\n`, `\t`, `\r`, `\\`, `\"`, `\'`, `\0`.
- **Interpolated strings (`f"..."` / `f'...'`)**:
  - Embed any expression inside `{...}`: `f"x={x}, sum={x + 2}, ok={flag}"`.
  - Literal braces: `{{` and `}}`.
  - Tip: use single quotes around the outer f-string if the inner expression needs double quotes (e.g., `f'val={m.Get("k")}'`), or bind a temporary variable first.
- **Booleans (`Truth`)**: `True`, `False`.
- **List & Array literals**: `[1, 2, 3]` (trailing comma allowed).
- **Map literals**: `{"a": 1, "b": 2}` (trailing comma allowed).
- **Short-form collections** (type inferred):
  ```text
  Nums[10 20 30]            # List<Box>
  Ages[alex[28] bob[22]]    # Map<Text, Box>
  ```

### 6.3 Variables, Bindings & Type Inference
CORE gives you **four** ways to declare variables — use whichever fits your style:
```text
# 1. Explicit type (classic CORE)
Box count = 10
Float pi = 3.14159
Text name = "Ada"
Truth ok = True

# 2. Type inference (Let / Var, case-insensitive)
let age = 25
var message = "hello"
let items = [1, 2, 3]
let doc = Json.Parse('{"a": 1}')

# 3. Natural-language binding (name is expr  OR  expr is name)
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost

# 4. Short-form collection declaration
Scores[95 87 100]
Lookup[us[1] uk[44]]
```
Reassignment:
```text
count = 20
count += 5     # also -=, *=, /=, %=
```
Note: Declaring the same variable name twice in the same scope raises `TypeCheckError`. Shadowing in an inner scope (e.g., inside `If` / `For`) is allowed.

### 6.4 Dimensional Units & Display Formatting
Attach units directly to numeric literals using brackets `[value 'unit']` or `float[value 'unit']`:
```text
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']     # prints: 1718.36 aed
show;[total_cost 'aed']    # prints: 1718.36 aed
show[total_cost 'aed']     # prints: 1718.36 aed
```
Unit rules checked **at compile time**:
- Same-unit `+`/`-`: `[10 'km'] plus [5 'km']` → `[15 'km']`.
- Incompatible `+`/`-`: `[10 'km'] plus [5 's']` → **`TypeCheckError: Incompatible units`**.
- Unit multiplication/cancellation: `'km'` × `'per km'` cancels to dimensionless; `'m'` × `'s'` → `'m*s'`; `'km'` ÷ `'h'` → `'km/h'`.
- Mixed `Box` + `Float` arithmetic automatically promotes `Box` → `Float`.

### 6.5 Complete Type System Reference

| Type | Aliases / Form | Mode | Size / Backing | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **`Box`** | `Num` | Both | 64-bit signed `int64_t` | Overflow-checked in `#HIGH`; unchecked in `#LOW` |
| **`Float`** | `Float64` | Both | 64-bit IEEE-754 `double` | Div-by-zero trapped in `#HIGH` |
| **`Text`** | — | Both | ARC `CoreText*` | Immutable UTF-8 string |
| **`Truth`** | — | Both | `bool` | `True` / `False` |
| **`Void`** | (omitted `Returns`) | Both | `void` | No return value |
| **`JsonValue`** | — | Both | ARC `CoreJson*` | Dynamic JSON tree (null/bool/num/text/array/object) |
| **`List<T>`** | — | Both | ARC `CoreList*` | Growable dynamic list |
| **`Array<T, N>`** | — | Both | ARC `CoreArray*` | Compile-time fixed length `N > 0` |
| **`Map<K, V>`** | — | Both | ARC `CoreMap*` | Keys must be `Text` or `Box`/integer |
| **`Option<T>`** | — | Both | ARC `CoreEnum*` | `None` (tag 0) / `Some(T)` (tag 1) |
| **`Result<T, E>`** | — | Both | ARC `CoreEnum*` | `Ok(T)` (tag 0) / `Err(E)` (tag 1) |
| **`Mutex<T>`** | — | Both | ARC `CoreMutex*` | `pthread_mutex_t`-protected value |
| **`Channel<T>`** | — | Both | ARC `CoreChannel*` | Thread-safe MPMC queue (`pthread_cond_t`) |
| **`Task<T>`** | — | Both | Handle to async task | Returned by `Async Action`, resolved by `Await` |
| **`Fn(P1, ...) Returns R`** | — | Both | ARC `CoreClosure*` | Storable capturing closure (up to 5 params) |
| **`Dyn <Contract>`** | — | Both | ARC `CoreDyn*` | Fat pointer + vtable for dynamic dispatch |
| **`Record`** | User-defined | Both | ARC `CoreObj*` | Fields + `Self` methods + optional generics/`Follows` |
| **`Choice`** | User-defined | Both | ARC `CoreEnum*` | Tagged enum with optional payloads & generics |
| **`Byte`** | — | `#LOW` | `uint8_t` (1 B) | Unsigned byte |
| **`Int8`/`Int16`/`Int32`/`Int64`** | — | `#LOW` | 1/2/4/8 B signed | Exact C ABI fixed-width ints |
| **`UInt8`/`UInt16`/`UInt32`/`UInt64`** | — | `#LOW` | 1/2/4/8 B unsigned | Exact C ABI fixed-width unsigned ints |
| **`CString`** | — | `#LOW` | `const char*` | NUL-terminated C string |
| **`Pointer<T>`** | `Pointer<mut T>` | `#LOW` | 8 B raw pointer | Shared/exclusive borrow or heap owner |
| **`CStruct`** / **`CUnion`** | User-defined | `#LOW` | Native C layout | Exact C ABI struct/union layout |

### 6.6 Operators & Precedence (English + Symbolic)

From lowest precedence to highest:

| Level | Operators | Mode |
| :--- | :--- | :--- |
| 1. Logical OR | `Or` / `or` / `\|\|` | Both |
| 2. Logical AND | `And` / `and` / `&&` | Both |
| 3. Comparison & Contains | `Is Equal To` / `Equals` / `==`, `Is Not Equal To` / `!=`, `Is Less Than` / `<`, `Is Greater Than` / `>`, `Is At Most` / `<=`, `Is At Least` / `>=`, `contains` | Both |
| 4. Bitwise OR | `BitOr` | `#LOW` |
| 5. Bitwise XOR | `BitXor` | `#LOW` |
| 6. Bitwise AND | `BitAnd` | `#LOW` |
| 7. Bit Shifts | `ShiftLeft`, `ShiftRight` | `#LOW` |
| 8. Additive | `+`, `-`, `plus`, `minus` | Both |
| 9. Multiplicative | `*`, `/`, `%`, `times`, `divided by` | Both |
| 10. Unary | `-`, `Not` / `not` / `!`, `Try` | Both |
| 11. Postfix | `.field`, `.method(...)`, `[idx]`, `[a:b]`, `[:b]`, `[a:]` | Both |

Compound assignment statements: `=`, `+=`, `-=`, `*=`, `/=`, `%=`.
Note: In expression position, `n < 10` is unambiguously parsed as a comparison; `Id<Box>(n)` and `Either<Box, Text>.Right("ok")` are parsed as generic calls/references via balanced `<...>` lookahead followed by `(` or `.`.

### 6.7 Control Flow, Loops & Pattern Matching
```text
# Conditionals (all forms equivalent)
if x > 10:
    print("big")
elif x == 10:
    print("exact")
otherwise if x > 0:
    print("small")
else:
    pass

# For..in over Range, List, Array, or Text
for i in Range(5):            # 0, 1, 2, 3, 4
    show(i)
for i in Range(1, 10):        # 1..9
    if i == 3:
        continue
    if i == 7:
        break
    show(i)
for item in my_list:          # works on List<T>, Array<T, N>, Text (char-by-char)
    show(item)

# Loop N Times [as var]
Loop 5 Times as i:
    show(i)

# While
while count > 0:
    count -= 1

# Match (exhaustive on Choice, Option, Result!)
Match shape:
    Case Shape.Circle(r):
        show(Pi * r * r)
    Case Shape.Rect(w, h):
        show(w * h)
    Case Shape.Empty:
        show("Empty")

# Match on literals / Default fallback
Match code:
    Case 200:
        show("OK")
    Case 404:
        show("Not Found")
    Default:
        show("Other")
```
- **Exhaustiveness**: Matching a `Choice`, `Option`, or `Result` without covering every variant AND without a `Default:` arm raises a compile-time `TypeCheckError: Non-exhaustive Match`.
- `Default:` must always be the final arm.
- In `#LOW`, `Break` and `Continue` emit scoped exits verified by the CFG solver — an unfreed heap pointer on a `Break` path raises `MemoryLeakError`.

### 6.8 Functions (`Action`, `Def`, One-Liners, `Async`, `Export`, `Constructor`)
```text
# Standard Action
Action Add(Box a, Box b) Returns Box:
    Return a + b

# Void Action (omit Returns)
Action Log(Text msg):
    show(msg)

# One-liner with => (Action or Def / def)
def double(Box x) returns Box => x * 2
Action greet(Text name) returns Text => f"Hello, {name}!"

# Async Action (returns Task<T>)
Async Action FetchWork(Box x) Returns Box:
    Return x * x + 1

Task<Box> t = FetchWork(6)
Box ans = Await t
```
And in `#LOW` mode for C ABI exports, library constructors, and custom linker sections:
```text
#LOW
# C ABI Export (unmangled default-visibility symbol)
Export Action core_add(Box a, Box b) Returns Box:
    Return a + b

# Library load hook (__attribute__((constructor)))
Constructor Action init_lib():
    show("library loaded")

# Custom linker section placement
Section "__TEXT,__boot" Export Action boot_entry():
    Asm "nop"
```

### 6.9 `Record`, `Choice`, Generics & `Contract` (`Follows`, `Dyn`)
```text
# Interface / trait
Contract Printable:
    Action ShowLabel Returns Text

# Record conforming to Contract(s)
Record User Follows Printable:
    Text Name
    Box Level
    Action ShowLabel Returns Text:
        Return f"{Self.Name} (Lv.{Self.Level})"
    Action LevelUp:
        Self.Level += 1

# Generic Record (monomorphized — zero runtime overhead)
Record Pair<A, B>:
    A First
    B Second
    Action GetFirst Returns A => Self.First
    Action GetSecond Returns B => Self.Second

# Generic Choice (tagged enum)
Choice Either<L, R>:
    Left(L Value)
    Right(R Value)

# Generic Action with Contract bound + type inference
Action FormatOne<T Follows Printable>(T item) Returns Text => item.ShowLabel()
Action Identity<T>(T x) Returns T => x

# Dynamic dispatch (trait object vtable — heterogeneous collections!)
Action PrintAny(Dyn Printable item):
    show(item.ShowLabel())

List<Dyn Printable> items = [User("Ada", 99)]
for it in items:
    PrintAny(it)
```
- **Type Inference**: `Pair("score", 42)` infers `Pair<Text, Box>`; `Identity(42)` infers `Box`; explicit args like `Identity<Text>("hi")` and `Either<Box, Text>.Right("ready")` are also supported.
- **Generic zero-arg variants**: `Either<Box, Text>.Empty` works with explicit generic type arguments or expected assignment type.

### 6.10 Error Handling: `Option<T>`, `Result<T, E>` & `Try`
CORE has no hidden null pointers or unchecked exceptions. Absence and failure are explicit in the type system:

```text
# Option<T>: Some(val) or None
Option<Box> found = Some(42)
Option<Box> empty = None
show(found.HasValue(), empty.IsEmpty())   # True True
show(found.Get(), empty.Or(99))           # 42 99

# Result<T, E>: Ok(val) or Err(err)
Action ParsePos(Text raw) Returns Result<Box, Text>:
    let n = Int(raw)
    if n <= 0:
        return Err("must be positive")
    return Ok(n)

# Try propagates Err / None early to the enclosing Action!
Action DoublePos(Text raw) Returns Result<Box, Text>:
    let n = Try ParsePos(raw)
    return Ok(n * 2)

Action MaybeDouble(Option<Box> opt) Returns Option<Box>:
    let n = Try opt
    return Some(n * 2)
```
- **Method aliases**:
  - `Option<T>`: `.IsSome()` / `.HasValue()`, `.IsNone()` / `.IsEmpty()`, `.Unwrap()` / `.Get()`, `.UnwrapOr(d)` / `.Or(d)`.
  - `Result<T, E>`: `.IsOk()`, `.IsErr()`, `.Unwrap()` / `.Get()`, `.UnwrapErr()` / `.GetErr()`, `.UnwrapOr(d)` / `.Or(d)`.
- In `#LOW`, `Try` early-return paths are verified by the CFG solver — an unfreed heap allocation before `Try` raises `MemoryLeakError`.

### 6.11 First-Class Closures, Lambdas & Functional Combinators
Closures are **ARC-managed, storable first-class values** (supporting up to 5 parameters) that capture outer local variables by value:

```text
# Returning a capturing closure
Action MakeAdder(Box delta) Returns Fn(Box) Returns Box:
    Return Fn(Box x) => x + delta

# Named Action used as a first-class function value
Action Square(Box x) Returns Box => x * x

# Passing a closure parameter
Action ApplyTwice(Fn(Box) Returns Box f, Box x) Returns Box => f(f(x))

Fn(Box) Returns Box add5 = MakeAdder(5)
Fn(Box) Returns Box sq = Square
show(add5(10), ApplyTwice(add5, 1), sq(4))   # 15 11 16

# Inline lambdas with List combinators (untyped or typed params)
let factor = 3
let nums = [1, 2, 3, 4, 5]
let res = nums.Filter(Fn(x) => x > 2).Map(Fn(x) => x * factor).Reduce(0, Fn(acc, x) => acc + x)
let any_big = nums.Any(Fn(x) => x == 5)
let all_pos = nums.All(Fn(x) => x > 0)
```

### 6.12 Indexing & Python-Style Slicing
```text
let s = "hello world"
show(s[0])        # "h"
show(s[:5])       # "hello"
show(s[6:])       # "world"
show(s[0:5])      # "hello"
show(s[:])        # "hello world"

let arr = [10, 20, 30]
arr[1] = 99
show(arr[1])      # 99
```
*(In `#HIGH`, out-of-bounds indexing/slicing panics cleanly with `index out of bounds` / `slice index out of bounds` / `List index out of bounds` / `Array index out of bounds`.)*

### 6.13 Multi-File Modules (`Import`)
```text
Import "math_lib.core"                   # unqualified imports
Import "fast_engine.core" as Engine      # aliased imports (.core extension optional)
let sum = Engine.FastSumRange(10)
```
- Diamond imports are automatically deduplicated.
- Circular imports (`A -> B -> A`) and self-imports are rejected with `CoreImportError`.
- Imported `Action`s, `Record`s, `Choice`s, `Contract`s, and generic templates are all visible to the importing module.

### 6.14 Embedded Testing (`Test`, `Assert`/`Check`, `AssertEqual`/`Same`)
```text
Test "arithmetic works":
    Same(2 + 2, 4)
    Check(10 > 3, "ten should exceed three")
    Assert(True)
    AssertEqual("CORE".Lower(), "core")
```
Run with `corec test [file_or_dir] [--backend c|nasm] [--filter SUBSTR]`.
Each `Test "..."` executes as an isolated native process invocation `[bin, idx]`, so a panic in one test never prevents the remaining tests from running.

### 6.15 Complete Keyword Reference (Case-Sensitive & Case-Insensitive)

**Primary keywords (`KEYWORDS` in `tokens.py`)**:
- **Types**: `Box`, `Num`, `Float`, `Float64`, `Text`, `Truth`, `JsonValue`, `List`, `Map`, `Array`, `Option`, `Result`, `Mutex`, `Channel`, `Byte`, `Int8`, `Int16`, `Int32`, `Int64`, `UInt8`, `UInt16`, `UInt32`, `UInt64`, `CString`, `Pointer`, `mut`
- **Declarations & modules**: `Import`, `as`, `Action`, `Def`, `Returns`, `Return`, `Record`, `Choice`, `Contract`, `Fn`, `Let`, `Var`, `CStruct`, `CUnion`
- **Values & ADT**: `Some`, `None`, `Ok`, `Err`, `Try`, `Range`, `True`, `False`
- **Control flow**: `If`, `Elif`, `Otherwise`, `Else`, `Loop`, `Times`, `While`, `For`, `in`, `Break`, `Continue`, `Pass`, `Match`, `Case`, `Default`
- **Logic & bitwise**: `And`, `Or`, `Not`, `BitAnd`, `BitOr`, `BitXor`, `ShiftLeft`, `ShiftRight`
- **Testing**: `Assert`, `Check` (contextual), `AssertEqual`, `Same`
- **`#LOW` systems**: `Allocate`/`Alloc`, `AllocateArray`/`AllocArray`, `Free`, `AddressOf`/`Ref`, `AddressOfMut`/`MutRef`, `Deref`/`Val` (contextual), `ByteSizeOf`/`SizeOf`, `Start`/`Spawn`, `Join`/`Wait`, `Insert`/`Asm`, `Clobbers`, `CallExternal`, `Function`, `Convention`, `With`, `Into`
- **Contextual keywords** (not reserved globally so you can still use them as identifiers where unambiguous): `Test`, `Follows`, `Export`, `Constructor`, `Async`, `Await`, `Dyn`, `Task`, `Include`, `CInline`, `Section`, `VolatileRead`, `VolatileWrite`, `FnPtr`, `Extern`, `Check`, `Val`, `Python`, `Rust`, `lib`

**Case-insensitive keywords (`CI_KEYWORDS`)**: `if`, `elif`, `otherwise`, `else`, `loop`, `times`, `while`, `for`, `in`, `break`, `continue`, `pass`, `let`, `var`, `def`, `action`, `returns`, `return`, `record`, `choice`, `match`, `case`, `default`, `and`, `or`, `not`, `plus`, `minus`, `contains`.

---

## 7. Complete Standard Library & Built-in API Reference

### 7.1 Simplified One-Word Commands Master Map

Every simplified command works in **both `#HIGH` and `#LOW`** (except `#LOW`-only items) and on **both `c` and `nasm`** backends. All original namespaced forms also remain supported!

| Simple Command | Equivalent Long Form | Category |
| :--- | :--- | :--- |
| `Show(...)` / `show(...)` / `Print(...)` / `print(...)` | `Screen.Write(...)` | Output (variadic!) |
| `Ask([prompt])` / `ask([prompt])` / `input([prompt])` | `Input.ReadLine([prompt])` / `Screen.Read([prompt])` | Input |
| `Check(cond [, msg])` | `Assert(cond [, msg])` | Assertion |
| `Same(a, b)` | `AssertEqual(a, b)` | Equality assertion |
| `Int(x)` / `int(x)` | `Convert.ToBox(x)` | Conversion |
| `Float(x)` / `float(x)` / `Num(x)` | `Convert.ToFloat(x)` | Conversion |
| `Str(x)` / `str(x)` | `Convert.ToText(x)` | Conversion |
| `Len(x)` / `len(x)` | `.Length()` | Length (`Text`/`List`/`Array`/`Map`) |
| `Pi` / `pi` | `Math.Pi` | Math constant |
| `Sqrt`, `Pow`, `Abs`, `Floor`, `Ceil`, `Round`, `Sin`, `Cos`, `Tan`, `Log`, `Min`, `Max`, `Clamp` | `Math.*` | Math (case-insensitive) |
| `Join(list, sep)` / `join(list, sep)` | `Text.Join(list, sep)` | Text |
| `ParseJson(s)`, `ToJson(m)`, `JsonGet(s, k)` | `Json.ParseObject`, `Json.StringifyMap`, `Json.Get` | JSON (flat) |
| `ReadFile(p)`, `WriteFile(p, s)`, `AppendFile(p, s)`, `HasFile(p)`, `DeleteFile(p)` | `File.*` | File I/O |
| `HasDir(p)`, `MakeDir(p)`, `ListDir(p)` | `Dir.*` | Directories |
| `Listen(h, p)`, `Port(fd)`, `Accept(fd)`, `Connect(h, p)`, `Send(fd, s)`, `Recv(fd, n)`, `Close(fd)`, `HttpGet(h, p, path)` | `Net.*` | Networking |
| `Now()`, `Sleep(ms)` | `Time.NowMs()`, `Time.SleepMs(ms)` | Time |
| `Seed(n)`, `RandInt(lo, hi)`, `RandFloat()` | `Random.*` | Random |
| `Args()`, `Env(name)`, `Exit(code)`, `RunCmd(cmd)` | `Sys.*` | System |
| `Alloc(T)`, `AllocArray(T, n)`, `Free(p)` | `Allocate`, `AllocateArray`, `Free` | `#LOW` heap |
| `Ref(v)`, `MutRef(v)`, `Val(p)`, `SizeOf(T)` | `AddressOf`, `AddressOfMut`, `Deref`, `ByteSizeOf` | `#LOW` pointers/layout |
| `Asm "..." [Clobbers [...]]` | `Insert "..." [Clobbers [...]]` | `#LOW` inline asm |
| `Extern "lib" "fn"(...) [Into v]` | `CallExternal "lib" Function "fn" ...` | `#LOW` C FFI |
| `Spawn Fn(...) as W` / `Wait W` | `Start Action Fn(...) as W` / `Join W` | `#LOW` threads |

*(User-defined `Action`s with the same name take precedence over simplified built-in aliases.)*

### 7.2 Output & Input (`Show`, `Print`, `Ask`, `Input`, `Screen`)
- `Show()` / `show()` / `print()` — prints blank line (`\n`).
- `Show(x)` — prints any `Box`, `Float`, `Text`, `Truth`, or fixed-width int followed by `\n`.
- `Show(a, b, c)` / `print(a, b, c)` — converts each arg to `Text`, separates with a single space, prints `\n`.
- `show:'text'`, `show['text']`, `show;[val]`, `show:[val'unit']`, `show;[val 'unit']`, `show[val 'unit']` — natural/unit display forms.
- `Screen.Write(...)` — canonical form of `Show(...)`.
- `Ask([prompt])` / `input([prompt])` / `Input.ReadLine([prompt])` / `Screen.Read([prompt])` → `Text` (reads one line from stdin, strips trailing newline).
- `ask:"Prompt: "` / `ask["Prompt: "]` — natural shorthand.
- `Screen.ReadAll()` → `Text` (reads all of stdin until EOF).

### 7.3 Conversions & Length (`Int`, `Float`, `Str`, `Len`, `Convert`)
- `Convert.ToBox(x)` / `Int(x)` → `Box` (from `Box`, `Float`, `Text`, `Truth`, or fixed-width int).
- `Convert.ToFloat(x)` / `Float(x)` / `Num(x)` → `Float` (from `Box`, `Float`, `Text`, or fixed-width int).
- `Convert.ToText(x)` / `Str(x)` → `Text` (from `Box`, `Float`, `Text`, `Truth`, or fixed-width int).
- `Len(x)` → `Box` (works on `Text`, `List<T>`, `Array<T, N>`, `Map<K, V>`).

### 7.4 `Math` & Dimensional Constants
- `Math.Pi` / `Pi` / `pi` → `Float` (`3.14159265358979323846`).
- Unary (accepts `Float` or `Box`, returns `Float`): `Sqrt(x)`, `Floor(x)`, `Ceil(x)`, `Round(x)`, `Sin(x)`, `Cos(x)`, `Tan(x)`, `Log(x)`.
- `Abs(x)` → preserves type (`Box` → `Box`, `Float` → `Float`).
- Binary: `Pow(a, b)` → `Float`; `Min(a, b)`, `Max(a, b)` → `Box` if both args are ints, else `Float`.
- Ternary: `Clamp(x, lo, hi)` → `Float`.

### 7.5 `Text` (Namespace + Instance Methods + `CString`)
- **Instance methods** (chainable on any `Text` expression or literal!):
  - `.Length()` / `.Len()` → `Box`
  - `.Trim()` → `Text`
  - `.Upper()` → `Text`
  - `.Lower()` → `Text`
  - `.Replace(old, new)` → `Text`
  - `.Contains(sub)` / `.Has(sub)` → `Truth`
  - `.StartsWith(prefix)` / `.Starts(prefix)` → `Truth`
  - `.EndsWith(suffix)` / `.Ends(suffix)` → `Truth`
  - `.Find(sub)` → `Box` (0-based index, or `-1` if absent)
  - `.Split(sep)` → `List<Text>`
  - `.Slice(start, end)` → `Text` (same as `s[start:end]`)
  - `.ToCString()` → `CString` (**`#LOW` only**)
- **Namespace / static forms**: `Text.Length(s)`, `Text.Contains(s, sub)`, `Text.Slice(s, a, b)`, `Text.Trim(s)`, `Text.Upper(s)`, `Text.Lower(s)`, `Text.Replace(s, old, new)`, `Text.StartsWith(s, p)`, `Text.EndsWith(s, suf)`, `Text.Find(s, sub)`, `Text.Split(s, sep)`, `Text.Join(list, sep)` (also `Join(list, sep)`).
- **`#LOW` C string helper**: `CString.ToText(cs)` → `Text`.

### 7.6 `List<T>`, `Array<T, N>` & `Map<K, V>`
- **`List<T>`**:
  - `.Push(val)` → `Void`
  - `.Pop()` → `T` (panics if empty)
  - `.Length()` / `.Len()` → `Box`
  - `.Contains(val)` / `.Has(val)` → `Truth`
  - `.Reverse()` → `Void` (in-place)
  - `.Sort()` → `Void` (in-place; supports `Box`, `Float`, `Text`)
  - `.RemoveAt(idx)` / `.Drop(idx)` → `T` (bounds-checked in `#HIGH`)
  - `.Clear()` → `Void`
  - `.Map(cb)` → `List<U>` (accepts lambda, closure var, or `Action`)
  - `.Filter(cb)` → `List<T>` (callback returns `Truth`)
  - `.Reduce(init, cb)` → `Acc` (callback `(Acc, T) => Acc`)
  - `.Any(cb)` → `Truth` (short-circuits on first `True`)
  - `.All(cb)` → `Truth` (short-circuits on first `False`)
  - Indexing: `lst[i]`, `lst[i] = val`
- **`Array<T, N>`**: `.Length()` / `.Len()` → `Box`, indexing `arr[i]`, `arr[i] = val`.
- **`Map<K, V>`** (`K` is `Text` or integer):
  - `.Set(key, val)` → `Void`
  - `.Get(key)` → `V` (panics if key not found; same as `m[key]`)
  - `.Has(key)` → `Truth`
  - `.Remove(key)` / `.Drop(key)` → `Truth`
  - `.Length()` / `.Len()` → `Box`
  - `.Keys()` → `List<K>`
  - `.Clear()` → `Void`
  - Indexing: `m[k]`, `m[k] = v`

### 7.7 `Json` & Recursive `JsonValue` Trees
CORE has **two** JSON layers:
1. **Recursive `JsonValue` API (recommended for real apps)**:
   - Constructors & parsing:
     - `Json.Parse(raw)` → `Result<JsonValue, Text>`
     - `Json.Null()` → `JsonValue`
     - `Json.EmptyObject()` → `JsonValue`
     - `Json.EmptyArray()` → `JsonValue`
     - `Json.FromText(s)` / `Json.FromBox(n)` / `Json.FromFloat(f)` / `Json.FromTruth(b)` → `JsonValue`
   - Type checks: `.IsNull()`, `.IsTruth()`, `.IsNumber()`, `.IsText()`, `.IsArray()`, `.IsObject()` → `Truth`
   - Extraction: `.AsTruth()` → `Truth`, `.AsBox()` → `Box`, `.AsFloat()` → `Float`, `.AsText()` → `Text`
   - Navigation & mutation: `.Get(key)` → `Option<JsonValue>`, `.At(idx)` → `Option<JsonValue>`, `.Length()` → `Box`, `.Keys()` → `List<Text>`, `.Set(key, jval)`, `.Push(jval)`, `.Stringify()` → `Text`
2. **Flat object helpers** (convenience):
   - `Json.ParseObject(raw)` / `ParseJson(raw)` → `Result<Map<Text, Text>, Text>`
   - `Json.StringifyMap(map)` / `ToJson(map)` → `Text`
   - `Json.Get(raw, key)` / `JsonGet(raw, key)` → `Option<Text>`

### 7.8 `Regex` (POSIX Extended Regular Expressions)
All return `Result<..., Text>` so invalid regex patterns return `Err(message)` instead of crashing:
- `Regex.IsMatch(pattern, text)` → `Result<Truth, Text>`
- `Regex.Find(pattern, text)` → `Result<Option<Text>, Text>`
- `Regex.FindAll(pattern, text)` → `Result<List<Text>, Text>`
- `Regex.Replace(pattern, text, replacement)` → `Result<Text, Text>`

### 7.9 `File` (Text & Binary I/O)
- `File.Read(path)` / `ReadFile(path)` → `Text`
- `File.Write(path, content)` / `WriteFile(path, content)` → `Truth`
- `File.Append(path, content)` / `AppendFile(path, content)` → `Truth`
- `File.Exists(path)` / `HasFile(path)` → `Truth`
- `File.Delete(path)` / `DeleteFile(path)` → `Truth`
- `File.ReadBytes(path)` → `List<Box>` (byte values `0..255`)
- `File.WriteBytes(path, bytes)` → `Truth` (`bytes` is `List<Box>`)

### 7.10 `Dir` (Filesystem Directories & Recursive Walk)
- `Dir.Exists(path)` / `HasDir(path)` → `Truth`
- `Dir.IsDir(path)` → `Truth`
- `Dir.Create(path)` / `MakeDir(path)` → `Truth`
- `Dir.List(path)` / `ListDir(path)` → `List<Text>` (sorted entries excluding `.` and `..`)
- `Dir.Walk(path)` → `List<Text>` (recursive listing)

### 7.11 `Net` (TCP Sockets, HTTP & HTTPS)
- `Net.TcpListen(host, port)` / `Listen(host, port)` → `Box` (socket fd; pass `port = 0` for ephemeral port)
- `Net.LocalPort(fd)` / `Port(fd)` → `Box` (actual bound port)
- `Net.TcpAccept(fd)` / `Accept(fd)` → `Box` (client fd)
- `Net.TcpConnect(host, port)` / `Connect(host, port)` → `Box` (socket fd)
- `Net.Send(fd, data)` / `Send(fd, data)` → `Box` (bytes sent)
- `Net.Receive(fd, max_bytes)` / `Recv(fd, max_bytes)` → `Text`
- `Net.Close(fd)` / `Close(fd)` → `Void`
- `Net.HttpGet(host, port, path)` / `HttpGet(host, port, path)` → `Text`
- `Net.HttpsGet(url)` → `Result<Text, Text>`

### 7.12 `Time` & `Random`
- `Time.NowMs()` / `Now()` → `Box` (Unix epoch milliseconds)
- `Time.SleepMs(ms)` / `Sleep(ms)` → `Void`
- `Random.Seed(seed)` / `Seed(seed)` → `Void` (deterministic xorshift64*)
- `Random.Int(lo, hi)` / `RandInt(lo, hi)` → `Box` (inclusive; panics if `hi < lo`)
- `Random.Float()` / `RandFloat()` → `Float` (`[0.0, 1.0)`)

### 7.13 `Sys` (Args, Env, Exit, Exec, ExecOutput, ExecReplace)
- `Sys.Args()` / `Args()` → `List<Text>` (`Args()[0]` is program path, `Args()[1]` is first CLI arg)
- `Sys.Env(name)` / `Env(name)` → `Option<Text>`
- `Sys.Exit(code)` / `Exit(code)` → `Void` (exits process with integer status)
- `Sys.Exec(cmd)` / `RunCmd(cmd)` → `Box` (shell exit code via `system()`)
- `Sys.ExecOutput(cmd)` → `Result<Text, Text>` (captures stdout)
- `Sys.ExecReplace(prog, args)` → `Box` (**`#LOW` only**; replaces current process via `exec` family)

### 7.14 Concurrency (`Mutex<T>`, `Channel<T>`, `Task<T>`, `Spawn`/`Wait`)
- **`Mutex<T>`** (available in both `#HIGH` and `#LOW`):
  - `Mutex<T>.New(initial_value)` → `Mutex<T>`
  - `.Get()` → `T` (locked read)
  - `.Set(val)` → `Void` (locked write)
  - `.Update(Fn(T v) => new_v)` → `Void` (atomic lock → read → callback → write → unlock)
- **`Channel<T>`** (thread-safe MPMC queue):
  - `Channel<T>.New()` → `Channel<T>`
  - `.Send(val)` → `Void` (panics if sent on closed channel)
  - `.Recv()` → `Option<T>` (blocks until item arrives or channel closes)
  - `.TryRecv()` → `Option<T>` (non-blocking)
  - `.Close()` → `Void`
  - `.Length()` → `Box`
- **`Async`/`Await` (`Task<T>`)**:
  - `Async Action Foo(Box x) Returns Box:` → calling `Foo(6)` returns `Task<Box>` running on a worker thread.
  - `Box v = Await t` blocks and retrieves the result.
- **Structured `#LOW` threads**: `Spawn Worker(arg) as W1` (or `Start Action Worker(arg) as W1`) and `Wait W1` (or `Join W1`).

### 7.15 Memory Management & Deterministic ARC (`Mem.LiveObjects()`)
All managed heap objects (`Text`, `List`, `Array`, `Map`, `Record`, `Choice`, `Option`, `Result`, `JsonValue`, `Mutex`, `Channel`, `Fn` closures, `Dyn`) carry an atomic reference-count header (`CoreArcHeader`).
- When a variable leaves scope, is reassigned, or is overwritten in a collection, its reference count is atomically decremented and freed immediately upon reaching `0`.
- `Mem.LiveObjects()` returns the current live ARC object count as `Box` — use it in tests and benchmarks to verify zero leaks across loops:
  ```text
  let base = Mem.LiveObjects()
  for i in Range(100):
      let tmp = BuildSummary(i)
  let delta = Mem.LiveObjects() - base
  Same(delta, 0)
  ```
- **Caveat**: Avoid creating strong reference cycles (e.g., `Record A` holding `B` holding `A`); break cycles explicitly before exit.
- In `--freestanding` builds, ARC and managed allocations are disabled completely so emitted code has zero runtime dependencies.

---

## 8. Complete `#LOW` Systems, Bare-Metal & Polyglot Interop Reference

### 8.1 Fixed-Width Types, `CStruct`, `CUnion` & `SizeOf`
```text
#LOW
CStruct Pixel:
    Byte R
    Byte G
    Byte B
    Byte A

CUnion Reg32:
    UInt32 Full
    Int32 Signed

Box sz = SizeOf(Pixel)    # 4 (alias: ByteSizeOf)
```
Supported fixed-width types: `Byte`, `Int8`, `Int16`, `Int32`, `Int64`, `UInt8`, `UInt16`, `UInt32`, `UInt64`, `CString`.

### 8.2 Manual Heap Memory (`Alloc`, `AllocArray`, `Free`)
```text
#LOW
Pointer<mut Box> buf = AllocArray(Box, 4)
buf[0] = 100
buf[1] = 200
Free(buf)

# Ownership transfer via Return is allowed!
Action MakeBox(Box v) Returns Pointer<mut Box>:
    Pointer<mut Box> p = Alloc(Box)
    Val(p) = v
    Return p
```
Aliases: `Alloc` = `Allocate`, `AllocArray` = `AllocateArray`, `Free` = `Free`.

### 8.3 Stack Pointers & Borrowing (`Ref`, `MutRef`, `Val`/`Deref`)
- `Pointer<T> p = Ref(x)` (`AddressOf(x)`): **shared borrow** — multiple readers allowed; direct mutation and `MutRef(x)` blocked.
- `Pointer<mut T> p = MutRef(x)` (`AddressOfMut(x)`): **exclusive borrow** — only one mutable pointer; NO other reads or writes of `x` until `p`'s scope ends.
- `Val(p)` (`Deref(p)`) reads or writes (`Val(p) = 42`).

### 8.4 CFG Static Safety Verifier (Exact Lattices & Rules)
`OwnershipTracker` runs a monotonic worklist fixed-point solver over each `Action`'s Basic-Block Control-Flow Graph (CFG):
- **Heap State Lattice (`HeapStatus`)**: `ALIVE`, `FREED`, `TRANSFERRED`, `MAYBE_FREED`.
  - Freeing in both `If` and `Else` → `FREED` (valid).
  - Freeing in only one branch → `MAYBE_FREED` → raises `MemoryLeakError` on scope exit, or `DoubleFreeError` / `UseAfterFreeError` on subsequent `Free`/read.
  - Early `Return` / `Try` exit paths are checked independently — leaking before `Return` or `Try` raises `MemoryLeakError`.
  - Loop back-edges merge `ALIVE ⊔ FREED = MAYBE_FREED`, rejecting double-free of an outer pointer inside a loop while allowing per-iteration `Alloc`+`Free` inside the loop body.
  - Overwriting an `ALIVE` heap pointer without freeing it first raises `MemoryLeakError`.
- **Worker State Lattice (`WorkerStatus`)**: `ACTIVE`, `JOINED`, `MAYBE_ACTIVE`.
  - Branch-asymmetric `Join`/`Wait` merges to `MAYBE_ACTIVE` → raises `UnjoinedWorkerError`.
- **Lifetime Dominance (`'pointee >= 'pointer`)**: Returning or escaping a pointer to a local stack variable raises `LifetimeEscapeError`.
- **Concurrency Safety**: Active workers holding conflicting borrows on the same variable raise `ConcurrencyHazardError`.

### 8.5 Bitwise Operators
`BitAnd`, `BitOr`, `BitXor`, `ShiftLeft`, `ShiftRight` (`#LOW` only):
```text
#LOW
let packed = (0xFF ShiftLeft 8) BitOr 0x80
let low_byte = packed BitAnd 0xFF
```

### 8.6 Inline Assembly (`Asm` / `Insert` & Clobber Rules)
```text
#LOW
Asm "nop"
Insert "mov r12d, 7" Clobbers ["r12"]
```
- **Protected registers** (forbidden to mutate — raises `ProtectedRegisterClobberError`):
  - x86-64: `rsp`, `rbp`
  - ARM64: `sp`, `x29` (`fp`), `x30` (`lr`)
- **Callee-saved registers** (must be listed in `Clobbers [...]` or raises `UndeclaredClobberError`):
  - x86-64: `rbx`, `r12`, `r13`, `r14`, `r15`
  - ARM64: `x19`–`x28`
- The NASM backend automatically pushes/pops declared callee-saved clobbers around the inline assembly block.

### 8.7 C ABI Exports, Constructors, `FnPtr` & Shared Libraries
```text
#LOW
Export Action add_nums(Box a, Box b) Returns Box:
    Return a + b

Constructor Action on_load():
    show("loaded")

Pointer<Byte> cb = FnPtr(add_nums)
```
Build with:
```bash
corec build mylib.core --shared -o libmylib.dylib   # macOS (.so on Linux)
corec build mylib.core --object -o mylib.o         # relocatable object file
```

### 8.8 Bare-Metal & OS Kernel Development (`--freestanding`, MMIO, `Section`, `asm-bin`)
```text
#LOW
Section "__TEXT,__boot" Export Action boot_entry():
    Asm "nop"

Export Action kernel_main(Pointer<mut UInt16> vga_buf):
    VolatileWrite(vga_buf, 0x0F43)   # white 'C' on black background
    UInt16 cell = VolatileRead(vga_buf)
```
*(Compile with `--freestanding --object` below rather than `corec run`.)*
Build commands:
```bash
# Zero-libc object file for host or cross-target
corec build examples/bare_metal_kernel.core --freestanding --object -o kernel.o
corec build examples/bare_metal_kernel.core --freestanding --target x86_64-elf --object -o kernel.o

# Emit raw freestanding C11
corec emit-c examples/bare_metal_kernel.core --freestanding -o kernel.c

# Assemble a 512-byte 16-bit MBR boot sector
corec asm-bin boot.asm -o boot.bin

# Link raw NASM stubs with a CORE binary
corec build use_stub.core --target x86_64-apple-darwin --asm stub.asm -o app
```

### 8.9 C & C++17 Interop (`Include`, `CInline`, `--cpp`, `CallExternal`, `Extern`)
```text
#LOW
# Inline C++17 STL (build with: corec build app.core --cpp -o app)
Include <vector>
Include <numeric>
CInline "static int64_t cpp_sum(int64_t n) { std::vector<int64_t> v(n); std::iota(v.begin(), v.end(), 1); return std::accumulate(v.begin(), v.end(), int64_t{0}); }"
Box total = CInline<Box>("cpp_sum(10)")
show(total)   # 55

# Calling C libraries
CallExternal "libc" Function "puts" Convention cdecl With ("FFI ready")
Box result = 0
Extern "libc" "abs"(-42) Into result
show(result)   # 42
```
Supported calling conventions: `cdecl`, `stdcall`, `fastcall`. Extra libraries/frameworks are passed with `--link <lib>` (on macOS, framework names like `AppKit`, `Foundation`, `WebKit` automatically emit `-framework <name>`).

### 8.10 Python Ecosystem Interop (`Import Python`, `Py.Eval`, `Py.Exec`, `--python-ext`)
```text
#HIGH
# 1. Embed Python libraries via CPython C API
Import Python lib[math]
Import Python lib[platform] as Plat
show(math.factorial(5), math.sqrt(81.0), Plat.system())

# 2. Direct Python evaluation
Truth ok = Py.Exec("x = 20 + 22")
Text val = Py.Eval("str(x * 2)")
show(ok, val)   # True 84
```
Build a **CORE-powered native CPython extension (`.so`)** importable from Python:
```bash
corec build core_py_demo.core --python-ext core_py_demo -o core_py_demo.so
python3 -c "import core_py_demo; print(core_py_demo.core_mul(6, 7))"
```
*(Every `Export Action` in the `.core` file becomes a native Python function.)*

### 8.11 Rust Ecosystem Interop (`Import Rust`, `corec pkg add rust`)
```text
#HIGH
Import Rust lib["./my_rust_crate"] as R
Box val = R.rust_mul_add(6, 7)
```
Manage Python and Rust deps in `core.toml`:
```bash
corec pkg add python numpy>=2.0
corec pkg add rust ./my_rust_crate
corec pkg list
```

### 8.12 Objective-C & macOS Foundation Bridge (`ObjC.*`, `--link`)
```text
#LOW
Pointer<Byte> s = ObjC.NSString("Hello from CORE!")
Pointer<Byte> sel = ObjC.Sel("uppercaseString")
Pointer<Byte> up = ObjC.Msg0(s, sel)
show(ObjC.ToText(up))   # HELLO FROM CORE!
```
Full `ObjC` API (`#LOW` only): `ObjC.Class(name)`, `ObjC.Sel(name)`, `ObjC.NSString(text)`, `ObjC.ToText(obj)`, `ObjC.Msg0(obj, sel)`, `ObjC.Msg1(obj, sel, a0)`, `ObjC.Msg2(obj, sel, a0, a1)`, `ObjC.AddMethod(cls, sel, imp, types)`.

---

## 9. What to Do When Things Go Right (Workflows & Shipping Playbook)

Use these checklists when a compile or run succeeds and you're ready to take the next step.

### 9.1 Quick Script → Clean App Checklist
1. Prototype quickly with no header, `let`, `print(...)`, and `corec repl`.
2. Add `corec check <file.core>` after every meaningful edit.
3. Convert critical invariants into embedded `Test "..."` blocks using `Same(...)` and `Check(...)`.
4. Run `corec fmt <file.core>` (or `corec fmt --check` in CI).
5. Cross-check on the alternate backend if targeting x86-64:
   `corec run --backend nasm <file.core>` and compare stdout against `corec run <file.core>`.

### 9.2 Promoting a Script Into a Multi-File Project
1. Run `corec init my_app --mode HIGH`.
2. Move core logic into `src/`, hot loops or FFI into `#LOW` helper modules imported with `Import "engine.core" as Engine`.
3. Put integration tests under `tests/*_test.core`.
4. Run `corec test` (no args — picks up `core.toml` automatically).
5. Ship an optimized standalone binary with `corec build -o dist/my_app --opt O3`.

### 9.3 Verifying Memory Health & Performance
- **Long-running `#HIGH` services**: Warm up once, capture `let base = Mem.LiveObjects()`, run your hot loop 100×, assert `Same(Mem.LiveObjects() - base, 0)`.
- **Performance tuning**: Profile with `--opt O3` (default). Move tight inner numeric loops to a `#LOW` module (removes overflow & bounds checks while preserving compile-time safety).
- **Inspecting generated code**: Run `corec emit-c app.core -o app.c` or `corec emit-nasm app.core -o app.asm` to verify generated machine-level behavior.

### 9.4 Shipping Libraries & Extensions
- **C/Rust/Go consumers**: `corec build lib.core --shared -o libfoo.dylib` with `Export Action`.
- **Python speedup module**: `corec build mod.core --python-ext mymod -o mymod.so`, then `import mymod` from Python.
- **Bare-metal / kernel**: `corec build kernel.core --freestanding --target x86_64-elf --object -o kernel.o`, then link with your bootloader/linker script (`--linker-script linker.ld`).

### 9.5 CI Pipeline Template
```bash
corec fmt --check .
corec check
corec test --backend c
corec test --backend nasm
corec build --opt O3 -o build/app
```

---

## 10. What to Do When Things Go Wrong (Complete Diagnostic & Panic Playbook)

### 10.1 Reading CORE Error Messages
CORE uses Rust-style diagnostics with source line, column, caret underline, and actionable hints:
```text
error[MemoryLeakError]: Heap pointer 'P' may leak when exiting scope
  --> app.core:9:1
    |
  9 |     Return 0
    | ^
  = help: call Free(ptr) before the scope exits or transfer ownership via Return ptr
```
**Golden debugging loop**:
1. Read the `[ErrorClass]` in brackets — look it up in Table 10.2 below.
2. Jump to the `--> file:line:column` line.
3. Follow the `= help:` hint (and fix the **first** error first — later errors often cascade).
4. Re-run `corec check <file.core>`.

### 10.2 Every Compile-Time Error Class & Fix

| Error Class | Stage | Typical Cause | How to Fix |
| :--- | :--- | :--- | :--- |
| **`LexerError`** | Lexer | Tab character in indentation; inconsistent dedent; unterminated string or unknown escape (`\q`); unmatched `(`, `[`, `{`; unexpected symbol. | Replace tabs with **4 spaces**; align dedents to a parent column; close quotes/delimiters; use valid escapes (`\n`, `\t`, `\r`, `\\`, `\"`, `\'`, `\0`). |
| **`ModeDirectiveError`** | Parser | Duplicate or mid-file `#HIGH` / `#LOW` directive (or garbage after `#HIGH`). | Put `#HIGH` or `#LOW` **at most once** at the very top of the file; use `# ` (with a space) for comments. |
| **`ParseError`** | Parser | Missing `:` before block; missing `)`/`]`/`>`/`}`; unclosed `{` in `f"..."`; wrong statement syntax. | Check colons on `if`/`for`/`while`/`Action`/`Record`/`Choice`/`Match`; check balanced delimiters; for nested quotes inside `f"..."`, wrap outer string in `'...'` or extract a variable. |
| **`CoreImportError`** | Module Loader | Missing imported `.core` file; circular import (`A -> B -> A`); self-import. | Verify relative path from the importing file's directory; break cycles by extracting shared types/actions into a third module. |
| **`ModeViolationError`** | Lowering | Using `#LOW` feature (`Pointer`, `Byte`/`Int32`/`UInt64`, `CString`, `CStruct`, `Alloc`/`Free`, `Ref`/`MutRef`, `Val`, `BitAnd`/`ShiftLeft`, `Spawn`/`Wait`, `Asm`, `CallExternal`, `ObjC.*`, `Sys.ExecReplace`, `Text.ToCString`) in a `#HIGH` file, or `#HIGH` calling a `#LOW` `Action` with pointer signature. | Put `#LOW` at the top of the file, OR isolate the systems code inside a `#LOW` helper module and expose only `#HIGH`-safe param/return types (`Box`, `Float`, `Text`, `Truth`, `List`, `Map`, `Record`, `Choice`). |
| **`TypeCheckError`** | Lowering | Type mismatch; undefined variable/Action/field/method; wrong arity; incompatible dimensional units (`'km'` + `'s'`); non-exhaustive `Match`; `Try` in non-`Result`/`Option` Action; missing `Contract` method or unsatisfied `<T Follows C>` bound; `Let x` with no initializer; `Default:` not last in `Match`. | Fix type annotation or convert explicitly (`Int()`, `Float()`, `Str()`); check spelling/scope; add missing `Case` or `Default:`; match `Try` with `Result`/`Option` return type; implement all required `Contract` methods; ensure `Let` has `= expr`. |
| **`SemanticError`** | Lowering | Base semantic failure (e.g., invalid declaration/mode semantics). | Follow the specific error message and span. |
| **`BorrowConflictError`** | CFG Verifier | Mutating/reading `x` while `MutRef(x)` is live; creating `MutRef(x)` while `Ref(x)` is live. | End the borrow scope first (e.g., wrap the borrow in an `If True:` block or move the read after the borrower goes out of scope). |
| **`UseAfterMoveError`** | CFG Verifier | Using a variable after ownership moved out of it. | Don't read a variable after moving it, or copy/rebind first. |
| **`LifetimeEscapeError`** | CFG Verifier | Returning `Ref(local)` or assigning address of an inner-scope variable to an outer pointer. | Return the value directly, OR allocate on the heap with `Alloc(T)` and transfer ownership via `Return ptr`. |
| **`UseAfterFreeError`** | CFG Verifier | Reading, writing, indexing, or returning a pointer after `Free(p)` (or after a conditional free on one branch). | Move all reads/writes before `Free(p)`, or allocate/free symmetrically on every branch. |
| **`DoubleFreeError`** | CFG Verifier | Calling `Free(p)` twice, freeing on a branch AND after the branch, or freeing an outer pointer inside a loop. | Ensure `Free(p)` executes **at most once** along every control-flow path; for loops, move `Alloc`+`Free` inside the loop body. |
| **`MemoryLeakError`** | CFG Verifier | Exiting scope / `Return` / `Break` / `Try` early-exit / overwriting an `ALIVE` heap pointer without calling `Free(p)` or returning `p`. | Call `Free(p)` on **every** path (including `Else`, before `Break`, before early `Return`), or return ownership (`Return p`). |
| **`InvalidFreeError`** | CFG Verifier | Calling `Free(p)` on a stack pointer (`Ref`/`MutRef`) or non-owning pointer. | Only call `Free` on pointers created by `Alloc` or `AllocArray`. |
| **`UnjoinedWorkerError`** | CFG Verifier | Exiting scope (or only joining in one branch) without calling `Wait W` / `Join W`. | Call `Wait W` / `Join W` on every control-flow path before the enclosing block exits. |
| **`DuplicateWorkerError`** | CFG Verifier | Spawning two active workers with the same `Worker_ID`. | Use distinct worker IDs (`w1`, `w2`) or `Wait` the first before reusing its ID. |
| **`ConcurrencyHazardError`** | CFG Verifier | Two active workers (or main + worker) holding conflicting borrows on the same variable. | Wait for the worker before mutating/reading, or share state safely through `Mutex<T>` / `Channel<T>`. |
| **`ProtectedRegisterClobberError`** | CFG Verifier | Inline `Asm`/`Insert` mutates `rsp`/`rbp` (x86-64) or `sp`/`x29`/`fp`/`x30`/`lr` (ARM64). | Never modify stack/frame/link registers inside inline assembly; use scratch registers instead. |
| **`UndeclaredClobberError`** | CFG Verifier | Inline `Asm`/`Insert` modifies callee-saved `rbx`/`r12`–`r15` (x86-64) or `x19`–`x28` (ARM64) without listing them. | Add `Clobbers ["r12"]` (etc.) so the backend preserves/restores them automatically. |
| **`CodegenError`** | Backend | C11 `clang` compile/link failure, `nasm` assembly/link failure, or missing `nasm` binary. | Check `clang`/`nasm` installation; inspect `emit-c` or `emit-nasm`; add missing `--link <lib>` flags; check `CallExternal` symbol names & arg counts. |

### 10.3 Every Runtime Panic Message & Fix
Runtime panics print `CORE runtime panic: <message>` to `stderr` and exit with code `1`:

| Panic Message | Cause | Fix |
| :--- | :--- | :--- |
| `integer overflow in addition/subtraction/multiplication/division/modulo` | `#HIGH` `Box` arithmetic exceeded `int64_t` range (or `INT64_MIN / -1`). | Reduce values, use `Float`, or switch hot bit-wrapping math to `#LOW`. |
| `division by zero` / `modulo by zero` / `float division by zero` | Divisor was `0` or `0.0` in `#HIGH`. | Guard divisor with `if b == 0:` or return `Result<T, Text>`. |
| `index out of bounds` / `slice index out of bounds` | `Text` index or `[a:b]` slice out of `0..len`. | Check `0 <= a <= b <= Len(s)` before indexing/slicing. |
| `List index out of bounds` / `Array index out of bounds` | Index `< 0` or `>= len` in `#HIGH`. | Check `i >= 0 && i < lst.Len()`. |
| `cannot Pop from empty List` | `.Pop()` called when `Len(lst) == 0`. | Check `if lst.Len() > 0:` before `.Pop()`. |
| `Map key not found` | `m[k]` or `m.Get(k)` on a missing key. | Check `if m.Has(k):` first. |
| `Option.Unwrap called on None` | `.Unwrap()`/`.Get()` on `None`. | Check `.HasValue()`, use `.Or(default)`, or `Match`. |
| `Result.Unwrap called on Err` / `Result.UnwrapErr called on Ok` | Unwrapping wrong `Result` variant. | Check `.IsOk()`/`.IsErr()`, use `Try`, or `Match`. |
| `cannot convert empty Text to Box/Float` / `invalid integer/float format` | `Int("")`, `Int("abc")`, `Float("xyz")`. | Trim and validate input (e.g., `Regex.IsMatch("^-?[0-9]+$", s)`). |
| `record field index out of bounds` / `enum payload index out of bounds` | Null/corrupt internal object or enum slot. | Ensure value was properly initialized; check FFI casts. |
| `File.Read failed to open file` / `File.ReadBytes failed to open file` | Missing file or permission error. | Guard with `if HasFile(path):` first. |
| `Net.HttpGet connection failed` | Host unreachable, wrong port, or server not listening. | Verify host/port, check firewall, or use `Net.HttpsGet(url)` which returns `Result`. |
| `Random.Int requires lo <= hi` | Called `RandInt(10, 1)`. | Pass `lo <= hi`. |
| `JsonValue is not Truth / a number / Text / an object / an array` | Called `.AsBox()` / `.Get()` / etc. on wrong JSON node kind. | Guard with `.IsObject()`, `.IsArray()`, `.IsNumber()`, `.IsText()`, `.IsTruth()`, or `.IsNull()`. |
| `Channel.Send called on closed Channel` | Sending after `ch.Close()`. | Join/stop producer workers before calling `ch.Close()`. |
| `null closure` / `null Dyn object` / `null Task` / `null enum` | Invoking uninitialized handle. | Always initialize variables before calling/awaiting them. |
| `failed to spawn worker thread` / `pthread_create failed for Async Task` | OS refused thread creation (resource limit). | Limit concurrent workers and always `Wait`/`Join` or `Await` them. |
| `assertion failed` / `AssertEqual failed: X != Y` | `Assert`/`Check` or `AssertEqual`/`Same` failed. | Expected in `corec test` on failing test; inspect `X` vs `Y` and fix logic. |
| `invalid allocation size` / `out of memory` | Negative/invalid allocation or system OOM. | Validate counts before `AllocArray` and check ARC/heap leaks. |

### 10.4 Toolchain, Linker, NASM, Interop & Platform Troubleshooting
- **`corec: command not found`**: Add `$HOME/.local/bin` to `PATH`, or run `.venv/bin/corec` from inside `core-compiler/`.
- **`clang` missing on macOS**: Run `xcode-select --install`.
- **NASM backend fails on Apple Silicon**: `--backend nasm` emits x86-64 `macho64` binaries linked with `clang -arch x86_64`, which require `nasm` installed and Rosetta 2 to execute. Use the default `--backend c` for native arm64 builds.
- **`corec build --cpp` fails on STL headers**: Verify `--cpp` flag is passed (`clang++ -std=c++17`) and headers use `Include <vector>` syntax.
- **`corec build --python-ext` import fails**: Ensure the `.so` filename matches `--python-ext <name>` and that the directory containing it is on `sys.path`.
- **Bare-metal `--freestanding` complains about `malloc`/`core_rt_*`**: Freestanding builds strip the OS runtime and ARC — avoid `Text`, `List`, `Map`, `JsonValue`, `Regex`, `Mutex`, `Channel`, `File`, `Net`, `Sys`, and `Show` in `--freestanding` modules; use fixed-width ints, `CStruct`, `Pointer`, `VolatileRead`/`VolatileWrite`, `Asm`, and `Export Action`.
- **`too few arguments to function call` when running a library file with `corec run`**: When a file has no top-level statements and no `Main` Action, the C backend invokes its first `Action` as the entry point. Library modules whose first `Action` takes arguments should be imported by an app file (or add top-level statements / a 0-arg `Action Main()`).
- **`corec fmt --check` exits `1`**: Run `corec fmt <target>` to rewrite files to canonical 4-space formatting.
- **Inspecting weird codegen bugs**: Run `corec emit-c file.core` (or `corec emit-nasm file.core`) to read the exact emitted C11/NASM, and run `corec check file.core` to isolate frontend vs backend issues.

---

## 11. Language Server (`corec lsp`) & Interactive REPL (`corec repl`)

### 11.1 `corec lsp` (JSON-RPC 2.0 Over Stdio)
Start with `corec lsp`. Supported LSP methods:
- Lifecycle: `initialize`, `shutdown`, `exit`
- Documents: `textDocument/didOpen`, `textDocument/didChange`, `textDocument/didSave`, `textDocument/didClose` → live `textDocument/publishDiagnostics`
- Navigation & intelligence:
  - `textDocument/hover` (shows symbol signatures & built-in keyword/type docs)
  - `textDocument/definition` (jumps to `Action`, `Record`, `Choice`, `Contract` declarations)
  - `textDocument/completion` (keywords, types, `Json.Parse`, `Regex.IsMatch`, `Mem.LiveObjects`, plus user symbols in file)
  - `textDocument/formatting` (uses the exact `format_core_source` formatter)

Minimal editor setup: configure your editor's LSP client for language ID `core` (`*.core`) with command `["corec", "lsp"]` over stdio.

### 11.2 `corec repl`
```text
corec repl [--mode HIGH|LOW] [--backend c|nasm]
```
Supports multi-line blocks (lines ending in `:` prompt `... ` until a blank line) and automatic error rollback. Meta-commands:
- `:help` — list commands
- `:mode HIGH|LOW` — switch mode
- `:backend c|nasm` — switch backend
- `:show` — print accumulated program source
- `:reset` — clear state
- `:quit` / `:q` / `:exit` — exit REPL

---

## 12. Compiler Architecture & Contributor Guide

### Compilation Pipeline
```
.core source(s)
   │
   ▼
src/frontend/lexer.py          ── Token stream (mode directive, INDENT/DEDENT, operators, f"...")
   │
   ▼
src/frontend/parser.py         ── Typed immutable AST (ast_nodes.py)
   │
   ▼
src/frontend/module_loader.py  ── Topological Import resolution (cycle & diamond checks)
   │
   ▼
src/ir_safety/lowering.py      ── Mode gate, type check, unit check, monomorphization, ARC & IRModule (ir_nodes.py)
   │
   ▼
src/ir_safety/ownership_tracker.py  ── CFG RPO worklist solver (heap, borrow, lifetime, worker, asm clobber checks)
   │
   ├──► src/codegen/c_backend.py     ── Portable C11 / C++17 / Freestanding / Shared / Python Ext (clang -O3)
   └──► src/codegen/nasm_x86_64.py   ── Executable x86-64 NASM assembly (macho64 / elf64)
            │
            ▼
       src/codegen/runtime_c.py      ── Shared C11 runtime (ARC, collections, JsonValue, Regex, Mutex, Channel, Net, File, ObjC, Task)
```

### Repository Map
- `src/__init__.py`: Public pipeline API (`compile_source`, `compile_file`, `build_file`, `run_source`, `run_file`).
- `src/cli.py`: `corec` CLI entrypoint.
- `src/frontend/`: `tokens.py`, `lexer.py`, `ast_nodes.py`, `parser.py`, `module_loader.py`, `diagnostics.py`.
- `src/ir_safety/`: `ir_nodes.py`, `lowering.py`, `ownership_tracker.py`.
- `src/codegen/`: `runtime_c.py`, `c_backend.py`, `nasm_x86_64.py`.
- `src/tooling/`: `project.py` (`core.toml`/`init`), `formatter.py` (`fmt`), `test_runner.py` (`test`), `repl.py` (`repl`), `lsp.py` (`lsp`), `pkg.py` (`pkg`).
- `docs/`: `01_core_user_grammar.md`, `02_ownership_model.md`.
- `examples/`: `high_hello.core`, `low_systems.core`, `everyday_app.core`, `fast_engine.core`, `game_score.core`, `math_lib.core`, `full_showcase.core`, `advanced_showcase.core`, `production_showcase.core`, `bare_metal_kernel.core`.
- `tests/`: `test_mvc_suite.py`, `test_cfg_safety.py`, `test_everyday_and_nasm.py`, `test_wave1_wave2.py`, `test_wave3_wave4.py`, `test_simple_commands.py`, `test_easy_mode.py`, `test_production_wave.py`, `test_universal_pillars.py`.

### How to Add a New Stdlib Function
1. Declare and implement `core_rt_<ns>_<fn>` in `src/codegen/runtime_c.py` (`CORE_RUNTIME_HEADER` + `CORE_RUNTIME_SOURCE`).
2. Add lowering in `src/ir_safety/lowering.py` emitting `ir.IRRuntimeCall(...)`. (`nasm_x86_64.py` auto-collects all `IRRuntimeCall.runtime_fn` symbols as `extern`!)
3. Optionally add a simplified top-level alias in `_try_lower_simple_builtin` and completion entry in `src/tooling/lsp.py`.
4. Add a `@pytest.mark.parametrize("backend", ["c", "nasm"])` test and run `.venv/bin/pytest -v tests/`.

---

## 13. Cookbook: Complete Ready-to-Run Patterns

### 13.1 CLI Tool With Args, File I/O & JsonValue
```text
# Reads a JSON config path from CLI arg 1 and prints a field
let argv = Args()
if argv.Len() < 2:
    print("Usage: tool <config.json>")
    Exit(1)

let raw = ReadFile(argv[1])
let doc = Json.Parse(raw).Get()
let name = doc.Get("name").Get().AsText()
print(f"Loaded project: {name}")
```

### 13.2 Regex Log Extractor
```text
let line = "order=42 status=200 item=99"
let nums = Regex.FindAll("[0-9]+", line).Get()
let redacted = Regex.Replace("[0-9]+", line, "#").Get()
print(f"Found {nums.Len()} numbers -> {redacted}")
```

### 13.3 Thread-Safe Producer/Consumer Pool (`#LOW`)
```text
#LOW
Action Produce(Channel<Text> ch, Mutex<Box> counter, Box id):
    for i in Range(4):
        counter.Update(Fn(Box v) => v + 1)
        ch.Send(f"w{id}:{i}")

Channel<Text> ch = Channel<Text>.New()
Mutex<Box> counter = Mutex<Box>.New(0)
Spawn Produce(ch, counter, 1) as w1
Spawn Produce(ch, counter, 2) as w2
Wait w1
Wait w2
ch.Close()

let seen = 0
while True:
    let item = ch.TryRecv()
    if item.IsEmpty():
        break
    seen += 1
print(f"Total={counter.Get()} Received={seen}")   # Total=8 Received=8
```

### 13.4 Dual-Mode `#HIGH` App Calling `#LOW` Engine
**`fast_engine.core`** *(library module imported by `app.core`)*:
```text
#LOW
Action FastSumSquares(Box count) Returns Box:
    Pointer<mut Box> buf = AllocArray(Box, count)
    Loop count Times as i:
        buf[i] = (i + 1) * (i + 1)
    let total = 0
    Loop count Times as i:
        total += buf[i]
    Free(buf)
    Return total
```
**`app.core`**:
```text
Import "fast_engine.core" as Engine
print("Sum of squares:", Engine.FastSumSquares(5))   # 55
```

### 13.5 Unit-Safe Financial / Engineering Calculator
```text
fuel_cost is float[3.23 'per km']
distance is [532 'km']
distance times fuel_cost is trip_cost
show:[trip_cost'aed']     # 1718.36 aed
```

---

## 14. AI Agent Operating Rules & Strict Conventions

When generating or modifying `.core` code as an AI agent:
1. **Default workflow**: Write `.core` → run `corec check <file.core>` → fix any diagnostics → run `corec run <file.core>` (or `corec test`).
2. **Never use tabs**: Always use **4-space indentation**.
3. **Choose the right mode**: Omit header (or write `#HIGH`) for apps, scripts, JSON/Regex, tests, and Python interop. Only write `#LOW` when using pointers, `Alloc`/`Free`, fixed-width types, `CStruct`/`CUnion`, bitwise ops, `Spawn`/`Wait`, `Asm`/`Insert`, `Export Action`, `ObjC.*`, `VolatileRead`/`VolatileWrite`, or `CallExternal`/`Extern`.
4. **Never invent syntax not in this file**:
   - CORE uses `Action`/`Def`, `let`/`var`/`is`, `Return`, `Record`, `Choice`, `Contract`/`Follows`, `Match`/`Case`/`Default`, `Show`/`Print`.
   - Do **not** emit `func`, `fn name()`, `struct`, `enum`, `class`, `try/except`, `null`, or semicolons.
   - Always prefer `Option<T>` / `Result<T, E>` + `Try` for fallible logic.
5. **Respect `#LOW` CFG rules**: Every `Alloc`/`AllocArray` must be freed or returned on **every** control-flow path (including `Else`, `Break`, early `Return`, and `Try`); every `Spawn` worker must be waited with `Wait`/`Join` on every path; never return `Ref(local)`.
6. **Verify ARC in loops** when editing runtime/code paths: use `Mem.LiveObjects()` before and after a churn loop.
7. **Always verify both backends** (`c` and `nasm`) when modifying compiler internals (`src/`).

---

## 15. One-Page Quick-Reference Cheat Sheet

```text
# HEADERS:  (omit = #HIGH) | #HIGH | #LOW
# CLI:      corec init | check | run | build | test | fmt | repl | lsp | emit-c | emit-nasm | asm-bin | pkg

# VARS & TYPES:
let x = 10               var s = "hi"             Box n = 42          Float f = 3.14
name is expr             expr is name             fuel is float[3.23 'per km']
Nums[10 20 30]           Ages[alex[28] bob[22]]   List<Box> l = [1, 2]

# OPS:
+ - * / %   plus minus times divided by   += -= *= /= %=
== != < > <= >=   && || !   is equal to / is less than / is at least / and / or / not / contains
#LOW bitwise: BitAnd BitOr BitXor ShiftLeft ShiftRight

# CONTROL FLOW:
if cond: ... elif cond: ... otherwise if cond: ... else: ... pass
for i in Range(1, 10): ...   for x in items: ...   Loop 5 Times as i: ...   while c: ...   break / continue
Match val:  Case Variant(x): ...  Default: ...

# FUNCTIONS & TYPES:
Action Add(Box a, Box b) Returns Box: ...     def dbl(Box x) returns Box => x * 2
Async Action Work(Box x) Returns Box: ...     Box r = Await Work(5)
Contract Printable:  Action Label Returns Text
Record User Follows Printable:  Text Name  ...
Choice Shape:  Circle(Float R)  Empty
Fn(Box) Returns Box add5 = MakeAdder(5)       Dyn Printable item = User("Ada")

# ERRORS & TESTS:
Option<T>: Some(v) None .HasValue() .IsEmpty() .Get() .Or(d)
Result<T, E>: Ok(v) Err(e) .IsOk() .IsErr() .Get() .GetErr() .Or(d)
Try expr      Test "name":   Check(cond [, msg])   Same(a, b)

# BUILT-INS:
Show(a, b) / Print(a, b) / Ask([p]) / Input([p]) / Int(x) / Float(x) / Str(x) / Len(x)
Pi Sqrt Pow Abs Floor Ceil Round Sin Cos Tan Log Min Max Clamp Join
Text: .Len() .Trim() .Upper() .Lower() .Replace() .Has() .Starts() .Ends() .Find() .Split() [a:b]
List: .Push() .Pop() .Len() .Has() .Reverse() .Sort() .Drop() .Clear() .Map() .Filter() .Reduce() .Any() .All()
Map:  .Set() .Get() .Has() .Drop() .Len() .Keys() .Clear()
Json: Json.Parse() .Get() .At() .Set() .Push() .AsText() .AsBox() .AsFloat() .AsTruth() .Stringify()
Regex: Regex.IsMatch() Regex.Find() Regex.FindAll() Regex.Replace()
IO/Sys: ReadFile WriteFile AppendFile HasFile DeleteFile File.ReadBytes/WriteBytes HasDir MakeDir ListDir Dir.Walk
Net/Time/Rand: Listen Port Accept Connect Send Recv Close HttpGet Net.HttpsGet Now Sleep Seed RandInt RandFloat
Sys: Args Env Exit RunCmd Sys.ExecOutput Sys.ExecReplace   Mem.LiveObjects()
Threads: Mutex<T>.New(v) (.Get .Set .Update)   Channel<T>.New() (.Send .Recv .TryRecv .Close .Length)

# #LOW & INTEROP:
Alloc(T) AllocArray(T, n) Free(p) Ref(v) MutRef(v) Val(p) SizeOf(T) CStruct CUnion
Spawn fn(...) as W   Wait W   Asm "..." Clobbers ["r12"]   Export Action   Constructor Action   FnPtr(fn)
VolatileRead(p) VolatileWrite(p, v)   Section "..."   Include <hdr>   CInline "..."   Extern "lib" "fn"(...)
Import Python lib[math]   Py.Eval() Py.Exec()   Import Rust lib["./crate"]   ObjC.NSString/Sel/Msg0/ToText
```
