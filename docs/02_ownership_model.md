# CORE `#LOW` Ownership, Heap Memory, Concurrency & FFI Model

## 1. Purpose
In `#LOW` mode, CORE gives systems, compiler, and engine developers full control over pointers, manual heap allocations, bitwise manipulation, inline assembly, C ABI FFI, and threads—while statically preventing use-after-free, double-free, memory leaks, dangling pointers, data races, and stack/callee-saved register corruption.

---

## 2. Ownership & Borrowing Rules

- **Aliasing XOR Mutability**:
  - `Pointer<T>` (`AddressOf(X)`) allows `N >= 1` concurrent shared readers while blocking direct mutation or `AddressOfMut(X)` (`BorrowConflictError`).
  - `Pointer<mut T>` (`AddressOfMut(X)`) grants exclusive access; no other borrows or direct reads/writes of `X` are permitted until the pointer's scope exits (`BorrowConflictError`).
- **Lexical Lifetime Dominance (`'pointee >= 'pointer`)**:
  - Assigning the address of an inner-scope variable to an outer-scope pointer or returning a pointer to a local stack variable raises `LifetimeEscapeError`.

---

## 3. Compile-Time Manual Heap Verification (`Allocate`, `AllocateArray`, `Free`)

- `Pointer<mut T> P = Allocate(T)` and `Pointer<mut T> Buf = AllocateArray(T, Count)` register `P`/`Buf` as owning a heap allocation in its declaration scope.
- **Memory Leak Prevention**: Exiting a scope (or `Return`ing) while an owned heap pointer has neither been passed to `Free(P)` nor ownership-transferred via `Return P` raises `MemoryLeakError`.
- **Double-Free Prevention**: Calling `Free(P)` more than once raises `DoubleFreeError`.
- **Use-After-Free Prevention**: Dereferencing, indexing, copying, or returning a freed pointer raises `UseAfterFreeError`.
- **Invalid-Free Prevention**: Calling `Free(...)` on a stack-borrowed or non-owning pointer raises `InvalidFreeError`.

---

## 3.1 CFG Branch- & Loop-Aware Dataflow Verification

`OwnershipTracker` verifies each `Action` over a **Basic-Block Control-Flow Graph (CFG)** using a monotonic worklist fixed-point solver:

- **Heap State Lattice (`HeapStatus`)**: `ALIVE`, `FREED`, `TRANSFERRED`, `MAYBE_FREED`.
  - Freeing a pointer in both `If` and `Else` branches merges to `FREED` (valid).
  - Freeing in only one branch merges to `MAYBE_FREED`, causing `MemoryLeakError` on scope exit or `UseAfterFreeError` / `DoubleFreeError` on subsequent use or `Free(...)`.
  - Early-`Return` paths (`IRReturn`) terminate without falling through to merge blocks.
  - Loop back-edges (`Loop ... Times:` and `While`) propagate outer `FREED` states back to the loop header (`ALIVE ⊔ FREED = MAYBE_FREED`), rejecting outer double-frees inside loops while allowing per-iteration `Allocate`/`Free` pairs inside the loop body scope.
- **Worker State Lattice (`WorkerStatus`)**: `ACTIVE`, `JOINED`, `MAYBE_ACTIVE`.
  - Branch-asymmetric `Join` merges to `MAYBE_ACTIVE` and raises `UnjoinedWorkerError` on scope exit.

---

## 4. Deterministic Structured Concurrency (`Start Action` / `Join`)

- `Start Action Fn(Args...) as Worker_ID` spawns a native POSIX thread (`pthread`) bound to the enclosing lexical scope.
- Every active worker **must** be synchronized via `Join Worker_ID` before its enclosing scope exits (`UnjoinedWorkerError`).
- Concurrent active workers cannot hold conflicting borrows on the same variable (`ConcurrencyHazardError`).

---

## 5. Register-Aware Inline Assembly (`Insert "..."`)

Supports both **x86-64** and **ARM64** register normalization:
- **Protected Registers**: Mutating `rsp`/`rbp` (x86-64) or `sp`/`x29`/`fp`/`x30`/`lr` (ARM64) raises `ProtectedRegisterClobberError`.
- **Callee-Saved Registers**: Mutating `rbx`/`r12`–`r15` (x86-64) or `x19`–`x28` (ARM64) without declaring `Clobbers [...]` raises `UndeclaredClobberError`.
- The NASM x86-64 backend automatically preserves and restores any declared callee-saved clobbers around `Insert "..."` blocks.

---

## 6. Backends (`--backend c` & `--backend nasm`)

Both backends link against CORE's shared C11 runtime (`core_rt_*` in [runtime_c.py](file:///Users/ahsan-nos/Documents/Ahsan-NOS/CORE/core-compiler/src/codegen/runtime_c.py)):
- **`--backend c`** (default): Emits portable C11 compiled with `clang -std=c11 -O3 -pthread`.
- **`--backend nasm`**: Emits real System V AMD64 NASM assembly (`macho64` on macOS, `elf64` on Linux) assembled with `nasm` and linked with `clang`.
