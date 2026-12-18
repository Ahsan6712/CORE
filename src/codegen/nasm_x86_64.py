"""Real Executable NASM x86-64 Assembly Backend (macho64 & elf64) for CORE."""

from __future__ import annotations

import platform
import shutil
import struct
import subprocess
import tempfile
from enum import StrEnum
from pathlib import Path

from src.codegen.c_backend import CodegenError
from src.codegen.runtime_c import CORE_RUNTIME_HEADER, CORE_RUNTIME_SOURCE
from src.ir_safety import ir_nodes as ir


class NasmFormat(StrEnum):
    """Supported NASM 64-bit object output formats."""

    MACHO64 = "macho64"
    ELF64 = "elf64"


_INT_ARG_REGS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9")
_XMM_ARG_REGS = ("xmm0", "xmm1", "xmm2", "xmm3", "xmm4", "xmm5", "xmm6", "xmm7")
_CALLEE_SAVED = frozenset({"rbx", "r12", "r13", "r14", "r15"})

_RUNTIME_EXTERNS = (
    "core_rt_panic",
    "core_rt_calloc",
    "core_rt_checked_add",
    "core_rt_checked_sub",
    "core_rt_checked_mul",
    "core_rt_checked_div",
    "core_rt_checked_mod",
    "core_rt_checked_fdiv",
    "core_rt_text_lit",
    "core_rt_text_concat",
    "core_rt_text_eq",
    "core_rt_text_len",
    "core_rt_text_index",
    "core_rt_text_contains",
    "core_rt_text_slice",
    "core_rt_write_text",
    "core_rt_write_i64",
    "core_rt_write_u64",
    "core_rt_write_f64",
    "core_rt_write_truth",
    "core_rt_text_to_i64",
    "core_rt_text_to_f64",
    "core_rt_i64_to_text",
    "core_rt_f64_to_text",
    "core_rt_truth_to_text",
    "core_rt_list_new",
    "core_rt_list_push",
    "core_rt_list_pop",
    "core_rt_list_get",
    "core_rt_list_set",
    "core_rt_list_len",
    "core_rt_array_new",
    "core_rt_array_get",
    "core_rt_array_set",
    "core_rt_array_len",
    "core_rt_map_new",
    "core_rt_map_set",
    "core_rt_map_get",
    "core_rt_map_has",
    "core_rt_map_remove",
    "core_rt_map_len",
    "core_rt_input_readline",
    "core_rt_file_read",
    "core_rt_file_write",
    "core_rt_file_append",
    "core_rt_file_exists",
    "core_rt_file_delete",
    "core_rt_net_tcp_listen",
    "core_rt_net_local_port",
    "core_rt_net_tcp_accept",
    "core_rt_net_tcp_connect",
    "core_rt_net_send",
    "core_rt_net_receive",
    "core_rt_net_close",
    "core_rt_net_http_get",
    "core_rt_spawn_worker",
    "core_rt_join_worker",
    "core_rt_retain",
    "core_rt_release",
    "core_rt_mem_live_objects",
    "core_rt_list_new_arc",
    "core_rt_array_new_arc",
    "core_rt_map_new_arc",
    "core_rt_obj_new_arc",
    "core_rt_enum_new_arc",
    "core_rt_closure_new",
    "core_rt_closure_set_env",
    "core_rt_closure_call0",
    "core_rt_closure_call1",
    "core_rt_closure_call2",
    "core_rt_closure_call3",
    "core_rt_closure_call4",
    "core_rt_closure_call5",
    "core_rt_mutex_new",
    "core_rt_mutex_get",
    "core_rt_mutex_set",
    "core_rt_mutex_lock",
    "core_rt_mutex_unlock",
    "core_rt_mutex_get_unlocked",
    "core_rt_mutex_set_unlocked",
    "core_rt_chan_new",
    "core_rt_chan_send",
    "core_rt_chan_recv",
    "core_rt_chan_try_recv",
    "core_rt_chan_close",
    "core_rt_chan_len",
    "core_rt_input_read_all",
    "core_rt_text_to_cstring",
    "core_rt_cstring_to_text",
    "core_rt_file_read_bytes",
    "core_rt_file_write_bytes",
    "core_rt_dir_is_dir",
    "core_rt_dir_walk",
    "core_rt_sys_exec_output",
    "core_rt_sys_exec_replace",
    "core_rt_net_https_get",
    "core_rt_dyn_new",
    "core_rt_dyn_data",
    "core_rt_dyn_vtable",
    "core_rt_task_spawn",
    "core_rt_task_await",
    "free",
)


def _nasm_escape_string(value: str) -> str:
    """Format a Python string as NASM db byte literals + null terminator."""
    parts: list[str] = []
    current: list[str] = []
    for ch in value:
        code = ord(ch)
        if 32 <= code <= 126 and ch != '"':
            current.append(ch)
        else:
            if current:
                parts.append('"' + "".join(current) + '"')
                current.clear()
            parts.append(str(code))
    if current:
        parts.append('"' + "".join(current) + '"')
    parts.append("0")
    return ", ".join(parts)


def _f64_hex(val: float) -> str:
    bits = struct.unpack("<Q", struct.pack("<d", float(val)))[0]
    return f"0x{bits:016x}"


def _align16(n: int) -> int:
    return (n + 15) & ~15


def _default_format() -> NasmFormat:
    return NasmFormat.MACHO64 if platform.system() == "Darwin" else NasmFormat.ELF64


def _find_nasm() -> str:
    found = shutil.which("nasm")
    if found:
        return found
    local_nasm = Path.home() / ".local" / "bin" / "nasm"
    if local_nasm.exists():
        return str(local_nasm)
    raise CodegenError("NASM assembler not found on PATH or at ~/.local/bin/nasm")


