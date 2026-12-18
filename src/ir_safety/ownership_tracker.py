"""CFG-based static safety verifier for CORE #LOW: borrows, lifetimes, manual heap memory, workers, and asm clobbers."""

from __future__ import annotations

import heapq
import re
from dataclasses import dataclass, field
from enum import StrEnum

from src.frontend.tokens import CoreCompilerError
from src.ir_safety import ir_nodes as ir


class OwnershipError(CoreCompilerError):
    """Base error for static ownership, lifetime, heap, concurrency, and register safety."""


class BorrowConflictError(OwnershipError):
    """Raised on Aliasing XOR Mutability violations."""


class UseAfterMoveError(OwnershipError):
    """Raised when accessing a moved variable."""


class LifetimeEscapeError(OwnershipError):
    """Raised when a pointer outlives its pointee's lexical scope."""


class UseAfterFreeError(OwnershipError):
    """Raised when reading/writing/returning a freed heap pointer."""


class DoubleFreeError(OwnershipError):
    """Raised when calling Free() more than once on a heap pointer."""


class MemoryLeakError(OwnershipError):
    """Raised when a heap allocation exits scope without Free() or Return."""


class InvalidFreeError(OwnershipError):
    """Raised when Free() is called on a pointer that does not own a heap allocation."""


class UnjoinedWorkerError(OwnershipError):
    """Raised when a scope exits with an active unjoined worker."""


class DuplicateWorkerError(OwnershipError):
    """Raised when spawning a worker with an already-active Worker_ID."""


class ConcurrencyHazardError(OwnershipError):
    """Raised when concurrent active workers or parent/worker accesses conflict."""


class ProtectedRegisterClobberError(OwnershipError):
    """Raised when inline assembly mutates protected stack/frame/link registers."""


class UndeclaredClobberError(OwnershipError):
    """Raised when inline assembly clobbers callee-saved registers without Clobbers [...]."""


@dataclass(frozen=True, slots=True)
class VerificationReport:
    """Summary of a successful OwnershipTracker verification pass."""

    verified_functions: tuple[str, ...]
    resolved_asm_clobbers: dict[int, tuple[str, ...]]
    warnings: tuple[str, ...] = ()


class HeapStatus(StrEnum):
    """Lattice states for a heap-allocated pointer across CFG paths."""

    ALIVE = "ALIVE"
    FREED = "FREED"
    TRANSFERRED = "TRANSFERRED"
    MAYBE_FREED = "MAYBE_FREED"


class WorkerStatus(StrEnum):
    """Lattice states for a structured concurrency worker handle across CFG paths."""

    ACTIVE = "ACTIVE"
    JOINED = "JOINED"
    MAYBE_ACTIVE = "MAYBE_ACTIVE"


def _merge_heap_status(a: HeapStatus, b: HeapStatus) -> HeapStatus:
    return a if a == b else HeapStatus.MAYBE_FREED


def _merge_worker_status(a: WorkerStatus, b: WorkerStatus) -> WorkerStatus:
    return a if a == b else WorkerStatus.MAYBE_ACTIVE


@dataclass(frozen=True, slots=True)
class _BorrowRecord:
    holder_scope_id: int
    mutable: bool
    worker_id: str | None = None


@dataclass(slots=True)
class _VarState:
    name: str
    decl_scope_id: int
    ir_type: ir.IRType
    moved: bool = False
    shared_borrows: set[_BorrowRecord] = field(default_factory=set)
    mut_borrow: _BorrowRecord | None = None

    def clone(self) -> _VarState:
        return _VarState(
            name=self.name,
            decl_scope_id=self.decl_scope_id,
            ir_type=self.ir_type,
            moved=self.moved,
            shared_borrows=set(self.shared_borrows),
            mut_borrow=self.mut_borrow,
        )


@dataclass(slots=True)
class _HeapState:
    decl_scope_id: int
    status: HeapStatus = HeapStatus.ALIVE

    def clone(self) -> _HeapState:
        return _HeapState(decl_scope_id=self.decl_scope_id, status=self.status)


@dataclass(slots=True)
class _WorkerState:
    spawn_scope_id: int
    status: WorkerStatus = WorkerStatus.ACTIVE
    borrows: frozenset[tuple[str, bool]] = frozenset()

    def clone(self) -> _WorkerState:
        return _WorkerState(spawn_scope_id=self.spawn_scope_id, status=self.status, borrows=self.borrows)


