# CORE Language Grammar & Dual-Mode Specification (`#HIGH` & `#LOW`)

## 1. Overview
**CORE** is a dual-level, general-purpose programming language designed to be both **effortless to learn** (`#HIGH`) and **maximally efficient** (`#LOW`). Both modes share the exact same English-readable, indentation-delimited syntax and compile through a single pipeline to native executables via **C11/Clang (`-O3`)** or **NASM x86-64 (`macho64` / `elf64`)**.

---

## 2. File-Level Mode Attribute (`#HIGH` / `#LOW`)

Every `.core` source file **must** begin with `#HIGH` or `#LOW` (case-insensitive, e.g., `#HIGH`, `#high`, `#LOW`, `#low`) at the very beginning of the file:

1. **Comment Coexistence**: `#` remains the single-line comment prefix (`# this is a comment`, `# high level notes`). Only `#HIGH` or `#LOW` with no space after `#` and no trailing identifier characters is parsed as the file-mode directive.
2. **Placement**: Missing, duplicate, or mid-file `#HIGH`/`#LOW` directives raise `ModeDirectiveError`.
3. **Capability Gate**: Using any `#LOW` type or construct inside a `#HIGH` file raises `ModeViolationError` at compile time.
4. **Cross-Mode Imports**: A `#HIGH` file may `Import` a `#LOW` module and call its `Action`s so long as their parameter and return types are `#HIGH`-safe (`Box`, `Float`, `Text`, `Truth`, `List`, `Map`, `Array`).

| Feature | `#HIGH` Mode | `#LOW` Mode |
| :--- | :--- | :--- |
| **Syntax & Indentation** | Identical | Identical |
| **Scalars** | `Box` (checked), `Float` (div-by-zero checked), `Text`, `Truth` | Unchecked `Box` & `Float`, `Text`, `Truth`, `Byte`, `Int8`..`UInt64`, `CString` |
| **Data & Control Flow** | `Record` (methods), `Choice`, `Match`/`Case`/`Default`, `Option<T>`, `Result<T, E>`, `For..in`, `Break`, `Continue`, `f"..."` | Same |
| **Collections** | `List<T>`, `Map<K, V>`, `Array<T, N>` (bounds/key checked) | Same + `Allocate`, `AllocateArray`, `Free`, `Pointer<T>` |
| **Built-in Stdlib** | `Screen`, `Input`, `File`, `Net`, `Convert`, `Text`, `Math`, `Json`, `Time`, `Random`, `Sys`, `Dir` | Same |
| **Multi-File** | `Import "path.core" [as Alias]` | Same |
| **Systems / FFI / Asm** | Not allowed (`ModeViolationError`) | `Pointer<T>`, `AddressOf`, `Deref`, `CStruct`, `CUnion`, `ByteSizeOf`, `BitAnd`/`BitOr`/`BitXor`/`ShiftLeft`/`ShiftRight`, `Start Action`/`Join`, `Insert`, `CallExternal` |

---

## 3. Formal EBNF Grammar

```ebnf
program           ::= ( "#HIGH" | "#LOW" ) NEWLINE { top_item } EOF ;
top_item          ::= import_stmt | action_decl | record_decl | choice_decl | c_layout_decl | statement ;
import_stmt       ::= "Import" STRING_LIT [ "as" IDENT ] NEWLINE ;

action_decl       ::= "Action" IDENT [ "(" [ param_list ] ")" ]
                      [ "Returns" type_ref ] ":" block ;
record_decl       ::= "Record" IDENT ":" NEWLINE INDENT { field_decl | action_decl } DEDENT ;
choice_decl       ::= "Choice" IDENT ":" NEWLINE INDENT { IDENT [ "(" param_list ")" ] NEWLINE } DEDENT ;
c_layout_decl     ::= ( "CStruct" | "CUnion" ) IDENT ":"
                      NEWLINE INDENT field_decl { field_decl } DEDENT ;
block             ::= NEWLINE INDENT statement { statement } DEDENT ;

match_stmt        ::= "Match" expr ":" NEWLINE INDENT { match_case } DEDENT ;
match_case        ::= ( "Case" pattern ":" block ) | ( "Default" ":" block ) ;
for_in_stmt       ::= "For" IDENT "in" expr ":" block ;

type_ref          ::= "Box" | "Float" | "Text" | "Truth"
                    | "List" "<" type_ref ">"
                    | "Map" "<" type_ref "," type_ref ">"
                    | "Array" "<" type_ref "," INT_LIT ">"
                    | "Option" "<" type_ref ">"
                    | "Result" "<" type_ref "," type_ref ">"
                    | "Mutex" "<" type_ref ">"
                    | "Channel" "<" type_ref ">"
                    | "Fn" "(" [ type_list ] ")" [ "Returns" type_ref ]
                    | "Pointer" "<" [ "mut" ] type_ref ">"
                    | "JsonValue"
                    | "Byte" | "Int8" | "Int16" | "Int32" | "Int64"
                    | "UInt8" | "UInt16" | "UInt32" | "UInt64" | "CString"
                    | IDENT ;
```

---

## 4. Wave 1 & Wave 2 Standard Library Quick Reference