class NasmX8664Emitter:
    """Emits real, executable 64-bit NASM x86-64 assembly linked against core_runtime."""

    def emit(self, module: ir.IRModule, fmt: NasmFormat | None = None) -> str:
        """Emit executable NASM x86-64 assembly for macho64 (macOS) or elf64 (Linux)."""
        target_fmt = fmt or _default_format()
        sym_prefix = "_" if target_fmt == NasmFormat.MACHO64 else ""

        def sym(name: str) -> str:
            return f"{sym_prefix}{name}"

        # Collect string constants (module string_pool + extra literals + panic messages)
        str_labels: dict[str, str] = {}
        rodata_strings: list[tuple[str, str]] = []

        def intern_str(text: str) -> str:
            if text not in str_labels:
                lbl = f"str_{len(rodata_strings)}"
                str_labels[text] = lbl
                rodata_strings.append((lbl, text))
            return str_labels[text]

        for s in module.string_pool:
            intern_str(s)
        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRConst) and isinstance(instr.ir_type, ir.IRText):
                    intern_str(str(instr.value))

        panic_ovf_lbl = intern_str("integer overflow")
        panic_div_lbl = intern_str("division by zero")
        panic_bnd_lbl = intern_str("index out of bounds")

        # Collect float constants
        flt_labels: dict[int, str] = {}
        rodata_floats: list[tuple[str, int]] = []

        def intern_flt(val: float) -> str:
            bits = struct.unpack("<Q", struct.pack("<d", float(val)))[0]
            if bits not in flt_labels:
                lbl = f"flt_{len(rodata_floats)}"
                flt_labels[bits] = lbl
                rodata_floats.append((lbl, bits))
            return flt_labels[bits]

        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRConst) and isinstance(instr.ir_type, ir.IRFloat):
                    intern_flt(float(instr.value))

        # Collect external C FFI symbols and dynamic runtime calls
        user_externs: set[str] = {
            "core_rt_set_args",
            "core_rt_obj_new",
            "core_rt_obj_get",
            "core_rt_obj_set",
            "core_rt_enum_new",
            "core_rt_enum_tag",
            "core_rt_enum_get",
            "core_rt_enum_set",
        }
        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRCallExternal):
                    user_externs.add(instr.function_name)
                elif isinstance(instr, ir.IRRuntimeCall):
                    user_externs.add(instr.runtime_fn)

        lines: list[str] = [
            "; ============================================================================",
            f"; Generated by CORE-Conversion Compiler (Mode: #{module.mode.value})",
            f"; Target: x86-64 NASM ({target_fmt.value})",
            "; ============================================================================",
            "bits 64",
            "default rel",
            "",
        ]

        all_externs = list(_RUNTIME_EXTERNS) + sorted(s for s in user_externs if s not in _RUNTIME_EXTERNS)
        for ext in all_externs:
            lines.append(f"extern {sym(ext)}")
        lines.append("")

        lines.append("section .rodata")
        for lbl, text_val in rodata_strings:
            lines.append(f"    {lbl}: db {_nasm_escape_string(text_val)}")
        for lbl, bits in rodata_floats:
            lines.append(f"    {lbl}: dq 0x{bits:016x}")
        lines.append("")

        if module.dyn_vtables:
            lines.append("section .data")
            for rec_name, contract_name, wrappers in module.dyn_vtables:
                vt_lbl = sym(f"core_vtable_{rec_name}_{contract_name}")
                lines.append(f"    {vt_lbl}:")
                for w in wrappers:
                    lines.append(f"        dq {sym(f'core_fn_{w}')}")
            lines.append("")

        lines.append("section .text")
        entry_fn = module.entry_function or self._select_entry_function(module)
        lines.append(f"global {sym('main')}")
        lines.append(f"{sym('main')}:")
        lines.append("    push rbp")
        lines.append("    mov rbp, rsp")
        lines.append(f"    call {sym('core_rt_set_args')}")
        if entry_fn is not None:
            lines.append(f"    call {sym(f'core_fn_{entry_fn}')}")
        lines.append("    xor eax, eax")
        lines.append("    pop rbp")
        lines.append("    ret")
        lines.append("")

        fn_sigs: dict[str, ir.IRFunction] = {fn.name: fn for fn in module.functions}

        # Emit worker & async task trampolines
        trampolines: dict[int, tuple[str, ir.IRFunction]] = {}
        task_trampolines: dict[int, tuple[str, ir.IRTaskSpawn]] = {}
        worker_counter = 0
        task_counter = 0
        for fn in module.functions:
            for instr in fn.instructions:
                if isinstance(instr, ir.IRSpawnWorker):
                    worker_counter += 1
                    tname = f"core_worker_tramp_{worker_counter}"
                    target_fn = fn_sigs[instr.action_name]
                    trampolines[id(instr)] = (tname, target_fn)
                    self._emit_worker_trampoline(tname, target_fn, sym, lines)
                elif isinstance(instr, ir.IRTaskSpawn):
                    task_counter += 1
                    tname = f"core_task_tramp_{task_counter}"
                    task_trampolines[id(instr)] = (tname, instr)
                    lines.append(f"{sym(tname)}:")
                    lines.append("    push rbp")
                    lines.append("    mov rbp, rsp")
                    lines.append("    sub rsp, 32")
                    lines.append("    mov [rbp - 8], rdi")
                    lines.append("    mov r11, rdi")
                    int_i = 0
                    xmm_i = 0
                    for p_idx, ptype in enumerate(instr.arg_types):
                        if isinstance(ptype, ir.IRFloat):
                            lines.append(f"    movsd {_XMM_ARG_REGS[xmm_i]}, qword [r11 + {p_idx * 8}]")
                            xmm_i += 1
                        else:
                            lines.append(f"    mov {_INT_ARG_REGS[int_i]}, qword [r11 + {p_idx * 8}]")
                            int_i += 1
                    lines.append(f"    call {sym(f'core_fn_{instr.fn_name}')}")
                    if isinstance(instr.result_type, ir.IRFloat):
                        lines.append("    movq rax, xmm0")
                    elif isinstance(instr.result_type, ir.IRVoid):
                        lines.append("    xor eax, eax")
                    lines.append("    mov [rbp - 16], rax")
                    for p_idx, ptype in enumerate(instr.arg_types):
                        if ir.is_arc_type(ptype):
                            lines.append("    mov r11, [rbp - 8]")
                            lines.append(f"    mov rdi, qword [r11 + {p_idx * 8}]")
                            lines.append(f"    call {sym('core_rt_release')}")
                    lines.append("    mov rdi, [rbp - 8]")
                    lines.append(f"    call {sym('free')}")
                    lines.append("    mov rax, [rbp - 16]")
                    lines.append("    leave")
                    lines.append("    ret")
                    lines.append("")

        for fn in module.functions:
            self._emit_function(fn, sym, str_labels, flt_labels, trampolines, task_trampolines, lines)

        # Shared runtime panic stubs
        lines.append("__core_panic_overflow:")
        lines.append(f"    lea rdi, [rel {panic_ovf_lbl}]")
        lines.append(f"    call {sym('core_rt_panic')}")
        lines.append("__core_panic_divzero:")
        lines.append(f"    lea rdi, [rel {panic_div_lbl}]")
        lines.append(f"    call {sym('core_rt_panic')}")
        lines.append("__core_panic_bounds:")
        lines.append(f"    lea rdi, [rel {panic_bnd_lbl}]")
        lines.append(f"    call {sym('core_rt_panic')}")
        lines.append("")

        return "\n".join(lines)

    def build_native(self, nasm_source: str, output_path: Path, fmt: NasmFormat | None = None) -> Path:
        """Assemble NASM x86-64 code and link with shared C runtime via clang -arch x86_64."""
        target_fmt = fmt or _default_format()
        nasm_bin = _find_nasm()
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            asm_file = tmp / "module.asm"
            obj_file = tmp / "module.o"
            rt_c_file = tmp / "runtime.c"
            rt_obj_file = tmp / "runtime.o"

            asm_file.write_text(nasm_source, encoding="utf-8")
            rt_c_file.write_text(f"{CORE_RUNTIME_HEADER}\n{CORE_RUNTIME_SOURCE}\n", encoding="utf-8")

            p_nasm = subprocess.run(
                [nasm_bin, "-f", target_fmt.value, str(asm_file), "-o", str(obj_file)],
                capture_output=True,
                text=True,
            )
            if p_nasm.returncode != 0:
                raise CodegenError(f"NASM assembly failed:\n{p_nasm.stderr}")

            arch_flags = ["-arch", "x86_64"] if platform.system() == "Darwin" else []
            p_rt = subprocess.run(
                ["clang", *arch_flags, "-std=c11", "-O2", "-c", str(rt_c_file), "-o", str(rt_obj_file)],
                capture_output=True,
                text=True,
            )
            if p_rt.returncode != 0:
                raise CodegenError(f"Runtime C compilation for NASM failed:\n{p_rt.stderr}")

            p_link = subprocess.run(
                ["clang", *arch_flags, "-pthread", "-lm", str(obj_file), str(rt_obj_file), "-o", str(output_path)],
                capture_output=True,
                text=True,
            )
            if p_link.returncode != 0:
                raise CodegenError(f"NASM linking failed:\n{p_link.stderr}")

        return output_path

    def _select_entry_function(self, module: ir.IRModule) -> str | None:
        names = {fn.name for fn in module.functions}
        if "Main" in names:
            return "Main"
        if "__core_main" in names:
            return "__core_main"
        return module.functions[0].name if module.functions else None

    def _emit_worker_trampoline(
        self,
        tramp_name: str,
        target_fn: ir.IRFunction,
        sym: object,
        lines: list[str],
    ) -> None:
        assert callable(sym)
        lines.append(f"{sym(tramp_name)}:")
        lines.append("    push rbp")
        lines.append("    mov rbp, rsp")
        lines.append("    sub rsp, 16")
        lines.append("    mov [rbp - 8], rdi")
        lines.append("    mov r11, rdi")

        int_idx = 0
        xmm_idx = 0
        for p_idx, (_pname, ptype) in enumerate(target_fn.params):
            if isinstance(ptype, ir.IRFloat):
                lines.append(f"    movsd {_XMM_ARG_REGS[xmm_idx]}, qword [r11 + {p_idx * 8}]")
                xmm_idx += 1
            else:
                lines.append(f"    mov {_INT_ARG_REGS[int_idx]}, qword [r11 + {p_idx * 8}]")
                int_idx += 1

        lines.append(f"    call {sym(f'core_fn_{target_fn.name}')}")
        for p_idx, (_pname, ptype) in enumerate(target_fn.params):
            if ir.is_arc_type(ptype):
                lines.append("    mov r11, [rbp - 8]")
                lines.append(f"    mov rdi, qword [r11 + {p_idx * 8}]")
                lines.append(f"    call {sym('core_rt_release')}")
        lines.append("    mov rdi, [rbp - 8]")
        lines.append(f"    call {sym('free')}")
        lines.append("    xor eax, eax")
        lines.append("    leave")
        lines.append("    ret")
        lines.append("")

    def _emit_function(
        self,
        fn: ir.IRFunction,
        sym: object,
        str_labels: dict[str, str],
        flt_labels: dict[int, str],
        trampolines: dict[int, tuple[str, ir.IRFunction]],
        task_trampolines: dict[int, tuple[str, ir.IRTaskSpawn]],
        lines: list[str],
    ) -> None:
        assert callable(sym)
        fn_label = str(sym(f"core_fn_{fn.name}"))
        lines.append(f"; Action {fn.name} [#{fn.mode.value}] -> {fn.return_type.name}")
        lines.append(f"global {fn_label}")
        lines.append(f"{fn_label}:")

        # Pre-pass: assign stack slots [rbp - off] for all locals, temps, and worker handles
        next_off = 0
        active_scopes: list[int] = []
        scope_slots: dict[tuple[str, int], int] = {}
        scope_arc_slots: dict[int, list[int]] = {}
        temp_slots: dict[str, int] = {}
        slot_types: dict[int, ir.IRType] = {}
        worker_slots: dict[str, int] = {}

        def alloc_slot(size_bytes: int, ir_type: ir.IRType) -> int:
            nonlocal next_off
            aligned_sz = max(8, (size_bytes + 7) & ~7)
            next_off += aligned_sz
            slot_types[next_off] = ir_type
            return next_off

        def bind_var(name: str, sid: int, ir_type: ir.IRType) -> int:
            if name.startswith("%"):
                if name not in temp_slots:
                    sl = alloc_slot(ir_type.byte_size, ir_type)
                    temp_slots[name] = sl
                    if ir.is_arc_type(ir_type):
                        scope_arc_slots.setdefault(sid, []).append(sl)
                return temp_slots[name]
            key = (name, sid)
            if key not in scope_slots:
                sl = alloc_slot(ir_type.byte_size, ir_type)
                scope_slots[key] = sl
                if ir.is_arc_type(ir_type):
                    scope_arc_slots.setdefault(sid, []).append(sl)
            return scope_slots[key]

        def resolve_slot(name: str) -> int:
            if name.startswith("%"):
                return temp_slots[name]
            for sid in reversed(active_scopes):
                if (name, sid) in scope_slots:
                    return scope_slots[(name, sid)]
            raise CodegenError(f"Unbound variable '{name}' in NASM backend")

        outer_sid = 1
        for instr in fn.instructions:
            if isinstance(instr, ir.IRScopeEnter):
                outer_sid = instr.scope_id
                break
        for pname, ptype in fn.params:
            bind_var(pname, outer_sid, ptype)

        last_exit_idx: dict[int, int] = {}
        for idx_i, instr in enumerate(fn.instructions):
            if isinstance(instr, ir.IRScopeExit):
                last_exit_idx[instr.scope_id] = idx_i

        for idx_i, instr in enumerate(fn.instructions):
            match instr:
                case ir.IRScopeEnter():
                    active_scopes.append(instr.scope_id)
                case ir.IRScopeExit():
                    if idx_i == last_exit_idx.get(instr.scope_id) and active_scopes:
                        active_scopes.pop()
                case ir.IRAlloca():
                    bind_var(instr.var_name, instr.scope_id, instr.ir_type)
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
                        rt_t: ir.IRType = ir.IRTruth() if instr.op == "Contains" else ir.IRText()
                        bind_var(instr.dst, instr.scope_id, rt_t)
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
                case ir.IRSpawnWorker():
                    if instr.worker_id not in worker_slots:
                        worker_slots[instr.worker_id] = alloc_slot(8, ir.IRBox())
                case _:
                    pass

        scratch_sl = alloc_slot(8, ir.IRBox())
        frame_size = _align16(max(16, next_off))
        lines.append("    push rbp")
        lines.append("    mov rbp, rsp")
        lines.append(f"    sub rsp, {frame_size}")

        for sid_slots in scope_arc_slots.values():
            for sl in sid_slots:
                lines.append(f"    mov qword [rbp - {sl}], 0")

        # Spill incoming System V AMD64 parameters into their outer-scope stack slots
        int_idx = 0
        xmm_idx = 0
        for pname, ptype in fn.params:
            pslot = scope_slots[(pname, outer_sid)]
            if isinstance(ptype, ir.IRFloat):
                lines.append(f"    movsd qword [rbp - {pslot}], {_XMM_ARG_REGS[xmm_idx]}")
                xmm_idx += 1
            else:
                lines.append(f"    mov qword [rbp - {pslot}], {_INT_ARG_REGS[int_idx]}")
                int_idx += 1
        for pname, ptype in fn.params:
            if ir.is_arc_type(ptype):
                pslot = scope_slots[(pname, outer_sid)]
                lines.append(f"    mov rdi, qword [rbp - {pslot}]")
                lines.append(f"    call {sym('core_rt_retain')}")

        lbl_prefix = f".fn_{fn.name}_"

        def local_lbl(ir_lbl: str) -> str:
            return f"{lbl_prefix}{ir_lbl.lstrip('.')}"

        def emit_load_reg(var_name: str, reg: str, ir_type: ir.IRType | None = None) -> None:
            sl = resolve_slot(var_name)
            t = ir_type or slot_types.get(sl, ir.IRBox())
            if isinstance(t, ir.IRFloat):
                lines.append(f"    movsd {reg}, qword [rbp - {sl}]")
            else:
                lines.append(f"    mov {reg}, qword [rbp - {sl}]")

        def emit_store_reg(var_name: str, reg: str, ir_type: ir.IRType | None = None) -> None:
            sl = resolve_slot(var_name)
            t = ir_type or slot_types.get(sl, ir.IRBox())
            if isinstance(t, ir.IRFloat):
                lines.append(f"    movsd qword [rbp - {sl}], {reg}")
            else:
                lines.append(f"    mov qword [rbp - {sl}], {reg}")

        def emit_pack_to_rax(var_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(var_name)
            if isinstance(ir_type, ir.IRFloat):
                lines.append(f"    movsd xmm0, qword [rbp - {sl}]")
                lines.append("    movq rax, xmm0")
            else:
                lines.append(f"    mov rax, qword [rbp - {sl}]")

        def emit_unpack_from_rax(dst_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(dst_name)
            if isinstance(ir_type, ir.IRFloat):
                lines.append("    movq xmm0, rax")
                lines.append(f"    movsd qword [rbp - {sl}], xmm0")
            else:
                lines.append(f"    mov qword [rbp - {sl}], rax")

        def emit_assign_owned_rax(dst_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(dst_name)
            if ir.is_arc_type(ir_type):
                lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                lines.append(f"    mov rdi, qword [rbp - {sl}]")
                lines.append(f"    call {sym('core_rt_release')}")
                lines.append(f"    mov rax, qword [rbp - {scratch_sl}]")
                lines.append(f"    mov qword [rbp - {sl}], rax")
            elif isinstance(ir_type, ir.IRFloat):
                lines.append(f"    movsd qword [rbp - {sl}], xmm0")
            else:
                lines.append(f"    mov qword [rbp - {sl}], rax")

        def emit_assign_borrowed_rax(dst_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(dst_name)
            if ir.is_arc_type(ir_type):
                lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                lines.append("    mov rdi, rax")
                lines.append(f"    call {sym('core_rt_retain')}")
                lines.append(f"    mov rdi, qword [rbp - {sl}]")
                lines.append(f"    call {sym('core_rt_release')}")
                lines.append(f"    mov rax, qword [rbp - {scratch_sl}]")
                lines.append(f"    mov qword [rbp - {sl}], rax")
            elif isinstance(ir_type, ir.IRFloat):
                lines.append(f"    movsd qword [rbp - {sl}], xmm0")
            else:
                lines.append(f"    mov qword [rbp - {sl}], rax")

        def emit_unpack_owned(dst_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(dst_name)
            if isinstance(ir_type, ir.IRFloat):
                lines.append("    movq xmm0, rax")
                lines.append(f"    movsd qword [rbp - {sl}], xmm0")
            elif ir.is_arc_type(ir_type):
                emit_assign_owned_rax(dst_name, ir_type)
            else:
                lines.append(f"    mov qword [rbp - {sl}], rax")

        def emit_unpack_borrowed(dst_name: str, ir_type: ir.IRType) -> None:
            sl = resolve_slot(dst_name)
            if isinstance(ir_type, ir.IRFloat):
                lines.append("    movq xmm0, rax")
                lines.append(f"    movsd qword [rbp - {sl}], xmm0")
            elif ir.is_arc_type(ir_type):
                emit_assign_borrowed_rax(dst_name, ir_type)
            else:
                lines.append(f"    mov qword [rbp - {sl}], rax")

        def emit_release_scope(sid: int) -> None:
            for sl in scope_arc_slots.get(sid, ()):
                lines.append(f"    mov rdi, qword [rbp - {sl}]")
                lines.append(f"    call {sym('core_rt_release')}")
                lines.append(f"    mov qword [rbp - {sl}], 0")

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
                    sl = resolve_slot(instr.dst)
                    if isinstance(instr.ir_type, ir.IRText):
                        s_lit = str(instr.value)
                        s_lbl = str_labels[s_lit]
                        byte_len = len(s_lit.encode("utf-8"))
                        lines.append(f"    lea rdi, [rel {s_lbl}]")
                        lines.append(f"    mov rsi, {byte_len}")
                        lines.append(f"    call {sym('core_rt_text_lit')}")
                        emit_assign_owned_rax(instr.dst, ir.IRText())
                    elif isinstance(instr.ir_type, ir.IRFloat):
                        bits = struct.unpack("<Q", struct.pack("<d", float(instr.value)))[0]
                        f_lbl = flt_labels[bits]
                        lines.append(f"    movsd xmm0, qword [rel {f_lbl}]")
                        lines.append(f"    movsd qword [rbp - {sl}], xmm0")
                    elif isinstance(instr.ir_type, ir.IRTruth):
                        lines.append(f"    mov qword [rbp - {sl}], {1 if instr.value else 0}")
                    else:
                        val = int(instr.value)
                        lines.append(f"    mov rax, {val}")
                        lines.append(f"    mov qword [rbp - {sl}], rax")

                case ir.IRCopy():
                    dst_sl = resolve_slot(instr.dst)
                    src_sl = resolve_slot(instr.src)
                    if isinstance(instr.ir_type, (ir.IRCStruct, ir.IRCUnion)):
                        for off in range(0, instr.ir_type.byte_size, 8):
                            lines.append(f"    mov rax, qword [rbp - {src_sl} + {off}]")
                            lines.append(f"    mov qword [rbp - {dst_sl} + {off}], rax")
                    elif isinstance(instr.ir_type, ir.IRFloat):
                        lines.append(f"    movsd xmm0, qword [rbp - {src_sl}]")
                        lines.append(f"    movsd qword [rbp - {dst_sl}], xmm0")
                    elif ir.is_arc_type(instr.ir_type):
                        lines.append(f"    mov rax, qword [rbp - {src_sl}]")
                        emit_assign_borrowed_rax(instr.dst, instr.ir_type)
                    else:
                        lines.append(f"    mov rax, qword [rbp - {src_sl}]")
                        lines.append(f"    mov qword [rbp - {dst_sl}], rax")

                case ir.IRCheckedArith():
                    emit_load_reg(instr.lhs, "rax", ir.IRBox())
                    emit_load_reg(instr.rhs, "rcx", ir.IRBox())
                    if instr.op == "+":
                        lines.append("    add rax, rcx")
                        if instr.overflow_checked:
                            lines.append("    jo __core_panic_overflow")
                    elif instr.op == "-":
                        lines.append("    sub rax, rcx")
                        if instr.overflow_checked:
                            lines.append("    jo __core_panic_overflow")
                    elif instr.op == "*":
                        lines.append("    imul rax, rcx")
                        if instr.overflow_checked:
                            lines.append("    jo __core_panic_overflow")
                    elif instr.op in ("/", "%"):
                        if instr.overflow_checked:
                            lines.append("    mov rdi, rax")
                            lines.append("    mov rsi, rcx")
                            fn_n = "core_rt_checked_div" if instr.op == "/" else "core_rt_checked_mod"
                            lines.append(f"    call {sym(fn_n)}")
                        else:
                            lines.append("    cqo")
                            lines.append("    idiv rcx")
                            if instr.op == "%":
                                lines.append("    mov rax, rdx")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IRFloatArith():
                    emit_load_reg(instr.lhs, "xmm0", ir.IRFloat())
                    emit_load_reg(instr.rhs, "xmm1", ir.IRFloat())
                    if instr.op == "/" and instr.checked_div_zero:
                        lines.append(f"    call {sym('core_rt_checked_fdiv')}")
                    else:
                        op_ins = {"+": "addsd", "-": "subsd", "*": "mulsd", "/": "divsd"}[instr.op]
                        lines.append(f"    {op_ins} xmm0, xmm1")
                    emit_store_reg(instr.dst, "xmm0", ir.IRFloat())

                case ir.IRBitOp():
                    emit_load_reg(instr.lhs, "rax", instr.ir_type)
                    emit_load_reg(instr.rhs, "rcx", instr.ir_type)
                    if instr.op == "BitAnd":
                        lines.append("    and rax, rcx")
                    elif instr.op == "BitOr":
                        lines.append("    or rax, rcx")
                    elif instr.op == "BitXor":
                        lines.append("    xor rax, rcx")
                    elif instr.op == "ShiftLeft":
                        lines.append("    shl rax, cl")
                    elif instr.op == "ShiftRight":
                        lines.append("    sar rax, cl")
                    emit_store_reg(instr.dst, "rax", instr.ir_type)

                case ir.IRConvert():
                    st, dt = instr.src_type, instr.dst_type
                    if st == dt:
                        if ir.is_arc_type(dt):
                            emit_load_reg(instr.src, "rax", st)
                            emit_assign_borrowed_rax(instr.dst, dt)
                        else:
                            emit_load_reg(instr.src, "xmm0" if isinstance(dt, ir.IRFloat) else "rax", st)
                            emit_store_reg(instr.dst, "xmm0" if isinstance(dt, ir.IRFloat) else "rax", dt)
                    elif isinstance(dt, ir.IRBox):
                        if isinstance(st, ir.IRFloat):
                            emit_load_reg(instr.src, "xmm0", st)
                            lines.append("    cvttsd2si rax, xmm0")
                        elif isinstance(st, ir.IRText):
                            emit_load_reg(instr.src, "rdi", st)
                            lines.append(f"    call {sym('core_rt_text_to_i64')}")
                        else:
                            emit_load_reg(instr.src, "rax", st)
                        emit_store_reg(instr.dst, "rax", dt)
                    elif isinstance(dt, ir.IRFloat):
                        if isinstance(st, ir.IRText):
                            emit_load_reg(instr.src, "rdi", st)
                            lines.append(f"    call {sym('core_rt_text_to_f64')}")
                        else:
                            emit_load_reg(instr.src, "rax", st)
                            lines.append("    cvtsi2sd xmm0, rax")
                        emit_store_reg(instr.dst, "xmm0", dt)
                    elif isinstance(dt, ir.IRText):
                        if isinstance(st, ir.IRFloat):
                            emit_load_reg(instr.src, "xmm0", st)
                            lines.append(f"    call {sym('core_rt_f64_to_text')}")
                            emit_assign_owned_rax(instr.dst, dt)
                        elif isinstance(st, ir.IRTruth):
                            emit_load_reg(instr.src, "rdi", st)
                            lines.append(f"    call {sym('core_rt_truth_to_text')}")
                            emit_assign_owned_rax(instr.dst, dt)
                        elif isinstance(st, ir.IRText):
                            emit_load_reg(instr.src, "rax", st)
                            emit_assign_borrowed_rax(instr.dst, dt)
                        else:
                            emit_load_reg(instr.src, "rdi", st)
                            lines.append(f"    call {sym('core_rt_i64_to_text')}")
                            emit_assign_owned_rax(instr.dst, dt)

                case ir.IRTextConcat():
                    emit_load_reg(instr.lhs, "rdi", ir.IRText())
                    emit_load_reg(instr.rhs, "rsi", ir.IRText())
                    lines.append(f"    call {sym('core_rt_text_concat')}")
                    emit_assign_owned_rax(instr.dst, ir.IRText())

                case ir.IRTextLen():
                    emit_load_reg(instr.text_var, "rdi", ir.IRText())
                    lines.append(f"    call {sym('core_rt_text_len')}")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IRTextOp():
                    if instr.op == "Contains":
                        emit_load_reg(instr.args[0], "rdi", ir.IRText())
                        emit_load_reg(instr.args[1], "rsi", ir.IRText())
                        lines.append(f"    call {sym('core_rt_text_contains')}")
                        emit_store_reg(instr.dst, "rax", ir.IRTruth())
                    else:
                        emit_load_reg(instr.args[0], "rdi", ir.IRText())
                        emit_load_reg(instr.args[1], "rsi", ir.IRBox())
                        emit_load_reg(instr.args[2], "rdx", ir.IRBox())
                        lines.append(f"    call {sym('core_rt_text_slice')}")
                        emit_assign_owned_rax(instr.dst, ir.IRText())

                case ir.IRBoundsCheck():
                    pass

                case ir.IRIndexLoad():
                    emit_load_reg(instr.collection_var, "rdi", ir.IRText())
                    emit_load_reg(instr.index_var, "rsi", ir.IRBox())
                    lines.append(f"    call {sym('core_rt_text_index')}")
                    emit_assign_owned_rax(instr.dst, ir.IRText())

                case ir.IRListNew():
                    cap = max(8, len(instr.init_vars))
                    lines.append(f"    mov rdi, {cap}")
                    lines.append(f"    mov rsi, {1 if ir.is_arc_type(instr.elem_type) else 0}")
                    lines.append(f"    call {sym('core_rt_list_new_arc')}")
                    emit_assign_owned_rax(instr.dst, ir.IRList(elem_type=instr.elem_type))
                    for ev in instr.init_vars:
                        emit_pack_to_rax(ev, instr.elem_type)
                        lines.append("    mov rsi, rax")
                        emit_load_reg(instr.dst, "rdi", ir.IRList(elem_type=instr.elem_type))
                        lines.append(f"    call {sym('core_rt_list_push')}")

                case ir.IRListPush():
                    emit_pack_to_rax(instr.val_var, instr.elem_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.list_var, "rdi", ir.IRList())
                    lines.append(f"    call {sym('core_rt_list_push')}")

                case ir.IRListPop():
                    emit_load_reg(instr.list_var, "rdi", ir.IRList())
                    lines.append(f"    call {sym('core_rt_list_pop')}")
                    emit_unpack_owned(instr.dst, instr.elem_type)

                case ir.IRListGet():
                    emit_load_reg(instr.list_var, "rdi", ir.IRList())
                    emit_load_reg(instr.index_var, "rsi", ir.IRBox())
                    lines.append(f"    mov rdx, {1 if instr.bounds_checked else 0}")
                    lines.append(f"    call {sym('core_rt_list_get')}")
                    emit_unpack_borrowed(instr.dst, instr.elem_type)

                case ir.IRListSet():
                    emit_pack_to_rax(instr.val_var, instr.elem_type)
                    lines.append("    mov rdx, rax")
                    emit_load_reg(instr.list_var, "rdi", ir.IRList())
                    emit_load_reg(instr.index_var, "rsi", ir.IRBox())
                    lines.append(f"    mov rcx, {1 if instr.bounds_checked else 0}")
                    lines.append(f"    call {sym('core_rt_list_set')}")

                case ir.IRListLen():
                    emit_load_reg(instr.list_var, "rdi", ir.IRList())
                    lines.append(f"    call {sym('core_rt_list_len')}")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IRArrayNew():
                    lines.append(f"    mov rdi, {instr.length}")
                    lines.append(f"    mov rsi, {1 if ir.is_arc_type(instr.elem_type) else 0}")
                    lines.append(f"    call {sym('core_rt_array_new_arc')}")
                    emit_assign_owned_rax(instr.dst, ir.IRArray(elem_type=instr.elem_type, length=instr.length))
                    for idx_el, ev in enumerate(instr.init_vars):
                        emit_pack_to_rax(ev, instr.elem_type)
                        lines.append("    mov rdx, rax")
                        emit_load_reg(instr.dst, "rdi", ir.IRArray())
                        lines.append(f"    mov rsi, {idx_el}")
                        lines.append("    xor ecx, ecx")
                        lines.append(f"    call {sym('core_rt_array_set')}")

                case ir.IRArrayGet():
                    emit_load_reg(instr.arr_var, "rdi", ir.IRArray())
                    emit_load_reg(instr.index_var, "rsi", ir.IRBox())
                    lines.append(f"    mov rdx, {1 if instr.bounds_checked else 0}")
                    lines.append(f"    call {sym('core_rt_array_get')}")
                    emit_unpack_borrowed(instr.dst, instr.elem_type)

                case ir.IRArraySet():
                    emit_pack_to_rax(instr.val_var, instr.elem_type)
                    lines.append("    mov rdx, rax")
                    emit_load_reg(instr.arr_var, "rdi", ir.IRArray())
                    emit_load_reg(instr.index_var, "rsi", ir.IRBox())
                    lines.append(f"    mov rcx, {1 if instr.bounds_checked else 0}")
                    lines.append(f"    call {sym('core_rt_array_set')}")

                case ir.IRMapNew():
                    key_is_text = 1 if isinstance(instr.key_type, ir.IRText) else 0
                    key_is_arc = 1 if ir.is_arc_type(instr.key_type) else 0
                    val_is_arc = 1 if ir.is_arc_type(instr.value_type) else 0
                    lines.append(f"    mov rdi, {key_is_text}")
                    lines.append(f"    mov rsi, {key_is_arc}")
                    lines.append(f"    mov rdx, {val_is_arc}")
                    lines.append(f"    call {sym('core_rt_map_new_arc')}")
                    emit_assign_owned_rax(instr.dst, ir.IRMap(key_type=instr.key_type, value_type=instr.value_type))
                    for kv, vv in instr.init_pairs:
                        emit_pack_to_rax(vv, instr.value_type)
                        lines.append("    mov r10, rax")
                        emit_pack_to_rax(kv, instr.key_type)
                        lines.append("    mov rsi, rax")
                        lines.append("    mov rdx, r10")
                        emit_load_reg(instr.dst, "rdi", ir.IRMap())
                        lines.append(f"    call {sym('core_rt_map_set')}")

                case ir.IRMapSet():
                    emit_pack_to_rax(instr.val_var, instr.value_type)
                    lines.append("    mov r10, rax")
                    emit_pack_to_rax(instr.key_var, instr.key_type)
                    lines.append("    mov rsi, rax")
                    lines.append("    mov rdx, r10")
                    emit_load_reg(instr.map_var, "rdi", ir.IRMap())
                    lines.append(f"    call {sym('core_rt_map_set')}")

                case ir.IRMapGet():
                    emit_pack_to_rax(instr.key_var, instr.key_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.map_var, "rdi", ir.IRMap())
                    lines.append(f"    call {sym('core_rt_map_get')}")
                    emit_unpack_borrowed(instr.dst, instr.value_type)

                case ir.IRMapHas():
                    emit_pack_to_rax(instr.key_var, instr.key_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.map_var, "rdi", ir.IRMap())
                    lines.append(f"    call {sym('core_rt_map_has')}")
                    emit_store_reg(instr.dst, "rax", ir.IRTruth())

                case ir.IRMapRemove():
                    emit_pack_to_rax(instr.key_var, instr.key_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.map_var, "rdi", ir.IRMap())
                    lines.append(f"    call {sym('core_rt_map_remove')}")
                    emit_store_reg(instr.dst, "rax", ir.IRTruth())

                case ir.IRMapLen():
                    emit_load_reg(instr.map_var, "rdi", ir.IRMap())
                    lines.append(f"    call {sym('core_rt_map_len')}")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IRObjNew():
                    arc_mask = sum(
                        (1 << i) for i, (_fn, ft) in enumerate(instr.record_type.fields) if ir.is_arc_type(ft)
                    )
                    lines.append(f"    mov rdi, {len(instr.init_vars)}")
                    lines.append(f"    mov rsi, {arc_mask}")
                    lines.append(f"    call {sym('core_rt_obj_new_arc')}")
                    emit_assign_owned_rax(instr.dst, instr.record_type)
                    for idx_f, (fv, (_fn, ft)) in enumerate(zip(instr.init_vars, instr.record_type.fields)):
                        emit_pack_to_rax(fv, ft)
                        lines.append("    mov rdx, rax")
                        emit_load_reg(instr.dst, "rdi", instr.record_type)
                        lines.append(f"    mov rsi, {idx_f}")
                        lines.append(f"    call {sym('core_rt_obj_set')}")

                case ir.IRObjGet():
                    emit_load_reg(instr.obj_var, "rdi", ir.IRPointer())
                    lines.append(f"    mov rsi, {instr.field_index}")
                    lines.append(f"    call {sym('core_rt_obj_get')}")
                    emit_unpack_borrowed(instr.dst, instr.field_type)

                case ir.IRObjSet():
                    emit_pack_to_rax(instr.val_var, instr.field_type)
                    lines.append("    mov rdx, rax")
                    emit_load_reg(instr.obj_var, "rdi", ir.IRPointer())
                    lines.append(f"    mov rsi, {instr.field_index}")
                    lines.append(f"    call {sym('core_rt_obj_set')}")

                case ir.IREnumNew():
                    arc_mask = sum(
                        (1 << i) for i, pt in enumerate(instr.payload_types) if ir.is_arc_type(pt)
                    )
                    lines.append(f"    mov rdi, {instr.tag}")
                    lines.append(f"    mov rsi, {len(instr.payload_vars)}")
                    lines.append(f"    mov rdx, {arc_mask}")
                    lines.append(f"    call {sym('core_rt_enum_new_arc')}")
                    emit_assign_owned_rax(instr.dst, instr.enum_type)
                    for idx_p, (pv, pt) in enumerate(zip(instr.payload_vars, instr.payload_types)):
                        emit_pack_to_rax(pv, pt)
                        lines.append("    mov rdx, rax")
                        emit_load_reg(instr.dst, "rdi", instr.enum_type)
                        lines.append(f"    mov rsi, {idx_p}")
                        lines.append(f"    call {sym('core_rt_enum_set')}")

                case ir.IREnumTag():
                    emit_load_reg(instr.enum_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('core_rt_enum_tag')}")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IREnumGet():
                    emit_load_reg(instr.enum_var, "rdi", ir.IRPointer())
                    lines.append(f"    mov rsi, {instr.field_index}")
                    lines.append(f"    call {sym('core_rt_enum_get')}")
                    emit_unpack_borrowed(instr.dst, instr.field_type)

                case ir.IRCompare():
                    if isinstance(instr.operand_type, ir.IRText):
                        emit_load_reg(instr.lhs, "rdi", ir.IRText())
                        emit_load_reg(instr.rhs, "rsi", ir.IRText())
                        lines.append(f"    call {sym('core_rt_text_eq')}")
                        if instr.op != "Is Equal To":
                            lines.append("    xor rax, 1")
                        emit_store_reg(instr.dst, "rax", ir.IRTruth())
                    elif isinstance(instr.operand_type, ir.IRFloat):
                        emit_load_reg(instr.lhs, "xmm0", ir.IRFloat())
                        emit_load_reg(instr.rhs, "xmm1", ir.IRFloat())
                        lines.append("    ucomisd xmm0, xmm1")
                        cc = {
                            "Is Greater Than": "seta",
                            "Is Less Than": "setb",
                            "Is At Least": "setae",
                            "Is At Most": "setbe",
                            "Is Equal To": "sete",
                            "Is Not Equal To": "setne",
                        }[instr.op]
                        lines.append(f"    {cc} al")
                        lines.append("    movzx eax, al")
                        emit_store_reg(instr.dst, "rax", ir.IRTruth())
                    else:
                        emit_load_reg(instr.lhs, "rax", instr.operand_type)
                        emit_load_reg(instr.rhs, "rcx", instr.operand_type)
                        lines.append("    cmp rax, rcx")
                        cc = {
                            "Is Greater Than": "setg",
                            "Is Less Than": "setl",
                            "Is At Least": "setge",
                            "Is At Most": "setle",
                            "Is Equal To": "sete",
                            "Is Not Equal To": "setne",
                        }[instr.op]
                        lines.append(f"    {cc} al")
                        lines.append("    movzx eax, al")
                        emit_store_reg(instr.dst, "rax", ir.IRTruth())

                case ir.IRLogicOp():
                    if instr.op == "Not":
                        emit_load_reg(instr.operands[0], "rax", ir.IRTruth())
                        lines.append("    xor rax, 1")
                    elif instr.op == "And":
                        emit_load_reg(instr.operands[0], "rax", ir.IRTruth())
                        emit_load_reg(instr.operands[1], "rcx", ir.IRTruth())
                        lines.append("    and rax, rcx")
                    else:
                        emit_load_reg(instr.operands[0], "rax", ir.IRTruth())
                        emit_load_reg(instr.operands[1], "rcx", ir.IRTruth())
                        lines.append("    or rax, rcx")
                    emit_store_reg(instr.dst, "rax", ir.IRTruth())

                case ir.IRLabel():
                    lines.append(f"{local_lbl(instr.name)}:")

                case ir.IRJump():
                    lines.append(f"    jmp {local_lbl(instr.target_label)}")

                case ir.IRCondBranch():
                    emit_load_reg(instr.cond_var, "rax", ir.IRTruth())
                    lines.append("    test rax, rax")
                    lines.append(f"    jnz {local_lbl(instr.true_label)}")
                    lines.append(f"    jmp {local_lbl(instr.false_label)}")

                case ir.IRScreenWrite():
                    if isinstance(instr.arg_type, ir.IRText):
                        emit_load_reg(instr.arg_var, "rdi", ir.IRText())
                        lines.append(f"    call {sym('core_rt_write_text')}")
                    elif isinstance(instr.arg_type, ir.IRFloat):
                        emit_load_reg(instr.arg_var, "xmm0", ir.IRFloat())
                        lines.append(f"    call {sym('core_rt_write_f64')}")
                    elif isinstance(instr.arg_type, ir.IRTruth):
                        emit_load_reg(instr.arg_var, "rdi", ir.IRTruth())
                        lines.append(f"    call {sym('core_rt_write_truth')}")
                    elif isinstance(instr.arg_type, ir.IRFixedInt) and not instr.arg_type.signed:
                        emit_load_reg(instr.arg_var, "rdi", instr.arg_type)
                        lines.append(f"    call {sym('core_rt_write_u64')}")
                    else:
                        emit_load_reg(instr.arg_var, "rdi", instr.arg_type)
                        lines.append(f"    call {sym('core_rt_write_i64')}")

                case ir.IRRuntimeCall():
                    if instr.runtime_fn == "core_rt_list_contains":
                        emit_pack_to_rax(instr.args[1], instr.arg_types[1])
                        lines.append("    mov r10, rax")
                        emit_load_reg(instr.args[0], "rdi", instr.arg_types[0])
                        lines.append("    mov rsi, r10")
                        emit_load_reg(instr.args[2], "rdx", instr.arg_types[2])
                        lines.append(f"    call {sym(instr.runtime_fn)}")
                        if instr.dst is not None:
                            emit_store_reg(instr.dst, "rax", instr.return_type)
                    else:
                        int_i = 0
                        xmm_i = 0
                        for av, at in zip(instr.args, instr.arg_types, strict=True):
                            if isinstance(at, ir.IRFloat):
                                emit_load_reg(av, _XMM_ARG_REGS[xmm_i], at)
                                xmm_i += 1
                            else:
                                emit_load_reg(av, _INT_ARG_REGS[int_i], at)
                                int_i += 1
                        lines.append(f"    call {sym(instr.runtime_fn)}")
                        if instr.dst is not None:
                            emit_assign_owned_rax(instr.dst, instr.return_type)

                case ir.IRCall():
                    int_i = 0
                    xmm_i = 0
                    for av in instr.args:
                        sl = resolve_slot(av)
                        at = slot_types.get(sl, ir.IRBox())
                        if isinstance(at, ir.IRFloat):
                            emit_load_reg(av, _XMM_ARG_REGS[xmm_i], at)
                            xmm_i += 1
                        else:
                            emit_load_reg(av, _INT_ARG_REGS[int_i], at)
                            int_i += 1
                    lines.append(f"    call {sym(f'core_fn_{instr.callee}')}")
                    if instr.dst is not None:
                        emit_assign_owned_rax(instr.dst, instr.return_type)

                case ir.IRFnPtr():
                    lines.append(f"    lea rax, [rel {sym(f'core_fn_{instr.fn_name}')}]")
                    emit_store_reg(instr.dst, "rax", ir.IRPointer())

                case ir.IRVolatileLoad():
                    emit_load_reg(instr.ptr_var, "rax", ir.IRPointer())
                    if instr.value_type.byte_size == 1:
                        lines.append("    movzx eax, byte [rax]")
                    elif instr.value_type.byte_size == 2:
                        lines.append("    movzx eax, word [rax]")
                    elif instr.value_type.byte_size == 4:
                        lines.append("    mov eax, dword [rax]")
                    else:
                        lines.append("    mov rax, qword [rax]")
                    emit_store_reg(instr.dst, "rax", instr.value_type)

                case ir.IRVolatileStore():
                    emit_load_reg(instr.ptr_var, "r10", ir.IRPointer())
                    emit_load_reg(instr.src_var, "rax", instr.value_type)
                    if instr.value_type.byte_size == 1:
                        lines.append("    mov byte [r10], al")
                    elif instr.value_type.byte_size == 2:
                        lines.append("    mov word [r10], ax")
                    elif instr.value_type.byte_size == 4:
                        lines.append("    mov dword [r10], eax")
                    else:
                        lines.append("    mov qword [r10], rax")

                case ir.IRTaskSpawn():
                    tname, _ti = task_trampolines[id(instr)]
                    n_args = max(1, len(instr.arg_vars))
                    lines.append(f"    mov rdi, {n_args}")
                    lines.append("    mov rsi, 8")
                    lines.append(f"    call {sym('core_rt_calloc')}")
                    lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                    for a_idx, (av, pt) in enumerate(zip(instr.arg_vars, instr.arg_types, strict=True)):
                        sl = resolve_slot(av)
                        lines.append(f"    mov rax, qword [rbp - {sl}]")
                        lines.append(f"    mov r10, qword [rbp - {scratch_sl}]")
                        lines.append(f"    mov qword [r10 + {a_idx * 8}], rax")
                        if ir.is_arc_type(pt):
                            lines.append("    mov rdi, rax")
                            lines.append(f"    call {sym('core_rt_retain')}")
                    lines.append(f"    lea rdi, [rel {sym(tname)}]")
                    lines.append(f"    mov rsi, qword [rbp - {scratch_sl}]")
                    lines.append(f"    mov rdx, {1 if ir.is_arc_type(instr.result_type) else 0}")
                    lines.append(f"    call {sym('core_rt_task_spawn')}")
                    emit_assign_owned_rax(instr.dst, ir.IRTask(inner=instr.result_type))

                case ir.IRTaskAwait():
                    emit_load_reg(instr.task_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('core_rt_task_await')}")
                    if instr.dst is not None:
                        emit_unpack_owned(instr.dst, instr.result_type)

                case ir.IRDynNew():
                    emit_load_reg(instr.data_var, "rdi", instr.data_type)
                    lines.append(f"    lea rsi, [rel {sym(f'core_vtable_{instr.record_name}_{instr.contract_name}')}]")
                    lines.append(f"    mov rdx, {1 if ir.is_arc_type(instr.data_type) else 0}")
                    lines.append(f"    call {sym('core_rt_dyn_new')}")
                    emit_assign_owned_rax(instr.dst, instr.dyn_type)

                case ir.IRDynCall():
                    emit_load_reg(instr.dyn_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('core_rt_dyn_vtable')}")
                    lines.append(f"    mov rax, qword [rax + {instr.method_index * 8}]")
                    lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                    emit_load_reg(instr.dyn_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('core_rt_dyn_data')}")
                    lines.append("    mov rdi, rax")
                    int_i = 1
                    xmm_i = 0
                    for av, at in zip(instr.arg_vars, instr.arg_types, strict=True):
                        if isinstance(at, ir.IRFloat):
                            emit_load_reg(av, _XMM_ARG_REGS[xmm_i], at)
                            xmm_i += 1
                        else:
                            emit_load_reg(av, _INT_ARG_REGS[int_i], at)
                            int_i += 1
                    lines.append(f"    call qword [rbp - {scratch_sl}]")
                    if instr.dst is not None:
                        emit_assign_owned_rax(instr.dst, instr.return_type)

                case ir.IRClosureNew():
                    arc_mask = sum((1 << i) for i, ct in enumerate(instr.capture_types) if ir.is_arc_type(ct))
                    lines.append(f"    lea rdi, [rel {sym(f'core_fn_{instr.fn_name}')}]")
                    lines.append(f"    mov rsi, {len(instr.capture_vars)}")
                    lines.append(f"    mov rdx, {arc_mask}")
                    lines.append(f"    call {sym('core_rt_closure_new')}")
                    emit_assign_owned_rax(instr.dst, instr.fn_type)
                    for idx_c, (cv, ct) in enumerate(zip(instr.capture_vars, instr.capture_types, strict=True)):
                        emit_pack_to_rax(cv, ct)
                        lines.append("    mov rdx, rax")
                        emit_load_reg(instr.dst, "rdi", instr.fn_type)
                        lines.append(f"    mov rsi, {idx_c}")
                        lines.append(f"    call {sym('core_rt_closure_set_env')}")

                case ir.IRClosureCall():
                    n_args = len(instr.arg_vars)
                    for idx_a, (av, at) in enumerate(zip(instr.arg_vars, instr.arg_types, strict=True)):
                        emit_pack_to_rax(av, at)
                        lines.append(f"    mov {_INT_ARG_REGS[idx_a + 1]}, rax")
                    emit_load_reg(instr.fn_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym(f'core_rt_closure_call{n_args}')}")
                    if instr.dst is not None:
                        emit_unpack_owned(instr.dst, instr.return_type)

                case ir.IRSlotLoad():
                    emit_load_reg(instr.arr_var, "rax", ir.IRPointer())
                    lines.append(f"    mov rax, qword [rax + {instr.index * 8}]")
                    emit_unpack_borrowed(instr.dst, instr.value_type)

                case ir.IRSlotPack():
                    emit_pack_to_rax(instr.src_var, instr.src_type)
                    if ir.is_arc_type(instr.src_type):
                        lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                        lines.append("    mov rdi, rax")
                        lines.append(f"    call {sym('core_rt_retain')}")
                        lines.append(f"    mov rax, qword [rbp - {scratch_sl}]")
                    emit_store_reg(instr.dst, "rax", ir.IRBox())

                case ir.IRMutexNew():
                    emit_pack_to_rax(instr.init_var, instr.inner_type)
                    lines.append("    mov rdi, rax")
                    lines.append(f"    mov rsi, {1 if ir.is_arc_type(instr.inner_type) else 0}")
                    lines.append(f"    call {sym('core_rt_mutex_new')}")
                    emit_assign_owned_rax(instr.dst, ir.IRMutex(inner=instr.inner_type))

                case ir.IRMutexGet():
                    fn_m = "core_rt_mutex_get" if instr.locked else "core_rt_mutex_get_unlocked"
                    emit_load_reg(instr.mutex_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym(fn_m)}")
                    if instr.locked:
                        emit_unpack_owned(instr.dst, instr.inner_type)
                    else:
                        emit_unpack_borrowed(instr.dst, instr.inner_type)

                case ir.IRMutexSet():
                    fn_m = "core_rt_mutex_set" if instr.locked else "core_rt_mutex_set_unlocked"
                    emit_pack_to_rax(instr.val_var, instr.inner_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.mutex_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym(fn_m)}")

                case ir.IRChanSend():
                    emit_pack_to_rax(instr.val_var, instr.elem_type)
                    lines.append("    mov rsi, rax")
                    emit_load_reg(instr.chan_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('core_rt_chan_send')}")

                case ir.IRReturn():
                    if instr.value_var is not None:
                        if isinstance(instr.return_type, ir.IRFloat):
                            emit_load_reg(instr.value_var, "xmm0", instr.return_type)
                            lines.append(f"    movsd qword [rbp - {scratch_sl}], xmm0")
                        else:
                            emit_load_reg(instr.value_var, "rax", instr.return_type)
                            lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                            if ir.is_arc_type(instr.return_type):
                                lines.append("    mov rdi, rax")
                                lines.append(f"    call {sym('core_rt_retain')}")
                    for sid in reversed(active_scopes):
                        emit_release_scope(sid)
                    if instr.value_var is not None:
                        if isinstance(instr.return_type, ir.IRFloat):
                            lines.append(f"    movsd xmm0, qword [rbp - {scratch_sl}]")
                        else:
                            lines.append(f"    mov rax, qword [rbp - {scratch_sl}]")
                    lines.append("    leave")
                    lines.append("    ret")

                case ir.IRBorrow():
                    t_sl = resolve_slot(instr.target_var)
                    lines.append(f"    lea rax, [rbp - {t_sl}]")
                    emit_store_reg(instr.dst_ptr, "rax", ir.IRPointer())

                case ir.IRPtrCopy():
                    emit_load_reg(instr.src_ptr, "rax", ir.IRPointer())
                    emit_store_reg(instr.dst_ptr, "rax", ir.IRPointer())

                case ir.IRPtrLoad():
                    emit_load_reg(instr.ptr_var, "rax", ir.IRPointer())
                    if isinstance(instr.value_type, ir.IRFloat):
                        lines.append("    movsd xmm0, qword [rax]")
                        emit_store_reg(instr.dst, "xmm0", instr.value_type)
                    elif instr.value_type.byte_size == 1:
                        lines.append("    movzx eax, byte [rax]")
                        emit_store_reg(instr.dst, "rax", instr.value_type)
                    elif instr.value_type.byte_size == 2:
                        lines.append("    movzx eax, word [rax]")
                        emit_store_reg(instr.dst, "rax", instr.value_type)
                    elif instr.value_type.byte_size == 4:
                        lines.append("    mov eax, dword [rax]")
                        emit_store_reg(instr.dst, "rax", instr.value_type)
                    else:
                        lines.append("    mov rax, qword [rax]")
                        emit_store_reg(instr.dst, "rax", instr.value_type)

                case ir.IRPtrStore():
                    emit_load_reg(instr.ptr_var, "rcx", ir.IRPointer())
                    if isinstance(instr.value_type, ir.IRFloat):
                        emit_load_reg(instr.src_var, "xmm0", instr.value_type)
                        lines.append("    movsd qword [rcx], xmm0")
                    elif instr.value_type.byte_size == 1:
                        emit_load_reg(instr.src_var, "rax", instr.value_type)
                        lines.append("    mov byte [rcx], al")
                    elif instr.value_type.byte_size == 2:
                        emit_load_reg(instr.src_var, "rax", instr.value_type)
                        lines.append("    mov word [rcx], ax")
                    elif instr.value_type.byte_size == 4:
                        emit_load_reg(instr.src_var, "rax", instr.value_type)
                        lines.append("    mov dword [rcx], eax")
                    else:
                        emit_load_reg(instr.src_var, "rax", instr.value_type)
                        lines.append("    mov qword [rcx], rax")

                case ir.IRFieldLoad():
                    b_sl = resolve_slot(instr.base_var)
                    if isinstance(instr.ir_type, ir.IRFloat):
                        lines.append(f"    movsd xmm0, qword [rbp - {b_sl} + {instr.offset}]")
                        emit_store_reg(instr.dst, "xmm0", instr.ir_type)
                    elif instr.ir_type.byte_size == 1:
                        lines.append(f"    movzx eax, byte [rbp - {b_sl} + {instr.offset}]")
                        emit_store_reg(instr.dst, "rax", instr.ir_type)
                    elif instr.ir_type.byte_size == 2:
                        lines.append(f"    movzx eax, word [rbp - {b_sl} + {instr.offset}]")
                        emit_store_reg(instr.dst, "rax", instr.ir_type)
                    elif instr.ir_type.byte_size == 4:
                        lines.append(f"    mov eax, dword [rbp - {b_sl} + {instr.offset}]")
                        emit_store_reg(instr.dst, "rax", instr.ir_type)
                    else:
                        lines.append(f"    mov rax, qword [rbp - {b_sl} + {instr.offset}]")
                        emit_store_reg(instr.dst, "rax", instr.ir_type)

                case ir.IRFieldStore():
                    b_sl = resolve_slot(instr.base_var)
                    if isinstance(instr.ir_type, ir.IRFloat):
                        emit_load_reg(instr.src, "xmm0", instr.ir_type)
                        lines.append(f"    movsd qword [rbp - {b_sl} + {instr.offset}], xmm0")
                    elif instr.ir_type.byte_size == 1:
                        emit_load_reg(instr.src, "rax", instr.ir_type)
                        lines.append(f"    mov byte [rbp - {b_sl} + {instr.offset}], al")
                    elif instr.ir_type.byte_size == 2:
                        emit_load_reg(instr.src, "rax", instr.ir_type)
                        lines.append(f"    mov word [rbp - {b_sl} + {instr.offset}], ax")
                    elif instr.ir_type.byte_size == 4:
                        emit_load_reg(instr.src, "rax", instr.ir_type)
                        lines.append(f"    mov dword [rbp - {b_sl} + {instr.offset}], eax")
                    else:
                        emit_load_reg(instr.src, "rax", instr.ir_type)
                        lines.append(f"    mov qword [rbp - {b_sl} + {instr.offset}], rax")

                case ir.IRHeapAlloc():
                    if instr.count_var is not None:
                        emit_load_reg(instr.count_var, "rdi", ir.IRBox())
                    else:
                        lines.append("    mov rdi, 1")
                    lines.append(f"    mov rsi, {max(1, instr.elem_type.byte_size)}")
                    lines.append(f"    call {sym('core_rt_calloc')}")
                    emit_store_reg(instr.dst_ptr, "rax", ir.IRPointer())

                case ir.IRHeapFree():
                    emit_load_reg(instr.ptr_var, "rdi", ir.IRPointer())
                    lines.append(f"    call {sym('free')}")

                case ir.IRPtrIndexLoad():
                    emit_load_reg(instr.ptr_var, "rax", ir.IRPointer())
                    emit_load_reg(instr.index_var, "rcx", ir.IRBox())
                    stride = max(1, instr.elem_type.byte_size)
                    if stride != 1:
                        lines.append(f"    imul rcx, {stride}")
                    lines.append("    add rax, rcx")
                    if isinstance(instr.elem_type, ir.IRFloat):
                        lines.append("    movsd xmm0, qword [rax]")
                        emit_store_reg(instr.dst, "xmm0", instr.elem_type)
                    elif instr.elem_type.byte_size == 1:
                        lines.append("    movzx eax, byte [rax]")
                        emit_store_reg(instr.dst, "rax", instr.elem_type)
                    elif instr.elem_type.byte_size == 4:
                        lines.append("    mov eax, dword [rax]")
                        emit_store_reg(instr.dst, "rax", instr.elem_type)
                    else:
                        lines.append("    mov rax, qword [rax]")
                        emit_store_reg(instr.dst, "rax", instr.elem_type)

                case ir.IRPtrIndexStore():
                    emit_load_reg(instr.ptr_var, "r10", ir.IRPointer())
                    emit_load_reg(instr.index_var, "rcx", ir.IRBox())
                    stride = max(1, instr.elem_type.byte_size)
                    if stride != 1:
                        lines.append(f"    imul rcx, {stride}")
                    lines.append("    add r10, rcx")
                    if isinstance(instr.elem_type, ir.IRFloat):
                        emit_load_reg(instr.src_var, "xmm0", instr.elem_type)
                        lines.append("    movsd qword [r10], xmm0")
                    elif instr.elem_type.byte_size == 1:
                        emit_load_reg(instr.src_var, "rax", instr.elem_type)
                        lines.append("    mov byte [r10], al")
                    elif instr.elem_type.byte_size == 4:
                        emit_load_reg(instr.src_var, "rax", instr.elem_type)
                        lines.append("    mov dword [r10], eax")
                    else:
                        emit_load_reg(instr.src_var, "rax", instr.elem_type)
                        lines.append("    mov qword [r10], rax")

                case ir.IRSpawnWorker():
                    tname, target_fn = trampolines[id(instr)]
                    n_args = max(1, len(instr.arg_vars))
                    lines.append(f"    mov rdi, {n_args}")
                    lines.append("    mov rsi, 8")
                    lines.append(f"    call {sym('core_rt_calloc')}")
                    lines.append(f"    mov qword [rbp - {scratch_sl}], rax")
                    for a_idx, (av, (_pn, pt)) in enumerate(zip(instr.arg_vars, target_fn.params, strict=True)):
                        sl = resolve_slot(av)
                        lines.append(f"    mov rax, qword [rbp - {sl}]")
                        lines.append(f"    mov r10, qword [rbp - {scratch_sl}]")
                        lines.append(f"    mov qword [r10 + {a_idx * 8}], rax")
                        if ir.is_arc_type(pt):
                            lines.append("    mov rdi, rax")
                            lines.append(f"    call {sym('core_rt_retain')}")
                    lines.append(f"    lea rdi, [rel {sym(tname)}]")
                    lines.append(f"    mov rsi, qword [rbp - {scratch_sl}]")
                    lines.append(f"    call {sym('core_rt_spawn_worker')}")
                    w_sl = worker_slots[instr.worker_id]
                    lines.append(f"    mov qword [rbp - {w_sl}], rax")

                case ir.IRJoinWorker():
                    w_sl = worker_slots[instr.worker_id]
                    lines.append(f"    mov rdi, qword [rbp - {w_sl}]")
                    lines.append(f"    call {sym('core_rt_join_worker')}")

                case ir.IRInlineAsm():
                    saved = sorted(r for r in instr.resolved_clobbers if r in _CALLEE_SAVED)
                    for r in saved:
                        lines.append(f"    push {r}")
                    for asm_line in instr.template.splitlines():
                        stripped = asm_line.strip()
                        if stripped:
                            lines.append(f"    {stripped}")
                    for r in reversed(saved):
                        lines.append(f"    pop {r}")

                case ir.IRCallExternal():
                    int_i = 0
                    xmm_i = 0
                    for av, at in zip(instr.arg_vars, instr.arg_types, strict=True):
                        if isinstance(at, ir.IRText):
                            emit_load_reg(av, "rax", at)
                            lines.append(f"    mov {_INT_ARG_REGS[int_i]}, qword [rax]")
                            int_i += 1
                        elif isinstance(at, ir.IRFloat):
                            emit_load_reg(av, _XMM_ARG_REGS[xmm_i], at)
                            xmm_i += 1
                        else:
                            emit_load_reg(av, _INT_ARG_REGS[int_i], at)
                            int_i += 1
                    lines.append("    xor eax, eax")
                    lines.append(f"    call {sym(instr.function_name)}")
                    if instr.into_var is not None:
                        emit_store_reg(instr.into_var, "rax", ir.IRBox())

                case _:
                    pass

        lines.append("    leave")
        lines.append("    ret")
        lines.append("")
