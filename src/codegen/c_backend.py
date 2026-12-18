"""Native C11 + Clang (-O3) Backend for CORE (#HIGH and #LOW modes)."""

from __future__ import annotations

import subprocess
import sysconfig
import tempfile
from pathlib import Path

from src.codegen.runtime_c import CORE_RUNTIME_HEADER, CORE_RUNTIME_SOURCE
from src.frontend.tokens import CoreCompilerError
from src.ir_safety import ir_nodes as ir


class CodegenError(CoreCompilerError):
    """Raised when C11 emission or native compilation fails."""


_STANDARD_LIBC_FUNCS: frozenset[str] = frozenset(
    {"puts", "printf", "strlen", "strcmp", "malloc", "calloc", "free", "exit", "abort", "abs"}
)

_PY_BRIDGE_PRELUDE = """\
#define PY_SSIZE_T_CLEAN
#include <Python.h>

static inline PyObject* _core_py_call(const char* mod_name, const char* fn_name, int argc, PyObject** argv) {
    PyObject* mod = PyImport_ImportModule(mod_name);
    if (!mod) { PyErr_Print(); exit(1); }
    PyObject* fn = PyObject_GetAttrString(mod, fn_name);
    Py_DECREF(mod);
    if (!fn || !PyCallable_Check(fn)) { PyErr_Print(); exit(1); }
    PyObject* args = PyTuple_New(argc);
    for (int i = 0; i < argc; i++) {
        PyTuple_SetItem(args, i, argv[i]);
    }
    PyObject* res = PyObject_CallObject(fn, args);
    Py_DECREF(args);
    Py_DECREF(fn);
    if (!res) { PyErr_Print(); exit(1); }
    return res;
}

static inline CoreText* _core_py_ret_text(PyObject* obj) {
    PyObject* s = PyObject_Str(obj);
    Py_DECREF(obj);
    if (!s) { PyErr_Print(); exit(1); }
    Py_ssize_t len = 0;
    const char* utf8 = PyUnicode_AsUTF8AndSize(s, &len);
    CoreText* out = core_rt_text_lit(utf8 ? utf8 : "", (int64_t)len);
    Py_DECREF(s);
    return out;
}

static inline int64_t _core_py_ret_box(PyObject* obj) {
    int64_t v = (int64_t)PyLong_AsLongLong(obj);
    Py_DECREF(obj);
    if (PyErr_Occurred()) { PyErr_Print(); exit(1); }
    return v;
}

static inline double _core_py_ret_float(PyObject* obj) {
    double v = PyFloat_AsDouble(obj);
    Py_DECREF(obj);
    if (PyErr_Occurred()) { PyErr_Print(); exit(1); }
    return v;
}

static inline bool _core_py_ret_truth(PyObject* obj) {
    int t = PyObject_IsTrue(obj);
    Py_DECREF(obj);
    if (t < 0) { PyErr_Print(); exit(1); }
    return t != 0;
}

static inline CoreText* _core_py_eval(CoreText* expr) {
    PyObject* main_mod = PyImport_AddModule("__main__");
    PyObject* dict = PyModule_GetDict(main_mod);
    PyObject* res = PyRun_String(expr->ptr, Py_eval_input, dict, dict);
    if (!res) { PyErr_Print(); exit(1); }
    return _core_py_ret_text(res);
}

static inline bool _core_py_exec(CoreText* code) {
    return PyRun_SimpleString(code->ptr) == 0;
}
"""

_CORE_OBJC_PRELUDE = """\
#include <objc/objc.h>
#include <objc/runtime.h>
#include <objc/message.h>

static inline const uint8_t* core_objc_class(CoreText* name) {
    return (const uint8_t*)objc_getClass(name->ptr);
}
static inline const uint8_t* core_objc_sel(CoreText* name) {
    return (const uint8_t*)sel_registerName(name->ptr);
}
static inline const uint8_t* core_objc_msg0(const uint8_t* obj, const uint8_t* sel) {
    return (const uint8_t*)((id (*)(id, SEL))objc_msgSend)((id)obj, (SEL)sel);
}
static inline const uint8_t* core_objc_msg1(const uint8_t* obj, const uint8_t* sel, const uint8_t* a0) {
    return (const uint8_t*)((id (*)(id, SEL, id))objc_msgSend)((id)obj, (SEL)sel, (id)a0);
}
static inline const uint8_t* core_objc_msg2(const uint8_t* obj, const uint8_t* sel, const uint8_t* a0, const uint8_t* a1) {
    return (const uint8_t*)((id (*)(id, SEL, id, id))objc_msgSend)((id)obj, (SEL)sel, (id)a0, (id)a1);
}
static inline const uint8_t* core_objc_nsstring(CoreText* t) {
    Class cls = objc_getClass("NSString");
    SEL sel = sel_registerName("stringWithUTF8String:");
    return (const uint8_t*)((id (*)(Class, SEL, const char*))objc_msgSend)(cls, sel, t->ptr);
}
static inline CoreText* core_objc_to_text(const uint8_t* nsstr) {
    if (!nsstr) return core_rt_text_lit("", 0);
    SEL sel = sel_registerName("UTF8String");
    const char* utf8 = ((const char* (*)(id, SEL))objc_msgSend)((id)nsstr, sel);
    return core_rt_cstring_to_text(utf8);
}
static inline bool core_objc_add_method(const uint8_t* cls, const uint8_t* sel, const uint8_t* imp, CoreText* types) {
    return class_addMethod((Class)cls, (SEL)sel, (IMP)imp, types->ptr) ? true : false;
}
"""


def _c_type(ir_type: ir.IRType) -> str:
    if isinstance(ir_type, ir.IRVoid):
        return "void"
    if isinstance(ir_type, ir.IRBox):
        return "int64_t"
    if isinstance(ir_type, ir.IRFloat):
        return "double"
    if isinstance(ir_type, ir.IRTruth):
        return "bool"
    if isinstance(ir_type, ir.IRText):
        return "CoreText*"
    if isinstance(ir_type, ir.IRList):
        return "CoreList*"
    if isinstance(ir_type, ir.IRMap):
        return "CoreMap*"
    if isinstance(ir_type, ir.IRArray):
        return "CoreArray*"
    if isinstance(ir_type, ir.IRRecord):
        return "CoreObj*"
    if isinstance(ir_type, (ir.IRChoice, ir.IROption, ir.IRResult)):
        return "CoreEnum*"
    if isinstance(ir_type, ir.IRJsonValue):
        return "CoreJson*"
    if isinstance(ir_type, ir.IRMutex):
        return "CoreMutex*"
    if isinstance(ir_type, ir.IRChannel):
        return "CoreChannel*"
    if isinstance(ir_type, ir.IRFn):
        return "CoreClosure*"
    if isinstance(ir_type, ir.IRTask):
        return "CoreTask*"
    if isinstance(ir_type, ir.IRDyn):
        return "CoreDyn*"
    if isinstance(ir_type, ir.IRCString):
        return "const char*"
    if isinstance(ir_type, ir.IRFixedInt):
        prefix = "int" if ir_type.signed else "uint"
        return f"{prefix}{ir_type.byte_size * 8}_t"
    if isinstance(ir_type, ir.IRPointer):
        base = _c_type(ir_type.pointee)
        return f"{base}*" if ir_type.mutable else f"const {base}*"
    if isinstance(ir_type, (ir.IRCStruct, ir.IRCUnion)):
        return ir_type.name
    return "int64_t"


def _pack_slot(expr_c: str, ir_type: ir.IRType) -> str:
    """Pack any 64-bit value into an int64_t collection slot."""
    if isinstance(ir_type, ir.IRFloat):
        return f"core_f64_to_bits({expr_c})"
    if isinstance(ir_type, (ir.IRText, ir.IRList, ir.IRMap, ir.IRArray, ir.IRRecord, ir.IRChoice, ir.IROption, ir.IRResult, ir.IRJsonValue, ir.IRMutex, ir.IRChannel, ir.IRFn, ir.IRTask, ir.IRDyn, ir.IRPointer, ir.IRCString)):
        return f"(int64_t)(uintptr_t)({expr_c})"
    return f"(int64_t)({expr_c})"