@dataclass(slots=True)
class _FlowState:
    """Abstract dataflow state at a CFG program point."""

    scope_ancestors: dict[int, frozenset[int]] = field(default_factory=dict)
    vars_state: dict[str, _VarState] = field(default_factory=dict)
    ptr_targets: dict[str, set[tuple[str, int, bool]]] = field(default_factory=dict)
    heap_ptrs: dict[str, _HeapState] = field(default_factory=dict)
    workers: dict[str, _WorkerState] = field(default_factory=dict)

    def clone(self) -> _FlowState:
        return _FlowState(
            scope_ancestors=dict(self.scope_ancestors),
            vars_state={k: v.clone() for k, v in self.vars_state.items()},
            ptr_targets={k: set(v) for k, v in self.ptr_targets.items()},
            heap_ptrs={k: v.clone() for k, v in self.heap_ptrs.items()},
            workers={k: v.clone() for k, v in self.workers.items()},
        )

    def snapshot_key(self) -> tuple[object, ...]:
        """Canonical hashable representation for fixed-point convergence detection."""
        scopes_k = tuple(sorted((sid, tuple(sorted(anc))) for sid, anc in self.scope_ancestors.items()))
        vars_k = tuple(
            sorted(
                (
                    name,
                    st.decl_scope_id,
                    st.moved,
                    tuple(sorted((b.holder_scope_id, b.mutable, b.worker_id or "") for b in st.shared_borrows)),
                    (st.mut_borrow.holder_scope_id, st.mut_borrow.mutable, st.mut_borrow.worker_id or "")
                    if st.mut_borrow is not None
                    else None,
                )
                for name, st in self.vars_state.items()
            )
        )
        ptrs_k = tuple(sorted((name, tuple(sorted(targets))) for name, targets in self.ptr_targets.items()))
        heaps_k = tuple(sorted((name, h.decl_scope_id, h.status) for name, h in self.heap_ptrs.items()))
        workers_k = tuple(
            sorted((wid, w.spawn_scope_id, w.status, tuple(sorted(w.borrows))) for wid, w in self.workers.items())
        )
        return (scopes_k, vars_k, ptrs_k, heaps_k, workers_k)


def _merge_states(a: _FlowState, b: _FlowState) -> _FlowState:
    """Monotonic join of two incoming CFG branch states."""
    merged_scopes: dict[int, frozenset[int]] = {}
    for sid in a.scope_ancestors.keys() | b.scope_ancestors.keys():
        merged_scopes[sid] = a.scope_ancestors.get(sid, frozenset()) | b.scope_ancestors.get(sid, frozenset())

    merged_vars: dict[str, _VarState] = {}
    for name in a.vars_state.keys() | b.vars_state.keys():
        va = a.vars_state.get(name)
        vb = b.vars_state.get(name)
        if va is not None and vb is not None:
            mut_b = va.mut_borrow if va.mut_borrow is not None else vb.mut_borrow
            if va.mut_borrow is not None and vb.mut_borrow is not None and vb.mut_borrow.worker_id is not None:
                mut_b = vb.mut_borrow
            merged_vars[name] = _VarState(
                name=name,
                decl_scope_id=va.decl_scope_id,
                ir_type=va.ir_type,
                moved=va.moved or vb.moved,
                shared_borrows=va.shared_borrows | vb.shared_borrows,
                mut_borrow=mut_b,
            )
        else:
            only = va if va is not None else vb
            assert only is not None
            merged_vars[name] = only.clone()

    merged_ptrs: dict[str, set[tuple[str, int, bool]]] = {}
    for name in a.ptr_targets.keys() | b.ptr_targets.keys():
        merged_ptrs[name] = set(a.ptr_targets.get(name, set())) | set(b.ptr_targets.get(name, set()))

    merged_heaps: dict[str, _HeapState] = {}
    for name in a.heap_ptrs.keys() | b.heap_ptrs.keys():
        ha = a.heap_ptrs.get(name)
        hb = b.heap_ptrs.get(name)
        if ha is not None and hb is not None:
            merged_heaps[name] = _HeapState(
                decl_scope_id=ha.decl_scope_id,
                status=_merge_heap_status(ha.status, hb.status),
            )
        else:
            only_h = ha if ha is not None else hb
            assert only_h is not None
            status = HeapStatus.FREED if only_h.status == HeapStatus.FREED else HeapStatus.MAYBE_FREED
            merged_heaps[name] = _HeapState(decl_scope_id=only_h.decl_scope_id, status=status)

    merged_workers: dict[str, _WorkerState] = {}
    for wid in a.workers.keys() | b.workers.keys():
        wa = a.workers.get(wid)
        wb = b.workers.get(wid)
        if wa is not None and wb is not None:
            merged_workers[wid] = _WorkerState(
                spawn_scope_id=wa.spawn_scope_id,
                status=_merge_worker_status(wa.status, wb.status),
                borrows=wa.borrows | wb.borrows,
            )
        else:
            only_w = wa if wa is not None else wb
            assert only_w is not None
            w_status = WorkerStatus.JOINED if only_w.status == WorkerStatus.JOINED else WorkerStatus.MAYBE_ACTIVE
            merged_workers[wid] = _WorkerState(
                spawn_scope_id=only_w.spawn_scope_id,
                status=w_status,
                borrows=only_w.borrows,
            )

    return _FlowState(
        scope_ancestors=merged_scopes,
        vars_state=merged_vars,
        ptr_targets=merged_ptrs,
        heap_ptrs=merged_heaps,
        workers=merged_workers,
    )


# ---------------------------------------------------------------------------
# Basic-Block CFG Construction
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _BasicBlock:
    block_id: int
    label: str | None = None
    instrs: list[ir.IRInstr] = field(default_factory=list)
    succs: list[int] = field(default_factory=list)


