# CORE Language Guide for AI Agents (`CORE.md`)

**CORE** is a dual-level, compiled systems and application language that pairs **minimal-symbol, Python-like readability (`#HIGH`)** with **Rust/C-level native `-O3` performance and compile-time safety (`#LOW`)**. Every `.core` program compiles through `corec` to a standalone native `-O3` executable (or x86-64 NASM assembly).

---

## 1. CLI Commands (`corec`)

Always verify and run `.core` files using the `corec` CLI:

```bash
corec check <file.core>                  # Parse, type-check, and run CFG safety/borrow verification
corec run <file.core>                    # Compile (-O3) and execute natively
corec build <file.core> -o <out_bin> [--shared | --object] [--freestanding] [--cpp] [--python-ext <name>] [--asm <stub.asm>] [--target <triple>] [--linker-script <ld>] [--link <lib>]
corec asm-bin <boot.asm> -o <boot.bin>   # Assemble a flat binary (e.g. 512-byte 16-bit boot sector)
corec pkg add <python|rust> <pkg>        # Install/register pip or Cargo dependencies in core.toml
corec pkg list                           # List configured dependencies
corec emit-c <file.core> [-o out.c]      # Inspect generated C11
corec emit-nasm <file.core> [-o out.asm] # Emit x86-64 NASM assembly
```

**Recommended AI workflow:** Write `.core` -> run `corec check <file.core>` -> fix any diagnostics -> run `corec run <file.core>`.

---

## 2. File Header (Optional `#HIGH` Default)

Files **default to `#HIGH`** when no header is present. Add `#LOW` at the very top (case-insensitive) when you need pointers, manual memory, inline asm, or FFI.
- `#` is used for single-line comments (`# comment`).
- Only `#HIGH` or `#LOW` with no space after `#` sets the file's compilation mode.
- Both modes share the **exact same 4-space indentation** (**never use tabs**).
- **Easy Mode shortcuts** (all work alongside the English syntax):
  - **Type inference**: `let x = 10` / `var y = "hi"` (in addition to `Box x = 10`).
  - **Symbol operators**: `==`, `!=`, `<`, `>`, `<=`, `>=`, `&&`, `||`, `!` (in addition to `Is Equal To`, `Is Less Than`, `And`, `Or`, `Not`).
  - **Compound assignment**: `+=`, `-=`, `*=`, `/=`, `%=`.
  - **One-line functions**: `def double(Box x) returns Box => x * 2` (or `Action`).
  - **Conditionals & placeholders**: `elif` / `Else If` / `Otherwise If`, and `pass`.
  - **Python-style slicing & variadic output**: `s[:5]`, `s[6:]`, `s[0:5]`, `print(a, b, c)` / `show(a, b, c)`, `input([prompt])`.
  - **Lowercase keywords**: `if`, `elif`, `else`, `for`, `while`, `let`, `var`, `def`, `action`, `return`, `record`, `choice`, `match`, `case`, `default`, `break`, `continue`, `pass`.

| Mode | Purpose | Guarantees & Capabilities |
| :--- | :--- | :--- |
| **`#HIGH`** | Apps, scripts, CLI tools, high-level logic | Automatic memory management, hardware overflow-checked `Box` math, bounds-checked `Text`/`List`/`Array` access. Rejects manual pointers/memory/asm. |
| **`#LOW`** | Engines, compilers, parsers, drivers, FFI | Unchecked native math, manual `Allocate`/`Free` (CFG-verified for leaks, double-free, use-after-free), pointers, `CStruct`/`CUnion`, bitwise ops, threads, inline asm, C FFI. |

---

## 3. Shared Syntax (`#HIGH` and `#LOW`)

### Output, Input & Strings
Top-level statements execute directly in order — no `Action Main:` wrapper is needed (though `Action Main:` remains supported if present).
- Both single-quoted `'...'` / `f'...'` and double-quoted `"..."` / `f"..."` strings are supported.
- Literal text uses quotes; variables/expressions do not.

```text
show:'Hello, World!'
show["Also works"]
show;[42]
show("Total:", 42, "aed")
show()                      # prints a blank line
Screen.Write("Full form")
Text Name = Screen.Read('Enter name: ')
```