- **Data & Safety**: `Record` (with `Self` methods and `Follows <Contract>`), `Choice` tagged enums, generic `Record<T>` / `Choice<T>` / `Action<T>`, `Contract` interfaces & bounds (`<T Follows Contract>`), exhaustive `Match`/`Case`/`Default`, `Option<T>`, `Result<T, E>`, `Try <expr>`, `Fn(X) => expr` lambdas, method chaining (`a.b().c()`), `For Item in Range(start, end) | List | Array | Text`, `Break`, `Continue`, `f"..."` interpolation, `Assert`, `AssertEqual`, and `Test "..."`.
- **Stdlib Namespaces (both `#HIGH` and `#LOW`, C11 & NASM)**:
  - `Math`: `Pi`, `Sqrt`, `Pow`, `Abs`, `Floor`, `Ceil`, `Round`, `Sin`, `Cos`, `Tan`, `Log`, `Min`, `Max`, `Clamp`.
  - `Text` (namespace & instance methods): `Length`, `Contains`, `Slice`, `Trim`, `Upper`, `Lower`, `Replace`, `StartsWith`, `EndsWith`, `Find`, `Split`, `Join`.
  - `List` & `Map`: `List.Contains`, `List.Reverse`, `List.Sort`, `List.RemoveAt`, `List.Clear`, `List.Map`, `List.Filter`, `List.Reduce`, `List.Any`, `List.All`, `Map.Keys`, `Map.Clear`.
  - `Json`: `Json.ParseObject`, `Json.StringifyMap`, `Json.Get`, `Json.Parse`, `Json.Null`, `Json.EmptyObject`, `Json.EmptyArray`, `Json.FromBox`, `Json.FromFloat`, `Json.FromText`, `Json.FromTruth`, and `JsonValue` methods (`.IsNull()`, `.IsTruth()`, `.IsBox()`, `.IsFloat()`, `.IsText()`, `.IsArray()`, `.IsObject()`, `.AsTruth()`, `.AsBox()`, `.AsFloat()`, `.AsText()`, `.Length()`, `.Get(k)`, `.At(i)`, `.Keys()`, `.Set(k, v)`, `.Push(v)`, `.Stringify()`).
  - `Regex`: `Regex.IsMatch(pat, txt)`, `Regex.Find(pat, txt)`, `Regex.FindAll(pat, txt)`, `Regex.Replace(pat, txt, repl)`.
  - `Concurrency & ARC`: `Mutex<T>.New(v)` (`.Get()`, `.Set(v)`, `.Update(fn)`), `Channel<T>.New()` (`.Send(v)`, `.Recv()`, `.TryRecv()`, `.Close()`, `.Length()`), `Mem.LiveObjects()`, and first-class `Fn(...) Returns ...` closures.
  - `Time` & `Random`: `Time.NowMs`, `Time.SleepMs`, `Random.Seed`, `Random.Int`, `Random.Float`.
  - `Sys` & `Dir`: `Sys.Args`, `Sys.Env`, `Sys.Exit`, `Sys.Exec`, `Dir.Exists`, `Dir.Create`, `Dir.List`.

---

## 5. `corec` Developer Toolchain CLI

- `corec init [dir] [--name NAME] [--mode HIGH|LOW]`: Scaffold a project with `core.toml`, `src/main.core`, and `tests/basic_test.core`.
- `corec check [file]`, `corec build [file]`, `corec run [file] [-- args...]`: Omit `file` inside a `core.toml` project to target the configured entrypoint automatically.
- `corec test [target] [--backend c|nasm] [--filter SUBSTR]`: Compile and run embedded `Test "..."` blocks natively with per-test isolation.
- `corec fmt [target] [--check]`: Format `.core` files to canonical 4-space indentation.
- `corec repl [--mode HIGH|LOW] [--backend c|nasm]`: Interactive native-compiled CORE REPL.
- `corec lsp`: Start the JSON-RPC 2.0 Language Server (`core-lsp`) over stdio for live diagnostics, hover, completion, go-to-definition, and formatting.

---

## 6. Simplified Word Commands (Primary Ergonomic API)

- **I/O & Assertions**: `Show(x)` / `show(x)`, `Ask([prompt])`, `Check(cond [, msg])`, `Same(a, b)`, `Test "name":`.
- **Conversions & Length**: `Int(x)`, `Float(x)`, `Str(x)`, `Len(x)`.
- **Math**: `Pi`, `Sqrt`, `Pow`, `Abs`, `Floor`, `Ceil`, `Round`, `Sin`, `Cos`, `Tan`, `Log`, `Min`, `Max`, `Clamp`.
- **Text & Collections**: `.Len()`, `.Has()`, `.Starts()`, `.Ends()`, `.Drop()`, `Join(list, sep)`.
- **Option & Result**: `.HasValue()`, `.IsEmpty()`, `.Get()`, `.GetErr()`, `.Or(default)`.
- **JSON, Files, Dirs, Net, Time, Random, Sys**: `ParseJson`, `ToJson`, `JsonGet`, `ReadFile`, `WriteFile`, `AppendFile`, `HasFile`, `DeleteFile`, `HasDir`, `MakeDir`, `ListDir`, `Listen`, `Port`, `Accept`, `Connect`, `Send`, `Recv`, `Close`, `HttpGet`, `Now`, `Sleep`, `Seed`, `RandInt`, `RandFloat`, `Args`, `Env`, `Exit`, `RunCmd`.
- **`#LOW` Short Aliases**: `Alloc(T)`, `AllocArray(T, n)`, `Free(p)`, `Ref(v)`, `MutRef(v)`, `Val(p)`, `SizeOf(T)`, `Asm "..."`, `Extern "lib" "fn"(...)`, `Spawn Fn(...) as W`, `Wait W`.