def _build_cfg(instructions: list[ir.IRInstr]) -> list[_BasicBlock]:
    blocks: list[_BasicBlock] = [_BasicBlock(block_id=0)]
    label_to_block: dict[str, int] = {}

    for instr in instructions:
        if isinstance(instr, ir.IRLabel):
            cur = blocks[-1]
            if cur.instrs or cur.label is not None:
                cur = _BasicBlock(block_id=len(blocks))
                blocks.append(cur)
            cur.label = instr.name
            label_to_block[instr.name] = cur.block_id
            cur.instrs.append(instr)
            continue

        cur = blocks[-1]
        cur.instrs.append(instr)
        if isinstance(instr, (ir.IRJump, ir.IRCondBranch, ir.IRReturn)):
            blocks.append(_BasicBlock(block_id=len(blocks)))

    if len(blocks) > 1 and not blocks[-1].instrs and blocks[-1].label is None:
        blocks.pop()

    n = len(blocks)
    for bid, blk in enumerate(blocks):
        if not blk.instrs:
            blk.succs = [bid + 1] if bid + 1 < n else []
            continue
        last = blk.instrs[-1]
        if isinstance(last, ir.IRJump):
            blk.succs = [label_to_block[last.target_label]]
        elif isinstance(last, ir.IRCondBranch):
            t_bid = label_to_block[last.true_label]
            f_bid = label_to_block[last.false_label]
            blk.succs = [t_bid] if t_bid == f_bid else [t_bid, f_bid]
        elif isinstance(last, ir.IRReturn):
            blk.succs = []
        else:
            blk.succs = [bid + 1] if bid + 1 < n else []

    return blocks


def _compute_rpo_rank(blocks: list[_BasicBlock]) -> dict[int, int]:
    """Compute Reverse Postorder (RPO) rank for each reachable basic block."""
    visited: set[int] = set()
    postorder: list[int] = []

    def dfs(bid: int) -> None:
        if bid in visited:
            return
        visited.add(bid)
        for succ in reversed(blocks[bid].succs):
            dfs(succ)
        postorder.append(bid)

    if blocks:
        dfs(0)
    rpo = list(reversed(postorder))
    return {bid: rank for rank, bid in enumerate(rpo)}


# ---------------------------------------------------------------------------
# x86-64 & ARM64 Register Normalization & Clobber Analysis
# ---------------------------------------------------------------------------

_X86_ALIASES: dict[str, str] = {
    "rax": "rax", "eax": "rax", "ax": "rax", "al": "rax", "ah": "rax",
    "rbx": "rbx", "ebx": "rbx", "bx": "rbx", "bl": "rbx", "bh": "rbx",
    "rcx": "rcx", "ecx": "rcx", "cx": "rcx", "cl": "rcx", "ch": "rcx",
    "rdx": "rdx", "edx": "rdx", "dx": "rdx", "dl": "rdx", "dh": "rdx",
    "rsi": "rsi", "esi": "rsi", "si": "rsi", "sil": "rsi",
    "rdi": "rdi", "edi": "rdi", "di": "rdi", "dil": "rdi",
    "rbp": "rbp", "ebp": "rbp", "bp": "rbp", "bpl": "rbp",
    "rsp": "rsp", "esp": "rsp", "sp": "rsp", "spl": "rsp",
}
for _i in range(8, 16):
    _base = f"r{_i}"
    _X86_ALIASES[_base] = _base
    _X86_ALIASES[f"{_base}d"] = _base
    _X86_ALIASES[f"{_base}w"] = _base
    _X86_ALIASES[f"{_base}b"] = _base

_ARM64_ALIASES: dict[str, str] = {"sp": "sp", "wsp": "sp", "fp": "x29", "lr": "x30", "xzr": "xzr", "wzr": "xzr"}
for _i in range(31):
    _ARM64_ALIASES[f"x{_i}"] = f"x{_i}"
    _ARM64_ALIASES[f"w{_i}"] = f"x{_i}"

_PROTECTED_REGS: frozenset[str] = frozenset({"rsp", "rbp", "sp", "x29", "x30"})
_CALLEE_SAVED_REGS: frozenset[str] = frozenset(
    {"rbx", "r12", "r13", "r14", "r15"} | {f"x{i}" for i in range(19, 29)}
)

_READ_ONLY_MNEMONICS: frozenset[str] = frozenset(
    {
        "nop", "cmp", "cmn", "tst", "test", "jmp", "je", "jne", "jz", "jnz",
        "jg", "jge", "jl", "jle", "ja", "jae", "jb", "jbe", "b", "bl", "br",
        "push", "stp", "mfence", "lfence", "sfence", "dsb", "dmb", "isb",
        "pause", "yield", "cli", "sti", "hlt", "cld", "std",
    }
)

_DEST_WRITE_MNEMONICS: frozenset[str] = frozenset(
    {
        "mov", "movz", "movk", "movn", "movzx", "movsx", "movsxd", "lea", "adr", "adrp",
        "add", "sub", "adc", "sbb", "xor", "eor", "and", "or", "orr", "inc", "dec",
        "neg", "not", "mvn", "shl", "shr", "sal", "sar", "lsl", "lsr", "asr",
        "rol", "ror", "pop", "ldr", "ldp", "bswap", "popcnt", "lzcnt", "tzcnt",
        "bsf", "bsr", "imul", "mul",
    }
)


def _normalize_reg(token: str) -> str | None:
    cleaned = token.strip().lower()
    return _X86_ALIASES.get(cleaned) or _ARM64_ALIASES.get(cleaned)