### Natural Syntax, Units & Word Math (`is`, `plus`, `minus`, `times`, `divided by`)
CORE supports a concise natural-language style with compile-time dimensional unit checking:
```text
#HIGH
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']     # prints: 1718.36 aed
```
- `show:[val 'unit']`, `show;[val 'unit']`, and `show[val 'unit']` format the value with its display unit (`1718.36 aed`).
- `name is expr` and `expr is name` bind/assign variables with type inference and automatic `Box` -> `Float` promotion in mixed arithmetic.
- `float[val 'unit']` or `[val 'unit']` attaches dimensional units (`'km'`, `'per km'`, `'km/h'`, `'m*s'`). Multiplying `'km'` by `'per km'` cancels units; adding/subtracting incompatible units (`[10 'km'] plus [5 's']`) is rejected at compile time.
- Word math operators: `plus` (`+`), `minus` (`-`), `times` (`*`), `divided by` (`/`), plus compound assignments `+=`, `-=`, `*=`, `/=`.

### Variables & Functions (`Action`)
```text
Box Count = 10
Float Pi = 3.14159
Text Greeting = 'Hello'
Truth Ready = True

Action Add(Box A, Box B) Returns Box:
    Return A + B
```
Top-level statements (without `Action Main:`) are valid for short scripts; multi-function programs can use `Action Main:` as the entry point.

### Control Flow & Comparisons
CORE supports both English comparison operators (case-insensitive) and standard symbolic operators (`==`, `!=`, `<=`, `>=`):
- `is equal to` (`equals`, `==`), `is not equal to` (`!=`)
- `is greater than`, `is less than`
- `is at least` (`is greater than or equal to`, `>=`)
- `is at most` (`is less than or equal to`, `<=`)
- Logical: `and`, `or`, `not`
- Branching: `if` / `elif` (or `otherwise if`) / `else`

```text
If Score Is At Least 90:
    show:'A'
Otherwise If Score Is Greater Than 70 And Not Failed:
    show:'B'
Else:
    show:'C'

Loop 5 Times as i:
    show:i

While Count Is Greater Than 0:
    Count = Count - 1
```

### Multi-File Modules & External Libraries (`Import`)
```text
# CORE module import (#HIGH can import #LOW)
Import "fast_engine.core" as Engine
Box Result = Engine.FastSumRange(10)

# Python standard/installed library interop (via CPython C API)
Import Python lib[math]
Import Python lib[platform] as Plat
Box Fact = math.factorial(5)
Float Root = math.sqrt(81.0)
show:Plat.system()

# Rust crate / C-ABI library interop (via Cargo or .dylib/.a)
Import Rust lib["./my_rust_crate"] as R
Box Val = R.rust_mul_add(6, 7)
```

---

## 4. `#HIGH` Mode Features

### Minimal-Symbol Collections (`List`, `Map`, `Array`)
You can write collections with minimal symbols (`[...]`, spaces, bare-word keys) or explicit types:

```text
# Minimal-symbol shorthand (type inferred)
Nums[10 20 30]
show:Nums[1]

Ages[alex[28] bob[22]]
show:Ages[alex]

# Explicit typed collections
List<Box> Scores = [10, 20]
Scores.Push(30)
show:Scores.Length()

Array<Float, 2> Coords = [1.5, 2.5]
show[Coords[0] + Coords[1]]

Map<Text, Box> AgesTyped = {'Alice': 28, 'Bob': 31}
AgesTyped.Set('Carol', 24)
show:AgesTyped.Has('Bob')
```

### Text & Conversion Helpers
```text
Text Msg = 'Hello, ' + 'CORE'
Box Len = Text.Length(Msg)
Truth HasIt = Text.Contains(Msg, 'CORE')
Text Sub = Text.Slice(Msg, 0, 5)
Text S = Convert.ToText(42)
```

### `Record`, `Choice`, `Contract` & `Match`
```text
Record User:
    Text Name
    Box Age

Choice Status:
    Ok
    Failed(Text Reason)

Match CurrentStatus:
    Case Ok:
        show:'Done'
    Case Failed(Msg):
        show:Msg
```

---

## 5. `#LOW` Mode Features

### Fixed-Width Types, `CStruct`, `CUnion`, `ByteSizeOf`
Types: `Byte`, `Int8`, `Int16`, `Int32`, `Int64`, `UInt8`, `UInt16`, `UInt32`, `UInt64`, `CString`, `Pointer<T>`, `Pointer<mut T>`.

```text
CStruct Pixel:
    Byte R
    Byte G
    Byte B
    Byte A

Box Size = ByteSizeOf(Pixel)
```

### Manual Heap Memory (Compile-Time CFG Verified)
Every `Allocate` / `AllocateArray` **must** be freed with `Free(...)` or returned (`Return Ptr`) along all control-flow paths before its scope exits. The compiler rejects memory leaks, double-frees, use-after-free, and freeing stack pointers.