def _unpack_slot(slot_expr: str, ir_type: ir.IRType) -> str:
    """Unpack an int64_t collection slot back to its concrete C type."""
    if isinstance(ir_type, ir.IRFloat):
        return f"core_bits_to_f64({slot_expr})"
    if isinstance(ir_type, ir.IRTruth):
        return f"(({slot_expr}) != 0)"
    if isinstance(ir_type, (ir.IRText, ir.IRList, ir.IRMap, ir.IRArray, ir.IRRecord, ir.IRChoice, ir.IROption, ir.IRResult, ir.IRJsonValue, ir.IRMutex, ir.IRChannel, ir.IRFn, ir.IRTask, ir.IRDyn, ir.IRPointer, ir.IRCString)):
        return f"({_c_type(ir_type)})(uintptr_t)({slot_expr})"
    return f"({_c_type(ir_type)})({slot_expr})"


def _c_escape(value: str) -> str:
    out: list[str] = ['"']
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\0":
            out.append("\\0")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _c_label(ir_label: str) -> str:
    return ir_label.lstrip(".").replace(".", "_")


class C11Backend:
    """Compiles a verified IRModule into portable, -O3-ready C11 and native binaries."""

    def emit(
        self,
        module: ir.IRModule,
        *,
        emit_main: bool = True,
        freestanding: bool = False,
        cpp: bool = False,
        python_ext_name: str | None = None,
    ) -> str:
        """Emit complete C11/C++17 source code for the verified IRModule."""
        if freestanding:
            lines: list[str] = [
                f"/* Generated by CORE-Conversion Compiler (Mode: #{module.mode.value}, Freestanding) */",
                "#include <stdint.h>",
                "#include <stdbool.h>",
                "#include <stddef.h>",
                "",
            ]
        elif cpp:
            lines = [
                f"/* Generated by CORE-Conversion Compiler (Mode: #{module.mode.value}, C++17) */",
                'extern "C" {',
                CORE_RUNTIME_HEADER,
                "}",
                "",
            ]
        else:
            lines = [
                f"/* Generated by CORE-Conversion Compiler (Mode: #{module.mode.value}) */",
                CORE_RUNTIME_HEADER,
                CORE_RUNTIME_SOURCE,
            ]
        for inc_hdr, is_sys in module.includes:
            lines.append(f"#include <{inc_hdr}>" if is_sys else f'#include "{inc_hdr}"')
        if module.includes:
            lines.append("")
        for c_pre in module.c_preludes:
            lines.append(c_pre)
        if module.c_preludes:
            lines.append("")

        for name, st in module.structs.items():
            lines.append(f"typedef struct {name} {{")
            for f in st.fields:
                lines.append(f"    {_c_type(f.ir_type)} {f.name};")
            lines.append(f"}} {name};")
            lines.append("")

        for name, un in module.unions.items():
            lines.append(f"typedef union {name} {{")
            for f in un.fields:
                lines.append(f"    {_c_type(f.ir_type)} {f.name};")
            lines.append(f"}} {name};")
            lines.append("")

        fn_sigs: dict[str, ir.IRFunction] = {fn.name: fn for fn in module.functions}

        seen_externs: set[str] = set()
        uses_python = python_ext_name is not None
        uses_objc = False
        rust_targets: list[str] = []
        ext_links: list[str] = []
        exported_names = {fn.name for fn in module.functions if fn.is_export}
        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRRuntimeCall) and instr.runtime_fn.startswith("core_objc_"):
                    uses_objc = True
                if isinstance(instr, ir.IRExternalLibCall):
                    if instr.lang == "python":
                        uses_python = True
                    elif instr.lang == "rust":
                        if instr.target not in rust_targets:
                            rust_targets.append(instr.target)
                        if instr.function_name not in seen_externs:
                            seen_externs.add(instr.function_name)
                            arg_tys = ", ".join(
                                "const char*" if isinstance(t, ir.IRText) else _c_type(t)
                                for t in instr.arg_types
                            ) or "void"
                            lines.append(f"extern {_c_type(instr.return_type)} {instr.function_name}({arg_tys});")
                if isinstance(instr, ir.IRCallExternal):
                    lib_name = instr.library.strip()
                    if lib_name and lib_name not in ("libc", "c", "libSystem") and lib_name not in ext_links:
                        ext_links.append(lib_name)
                    if instr.function_name in _STANDARD_LIBC_FUNCS or instr.function_name in seen_externs:
                        continue
                    seen_externs.add(instr.function_name)
                    arg_tys = ", ".join(
                        "const char*" if isinstance(t, ir.IRText) else _c_type(t)
                        for t in instr.arg_types
                    ) or "void"
                    ret_ty = "int64_t" if instr.into_var else "void"
                    lines.append(f"extern {ret_ty} {instr.function_name}({arg_tys});")
        if uses_python:
            lines.insert(2, _PY_BRIDGE_PRELUDE)
        if uses_objc:
            lines.insert(2, _CORE_OBJC_PRELUDE)
            for ol in ("objc", "Foundation"):
                if ol not in ext_links:
                    ext_links.append(ol)
        for rt in rust_targets:
            lines.insert(2, f"/* CORE_RUST_LINK: {rt} */")
        for lib in ext_links:
            lines.insert(2, f"/* CORE_LINK: {lib} */")
        if seen_externs:
            lines.append("")

        for fn in module.functions:
            lines.append(f"{self._fn_signature(fn)};")
        lines.append("")

        for rec_name, contract_name, wrappers in module.dyn_vtables:
            vt_name = f"_core_vtable_{rec_name}_{contract_name}"
            entries = ", ".join(f"(const void*)core_fn_{w}" for w in wrappers)
            lines.append(f"static const void* {vt_name}[] = {{ {entries} }};")
        if module.dyn_vtables:
            lines.append("")

        trampolines: dict[int, tuple[str, ir.IRFunction]] = {}
        task_trampolines: dict[int, tuple[str, ir.IRTaskSpawn]] = {}
        worker_counter = 0
        task_counter = 0
        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRTaskSpawn):
                    task_counter += 1
                    tramp_name = f"_core_task_runner_{task_counter}"
                    args_struct = f"_CoreTaskArgs_{task_counter}"
                    task_trampolines[id(instr)] = (f"{task_counter}", instr)
                    lines.append("typedef struct {")
                    if instr.arg_types:
                        for idx_p, ptype in enumerate(instr.arg_types):
                            lines.append(f"    {_c_type(ptype)} arg_{idx_p};")
                    else:
                        lines.append("    int _unused;")
                    lines.append(f"}} {args_struct};")
                    lines.append(f"static void* {tramp_name}(void* raw) {{")
                    lines.append(f"    {args_struct}* args = ({args_struct}*)raw;")
                    call_args = ", ".join(f"args->arg_{idx_p}" for idx_p in range(len(instr.arg_types)))
                    callee_sym = instr.fn_name if instr.fn_name in exported_names else f"core_fn_{instr.fn_name}"
                    if isinstance(instr.result_type, ir.IRVoid):
                        lines.append(f"    {callee_sym}({call_args});")
                        lines.append("    int64_t _ret = 0;")
                    else:
                        lines.append(f"    {_c_type(instr.result_type)} _r = {callee_sym}({call_args});")
                        lines.append(f"    int64_t _ret = {_pack_slot('_r', instr.result_type)};")
                    for idx_p, ptype in enumerate(instr.arg_types):
                        if ir.is_arc_type(ptype):
                            lines.append(f"    core_rt_release((void*)args->arg_{idx_p});")
                    lines.append("    free(args);")
                    lines.append("    return (void*)(uintptr_t)_ret;")
                    lines.append("}")
                    lines.append("")
                if isinstance(instr, ir.IRSpawnWorker):
                    worker_counter += 1
                    tramp_name = f"_core_worker_tramp_{worker_counter}"
                    args_struct = f"_CoreWorkerArgs_{worker_counter}"
                    target_fn = fn_sigs[instr.action_name]
                    trampolines[id(instr)] = (f"{worker_counter}", target_fn)
                    lines.append("typedef struct {")
                    if target_fn.params:
                        for idx_p, (_pname, ptype) in enumerate(target_fn.params):
                            lines.append(f"    {_c_type(ptype)} arg_{idx_p};")
                    else:
                        lines.append("    int _unused;")
                    lines.append(f"}} {args_struct};")
                    lines.append(f"static void* {tramp_name}(void* raw) {{")
                    lines.append(f"    {args_struct}* args = ({args_struct}*)raw;")
                    call_args = ", ".join(f"args->arg_{idx_p}" for idx_p in range(len(target_fn.params)))
                    lines.append(f"    core_fn_{target_fn.name}({call_args});")
                    for idx_p, (_pname, ptype) in enumerate(target_fn.params):
                        if ir.is_arc_type(ptype):
                            lines.append(f"    core_rt_release((void*)args->arg_{idx_p});")
                    lines.append("    free(args);")
                    lines.append("    return NULL;")
                    lines.append("}")
                    lines.append("")

        for fn in module.functions:
            self._emit_function(fn, trampolines, task_trampolines, exported_names, lines, freestanding=freestanding)

        if python_ext_name is not None:
            self._emit_python_ext_module(python_ext_name, module, lines)
        elif emit_main and not freestanding:
            entry = module.entry_function or self._select_entry_function(module)
            lines.append("int main(int argc, char** argv) {")
            lines.append("    core_rt_set_args(argc, argv);")
            if uses_python:
                lines.append("    Py_Initialize();")
            if entry is not None:
                lines.append(f"    core_fn_{entry}();")
            if uses_python:
                lines.append("    Py_Finalize();")
            lines.append("    return 0;")
            lines.append("}")
            lines.append("")
        return "\n".join(lines)

    def _emit_python_ext_module(self, mod_name: str, module: ir.IRModule, lines: list[str]) -> None:
        exports = [fn for fn in module.functions if fn.is_export]
        method_entries: list[str] = []
        for fn in exports:
            wname = f"_core_pyext_{fn.name}"
            lines.append(f"static PyObject* {wname}(PyObject* self, PyObject* args) {{")
            fmt_chars: list[str] = []
            decl_vars: list[str] = []
            parse_ptrs: list[str] = []
            call_args: list[str] = []
            for idx_p, (_pn, pt) in enumerate(fn.params):
                if isinstance(pt, ir.IRFloat):
                    fmt_chars.append("d")
                    decl_vars.append(f"    double _a{idx_p} = 0.0;")
                    parse_ptrs.append(f"&_a{idx_p}")
                    call_args.append(f"_a{idx_p}")
                elif isinstance(pt, ir.IRTruth):
                    fmt_chars.append("p")
                    decl_vars.append(f"    int _a{idx_p} = 0;")
                    parse_ptrs.append(f"&_a{idx_p}")
                    call_args.append(f"(_a{idx_p} != 0)")
                elif isinstance(pt, ir.IRCString):
                    fmt_chars.append("s")
                    decl_vars.append(f"    const char* _a{idx_p} = \"\";")
                    parse_ptrs.append(f"&_a{idx_p}")
                    call_args.append(f"_a{idx_p}")
                elif isinstance(pt, ir.IRText):
                    fmt_chars.append("s")
                    decl_vars.append(f"    const char* _a{idx_p} = \"\";")
                    parse_ptrs.append(f"&_a{idx_p}")
                    call_args.append(f"core_rt_cstring_to_text(_a{idx_p})")
                else:
                    fmt_chars.append("L")
                    decl_vars.append(f"    long long _a{idx_p} = 0;")
                    parse_ptrs.append(f"&_a{idx_p}")
                    call_args.append(f"({_c_type(pt)})_a{idx_p}")
            for dv in decl_vars:
                lines.append(dv)
            if fmt_chars:
                lines.append(f'    if (!PyArg_ParseTuple(args, "{"".join(fmt_chars)}", {", ".join(parse_ptrs)})) return NULL;')
            call_s = f"{fn.name}({', '.join(call_args)})"
            if isinstance(fn.return_type, ir.IRVoid):
                lines.append(f"    {call_s};")
                lines.append("    Py_RETURN_NONE;")
            elif isinstance(fn.return_type, ir.IRFloat):
                lines.append(f"    return PyFloat_FromDouble({call_s});")
            elif isinstance(fn.return_type, ir.IRTruth):
                lines.append(f"    return PyBool_FromLong({call_s} ? 1 : 0);")
            elif isinstance(fn.return_type, ir.IRCString):
                lines.append(f"    const char* _rs = {call_s};")
                lines.append("    return PyUnicode_FromString(_rs ? _rs : \"\");")
            elif isinstance(fn.return_type, ir.IRText):
                lines.append(f"    CoreText* _rt = {call_s};")
                lines.append("    PyObject* _po = PyUnicode_FromStringAndSize(_rt->ptr, (Py_ssize_t)_rt->len);")
                lines.append("    core_rt_release(_rt);")
                lines.append("    return _po;")
            else:
                lines.append(f"    return PyLong_FromLongLong((long long)({call_s}));")
            lines.append("}")
            method_entries.append(f'    {{"{fn.name}", {wname}, METH_VARARGS, "Exported CORE action {fn.name}"}},')
        lines.append(f"static PyMethodDef _core_pymethods_{mod_name}[] = {{")
        lines.extend(method_entries)
        lines.append("    {NULL, NULL, 0, NULL}")
        lines.append("};")
        lines.append(f"static struct PyModuleDef _core_pymodule_{mod_name} = {{")
        lines.append(f'    PyModuleDef_HEAD_INIT, "{mod_name}", NULL, -1, _core_pymethods_{mod_name}')
        lines.append("};")
        lines.append(f"PyMODINIT_FUNC PyInit_{mod_name}(void) {{")
        lines.append(f"    return PyModule_Create(&_core_pymodule_{mod_name});")
        lines.append("}")
        lines.append("")

    def build_native(
        self,
        c_source: str,
        output_path: Path,
        opt_level: str = "O3",
        target_kind: str = "exe",
        links: list[str] | None = None,
        freestanding: bool = False,
        target: str | None = None,
        linker_script: str | None = None,
        cpp: bool = False,
        python_ext: bool = False,
        extra_asm_files: list[str] | None = None,
    ) -> Path:
        """Compile emitted C11/C++17 source to a native exe, shared lib, object, or Python ext."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        macos_frameworks = {
            "AppKit",
            "WebKit",
            "Foundation",
            "Cocoa",
            "Security",
            "CoreFoundation",
            "CoreGraphics",
            "Metal",
            "QuartzCore",
        }
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            src_ext = ".cpp" if cpp else ".c"
            c_file = tmp / f"core_module{src_ext}"
            c_file.write_text(c_source, encoding="utf-8")
            extra_objs: list[str] = []
            if cpp and not freestanding:
                rt_c = tmp / "core_runtime.c"
                rt_o = tmp / "core_runtime.o"
                rt_c.write_text(f"{CORE_RUNTIME_HEADER}\n{CORE_RUNTIME_SOURCE}\n", encoding="utf-8")
                rt_cmd = ["clang", "-std=c11", f"-{opt_level}", "-fPIC", *([f"--target={target}"] if target else []), "-c", str(rt_c), "-o", str(rt_o)]
                pr = subprocess.run(rt_cmd, capture_output=True, text=True)
                if pr.returncode != 0:
                    raise CodegenError(f"Runtime C compilation for C++ failed:\n{pr.stderr}")
                extra_objs.append(str(rt_o))
            for asm_idx, asm_path_s in enumerate(extra_asm_files or []):
                asm_p = Path(asm_path_s)
                asm_o = tmp / f"extra_asm_{asm_idx}.o"
                is_darwin = (target is not None and "darwin" in target.lower()) or (
                    target is None and __import__("platform").system() == "Darwin"
                )
                fmt_a = "macho64" if is_darwin else "elf64"
                pa = subprocess.run(["nasm", "-f", fmt_a, str(asm_p), "-o", str(asm_o)], capture_output=True, text=True)
                if pa.returncode != 0:
                    raise CodegenError(f"NASM assembly failed for '{asm_p}':\n{pa.stderr}")
                extra_objs.append(str(asm_o))
            compiler = "clang++" if cpp else "clang"
            std_flag = "-std=c++17" if cpp else "-std=c11"
            cmd = [
                compiler,
                std_flag,
                f"-{opt_level}",
                "-Wall",
                "-Wno-unused-variable",
                "-Wno-unused-but-set-variable",
            ]
            if target:
                cmd.append(f"--target={target}")
            if freestanding:
                cmd.extend(["-ffreestanding", "-fno-stack-protector", "-fno-builtin"])
                if target and "x86_64" in target:
                    cmd.append("-mno-red-zone")
                if target_kind != "object":
                    cmd.append("-nostdlib")
            if target_kind == "shared" or python_ext:
                cmd.extend(["-shared", "-fPIC"])
                if python_ext and __import__("platform").system() == "Darwin":
                    cmd.extend(["-undefined", "dynamic_lookup"])
            elif target_kind == "object":
                cmd.append("-c")
            if target_kind != "object" and not freestanding:
                cmd.extend(["-pthread", "-lm"])
            if linker_script:
                cmd.extend(["-T", linker_script])
            cmd.extend([str(c_file), *extra_objs, "-o", str(output_path)])
            all_links: list[str] = list(links or [])
            for line in c_source.splitlines():
                if line.startswith("/* CORE_LINK: ") and line.endswith(" */"):
                    lib_n = line[len("/* CORE_LINK: "):-3].strip()
                    if lib_n and lib_n not in all_links:
                        all_links.append(lib_n)
            if target_kind != "object":
                for lib_n in all_links:
                    if lib_n.startswith("framework:"):
                        cmd.extend(["-framework", lib_n.split(":", 1)[1]])
                    elif lib_n in macos_frameworks:
                        cmd.extend(["-framework", lib_n])
                    elif lib_n.startswith("-"):
                        cmd.append(lib_n)
                    elif lib_n.startswith("lib") and len(lib_n) > 3 and "." not in lib_n:
                        cmd.append(f"-l{lib_n[3:]}")
                    else:
                        cmd.append(f"-l{lib_n}")
            if "#include <Python.h>" in c_source and not python_ext:
                py_inc = sysconfig.get_path("include")
                py_lib = sysconfig.get_config_var("LIBDIR")
                py_ver = sysconfig.get_config_var("VERSION") or "3.15"
                if py_inc:
                    cmd.extend([f"-I{py_inc}"])
                if py_lib:
                    cmd.extend([f"-L{py_lib}", f"-lpython{py_ver}", f"-Wl,-rpath,{py_lib}"])
            elif python_ext:
                py_inc = sysconfig.get_path("include")
                if py_inc:
                    cmd.extend([f"-I{py_inc}"])
            for line in c_source.splitlines():
                if line.startswith("/* CORE_RUST_LINK: ") and line.endswith(" */"):
                    rt_path = Path(line[len("/* CORE_RUST_LINK: "):-3].strip())
                    if rt_path.is_dir() and (rt_path / "Cargo.toml").exists():
                        c_proc = subprocess.run(["cargo", "build", "--release"], cwd=rt_path, capture_output=True, text=True)
                        if c_proc.returncode != 0:
                            raise CodegenError(f"Cargo build failed for '{rt_path}':\n{c_proc.stderr}")
                        rel_dir = rt_path / "target" / "release"
                        libs = list(rel_dir.glob("lib*.dylib")) or list(rel_dir.glob("lib*.so")) or list(rel_dir.glob("lib*.a"))
                        if not libs:
                            raise CodegenError(f"No compiled Rust library found in '{rel_dir}'")
                        cmd.append(str(libs[0]))
                        if libs[0].suffix in (".dylib", ".so"):
                            cmd.append(f"-Wl,-rpath,{rel_dir}")
                    elif rt_path.exists():
                        cmd.append(str(rt_path))
                        if rt_path.suffix in (".dylib", ".so"):
                            cmd.append(f"-Wl,-rpath,{rt_path.parent}")
                    else:
                        cmd.append(f"-l{rt_path}")
            proc = subprocess.run(cmd, capture_output=True, text=True)
            if proc.returncode != 0:
                raise CodegenError(f"Native clang compilation failed:\n{proc.stderr}")
        return output_path

    def _select_entry_function(self, module: ir.IRModule) -> str | None:
        names = {fn.name for fn in module.functions}
        if "Main" in names:
            return "Main"
        if "__core_main" in names:
            return "__core_main"
        return module.functions[0].name if module.functions else None

    def _fn_signature(self, fn: ir.IRFunction) -> str:
        outer_sid = 1
        for instr in fn.instructions:
            if isinstance(instr, ir.IRScopeEnter):
                outer_sid = instr.scope_id
                break
        params_c = ", ".join(
            f"{_c_type(ptype)} v_{pname}_s{outer_sid}" for pname, ptype in fn.params
        ) or "void"
        sec_attr = f'__attribute__((section("{fn.section}"))) ' if fn.section else ""
        if fn.is_export:
            return f'{sec_attr}__attribute__((visibility("default"))) {_c_type(fn.return_type)} {fn.name}({params_c})'
        if fn.is_constructor:
            return f"{sec_attr}__attribute__((constructor)) static {_c_type(fn.return_type)} core_fn_{fn.name}({params_c})"
        return f"{sec_attr}static {_c_type(fn.return_type)} core_fn_{fn.name}({params_c})"

    def _emit_function(
        self,
        fn: ir.IRFunction,
        trampolines: dict[int, tuple[str, ir.IRFunction]],
        task_trampolines: dict[int, tuple[str, ir.IRTaskSpawn]],
        exported_names: set[str],
        lines: list[str],
        *,
        freestanding: bool = False,
    ) -> None:
        lines.append(f"{self._fn_signature(fn)} {{")

        outer_sid = 1
        for instr in fn.instructions:
            if isinstance(instr, ir.IRScopeEnter):
                outer_sid = instr.scope_id
                break
        param_c_names = {f"v_{pname}_s{outer_sid}" for pname, _ in fn.params}

        c_decls: dict[str, ir.IRType] = {}
        worker_decls: set[str] = set()
        active_scopes: list[int] = []
        scope_vars: dict[tuple[str, int], str] = {}
        scope_arc_vars: dict[int, list[str]] = {}
        arc_seen: set[str] = set()

        def bind_var(name: str, sid: int, ir_type: ir.IRType) -> str:
            if name.startswith("%"):
                cname = f"t_{name[1:]}"
            else:
                cname = f"v_{name}_s{sid}"
                scope_vars[(name, sid)] = cname
            if cname not in param_c_names and cname not in c_decls:
                c_decls[cname] = ir_type
            if ir.is_arc_type(ir_type) and cname not in arc_seen:
                arc_seen.add(cname)
                scope_arc_vars.setdefault(sid, []).append(cname)
            return cname

        for pname, ptype in fn.params:
            bind_var(pname, outer_sid, ptype)

        def resolve(name: str) -> str:
            if name.startswith("%"):
                return f"t_{name[1:]}"
            for sid in reversed(active_scopes):
                if (name, sid) in scope_vars:
                    return scope_vars[(name, sid)]
            return name

        last_exit_idx: dict[int, int] = {}
        for idx_i, instr in enumerate(fn.instructions):
            if isinstance(instr, ir.IRScopeExit):
                last_exit_idx[instr.scope_id] = idx_i

        # Pre-pass: bind ONLY IRAlloca for named variables and %t temps
        for idx_i, instr in enumerate(fn.instructions):
            match instr:
                case ir.IRScopeEnter():
                    active_scopes.append(instr.scope_id)
                case ir.IRScopeExit():
                    if idx_i == last_exit_idx.get(instr.scope_id) and active_scopes:
                        active_scopes.pop()
                case ir.IRAlloca():
                    cname = bind_var(instr.var_name, instr.scope_id, instr.ir_type)
                    if cname in param_c_names:
                        c_decls.setdefault(cname, instr.ir_type)
                case ir.IRConst():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.ir_type)
                case ir.IRCopy():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.ir_type)
                case ir.IRFieldLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.ir_type)
                case ir.IRCheckedArith():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRBox())
                case ir.IRFloatArith():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRFloat())
                case ir.IRConvert():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.dst_type)
                case ir.IRBitOp():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.ir_type)
                case ir.IRTextConcat() | ir.IRIndexLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRText())
                case ir.IRTextLen() | ir.IRListLen() | ir.IRMapLen():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRBox())
                case ir.IRTextOp():
                    if instr.dst.startswith("%"):
                        ret_t: ir.IRType = ir.IRTruth() if instr.op == "Contains" else ir.IRText()
                        bind_var(instr.dst, instr.scope_id, ret_t)
                case ir.IRListNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRList(elem_type=instr.elem_type))
                case ir.IRListPop() | ir.IRListGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.elem_type)
                case ir.IRArrayNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRArray(elem_type=instr.elem_type, length=instr.length))
                case ir.IRArrayGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.elem_type)
                case ir.IRMapNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRMap(key_type=instr.key_type, value_type=instr.value_type))
                case ir.IRMapGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.value_type)
                case ir.IRMapHas() | ir.IRMapRemove() | ir.IRCompare() | ir.IRLogicOp():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRTruth())
                case ir.IRObjNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.record_type)
                case ir.IRObjGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.field_type)
                case ir.IREnumNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.enum_type)
                case ir.IREnumTag():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRBox())
                case ir.IREnumGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.field_type)
                case ir.IRClosureNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.fn_type)
                case ir.IRClosureCall() if instr.dst is not None:
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.return_type)
                case ir.IRSlotLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.value_type)
                case ir.IRSlotPack():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRBox())
                case ir.IRMutexNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRMutex(inner=instr.inner_type))
                case ir.IRMutexGet():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.inner_type)
                case ir.IRRuntimeCall() if instr.dst is not None:
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.return_type)
                case ir.IRBorrow():
                    if instr.dst_ptr.startswith("%"):
                        bind_var(instr.dst_ptr, instr.scope_id, ir.IRPointer(mutable=instr.mutable))
                case ir.IRPtrCopy():
                    if instr.dst_ptr.startswith("%"):
                        bind_var(instr.dst_ptr, instr.scope_id, ir.IRPointer())
                case ir.IRPtrLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.value_type)
                case ir.IRHeapAlloc():
                    if instr.dst_ptr.startswith("%"):
                        bind_var(instr.dst_ptr, instr.scope_id, ir.IRPointer(pointee=instr.elem_type, mutable=True))
                case ir.IRPtrIndexLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.elem_type)
                case ir.IRCall() if instr.dst is not None:
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.return_type)
                case ir.IRFnPtr():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRPointer(pointee=ir.IRVoid()))
                case ir.IRVolatileLoad():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.value_type)
                case ir.IRTaskSpawn():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, ir.IRTask(inner=instr.result_type))
                case ir.IRTaskAwait() if instr.dst is not None:
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.result_type)
                case ir.IRDynNew():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.dyn_type)
                case ir.IRDynCall() if instr.dst is not None:
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.return_type)
                case ir.IRCInlineExpr():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.ir_type)
                case ir.IRExternalLibCall():
                    if instr.dst.startswith("%"):
                        bind_var(instr.dst, instr.scope_id, instr.return_type)
                case ir.IRSpawnWorker():
                    worker_decls.add(instr.worker_id)
                case _:
                    pass

        for cname, ctype in c_decls.items():
            if cname in param_c_names:
                continue
            if isinstance(ctype, (ir.IRCStruct, ir.IRCUnion)):
                lines.append(f"    {_c_type(ctype)} {cname} = {{0}};")
            elif ir.is_arc_type(ctype):
                lines.append(f"    {_c_type(ctype)} {cname} = NULL;")
            else:
                lines.append(f"    {_c_type(ctype)} {cname};")
        for wid in sorted(worker_decls):
            lines.append(f"    int64_t w_{wid};")
        if not freestanding:
            for pname, ptype in fn.params:
                if ir.is_arc_type(ptype):
                    lines.append(f"    core_rt_retain((void*)v_{pname}_s{outer_sid});")

        def emit_assign_owned(dst_c: str, expr_c: str, ir_type: ir.IRType) -> None:
            if not freestanding and ir.is_arc_type(ir_type):
                ct = _c_type(ir_type)
                lines.append(f"    {{ {ct} __arc_v = ({expr_c}); core_rt_release((void*){dst_c}); {dst_c} = __arc_v; }}")
            else:
                lines.append(f"    {dst_c} = {expr_c};")

        def emit_assign_borrowed(dst_c: str, expr_c: str, ir_type: ir.IRType) -> None:
            if not freestanding and ir.is_arc_type(ir_type):
                ct = _c_type(ir_type)
                lines.append(f"    {{ {ct} __arc_v = ({expr_c}); core_rt_retain((void*)__arc_v); core_rt_release((void*){dst_c}); {dst_c} = __arc_v; }}")
            else:
                lines.append(f"    {dst_c} = {expr_c};")

        def emit_release_scope(sid: int) -> None:
            if freestanding:
                return
            for cname in scope_arc_vars.get(sid, ()):
                lines.append(f"    core_rt_release((void*){cname}); {cname} = NULL;")

        # Emission pass
        active_scopes.clear()
        for idx_i, instr in enumerate(fn.instructions):
            match instr:
                case ir.IRScopeEnter():
                    active_scopes.append(instr.scope_id)
                case ir.IRScopeExit():
                    emit_release_scope(instr.scope_id)
                    if idx_i == last_exit_idx.get(instr.scope_id) and active_scopes:
                        active_scopes.pop()
                case ir.IRAlloca():
                    pass
                case ir.IRConst():
                    dst = resolve(instr.dst)
                    if isinstance(instr.ir_type, ir.IRText):
                        s_lit = str(instr.value)
                        byte_len = len(s_lit.encode("utf-8"))
                        emit_assign_owned(dst, f"core_rt_text_lit({_c_escape(s_lit)}, {byte_len})", instr.ir_type)
                    elif isinstance(instr.ir_type, ir.IRFloat):
                        lines.append(f"    {dst} = {repr(float(instr.value))};")
                    elif isinstance(instr.ir_type, ir.IRTruth):
                        lines.append(f"    {dst} = {'true' if instr.value else 'false'};")
                    else:
                        lines.append(f"    {dst} = {int(instr.value)}LL;")
                case ir.IRCopy():
                    emit_assign_borrowed(resolve(instr.dst), resolve(instr.src), instr.ir_type)
                case ir.IRFieldLoad():
                    lines.append(f"    {resolve(instr.dst)} = {resolve(instr.base_var)}.{instr.field_name};")
                case ir.IRFieldStore():
                    lines.append(f"    {resolve(instr.base_var)}.{instr.field_name} = {resolve(instr.src)};")
                case ir.IRCheckedArith():
                    dst, lhs, rhs = resolve(instr.dst), resolve(instr.lhs), resolve(instr.rhs)
                    if instr.overflow_checked:
                        op_fn = {
                            "+": "core_rt_checked_add",
                            "-": "core_rt_checked_sub",
                            "*": "core_rt_checked_mul",
                            "/": "core_rt_checked_div",
                            "%": "core_rt_checked_mod",
                        }[instr.op]
                        lines.append(f"    {dst} = {op_fn}({lhs}, {rhs});")
                    else:
                        lines.append(f"    {dst} = ({lhs} {instr.op} {rhs});")
                case ir.IRFloatArith():
                    dst, lhs, rhs = resolve(instr.dst), resolve(instr.lhs), resolve(instr.rhs)
                    if instr.op == "/" and instr.checked_div_zero:
                        lines.append(f"    {dst} = core_rt_checked_fdiv({lhs}, {rhs});")
                    else:
                        lines.append(f"    {dst} = ({lhs} {instr.op} {rhs});")
                case ir.IRConvert():
                    dst, src = resolve(instr.dst), resolve(instr.src)
                    st, dt = instr.src_type, instr.dst_type
                    if st == dt:
                        emit_assign_borrowed(dst, src, dt)
                    elif isinstance(dt, ir.IRBox):
                        if isinstance(st, ir.IRFloat):
                            lines.append(f"    {dst} = (int64_t)({src});")
                        elif isinstance(st, ir.IRText):
                            lines.append(f"    {dst} = core_rt_text_to_i64({src});")
                        else:
                            lines.append(f"    {dst} = (int64_t)({src});")
                    elif isinstance(dt, ir.IRFloat):
                        if isinstance(st, ir.IRText):
                            lines.append(f"    {dst} = core_rt_text_to_f64({src});")
                        else:
                            lines.append(f"    {dst} = (double)({src});")
                    elif isinstance(dt, ir.IRText):
                        if isinstance(st, ir.IRFloat):
                            emit_assign_owned(dst, f"core_rt_f64_to_text({src})", dt)
                        elif isinstance(st, ir.IRTruth):
                            emit_assign_owned(dst, f"core_rt_truth_to_text((int64_t){src})", dt)
                        elif isinstance(st, ir.IRText):
                            emit_assign_borrowed(dst, src, dt)
                        else:
                            emit_assign_owned(dst, f"core_rt_i64_to_text((int64_t){src})", dt)
                case ir.IRBitOp():
                    dst, lhs, rhs = resolve(instr.dst), resolve(instr.lhs), resolve(instr.rhs)
                    c_op = {"BitAnd": "&", "BitOr": "|", "BitXor": "^", "ShiftLeft": "<<", "ShiftRight": ">>"}[instr.op]
                    lines.append(f"    {dst} = ({lhs} {c_op} {rhs});")
                case ir.IRTextConcat():
                    emit_assign_owned(resolve(instr.dst), f"core_rt_text_concat({resolve(instr.lhs)}, {resolve(instr.rhs)})", ir.IRText())
                case ir.IRTextLen():
                    lines.append(f"    {resolve(instr.dst)} = core_rt_text_len({resolve(instr.text_var)});")
                case ir.IRTextOp():
                    dst = resolve(instr.dst)
                    if instr.op == "Contains":
                        lines.append(f"    {dst} = (core_rt_text_contains({resolve(instr.args[0])}, {resolve(instr.args[1])}) != 0);")
                    else:
                        emit_assign_owned(
                            dst,
                            f"core_rt_text_slice({resolve(instr.args[0])}, (int64_t){resolve(instr.args[1])}, (int64_t){resolve(instr.args[2])})",
                            ir.IRText(),
                        )
                case ir.IRBoundsCheck():
                    pass
                case ir.IRIndexLoad():
                    emit_assign_owned(
                        resolve(instr.dst),
                        f"core_rt_text_index({resolve(instr.collection_var)}, (int64_t){resolve(instr.index_var)})",
                        ir.IRText(),
                    )
                case ir.IRListNew():
                    dst = resolve(instr.dst)
                    cap = max(8, len(instr.init_vars))
                    e_arc = 1 if ir.is_arc_type(instr.elem_type) else 0
                    emit_assign_owned(dst, f"core_rt_list_new_arc({cap}, {e_arc})", ir.IRList(elem_type=instr.elem_type))
                    for ev in instr.init_vars:
                        lines.append(f"    core_rt_list_push({dst}, {_pack_slot(resolve(ev), instr.elem_type)});")
                case ir.IRListPush():
                    lines.append(
                        f"    core_rt_list_push({resolve(instr.list_var)}, {_pack_slot(resolve(instr.val_var), instr.elem_type)});"
                    )
                case ir.IRListPop():
                    slot = f"core_rt_list_pop({resolve(instr.list_var)})"
                    emit_assign_owned(resolve(instr.dst), _unpack_slot(slot, instr.elem_type), instr.elem_type)
                case ir.IRListGet():
                    chk = 1 if instr.bounds_checked else 0
                    slot = f"core_rt_list_get({resolve(instr.list_var)}, (int64_t){resolve(instr.index_var)}, {chk})"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.elem_type), instr.elem_type)
                case ir.IRListSet():
                    chk = 1 if instr.bounds_checked else 0
                    lines.append(
                        f"    core_rt_list_set({resolve(instr.list_var)}, (int64_t){resolve(instr.index_var)}, {_pack_slot(resolve(instr.val_var), instr.elem_type)}, {chk});"
                    )
                case ir.IRListLen():
                    lines.append(f"    {resolve(instr.dst)} = core_rt_list_len({resolve(instr.list_var)});")
                case ir.IRArrayNew():
                    dst = resolve(instr.dst)
                    e_arc = 1 if ir.is_arc_type(instr.elem_type) else 0
                    emit_assign_owned(dst, f"core_rt_array_new_arc({instr.length}, {e_arc})", ir.IRArray(elem_type=instr.elem_type, length=instr.length))
                    for idx_el, ev in enumerate(instr.init_vars):
                        lines.append(
                            f"    core_rt_array_set({dst}, {idx_el}, {_pack_slot(resolve(ev), instr.elem_type)}, 0);"
                        )
                case ir.IRArrayGet():
                    chk = 1 if instr.bounds_checked else 0
                    slot = f"core_rt_array_get({resolve(instr.arr_var)}, (int64_t){resolve(instr.index_var)}, {chk})"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.elem_type), instr.elem_type)
                case ir.IRArraySet():
                    chk = 1 if instr.bounds_checked else 0
                    lines.append(
                        f"    core_rt_array_set({resolve(instr.arr_var)}, (int64_t){resolve(instr.index_var)}, {_pack_slot(resolve(instr.val_var), instr.elem_type)}, {chk});"
                    )
                case ir.IRMapNew():
                    dst = resolve(instr.dst)
                    key_is_text = 1 if isinstance(instr.key_type, ir.IRText) else 0
                    k_arc = 1 if ir.is_arc_type(instr.key_type) else 0
                    v_arc = 1 if ir.is_arc_type(instr.value_type) else 0
                    emit_assign_owned(dst, f"core_rt_map_new_arc({key_is_text}, {k_arc}, {v_arc})", ir.IRMap(key_type=instr.key_type, value_type=instr.value_type))
                    for kv, vv in instr.init_pairs:
                        lines.append(
                            f"    core_rt_map_set({dst}, {_pack_slot(resolve(kv), instr.key_type)}, {_pack_slot(resolve(vv), instr.value_type)});"
                        )
                case ir.IRMapSet():
                    lines.append(
                        f"    core_rt_map_set({resolve(instr.map_var)}, {_pack_slot(resolve(instr.key_var), instr.key_type)}, {_pack_slot(resolve(instr.val_var), instr.value_type)});"
                    )
                case ir.IRMapGet():
                    slot = f"core_rt_map_get({resolve(instr.map_var)}, {_pack_slot(resolve(instr.key_var), instr.key_type)})"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.value_type), instr.value_type)
                case ir.IRMapHas():
                    lines.append(
                        f"    {resolve(instr.dst)} = (core_rt_map_has({resolve(instr.map_var)}, {_pack_slot(resolve(instr.key_var), instr.key_type)}) != 0);"
                    )
                case ir.IRMapRemove():
                    lines.append(
                        f"    {resolve(instr.dst)} = (core_rt_map_remove({resolve(instr.map_var)}, {_pack_slot(resolve(instr.key_var), instr.key_type)}) != 0);"
                    )
                case ir.IRObjNew():
                    dst = resolve(instr.dst)
                    mask = 0
                    for idx_f, (_fn, ft) in enumerate(instr.record_type.fields):
                        if idx_f < 64 and ir.is_arc_type(ft):
                            mask |= (1 << idx_f)
                    emit_assign_owned(dst, f"core_rt_obj_new_arc({len(instr.init_vars)}, {mask}ULL)", instr.record_type)
                    for idx_f, (fv, (_fn, ft)) in enumerate(zip(instr.init_vars, instr.record_type.fields)):
                        lines.append(f"    core_rt_obj_set({dst}, {idx_f}, {_pack_slot(resolve(fv), ft)});")
                case ir.IRObjGet():
                    slot = f"core_rt_obj_get({resolve(instr.obj_var)}, {instr.field_index})"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.field_type), instr.field_type)
                case ir.IRObjSet():
                    lines.append(
                        f"    core_rt_obj_set({resolve(instr.obj_var)}, {instr.field_index}, {_pack_slot(resolve(instr.val_var), instr.field_type)});"
                    )
                case ir.IREnumNew():
                    dst = resolve(instr.dst)
                    mask = 0
                    for idx_p, pt in enumerate(instr.payload_types):
                        if idx_p < 64 and ir.is_arc_type(pt):
                            mask |= (1 << idx_p)
                    emit_assign_owned(dst, f"core_rt_enum_new_arc({instr.tag}, {len(instr.payload_vars)}, {mask}ULL)", instr.enum_type)
                    for idx_p, (pv, pt) in enumerate(zip(instr.payload_vars, instr.payload_types)):
                        lines.append(f"    core_rt_enum_set({dst}, {idx_p}, {_pack_slot(resolve(pv), pt)});")
                case ir.IREnumTag():
                    lines.append(f"    {resolve(instr.dst)} = core_rt_enum_tag({resolve(instr.enum_var)});")
                case ir.IREnumGet():
                    slot = f"core_rt_enum_get({resolve(instr.enum_var)}, {instr.field_index})"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.field_type), instr.field_type)
                case ir.IRClosureNew():
                    dst = resolve(instr.dst)
                    mask = 0
                    for idx_c, ct in enumerate(instr.capture_types):
                        if idx_c < 64 and ir.is_arc_type(ct):
                            mask |= (1 << idx_c)
                    emit_assign_owned(
                        dst,
                        f"core_rt_closure_new((CoreClosureFn)core_fn_{instr.fn_name}, {len(instr.capture_vars)}, {mask}ULL)",
                        instr.fn_type,
                    )
                    for idx_c, (cv, ct) in enumerate(zip(instr.capture_vars, instr.capture_types)):
                        lines.append(f"    core_rt_closure_set_env({dst}, {idx_c}, {_pack_slot(resolve(cv), ct)});")
                case ir.IRClosureCall():
                    n_args = len(instr.arg_vars)
                    packed_args = ", ".join(_pack_slot(resolve(av), at) for av, at in zip(instr.arg_vars, instr.arg_types))
                    fn_call = (
                        f"core_rt_closure_call{n_args}({resolve(instr.fn_var)}, {packed_args})"
                        if packed_args
                        else f"core_rt_closure_call0({resolve(instr.fn_var)})"
                    )
                    if instr.dst is not None:
                        emit_assign_owned(resolve(instr.dst), _unpack_slot(fn_call, instr.return_type), instr.return_type)
                    else:
                        lines.append(f"    {fn_call};")
                case ir.IRSlotLoad():
                    slot = f"{resolve(instr.arr_var)}[{instr.index}]"
                    emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.value_type), instr.value_type)
                case ir.IRSlotPack():
                    src_c = resolve(instr.src_var)
                    if ir.is_arc_type(instr.src_type):
                        lines.append(f"    core_rt_retain((void*){src_c});")
                    lines.append(f"    {resolve(instr.dst)} = {_pack_slot(src_c, instr.src_type)};")
                case ir.IRMutexNew():
                    is_arc = 1 if ir.is_arc_type(instr.inner_type) else 0
                    emit_assign_owned(
                        resolve(instr.dst),
                        f"core_rt_mutex_new({_pack_slot(resolve(instr.init_var), instr.inner_type)}, {is_arc})",
                        ir.IRMutex(inner=instr.inner_type),
                    )
                case ir.IRMutexGet():
                    fn_m = "core_rt_mutex_get" if instr.locked else "core_rt_mutex_get_unlocked"
                    slot = f"{fn_m}({resolve(instr.mutex_var)})"
                    if instr.locked:
                        emit_assign_owned(resolve(instr.dst), _unpack_slot(slot, instr.inner_type), instr.inner_type)
                    else:
                        emit_assign_borrowed(resolve(instr.dst), _unpack_slot(slot, instr.inner_type), instr.inner_type)
                case ir.IRMutexSet():
                    fn_m = "core_rt_mutex_set" if instr.locked else "core_rt_mutex_set_unlocked"
                    lines.append(f"    {fn_m}({resolve(instr.mutex_var)}, {_pack_slot(resolve(instr.val_var), instr.inner_type)});")
                case ir.IRChanSend():
                    lines.append(f"    core_rt_chan_send({resolve(instr.chan_var)}, {_pack_slot(resolve(instr.val_var), instr.elem_type)});")
                case ir.IRMapLen():
                    lines.append(f"    {resolve(instr.dst)} = core_rt_map_len({resolve(instr.map_var)});")
                case ir.IRCompare():
                    dst, lhs, rhs = resolve(instr.dst), resolve(instr.lhs), resolve(instr.rhs)
                    if isinstance(instr.operand_type, ir.IRText):
                        if instr.op == "Is Equal To":
                            lines.append(f"    {dst} = (core_rt_text_eq({lhs}, {rhs}) != 0);")
                        else:
                            lines.append(f"    {dst} = (core_rt_text_eq({lhs}, {rhs}) == 0);")
                    else:
                        c_cmp = {
                            "Is Greater Than": ">",
                            "Is Less Than": "<",
                            "Is At Least": ">=",
                            "Is At Most": "<=",
                            "Is Equal To": "==",
                            "Is Not Equal To": "!=",
                        }[instr.op]
                        lines.append(f"    {dst} = ({lhs} {c_cmp} {rhs});")
                case ir.IRLogicOp():
                    dst = resolve(instr.dst)
                    if instr.op == "Not":
                        lines.append(f"    {dst} = !({resolve(instr.operands[0])});")
                    elif instr.op == "And":
                        lines.append(f"    {dst} = ({resolve(instr.operands[0])} && {resolve(instr.operands[1])});")
                    else:
                        lines.append(f"    {dst} = ({resolve(instr.operands[0])} || {resolve(instr.operands[1])});")
                case ir.IRLabel():
                    lines.append(f"{_c_label(instr.name)}: ;")
                case ir.IRJump():
                    lines.append(f"    goto {_c_label(instr.target_label)};")
                case ir.IRCondBranch():
                    lines.append(
                        f"    if ({resolve(instr.cond_var)}) goto {_c_label(instr.true_label)}; else goto {_c_label(instr.false_label)};"
                    )
                case ir.IRScreenWrite():
                    arg = resolve(instr.arg_var)
                    if isinstance(instr.arg_type, ir.IRText):
                        lines.append(f"    core_rt_write_text({arg});")
                    elif isinstance(instr.arg_type, ir.IRFloat):
                        lines.append(f"    core_rt_write_f64({arg});")
                    elif isinstance(instr.arg_type, ir.IRTruth):
                        lines.append(f"    core_rt_write_truth((int64_t){arg});")
                    elif isinstance(instr.arg_type, ir.IRFixedInt) and not instr.arg_type.signed:
                        lines.append(f"    core_rt_write_u64((uint64_t){arg});")
                    else:
                        lines.append(f"    core_rt_write_i64((int64_t){arg});")
                case ir.IRRuntimeCall():
                    if instr.runtime_fn == "core_rt_list_contains":
                        packed_val = _pack_slot(resolve(instr.args[1]), instr.arg_types[1])
                        call_expr = f"core_rt_list_contains({resolve(instr.args[0])}, {packed_val}, {resolve(instr.args[2])})"
                    else:
                        args_c = ", ".join(resolve(a) for a in instr.args)
                        call_expr = f"{instr.runtime_fn}({args_c})"
                    if instr.dst is not None:
                        if isinstance(instr.return_type, ir.IRTruth):
                            lines.append(f"    {resolve(instr.dst)} = ({call_expr} != 0);")
                        else:
                            emit_assign_owned(resolve(instr.dst), call_expr, instr.return_type)
                    else:
                        lines.append(f"    {call_expr};")
                case ir.IRCall():
                    args_c = ", ".join(resolve(a) for a in instr.args)
                    callee_sym = instr.callee if instr.callee in exported_names else f"core_fn_{instr.callee}"
                    if instr.dst is not None:
                        emit_assign_owned(resolve(instr.dst), f"{callee_sym}({args_c})", instr.return_type)
                    else:
                        lines.append(f"    {callee_sym}({args_c});")
                case ir.IRFnPtr():
                    target_sym = instr.fn_name if instr.fn_name in exported_names else f"core_fn_{instr.fn_name}"
                    lines.append(f"    {resolve(instr.dst)} = (const void*){target_sym};")
                case ir.IRVolatileLoad():
                    vt = _c_type(instr.value_type)
                    lines.append(f"    {resolve(instr.dst)} = *(const volatile {vt}*){resolve(instr.ptr_var)};")
                case ir.IRVolatileStore():
                    vt = _c_type(instr.value_type)
                    lines.append(f"    *(volatile {vt}*){resolve(instr.ptr_var)} = {resolve(instr.src_var)};")
                case ir.IRCInlineStmt():
                    lines.append(f"    {instr.code}")
                case ir.IRCInlineExpr():
                    lines.append(f"    {resolve(instr.dst)} = ({instr.code});")
                case ir.IRTaskSpawn():
                    t_num, _ti = task_trampolines[id(instr)]
                    args_struct = f"_CoreTaskArgs_{t_num}"
                    tramp_name = f"_core_task_runner_{t_num}"
                    init_vals = ", ".join(resolve(a) for a in instr.arg_vars) or "0"
                    lines.append(f"    {args_struct}* targs_{t_num} = ({args_struct}*)malloc(sizeof({args_struct}));")
                    lines.append(f"    *targs_{t_num} = ({args_struct}){{ {init_vals} }};")
                    for idx_a, ptype in enumerate(instr.arg_types):
                        if ir.is_arc_type(ptype):
                            lines.append(f"    core_rt_retain((void*)targs_{t_num}->arg_{idx_a});")
                    res_is_arc = 1 if ir.is_arc_type(instr.result_type) else 0
                    emit_assign_owned(
                        resolve(instr.dst),
                        f"core_rt_task_spawn({tramp_name}, targs_{t_num}, {res_is_arc})",
                        ir.IRTask(inner=instr.result_type),
                    )
                case ir.IRTaskAwait():
                    raw_expr = f"core_rt_task_await({resolve(instr.task_var)})"
                    if instr.dst is not None:
                        emit_assign_owned(resolve(instr.dst), _unpack_slot(raw_expr, instr.result_type), instr.result_type)
                    else:
                        lines.append(f"    {raw_expr};")
                case ir.IRDynNew():
                    vt_name = f"_core_vtable_{instr.record_name}_{instr.contract_name}"
                    d_is_arc = 1 if ir.is_arc_type(instr.data_type) else 0
                    emit_assign_owned(
                        resolve(instr.dst),
                        f"core_rt_dyn_new((void*){resolve(instr.data_var)}, {vt_name}, {d_is_arc})",
                        instr.dyn_type,
                    )
                case ir.IRDynCall():
                    arg_tys = ", ".join(["void*"] + [_c_type(t) for t in instr.arg_types])
                    ret_c = _c_type(instr.return_type)
                    fn_cast = f"(({ret_c} (*)({arg_tys}))core_rt_dyn_vtable({resolve(instr.dyn_var)})[{instr.method_index}])"
                    call_args = ", ".join([f"core_rt_dyn_data({resolve(instr.dyn_var)})"] + [resolve(a) for a in instr.arg_vars])
                    if instr.dst is not None:
                        emit_assign_owned(resolve(instr.dst), f"{fn_cast}({call_args})", instr.return_type)
                    else:
                        lines.append(f"    {fn_cast}({call_args});")
                case ir.IRReturn():
                    if instr.value_var is not None and ir.is_arc_type(instr.return_type):
                        ret_c = _c_type(instr.return_type)
                        lines.append(f"    {{ {ret_c} __arc_ret = {resolve(instr.value_var)};")
                        lines.append("    core_rt_retain((void*)__arc_ret);")
                        for sid in reversed(active_scopes):
                            emit_release_scope(sid)
                        lines.append("    return __arc_ret; }")
                    else:
                        for sid in reversed(active_scopes):
                            emit_release_scope(sid)
                        if instr.value_var is not None:
                            lines.append(f"    return {resolve(instr.value_var)};")
                        else:
                            lines.append("    return;")
                case ir.IRBorrow():
                    lines.append(f"    {resolve(instr.dst_ptr)} = &{resolve(instr.target_var)};")
                case ir.IRPtrCopy():
                    lines.append(f"    {resolve(instr.dst_ptr)} = {resolve(instr.src_ptr)};")
                case ir.IRPtrLoad():
                    lines.append(f"    {resolve(instr.dst)} = *{resolve(instr.ptr_var)};")
                case ir.IRPtrStore():
                    lines.append(f"    *{resolve(instr.ptr_var)} = {resolve(instr.src_var)};")
                case ir.IRHeapAlloc():
                    dst = resolve(instr.dst_ptr)
                    cnt = resolve(instr.count_var) if instr.count_var is not None else "1"
                    elem_c = _c_type(instr.elem_type)
                    lines.append(f"    {dst} = ({elem_c}*)core_rt_calloc((int64_t)({cnt}), (int64_t)sizeof({elem_c}));")
                case ir.IRHeapFree():
                    lines.append(f"    free((void*){resolve(instr.ptr_var)});")
                case ir.IRPtrIndexLoad():
                    lines.append(f"    {resolve(instr.dst)} = {resolve(instr.ptr_var)}[{resolve(instr.index_var)}];")
                case ir.IRPtrIndexStore():
                    lines.append(f"    {resolve(instr.ptr_var)}[{resolve(instr.index_var)}] = {resolve(instr.src_var)};")
                case ir.IRSpawnWorker():
                    w_num, target_fn = trampolines[id(instr)]
                    args_struct = f"_CoreWorkerArgs_{w_num}"
                    tramp_name = f"_core_worker_tramp_{w_num}"
                    init_vals = ", ".join(resolve(a) for a in instr.arg_vars) or "0"
                    lines.append(f"    {args_struct}* wargs_{w_num} = ({args_struct}*)malloc(sizeof({args_struct}));")
                    lines.append(f"    *wargs_{w_num} = ({args_struct}){{ {init_vals} }};")
                    for idx_a, (_pname, ptype) in enumerate(target_fn.params):
                        if ir.is_arc_type(ptype):
                            lines.append(f"    core_rt_retain((void*)wargs_{w_num}->arg_{idx_a});")
                    lines.append(f"    w_{instr.worker_id} = core_rt_spawn_worker({tramp_name}, wargs_{w_num});")
                case ir.IRJoinWorker():
                    lines.append(f"    core_rt_join_worker(w_{instr.worker_id});")
                case ir.IRInlineAsm():
                    asm_body = "; ".join(s.strip() for s in instr.template.splitlines() if s.strip())
                    if asm_body == "nop":
                        lines.append('    __asm__ volatile("nop");')
                    else:
                        clobber_str = ", ".join(f'"{c}"' for c in instr.resolved_clobbers)
                        if clobber_str:
                            lines.append(f'    __asm__ volatile("{asm_body}" : : : {clobber_str});')
                        else:
                            lines.append(f'    __asm__ volatile("{asm_body}");')
                case ir.IRCallExternal():
                    c_args: list[str] = []
                    for av, at in zip(instr.arg_vars, instr.arg_types, strict=True):
                        rv = resolve(av)
                        c_args.append(f"{rv}->ptr" if isinstance(at, ir.IRText) else rv)
                    call_expr = f"{instr.function_name}({', '.join(c_args)})"
                    if instr.into_var is not None:
                        lines.append(f"    {resolve(instr.into_var)} = {call_expr};")
                    else:
                        lines.append(f"    {call_expr};")
                case ir.IRExternalLibCall():
                    dst = resolve(instr.dst)
                    if instr.lang == "python":
                        if instr.target == "__core_py__" and instr.function_name == "eval":
                            emit_assign_owned(dst, f"_core_py_eval({resolve(instr.arg_vars[0])})", ir.IRText())
                        elif instr.target == "__core_py__" and instr.function_name == "exec":
                            lines.append(f"    {dst} = _core_py_exec({resolve(instr.arg_vars[0])});")
                        else:
                            py_args: list[str] = []
                            for av, at in zip(instr.arg_vars, instr.arg_types, strict=True):
                                rv = resolve(av)
                                if isinstance(at, ir.IRText):
                                    py_args.append(f"PyUnicode_FromStringAndSize({rv}->ptr, (Py_ssize_t){rv}->len)")
                                elif isinstance(at, ir.IRFloat):
                                    py_args.append(f"PyFloat_FromDouble({rv})")
                                elif isinstance(at, ir.IRTruth):
                                    py_args.append(f"PyBool_FromLong({rv} ? 1 : 0)")
                                else:
                                    py_args.append(f"PyLong_FromLongLong((long long){rv})")
                            n_args = len(py_args)
                            arr_decl = f"PyObject* _pya_{dst}[] = {{ {', '.join(py_args) if py_args else 'NULL'} }};"
                            lines.append(f"    {arr_decl}")
                            call_p = f'_core_py_call({_c_escape(instr.target)}, {_c_escape(instr.function_name)}, {n_args}, _pya_{dst})'
                            if isinstance(instr.return_type, ir.IRBox):
                                lines.append(f"    {dst} = _core_py_ret_box({call_p});")
                            elif isinstance(instr.return_type, ir.IRFloat):
                                lines.append(f"    {dst} = _core_py_ret_float({call_p});")
                            elif isinstance(instr.return_type, ir.IRTruth):
                                lines.append(f"    {dst} = _core_py_ret_truth({call_p});")
                            else:
                                emit_assign_owned(dst, f"_core_py_ret_text({call_p})", ir.IRText())
                    else:
                        r_args: list[str] = []
                        for av, at in zip(instr.arg_vars, instr.arg_types, strict=True):
                            rv = resolve(av)
                            r_args.append(f"{rv}->ptr" if isinstance(at, ir.IRText) else rv)
                        lines.append(f"    {dst} = {instr.function_name}({', '.join(r_args)});")
                case _:
                    pass

        lines.append("}")
        lines.append("")