def analyze_asm_clobbers(
    template: str,
    declared_clobbers: tuple[str, ...],
    span: object,
) -> tuple[str, ...]:
    """Analyze x86-64 or ARM64 inline assembly and enforce clobber/stack invariants."""
    inferred: set[str] = set()
    normalized_declared: set[str] = set()
    for reg in declared_clobbers:
        canon = _normalize_reg(reg)
        if canon is None:
            raise UndeclaredClobberError(f"Unknown register '{reg}' in Clobbers list", span)  # type: ignore[arg-type]
        normalized_declared.add(canon)

    for raw_line in template.splitlines():
        line = raw_line.split(";", 1)[0].split("//", 1)[0].strip()
        if not line:
            continue
        parts = re.split(r"\s+", line, maxsplit=1)
        mnemonic = parts[0].lower()
        ops_str = parts[1] if len(parts) > 1 else ""
        operands = [op.strip() for op in ops_str.split(",")] if ops_str else []

        if mnemonic == "syscall":
            inferred.update({"rax", "rcx", "r11"})
            continue
        if mnemonic == "svc":
            inferred.update({"x0", "x16"})
            continue
        if mnemonic == "cpuid":
            inferred.update({"rax", "rbx", "rcx", "rdx"})
            continue
        if mnemonic == "rdtsc":
            inferred.update({"rax", "rdx"})
            continue
        if mnemonic == "rdtscp":
            inferred.update({"rax", "rcx", "rdx"})
            continue
        if mnemonic in ("cqo", "cdq", "cwd", "cbw"):
            inferred.add("rdx")
            continue
        if mnemonic in ("leave", "ret", "enter"):
            inferred.update({"rsp", "rbp"})
            continue
        if mnemonic in ("mul", "div", "idiv") or (mnemonic == "imul" and len(operands) == 1):
            inferred.update({"rax", "rdx"})
            continue
        if mnemonic == "xchg":
            for op in operands:
                if "[" not in op:
                    reg = _normalize_reg(op)
                    if reg is not None:
                        inferred.add(reg)
            continue

        if mnemonic in _READ_ONLY_MNEMONICS or mnemonic.startswith("j") or mnemonic.startswith("b."):
            continue

        if (
            mnemonic in _DEST_WRITE_MNEMONICS
            or mnemonic.startswith("cmov")
            or mnemonic.startswith("set")
            or mnemonic.startswith("csel")
        ) and operands:
            dst_op = operands[0]
            if "[" not in dst_op:
                reg = _normalize_reg(dst_op)
                if reg is not None and reg != "xzr":
                    inferred.add(reg)

    protected_hits = sorted(inferred & _PROTECTED_REGS)
    if protected_hits:
        raise ProtectedRegisterClobberError(
            f"Inline assembly cannot mutate protected stack/frame register(s): {', '.join(protected_hits)}",
            span,  # type: ignore[arg-type]
        )

    undeclared_callee = sorted((inferred & _CALLEE_SAVED_REGS) - normalized_declared)
    if undeclared_callee:
        raise UndeclaredClobberError(
            f"Inline assembly clobbers callee-saved register(s) {undeclared_callee} without Clobbers [...]",
            span,  # type: ignore[arg-type]
        )

    return tuple(sorted(inferred | normalized_declared))


# ---------------------------------------------------------------------------
# CFG Ownership, Lifetime, Heap & Concurrency Verifier
# ---------------------------------------------------------------------------