```text
Pointer<mut Box> Buf = AllocateArray(Box, 4)
Buf[0] = 100
Buf[1] = 200
Free(Buf)
```

### Stack Pointers & Borrowing
- `Pointer<T> P = AddressOf(X)` (shared borrow: multiple readers allowed, mutation of `X` blocked).
- `Pointer<mut T> P = AddressOfMut(X)` (exclusive borrow: only one mutable pointer, no other reads/writes of `X`).
- `Deref(P)` reads or writes (`Deref(P) = 42`).

### Bitwise Operators
`BitAnd`, `BitOr`, `BitXor`, `ShiftLeft`, `ShiftRight`:
```text
Box Packed = (255 ShiftLeft 8) BitOr 128
Box LowByte = Packed BitAnd 255
```

### Deterministic Concurrency (`Start Action` / `Join`)
Every spawned worker **must** be joined along all paths before its scope exits, and concurrent workers cannot hold conflicting borrows:
```text
Start Action BackgroundTask as Worker_1
Join Worker_1
```

### Inline Assembly, C ABI Exports, Constructors & FFI
```text
Insert "nop"
Insert "mov r12d, 7" Clobbers ["r12"]

Export Action AddNums(Box A, Box B) Returns Box:
    Return A + B

Constructor Action OnLoad():
    show:"loaded"

CString S = "hello".ToCString()
Text Back = CString.ToText(S)
Pointer<Void> Cb = FnPtr(AddNums)
CallExternal "objc" Function "objc_getClass" Convention cdecl With ("NSObject") Into ObjCls
```
- `Export Action` emits an unmangled, default-visibility C-ABI symbol (use with `corec build --shared` or `--object`).
- `Constructor Action` emits `__attribute__((constructor))` for library load hooks.
- `CallExternal "<lib>" ...` and `--link <lib>` automatically pass `-l<lib>` (or `-framework AppKit`/`Foundation`/`WebKit` on macOS).
- **Async / Await & Dynamic Dispatch (`#HIGH` and `#LOW`)**:
  - `Async Action Foo(...) Returns T:` returns `Task<T>`; `Await task` awaits and unwraps `T` (ARC-managed pthread task pool on both C11 and NASM).
  - `Dyn ContractName` boxes any conforming `Record` into a vtable fat pointer (`List<Dyn Labeler> items = [User("Ada"), Bot(7)]`).
- **Python Ecosystem & In-Process Extensions**:
  - `Py.Eval("expr")` / `Py.Exec("code")` and `Import Python lib[...]`.
  - `corec build mod.core --python-ext mod -o mod.so` builds an importable CPython C-extension wrapping every `Export Action`.
- **C / C++17 & Objective-C Interop (`#LOW`)**:
  - `Include <vector>` / `Include "my.h"`, `CInline "..."`, `CInline<T>("expr")`, and `corec build --cpp` (`clang++ -std=c++17`).
  - `ObjC.Class`, `ObjC.Sel`, `ObjC.NSString`, `ObjC.ToText`, `ObjC.Msg0/1/2`, `ObjC.AddMethod` (auto-links `-lobjc -framework Foundation`).
- **Bare-Metal Assembly & Custom Sections (`#LOW`)**:
  - `Section ".text.boot" Export Action _start():`, `corec build --asm stub.asm`, and `corec asm-bin boot.asm -o boot.bin`.
- Additional systems I/O: `File.ReadBytes(p)`, `File.WriteBytes(p, bytes)`, `Screen.ReadAll()`, `Sys.ExecOutput(cmd)`, `Sys.ExecReplace(prog, args)`, `Dir.IsDir(p)`, `Dir.Walk(p)`, `Net.HttpsGet(url)`.
Supported conventions: `cdecl`, `stdcall`, `fastcall`. Protected stack/frame registers (`rsp`, `rbp`, `sp`, `x29`, `x30`) cannot be mutated.

---

## 6. Complete Dual-Mode Example (`#HIGH` + `#LOW`)

**`fast_engine.core` (`#LOW`)**:
```text
#LOW
Action FastSumRange(Box Count) Returns Box:
    Pointer<mut Box> Buf = AllocateArray(Box, Count)
    Loop Count Times as i:
        Buf[i] = (i + 1) * (i + 1)
    Box Total = 0
    Loop Count Times as i:
        Total = Total + Buf[i]
    Free(Buf)
    Return Total
```

**`app.core` (`#HIGH`)**:
```text
#HIGH
Import "fast_engine.core" as Engine

Ages[alex[28] bob[22]]
Box Sum = Engine.FastSumRange(5)
show:'Alex age and sum of squares:'
show:Ages[alex]
show:Sum
```
