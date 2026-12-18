"""Production Wave tests: ARC, JsonValue, Regex, Mutex<T>, Channel<T>, Closures, and LSP."""

from __future__ import annotations

from pathlib import Path

import pytest

from src import run_file
from src.tooling.lsp import CoreLanguageServer


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_arc_leak_freedom_high_and_low(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"arc_{backend}.core"
    src.write_text(
        """#HIGH

Action Churn(Box n) Returns Text:
    List<Text> items = ["alpha", "beta", "gamma"]
    JsonValue doc = Json.EmptyObject()
    doc.Set("name", Json.FromText(items[1]))
    Return doc.Stringify()

Action Main:
    Text warm = Churn(0)
    Box base = Mem.LiveObjects()
    Box i = 0
    While i Is Less Than 50:
        Text s = Churn(i)
        i = i + 1
    Box end_live = Mem.LiveObjects()
    Screen.Write(end_live - base)
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "0"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_nested_json_and_regex(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"json_regex_{backend}.core"
    src.write_text(
        """#LOW

Action Main:
    Result<JsonValue, Text> res = Json.Parse("{\\"ok\\":true,\\"arr\\":[10,20],\\"nested\\":{\\"k\\":\\"v\\"}}")
    JsonValue j = res.Unwrap()
    Truth b = j.Get("ok").Unwrap().AsTruth()
    Box n = j.Get("arr").Unwrap().At(1).Unwrap().AsBox()
    Text s = j.Get("nested").Unwrap().Get("k").Unwrap().AsText()
    List<Text> keys = j.Keys()

    Truth m = Regex.IsMatch("[a-z]+-[0-9]+", "id=core-99!").Unwrap()
    Option<Text> f = Regex.Find("[a-z]+-[0-9]+", "id=core-99!").Unwrap()
    List<Text> all_m = Regex.FindAll("[0-9]+", "a1 b22 c333").Unwrap()
    Text rep = Regex.Replace("[0-9]+", "a1 b22", "X").Unwrap()

    Screen.Write(f"{b}|{n}|{s}|{keys.Length()}|{m}|{f.Unwrap()}|{all_m.Length()}|{rep}")
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "True|20|v|3|True|core-99|3|aX bX"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_closures_and_action_values(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"closures_{backend}.core"
    src.write_text(
        """#HIGH

Action MakeAdder(Box delta) Returns Fn(Box) Returns Box:
    Return Fn(Box x) => x + delta

Action Square(Box x) Returns Box:
    Return x * x

Action ApplyTwice(Fn(Box) Returns Box f, Box x) Returns Box:
    Return f(f(x))

Action Main:
    Fn(Box) Returns Box add5 = MakeAdder(5)
    Fn(Box) Returns Box sq = Square
    List<Box> nums = [1, 2, 3]
    List<Box> mapped = nums.Map(add5)
    Screen.Write(f"{add5(10)}|{ApplyTwice(add5, 1)}|{sq(4)}|{mapped[2]}")
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "15|11|16|8"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_mutex_and_channel_multithreaded(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"concurrency_{backend}.core"
    src.write_text(
        """#LOW

Action Worker(Channel<Text> ch, Mutex<Box> mtx, Box wid):
    Box i = 0
    While i Is Less Than 4:
        mtx.Update(Fn(Box v) => v + 1)
        ch.Send(f"w{wid}:{i}")
        i = i + 1

Action Main:
    Channel<Text> ch = Channel<Text>.New()
    Mutex<Box> mtx = Mutex<Box>.New(0)
    Spawn Worker(ch, mtx, 1) as w1
    Spawn Worker(ch, mtx, 2) as w2
    Wait w1
    Wait w2
    ch.Close()
    Box count = 0
    While True:
        Option<Text> item = ch.TryRecv()
        If item.IsNone():
            Break
        count = count + 1
    Screen.Write(f"{mtx.Get()}|{count}|{ch.Length()}")
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "8|8|0"


def test_core_lsp_protocol(tmp_path: Path) -> None:
    server = CoreLanguageServer()
    uri = (tmp_path / "sample.core").as_uri()

    init_msgs = server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_msgs[0]["result"]["capabilities"]["hoverProvider"] is True
    assert init_msgs[0]["result"]["capabilities"]["definitionProvider"] is True

    valid_src = (
        "#HIGH\n\n"
        "Action Greet(Text name) Returns Text:\n"
        "    Return f\"hi {name}\"\n\n"
        "Action Main:\n"
        "    Screen.Write(Greet(\"world\"))\n"
    )
    open_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {"textDocument": {"uri": uri, "languageId": "core", "version": 1, "text": valid_src}},
        }
    )
    assert open_msgs[0]["method"] == "textDocument/publishDiagnostics"
    assert open_msgs[0]["params"]["diagnostics"] == []

    hover_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "textDocument/hover",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 6, "character": 18}},
        }
    )
    assert "Action Greet(name)" in hover_msgs[0]["result"]["contents"]["value"]

    def_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "textDocument/definition",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 6, "character": 18}},
        }
    )
    assert def_msgs[0]["result"]["uri"] == uri
    assert def_msgs[0]["result"]["range"]["start"]["line"] == 2

    comp_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "textDocument/completion",
            "params": {"textDocument": {"uri": uri}, "position": {"line": 6, "character": 4}},
        }
    )
    labels = {item["label"] for item in comp_msgs[0]["result"]}
    assert {"Json.Parse", "Regex.IsMatch", "Mem.LiveObjects", "Greet"}.issubset(labels)

    fmt_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "textDocument/formatting",
            "params": {"textDocument": {"uri": uri}},
        }
    )
    assert "Action Greet" in fmt_msgs[0]["result"][0]["newText"]

    bad_msgs = server.handle_message(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didChange",
            "params": {
                "textDocument": {"uri": uri, "version": 2},
                "contentChanges": [{"text": "#HIGH\nAction Main:\n    Box x = \"oops\"\n"}],
            },
        }
    )
    assert len(bad_msgs[0]["params"]["diagnostics"]) == 1

    shut_msgs = server.handle_message({"jsonrpc": "2.0", "id": 6, "method": "shutdown"})
    assert shut_msgs[0]["result"] is None
    server.handle_message({"jsonrpc": "2.0", "method": "exit"})
    assert server.should_exit is True


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_natural_unit_syntax_and_top_level_script(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"natural_{backend}.core"
    src.write_text(
        """#HIGH
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show;[total_cost]
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "1718.36"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_word_math_operators(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"word_math_{backend}.core"
    src.write_text(
        """#HIGH
a is [10 'km']
b is [5 'km']
a plus b is total
total minus [3 'km'] is rem
rem divided by [2 'h'] is speed
show;[speed]
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "6"


def test_unit_mismatch_rejected_at_compile_time(tmp_path: Path) -> None:
    from src import compile_file
    from src.ir_safety.lowering import TypeCheckError

    src = tmp_path / "bad_units.core"
    src.write_text(
        """#HIGH
d is [10 'km']
t is [5 's']
d plus t is bad
show;[bad]
""",
        encoding="utf-8",
    )
    with pytest.raises(TypeCheckError, match="Incompatible units"):
        compile_file(src)


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_display_unit_show_and_multiarg(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"show_units_{backend}.core"
    src.write_text(
        """#HIGH
fuel_cost is float[3.23 'per km']
range is [532 'km']
range times fuel_cost is total_cost
show:[total_cost'aed']
show;[total_cost 'aed']
show[total_cost 'aed']
show("Total:", total_cost, "aed")
show()
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == "1718.36 aed\n1718.36 aed\n1718.36 aed\nTotal: 1718.36 aed\n\n"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_ergonomics_elif_lowercase_cmp_and_compound_assign(tmp_path: Path, backend: str) -> None:
    src = tmp_path / f"ergonomics_{backend}.core"
    src.write_text(
        """#HIGH
x is 10
x += 5
x -= 3
x *= 2
x /= 4
if x == 6 and x != 5:
    show("eq")
if x <= 6 and x >= 6:
    show("bounds")
score is 82
if score is greater than 90:
    show("A")
elif score is at least 80:
    show("B")
else:
    show("C")
""",
        encoding="utf-8",
    )
    proc = run_file(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip().splitlines() == ["eq", "bounds", "B"]


def test_shared_library_exports_and_object_constructor(tmp_path: Path) -> None:
    import ctypes
    import subprocess
    from src import build_file

    lib_src = tmp_path / "mylib.core"
    lib_src.write_text(
        """#LOW

Export Action core_add(Box a, Box b) Returns Box:
    Return a + b

Export Action core_greet(CString who) Returns CString:
    Text t = f"hello {CString.ToText(who)}"
    Return t.ToCString()
""",
        encoding="utf-8",
    )
    dylib_path = tmp_path / "libmylib.dylib"
    build_file(lib_src, dylib_path, target_kind="shared")
    assert dylib_path.exists()

    lib = ctypes.CDLL(str(dylib_path))
    lib.core_add.argtypes = [ctypes.c_int64, ctypes.c_int64]
    lib.core_add.restype = ctypes.c_int64
    assert lib.core_add(19, 23) == 42

    lib.core_greet.argtypes = [ctypes.c_char_p]
    lib.core_greet.restype = ctypes.c_char_p
    assert lib.core_greet(b"Velo") == b"hello Velo"

    ctor_src = tmp_path / "ctor.core"
    ctor_src.write_text(
        """#LOW

Constructor Action init_hook():
    show("ctor_ok")
""",
        encoding="utf-8",
    )
    obj_path = tmp_path / "ctor.o"
    build_file(ctor_src, obj_path, target_kind="object")
    assert obj_path.exists()
    nm_proc = subprocess.run(["nm", str(obj_path)], capture_output=True, text=True, check=True)
    assert "_main" not in nm_proc.stdout
    assert "init_hook" in nm_proc.stdout


def test_objc_framework_link_and_fnptr(tmp_path: Path) -> None:
    from src import build_file
    import subprocess

    src = tmp_path / "objc_test.core"
    src.write_text(
        """#LOW

Action MyCb(Box x) Returns Box:
    Return x + 1

Box cls = 0
CallExternal "objc" Function "objc_getClass" Convention cdecl With ("NSObject") Into cls
Pointer<Byte> cb = FnPtr(MyCb)
If cls Is Not Equal To 0:
    show("objc_ok")
""",
        encoding="utf-8",
    )
    bin_path = tmp_path / "objc_test"
    build_file(src, bin_path, links=["Foundation"])
    proc = subprocess.run([str(bin_path)], capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "objc_ok"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_binary_file_stdin_eof_exec_output_and_dir_walk(tmp_path: Path, backend: str) -> None:
    from src import run_source

    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "a.txt").write_text("hi", encoding="utf-8")
    bin_out = tmp_path / "data.bin"

    src = f"""#HIGH
List<Box> raw = [80, 65, 75, 5]
Truth ok = File.WriteBytes("{bin_out}", raw)
List<Box> rd = File.ReadBytes("{bin_out}")
Text all_in = Screen.ReadAll()
Result<Text, Text> cmd_res = Sys.ExecOutput("echo core_out")
Truth is_d = Dir.IsDir("{sub}")
List<Text> walked = Dir.Walk("{tmp_path}")
show(f"{{ok}}|{{rd.Length()}}|{{rd[0]}}|{{all_in.Trim()}}|{{cmd_res.Unwrap().Trim()}}|{{is_d}}|{{walked.Length()}}")
"""
    proc = run_source(src, backend=backend, stdin_data="line1\nline2\n")  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "True|4|80|line1\nline2|core_out|True|2"


def test_freestanding_kernel_object_no_libc(tmp_path: Path) -> None:
    import subprocess
    from src import build_file

    kernel_src = Path(__file__).resolve().parent.parent / "examples" / "bare_metal_kernel.core"
    obj_path = tmp_path / "kernel.o"
    build_file(kernel_src, obj_path, freestanding=True, target_kind="object")
    assert obj_path.exists()

    nm_proc = subprocess.run(["nm", str(obj_path)], capture_output=True, text=True, check=True)
    assert "kernel_main" in nm_proc.stdout
    assert "kernel_write_word" in nm_proc.stdout
    assert "kernel_read_word" in nm_proc.stdout
    for forbidden in (" _main\n", "_malloc", "_free", "_printf", "core_rt_"):
        assert forbidden not in nm_proc.stdout, f"Unexpected hosted symbol {forbidden!r} in:\n{nm_proc.stdout}"


@pytest.mark.parametrize("backend", ["c", "nasm"])
def test_volatile_mmio_read_write(backend: str) -> None:
    from src import run_source

    src = """#LOW
Box reg = 10
Pointer<mut Box> ptr = MutRef(reg)
VolatileWrite(ptr, 42)
Box got = VolatileRead(ptr)
show(got)
"""
    proc = run_source(src, backend=backend)  # type: ignore[arg-type]
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "42"