class OwnershipTracker:
    """CFG path-sensitive verifier for CORE-Low ownership, lifetimes, heap memory, workers, and asm."""

    def verify(self, module: ir.IRModule) -> VerificationReport:
        verified_fns: list[str] = []
        resolved_clobbers: dict[int, tuple[str, ...]] = {}

        for fn in module.functions:
            self._verify_function(fn, resolved_clobbers)
            verified_fns.append(fn.name)

        return VerificationReport(
            verified_functions=tuple(verified_fns),
            resolved_asm_clobbers=resolved_clobbers,
        )

    def _verify_function(
        self,
        fn: ir.IRFunction,
        resolved_clobbers: dict[int, tuple[str, ...]],
    ) -> None:
        # Pre-pass: validate inline assembly clobbers deterministically across all blocks
        for idx, instr in enumerate(fn.instructions):
            if isinstance(instr, ir.IRInlineAsm):
                clobbers = analyze_asm_clobbers(
                    instr.template,
                    instr.declared_clobbers,
                    instr.span,
                )
                resolved_clobbers[id(instr)] = clobbers
                fn.instructions[idx] = ir.IRInlineAsm(
                    span=instr.span,
                    scope_id=instr.scope_id,
                    template=instr.template,
                    declared_clobbers=instr.declared_clobbers,
                    resolved_clobbers=clobbers,
                )

        blocks = _build_cfg(fn.instructions)
        if not blocks:
            return

        rpo_rank = _compute_rpo_rank(blocks)
        in_states: dict[int, _FlowState] = {0: _FlowState()}
        worklist: list[tuple[int, int]] = [(rpo_rank.get(0, 0), 0)]
        in_queue: set[int] = {0}
        steps = 0
        max_steps = max(500, len(blocks) * 25)

        while worklist:
            steps += 1
            if steps > max_steps:
                raise OwnershipError(f"CFG safety analysis did not converge in Action '{fn.name}'", fn.span)

            _, bid = heapq.heappop(worklist)
            in_queue.discard(bid)
            out_state = self._transfer_block(blocks[bid], in_states[bid].clone())
            for succ in blocks[bid].succs:
                if succ not in in_states:
                    in_states[succ] = out_state.clone()
                    if succ not in in_queue:
                        heapq.heappush(worklist, (rpo_rank.get(succ, succ), succ))
                        in_queue.add(succ)
                else:
                    merged = _merge_states(in_states[succ], out_state)
                    if merged.snapshot_key() != in_states[succ].snapshot_key():
                        in_states[succ] = merged
                        if succ not in in_queue:
                            heapq.heappush(worklist, (rpo_rank.get(succ, succ), succ))
                            in_queue.add(succ)

    def _transfer_block(self, block: _BasicBlock, state: _FlowState) -> _FlowState:
        def check_not_freed(ptr_var: str, span: object) -> None:
            hst = state.heap_ptrs.get(ptr_var)
            if hst is None:
                return
            if hst.status == HeapStatus.FREED:
                raise UseAfterFreeError(f"Use after Free of heap pointer '{ptr_var}'", span)  # type: ignore[arg-type]
            if hst.status == HeapStatus.MAYBE_FREED:
                raise UseAfterFreeError(
                    f"Possible use after Free of heap pointer '{ptr_var}' (freed on another control-flow path)",
                    span,  # type: ignore[arg-type]
                )

        def check_read(var_name: str, span: object) -> None:
            check_not_freed(var_name, span)
            st = state.vars_state.get(var_name)
            if st is None:
                return
            if st.moved:
                raise UseAfterMoveError(f"Use of moved variable '{var_name}'", span)  # type: ignore[arg-type]
            if st.mut_borrow is not None:
                if st.mut_borrow.worker_id is not None:
                    raise ConcurrencyHazardError(
                        f"Cannot read '{var_name}' while worker '{st.mut_borrow.worker_id}' holds an exclusive borrow",
                        span,  # type: ignore[arg-type]
                    )
                raise BorrowConflictError(
                    f"Cannot read '{var_name}' while it is mutably borrowed",
                    span,  # type: ignore[arg-type]
                )

        def check_write(var_name: str, span: object) -> None:
            st = state.vars_state.get(var_name)
            if st is None:
                return
            if st.moved:
                raise UseAfterMoveError(f"Write to moved variable '{var_name}'", span)  # type: ignore[arg-type]
            if st.mut_borrow is not None:
                if st.mut_borrow.worker_id is not None:
                    raise ConcurrencyHazardError(
                        f"Cannot mutate '{var_name}' while worker '{st.mut_borrow.worker_id}' holds an exclusive borrow",
                        span,  # type: ignore[arg-type]
                    )
                raise BorrowConflictError(
                    f"Cannot mutate '{var_name}' while it is mutably borrowed",
                    span,  # type: ignore[arg-type]
                )
            if st.shared_borrows:
                worker_holders = [b.worker_id for b in st.shared_borrows if b.worker_id is not None]
                if worker_holders:
                    raise ConcurrencyHazardError(
                        f"Cannot mutate '{var_name}' while active worker '{worker_holders[0]}' holds a shared borrow",
                        span,  # type: ignore[arg-type]
                    )
                raise BorrowConflictError(
                    f"Cannot mutate '{var_name}' while it has {len(st.shared_borrows)} active shared borrow(s)",
                    span,  # type: ignore[arg-type]
                )

        for instr in block.instrs:
            match instr:
                case ir.IRScopeEnter():
                    parent_anc = (
                        state.scope_ancestors.get(instr.parent_scope_id, frozenset())
                        if instr.parent_scope_id
                        else frozenset()
                    )
                    state.scope_ancestors[instr.scope_id] = parent_anc | {instr.scope_id}

                case ir.IRAlloca():
                    state.vars_state[instr.var_name] = _VarState(
                        name=instr.var_name,
                        decl_scope_id=instr.scope_id,
                        ir_type=instr.ir_type,
                    )

                case ir.IRHeapAlloc():
                    if instr.count_var is not None:
                        check_read(instr.count_var, instr.span)
                    existing = state.heap_ptrs.get(instr.dst_ptr)
                    if existing is not None and existing.status in (HeapStatus.ALIVE, HeapStatus.MAYBE_FREED):
                        raise MemoryLeakError(
                            f"Overwriting unfreed heap allocation '{instr.dst_ptr}' leaks memory; Free({instr.dst_ptr}) first",
                            instr.span,
                        )
                    ptr_st = state.vars_state.get(instr.dst_ptr)
                    decl_sid = ptr_st.decl_scope_id if ptr_st is not None else instr.scope_id
                    state.heap_ptrs[instr.dst_ptr] = _HeapState(decl_scope_id=decl_sid, status=HeapStatus.ALIVE)

                case ir.IRHeapFree():
                    hst = state.heap_ptrs.get(instr.ptr_var)
                    if hst is None:
                        raise InvalidFreeError(
                            f"Cannot Free '{instr.ptr_var}': pointer does not own a heap allocation",
                            instr.span,
                        )
                    if hst.status == HeapStatus.FREED:
                        raise DoubleFreeError(
                            f"Double Free of heap pointer '{instr.ptr_var}'",
                            instr.span,
                        )
                    if hst.status == HeapStatus.MAYBE_FREED:
                        raise DoubleFreeError(
                            f"Possible double Free of heap pointer '{instr.ptr_var}' (already freed on another path or loop iteration)",
                            instr.span,
                        )
                    hst.status = HeapStatus.FREED

                case ir.IRBorrow():
                    target_st = state.vars_state.get(instr.target_var)
                    if target_st is None:
                        raise OwnershipError(f"Borrow target '{instr.target_var}' not in scope", instr.span)
                    if target_st.moved:
                        raise UseAfterMoveError(f"Cannot borrow moved variable '{instr.target_var}'", instr.span)

                    ptr_st = state.vars_state.get(instr.dst_ptr)
                    ptr_scope = ptr_st.decl_scope_id if ptr_st is not None else instr.scope_id
                    if target_st.decl_scope_id not in state.scope_ancestors.get(ptr_scope, frozenset()):
                        raise LifetimeEscapeError(
                            f"Pointer '{instr.dst_ptr}' outlives pointee '{instr.target_var}'",
                            instr.span,
                        )

                    if instr.mutable:
                        if target_st.mut_borrow is not None:
                            if target_st.mut_borrow.worker_id is not None:
                                raise ConcurrencyHazardError(
                                    f"Cannot mutably borrow '{instr.target_var}' while worker '{target_st.mut_borrow.worker_id}' borrows it",
                                    instr.span,
                                )
                            raise BorrowConflictError(
                                f"Cannot take second mutable borrow of '{instr.target_var}'",
                                instr.span,
                            )
                        if target_st.shared_borrows:
                            raise BorrowConflictError(
                                f"Cannot mutably borrow '{instr.target_var}' while shared borrow(s) are active",
                                instr.span,
                            )
                        target_st.mut_borrow = _BorrowRecord(holder_scope_id=ptr_scope, mutable=True)
                    else:
                        if target_st.mut_borrow is not None:
                            if target_st.mut_borrow.worker_id is not None:
                                raise ConcurrencyHazardError(
                                    f"Cannot share-borrow '{instr.target_var}' while worker '{target_st.mut_borrow.worker_id}' holds an exclusive borrow",
                                    instr.span,
                                )
                            raise BorrowConflictError(
                                f"Cannot take shared borrow of '{instr.target_var}' while mutably borrowed",
                                instr.span,
                            )
                        target_st.shared_borrows.add(_BorrowRecord(holder_scope_id=ptr_scope, mutable=False))

                    state.ptr_targets[instr.dst_ptr] = {(instr.target_var, target_st.decl_scope_id, instr.mutable)}

                case ir.IRPtrCopy():
                    check_not_freed(instr.src_ptr, instr.span)
                    if instr.src_ptr in state.ptr_targets:
                        targets = state.ptr_targets[instr.src_ptr]
                        dst_st = state.vars_state.get(instr.dst_ptr)
                        dst_scope = dst_st.decl_scope_id if dst_st is not None else instr.scope_id
                        for t_var, t_scope, _ in targets:
                            if t_scope not in state.scope_ancestors.get(dst_scope, frozenset()):
                                raise LifetimeEscapeError(
                                    f"Pointer '{instr.dst_ptr}' cannot receive address of shorter-lived '{t_var}'",
                                    instr.span,
                                )
                        state.ptr_targets[instr.dst_ptr] = set(targets)

                case ir.IRCopy():
                    check_read(instr.src, instr.span)
                    check_write(instr.dst, instr.span)

                case ir.IRFieldLoad():
                    check_read(instr.base_var, instr.span)

                case ir.IRFieldStore():
                    check_read(instr.src, instr.span)
                    check_write(instr.base_var, instr.span)

                case ir.IRCheckedArith():
                    check_read(instr.lhs, instr.span)
                    check_read(instr.rhs, instr.span)
                    check_write(instr.dst, instr.span)

                case ir.IRFloatArith():
                    check_read(instr.lhs, instr.span)
                    check_read(instr.rhs, instr.span)

                case ir.IRConvert():
                    check_read(instr.src, instr.span)

                case ir.IRBitOp():
                    check_read(instr.lhs, instr.span)
                    check_read(instr.rhs, instr.span)

                case ir.IRTextOp():
                    for arg_v in instr.args:
                        check_read(arg_v, instr.span)

                case ir.IRRuntimeCall():
                    for arg_v in instr.args:
                        check_read(arg_v, instr.span)

                case ir.IRListNew():
                    for init_v in instr.init_vars:
                        check_read(init_v, instr.span)

                case ir.IRListPush():
                    check_read(instr.list_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRListPop() | ir.IRListLen():
                    check_read(instr.list_var, instr.span)

                case ir.IRListGet():
                    check_read(instr.list_var, instr.span)
                    check_read(instr.index_var, instr.span)

                case ir.IRListSet():
                    check_read(instr.list_var, instr.span)
                    check_read(instr.index_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRArrayNew():
                    for init_v in instr.init_vars:
                        check_read(init_v, instr.span)

                case ir.IRArrayGet():
                    check_read(instr.arr_var, instr.span)
                    check_read(instr.index_var, instr.span)

                case ir.IRArraySet():
                    check_read(instr.arr_var, instr.span)
                    check_read(instr.index_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRMapNew():
                    for kv, vv in instr.init_pairs:
                        check_read(kv, instr.span)
                        check_read(vv, instr.span)

                case ir.IRMapSet():
                    check_read(instr.map_var, instr.span)
                    check_read(instr.key_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRMapGet() | ir.IRMapHas() | ir.IRMapRemove():
                    check_read(instr.map_var, instr.span)
                    check_read(instr.key_var, instr.span)

                case ir.IRMapLen():
                    check_read(instr.map_var, instr.span)

                case ir.IRObjNew():
                    for init_v in instr.init_vars:
                        check_read(init_v, instr.span)

                case ir.IRObjGet():
                    check_read(instr.obj_var, instr.span)

                case ir.IRObjSet():
                    check_read(instr.obj_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IREnumNew():
                    for pv in instr.payload_vars:
                        check_read(pv, instr.span)

                case ir.IREnumTag() | ir.IREnumGet():
                    check_read(instr.enum_var, instr.span)

                case ir.IRClosureNew():
                    for cv in instr.capture_vars:
                        check_read(cv, instr.span)

                case ir.IRClosureCall():
                    check_read(instr.fn_var, instr.span)
                    for av in instr.arg_vars:
                        check_read(av, instr.span)

                case ir.IRSlotLoad():
                    check_read(instr.arr_var, instr.span)

                case ir.IRSlotPack():
                    check_read(instr.src_var, instr.span)

                case ir.IRMutexNew():
                    check_read(instr.init_var, instr.span)

                case ir.IRMutexGet():
                    check_read(instr.mutex_var, instr.span)

                case ir.IRMutexSet():
                    check_read(instr.mutex_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRChanSend():
                    check_read(instr.chan_var, instr.span)
                    check_read(instr.val_var, instr.span)

                case ir.IRCompare():
                    check_read(instr.lhs, instr.span)
                    check_read(instr.rhs, instr.span)

                case ir.IRScreenWrite():
                    check_read(instr.arg_var, instr.span)

                case ir.IRCall():
                    for arg_v in instr.args:
                        check_read(arg_v, instr.span)

                case ir.IRPtrLoad():
                    check_not_freed(instr.ptr_var, instr.span)
                    for t_var, _, _ in state.ptr_targets.get(instr.ptr_var, set()):
                        t_st = state.vars_state.get(t_var)
                        if t_st is not None and t_st.mut_borrow and t_st.mut_borrow.worker_id is not None:
                            raise ConcurrencyHazardError(
                                f"Cannot dereference pointer to '{t_var}' while worker '{t_st.mut_borrow.worker_id}' holds an exclusive borrow",
                                instr.span,
                            )

                case ir.IRPtrStore():
                    check_not_freed(instr.ptr_var, instr.span)
                    check_read(instr.src_var, instr.span)
                    for t_var, _, _ in state.ptr_targets.get(instr.ptr_var, set()):
                        t_st = state.vars_state.get(t_var)
                        if t_st is not None and t_st.mut_borrow and t_st.mut_borrow.worker_id is not None:
                            raise ConcurrencyHazardError(
                                f"Cannot write through pointer to '{t_var}' while worker '{t_st.mut_borrow.worker_id}' holds an exclusive borrow",
                                instr.span,
                            )

                case ir.IRPtrIndexLoad():
                    check_not_freed(instr.ptr_var, instr.span)
                    check_read(instr.index_var, instr.span)

                case ir.IRPtrIndexStore():
                    check_not_freed(instr.ptr_var, instr.span)
                    check_read(instr.index_var, instr.span)
                    check_read(instr.src_var, instr.span)

                case ir.IRSpawnWorker():
                    existing_w = state.workers.get(instr.worker_id)
                    if existing_w is not None and existing_w.status in (WorkerStatus.ACTIVE, WorkerStatus.MAYBE_ACTIVE):
                        raise DuplicateWorkerError(
                            f"Worker '{instr.worker_id}' is already active (or may be active from another path)",
                            instr.span,
                        )
                    worker_borrows: list[tuple[str, bool]] = []
                    for b_var, is_mut in instr.arg_borrows:
                        check_not_freed(b_var, instr.span)
                        resolved_targets: list[tuple[str, bool]] = []
                        if b_var in state.ptr_targets:
                            for t_var, _, ptr_mut in state.ptr_targets[b_var]:
                                resolved_targets.append((t_var, is_mut or ptr_mut))
                        else:
                            resolved_targets.append((b_var, is_mut))

                        for target_var, eff_mut in resolved_targets:
                            for other_id, other_w in state.workers.items():
                                if other_id == instr.worker_id or other_w.status == WorkerStatus.JOINED:
                                    continue
                                for other_var, other_mut in other_w.borrows:
                                    if other_var == target_var and (eff_mut or other_mut):
                                        raise ConcurrencyHazardError(
                                            f"Concurrent worker '{instr.worker_id}' conflicts with active worker '{other_id}' on '{target_var}'",
                                            instr.span,
                                        )

                            t_st = state.vars_state.get(target_var)
                            if t_st is not None:
                                rec = _BorrowRecord(
                                    holder_scope_id=instr.scope_id,
                                    mutable=eff_mut,
                                    worker_id=instr.worker_id,
                                )
                                if eff_mut:
                                    t_st.mut_borrow = rec
                                else:
                                    t_st.shared_borrows.add(rec)
                            worker_borrows.append((target_var, eff_mut))

                    state.workers[instr.worker_id] = _WorkerState(
                        spawn_scope_id=instr.scope_id,
                        status=WorkerStatus.ACTIVE,
                        borrows=frozenset(worker_borrows),
                    )

                case ir.IRJoinWorker():
                    w = state.workers.get(instr.worker_id)
                    if w is None or w.status == WorkerStatus.JOINED:
                        raise OwnershipError(
                            f"Cannot Join unknown or already-joined worker '{instr.worker_id}'",
                            instr.span,
                        )
                    if w.status == WorkerStatus.MAYBE_ACTIVE:
                        raise OwnershipError(
                            f"Cannot Join worker '{instr.worker_id}': already joined on another control-flow path or prior loop iteration",
                            instr.span,
                        )
                    w.status = WorkerStatus.JOINED
                    for target_var, eff_mut in w.borrows:
                        t_st = state.vars_state.get(target_var)
                        if t_st is None:
                            continue
                        if eff_mut and t_st.mut_borrow and t_st.mut_borrow.worker_id == instr.worker_id:
                            t_st.mut_borrow = None
                        else:
                            t_st.shared_borrows = {
                                b for b in t_st.shared_borrows if b.worker_id != instr.worker_id
                            }

                case ir.IRTaskSpawn():
                    for arg_v in instr.arg_vars:
                        check_read(arg_v, instr.span)

                case ir.IRTaskAwait():
                    check_read(instr.task_var, instr.span)

                case ir.IRDynNew():
                    check_read(instr.data_var, instr.span)

                case ir.IRDynCall():
                    check_read(instr.dyn_var, instr.span)
                    for arg_v in instr.arg_vars:
                        check_read(arg_v, instr.span)

                case ir.IRVolatileLoad():
                    check_read(instr.ptr_var, instr.span)

                case ir.IRVolatileStore():
                    check_read(instr.ptr_var, instr.span)
                    check_read(instr.src_var, instr.span)

                case ir.IRCallExternal():
                    for arg_v in instr.arg_vars:
                        check_read(arg_v, instr.span)

                case ir.IRReturn():
                    unjoined = [
                        wid
                        for wid, w in state.workers.items()
                        if w.status in (WorkerStatus.ACTIVE, WorkerStatus.MAYBE_ACTIVE)
                    ]
                    if unjoined:
                        raise UnjoinedWorkerError(
                            f"Cannot Return with unjoined worker(s): {', '.join(sorted(unjoined))}",
                            instr.span,
                        )
                    if instr.value_var is not None:
                        if instr.value_var in state.heap_ptrs:
                            hst = state.heap_ptrs[instr.value_var]
                            if hst.status in (HeapStatus.FREED, HeapStatus.MAYBE_FREED):
                                raise UseAfterFreeError(
                                    f"Cannot Return freed (or possibly freed) heap pointer '{instr.value_var}'",
                                    instr.span,
                                )
                            hst.status = HeapStatus.TRANSFERRED
                        elif instr.value_var in state.ptr_targets:
                            for t_var, t_scope, _ in state.ptr_targets[instr.value_var]:
                                if t_scope in state.scope_ancestors:
                                    raise LifetimeEscapeError(
                                        f"Cannot return pointer to local variable '{t_var}'",
                                        instr.span,
                                    )
                    leaked = [
                        name
                        for name, hst in state.heap_ptrs.items()
                        if hst.status in (HeapStatus.ALIVE, HeapStatus.MAYBE_FREED)
                    ]
                    if leaked:
                        raise MemoryLeakError(
                            f"Heap allocation(s) leaked on Return without Free(): {', '.join(sorted(leaked))}",
                            instr.span,
                        )

                case ir.IRScopeExit():
                    unjoined = [
                        wid
                        for wid, w in state.workers.items()
                        if w.spawn_scope_id == instr.scope_id
                        and w.status in (WorkerStatus.ACTIVE, WorkerStatus.MAYBE_ACTIVE)
                    ]
                    if unjoined:
                        raise UnjoinedWorkerError(
                            f"Scope exited without joining worker(s): {', '.join(sorted(unjoined))}",
                            instr.span,
                        )
                    for wid in [wid for wid, w in state.workers.items() if w.spawn_scope_id == instr.scope_id]:
                        state.workers.pop(wid, None)

                    leaked_here = [
                        name
                        for name, hst in state.heap_ptrs.items()
                        if hst.decl_scope_id == instr.scope_id
                        and hst.status in (HeapStatus.ALIVE, HeapStatus.MAYBE_FREED)
                    ]
                    if leaked_here:
                        raise MemoryLeakError(
                            f"Heap allocation '{leaked_here[0]}' leaked when exiting scope without Free({leaked_here[0]})",
                            instr.span,
                        )
                    for name in [n for n, h in state.heap_ptrs.items() if h.decl_scope_id == instr.scope_id]:
                        state.heap_ptrs.pop(name, None)

                    for st in state.vars_state.values():
                        if (
                            st.mut_borrow is not None
                            and st.mut_borrow.holder_scope_id == instr.scope_id
                            and st.mut_borrow.worker_id is None
                        ):
                            st.mut_borrow = None
                        st.shared_borrows = {
                            b
                            for b in st.shared_borrows
                            if not (b.holder_scope_id == instr.scope_id and b.worker_id is None)
                        }
                    expired = [name for name, st in state.vars_state.items() if st.decl_scope_id == instr.scope_id]
                    for name in expired:
                        state.vars_state.pop(name, None)
                        state.ptr_targets.pop(name, None)

                case _:
                    pass

        return state
