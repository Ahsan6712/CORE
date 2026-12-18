"""Typed Intermediate Representation (IR) nodes and C ABI layout calculators."""

from __future__ import annotations

from dataclasses import dataclass, field

from src.frontend.tokens import CallingConvention, CoreMode, SourceSpan


# ---------------------------------------------------------------------------
# IR Type Descriptors
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IRType:
    """Base descriptor for all CORE IR types."""

    name: str
    byte_size: int
    alignment: int
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRVoid(IRType):
    name: str = "Void"
    byte_size: int = 0
    alignment: int = 1
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRBox(IRType):
    name: str = "Box"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRFloat(IRType):
    """64-bit IEEE-754 floating-point number."""

    name: str = "Float"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRTruth(IRType):
    name: str = "Truth"
    byte_size: int = 1
    alignment: int = 1
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRText(IRType):
    """Heap/rodata-backed 8-byte CoreText* handle."""

    name: str = "Text"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRList(IRType):
    """Dynamic typed List<T> handle (8-byte CoreList*)."""

    elem_type: IRType = IRVoid()
    name: str = "List"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRMap(IRType):
    """Associative Map<K, V> handle (8-byte CoreMap*)."""

    key_type: IRType = IRVoid()
    value_type: IRType = IRVoid()
    name: str = "Map"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRArray(IRType):
    """Fixed-length Array<T, N> handle (8-byte CoreArray*)."""

    elem_type: IRType = IRVoid()
    length: int = 0
    name: str = "Array"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRRecord(IRType):
    """User-defined Record handle (8-byte CoreObj*)."""

    fields: tuple[tuple[str, IRType], ...] = ()
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRChoiceVariant:
    """Single variant descriptor inside an IRChoice."""

    name: str
    tag: int
    fields: tuple[tuple[str, IRType], ...] = ()


@dataclass(frozen=True, slots=True)
class IRChoice(IRType):
    """Tagged enum handle (8-byte CoreEnum*)."""

    variants: tuple[IRChoiceVariant, ...] = ()
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IROption(IRType):
    """Built-in Option<T> handle (8-byte CoreEnum*: tag 0=None, 1=Some)."""

    inner: IRType = IRVoid()
    name: str = "Option"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRResult(IRType):
    """Built-in Result<T, E> handle (8-byte CoreEnum*: tag 0=Ok, 1=Err)."""

    ok_type: IRType = IRVoid()
    err_type: IRType = IRVoid()
    name: str = "Result"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRJsonValue(IRType):
    """Dynamic nested JSON value handle (8-byte CoreJson*)."""

    name: str = "JsonValue"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRMutex(IRType):
    """Thread-safe mutex handle (8-byte CoreMutex*)."""

    inner: IRType = IRBox()
    name: str = "Mutex"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRChannel(IRType):
    """Thread-safe MPMC channel handle (8-byte CoreChannel*)."""

    inner: IRType = IRBox()
    name: str = "Channel"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRFn(IRType):
    """First-class closure handle (8-byte CoreClosure*)."""

    param_types: tuple[IRType, ...] = ()
    return_type: IRType = IRVoid()
    name: str = "Fn"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False


@dataclass(frozen=True, slots=True)
class IRTask(IRType):
    name: str = "Task"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False
    inner: IRType = field(default_factory=IRVoid)


@dataclass(frozen=True, slots=True)
class IRDyn(IRType):
    name: str = "Dyn"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = False
    contract_name: str = ""
    methods: tuple[tuple[str, tuple[IRType, ...], IRType], ...] = ()


def is_arc_type(t: IRType) -> bool:
    """Return True if `t` is a heap-allocated ARC-managed CORE handle."""
    return isinstance(
        t,
        (
            IRText,
            IRList,
            IRArray,
            IRMap,
            IRRecord,
            IRChoice,
            IROption,
            IRResult,
            IRJsonValue,
            IRMutex,
            IRChannel,
            IRFn,
            IRTask,
            IRDyn,
        ),
    )


@dataclass(frozen=True, slots=True)
class IRFixedInt(IRType):
    """#LOW fixed-width FFI & systems integer (Byte, Int8..UInt64)."""

    signed: bool = True
    is_low_only: bool = True


@dataclass(frozen=True, slots=True)
class IRCString(IRType):
    """#LOW null-terminated C string pointer."""

    name: str = "CString"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = True


@dataclass(frozen=True, slots=True)
class IRPointer(IRType):
    """#LOW typed pointer: Pointer<T> or Pointer<mut T>."""

    pointee: IRType = IRVoid()
    mutable: bool = False
    name: str = "Pointer"
    byte_size: int = 8
    alignment: int = 8
    is_low_only: bool = True


@dataclass(frozen=True, slots=True)
class IRFieldLayout:
    """Computed byte offset and type of a CStruct/CUnion field."""

    name: str
    ir_type: IRType
    offset: int


@dataclass(frozen=True, slots=True)
class IRCStruct(IRType):
    """C ABI naturally-aligned struct layout."""

    fields: tuple[IRFieldLayout, ...] = ()
    is_low_only: bool = True

    def field_map(self) -> dict[str, IRFieldLayout]:
        return {f.name: f for f in self.fields}


@dataclass(frozen=True, slots=True)
class IRCUnion(IRType):
    """C ABI union layout (all fields at offset 0)."""

    fields: tuple[IRFieldLayout, ...] = ()
    is_low_only: bool = True

    def field_map(self) -> dict[str, IRFieldLayout]:
        return {f.name: f for f in self.fields}


def align_up(value: int, alignment: int) -> int:
    """Round value up to the next multiple of alignment."""
    if alignment <= 1:
        return value
    return (value + alignment - 1) & ~(alignment - 1)


def build_cstruct_type(name: str, raw_fields: list[tuple[str, IRType]]) -> IRCStruct:
    """Compute C ABI natural field offsets, internal padding, and tail padding."""
    cursor = 0
    max_align = 1
    laid_out: list[IRFieldLayout] = []
    for field_name, field_type in raw_fields:
        max_align = max(max_align, field_type.alignment)
        offset = align_up(cursor, field_type.alignment)
        laid_out.append(IRFieldLayout(name=field_name, ir_type=field_type, offset=offset))
        cursor = offset + field_type.byte_size
    total_size = align_up(cursor, max_align)
    return IRCStruct(
        name=name,
        byte_size=total_size,
        alignment=max_align,
        fields=tuple(laid_out),
        is_low_only=True,
    )


def build_cunion_type(name: str, raw_fields: list[tuple[str, IRType]]) -> IRCUnion:
    """Compute C ABI union layout (all fields at offset 0)."""
    max_size = 0
    max_align = 1
    laid_out: list[IRFieldLayout] = []
    for field_name, field_type in raw_fields:
        max_align = max(max_align, field_type.alignment)
        max_size = max(max_size, field_type.byte_size)
        laid_out.append(IRFieldLayout(name=field_name, ir_type=field_type, offset=0))
    total_size = align_up(max_size, max_align)
    return IRCUnion(
        name=name,
        byte_size=total_size,
        alignment=max_align,
        fields=tuple(laid_out),
        is_low_only=True,
    )


# ---------------------------------------------------------------------------
# Linear Typed IR Instructions
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class IRInstr:
    """Base typed IR instruction."""

    span: SourceSpan
    scope_id: int


@dataclass(frozen=True, slots=True)
class IRScopeEnter(IRInstr):
    parent_scope_id: int | None
    mode: CoreMode


@dataclass(frozen=True, slots=True)
class IRScopeExit(IRInstr):
    pass


@dataclass(frozen=True, slots=True)
class IRAlloca(IRInstr):
    var_name: str
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRConst(IRInstr):
    dst: str
    value: int | float | str | bool
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRCopy(IRInstr):
    dst: str
    src: str
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRFieldLoad(IRInstr):
    dst: str
    base_var: str
    field_name: str
    offset: int
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRFieldStore(IRInstr):
    base_var: str
    field_name: str
    offset: int
    src: str
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRCheckedArith(IRInstr):
    op: str
    dst: str
    lhs: str
    rhs: str
    overflow_checked: bool = True


@dataclass(frozen=True, slots=True)
class IRFloatArith(IRInstr):
    op: str
    dst: str
    lhs: str
    rhs: str
    checked_div_zero: bool = True


@dataclass(frozen=True, slots=True)
class IRBitOp(IRInstr):
    op: str
    dst: str
    lhs: str
    rhs: str
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRConvert(IRInstr):
    dst: str
    src: str
    src_type: IRType
    dst_type: IRType


@dataclass(frozen=True, slots=True)
class IRTextConcat(IRInstr):
    dst: str
    lhs: str
    rhs: str


@dataclass(frozen=True, slots=True)
class IRTextLen(IRInstr):
    dst: str
    text_var: str


@dataclass(frozen=True, slots=True)
class IRTextOp(IRInstr):
    op: str  # "Contains" or "Slice"
    dst: str
    args: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IRBoundsCheck(IRInstr):
    collection_var: str
    index_var: str


@dataclass(frozen=True, slots=True)
class IRIndexLoad(IRInstr):
    dst: str
    collection_var: str
    index_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRListNew(IRInstr):
    dst: str
    elem_type: IRType
    init_vars: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IRListPush(IRInstr):
    list_var: str
    val_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRListPop(IRInstr):
    dst: str
    list_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRListGet(IRInstr):
    dst: str
    list_var: str
    index_var: str
    elem_type: IRType
    bounds_checked: bool = True


@dataclass(frozen=True, slots=True)
class IRListSet(IRInstr):
    list_var: str
    index_var: str
    val_var: str
    elem_type: IRType
    bounds_checked: bool = True


@dataclass(frozen=True, slots=True)
class IRListLen(IRInstr):
    dst: str
    list_var: str


@dataclass(frozen=True, slots=True)
class IRArrayNew(IRInstr):
    dst: str
    elem_type: IRType
    length: int
    init_vars: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IRArrayGet(IRInstr):
    dst: str
    arr_var: str
    index_var: str
    elem_type: IRType
    bounds_checked: bool = True


@dataclass(frozen=True, slots=True)
class IRArraySet(IRInstr):
    arr_var: str
    index_var: str
    val_var: str
    elem_type: IRType
    bounds_checked: bool = True


@dataclass(frozen=True, slots=True)
class IRMapNew(IRInstr):
    dst: str
    key_type: IRType
    value_type: IRType
    init_pairs: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class IRMapSet(IRInstr):
    map_var: str
    key_var: str
    val_var: str
    key_type: IRType
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRMapGet(IRInstr):
    dst: str
    map_var: str
    key_var: str
    key_type: IRType
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRMapHas(IRInstr):
    dst: str
    map_var: str
    key_var: str
    key_type: IRType


@dataclass(frozen=True, slots=True)
class IRMapRemove(IRInstr):
    dst: str
    map_var: str
    key_var: str
    key_type: IRType


@dataclass(frozen=True, slots=True)
class IRMapLen(IRInstr):
    dst: str
    map_var: str


@dataclass(frozen=True, slots=True)
class IRObjNew(IRInstr):
    dst: str
    record_type: IRRecord
    init_vars: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IRObjGet(IRInstr):
    dst: str
    obj_var: str
    field_index: int
    field_type: IRType


@dataclass(frozen=True, slots=True)
class IRObjSet(IRInstr):
    obj_var: str
    field_index: int
    val_var: str
    field_type: IRType


@dataclass(frozen=True, slots=True)
class IREnumNew(IRInstr):
    dst: str
    enum_type: IRType
    tag: int
    payload_vars: tuple[str, ...]
    payload_types: tuple[IRType, ...]


@dataclass(frozen=True, slots=True)
class IREnumTag(IRInstr):
    dst: str
    enum_var: str


@dataclass(frozen=True, slots=True)
class IREnumGet(IRInstr):
    dst: str
    enum_var: str
    field_index: int
    field_type: IRType


@dataclass(frozen=True, slots=True)
class IRClosureNew(IRInstr):
    dst: str
    fn_name: str
    capture_vars: tuple[str, ...]
    capture_types: tuple[IRType, ...]
    fn_type: IRFn


@dataclass(frozen=True, slots=True)
class IRClosureCall(IRInstr):
    dst: str | None
    fn_var: str
    arg_vars: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    return_type: IRType


@dataclass(frozen=True, slots=True)
class IRSlotLoad(IRInstr):
    dst: str
    arr_var: str
    index: int
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRSlotPack(IRInstr):
    dst: str
    src_var: str
    src_type: IRType


@dataclass(frozen=True, slots=True)
class IRMutexNew(IRInstr):
    dst: str
    init_var: str
    inner_type: IRType


@dataclass(frozen=True, slots=True)
class IRMutexGet(IRInstr):
    dst: str
    mutex_var: str
    inner_type: IRType
    locked: bool = True


@dataclass(frozen=True, slots=True)
class IRMutexSet(IRInstr):
    mutex_var: str
    val_var: str
    inner_type: IRType
    locked: bool = True


@dataclass(frozen=True, slots=True)
class IRChanSend(IRInstr):
    chan_var: str
    val_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRCompare(IRInstr):
    op: str
    dst: str
    lhs: str
    rhs: str
    operand_type: IRType = IRBox()


@dataclass(frozen=True, slots=True)
class IRLogicOp(IRInstr):
    op: str
    dst: str
    operands: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class IRLabel(IRInstr):
    name: str


@dataclass(frozen=True, slots=True)
class IRJump(IRInstr):
    target_label: str


@dataclass(frozen=True, slots=True)
class IRCondBranch(IRInstr):
    cond_var: str
    true_label: str
    false_label: str


@dataclass(frozen=True, slots=True)
class IRScreenWrite(IRInstr):
    arg_var: str
    arg_type: IRType


@dataclass(frozen=True, slots=True)
class IRRuntimeCall(IRInstr):
    runtime_fn: str
    args: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    dst: str | None
    return_type: IRType


@dataclass(frozen=True, slots=True)
class IRCall(IRInstr):
    callee: str
    args: tuple[str, ...]
    dst: str | None
    return_type: IRType


@dataclass(frozen=True, slots=True)
class IRReturn(IRInstr):
    value_var: str | None
    return_type: IRType


@dataclass(frozen=True, slots=True)
class IRBorrow(IRInstr):
    dst_ptr: str
    target_var: str
    mutable: bool


@dataclass(frozen=True, slots=True)
class IRPtrCopy(IRInstr):
    dst_ptr: str
    src_ptr: str


@dataclass(frozen=True, slots=True)
class IRPtrLoad(IRInstr):
    dst: str
    ptr_var: str
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRPtrStore(IRInstr):
    ptr_var: str
    src_var: str
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRHeapAlloc(IRInstr):
    dst_ptr: str
    elem_type: IRType
    count_var: str | None = None


@dataclass(frozen=True, slots=True)
class IRHeapFree(IRInstr):
    ptr_var: str


@dataclass(frozen=True, slots=True)
class IRPtrIndexLoad(IRInstr):
    dst: str
    ptr_var: str
    index_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRPtrIndexStore(IRInstr):
    ptr_var: str
    index_var: str
    src_var: str
    elem_type: IRType


@dataclass(frozen=True, slots=True)
class IRSpawnWorker(IRInstr):
    worker_id: str
    action_name: str
    arg_vars: tuple[str, ...]
    arg_borrows: tuple[tuple[str, bool], ...]


@dataclass(frozen=True, slots=True)
class IRJoinWorker(IRInstr):
    worker_id: str


@dataclass(frozen=True, slots=True)
class IRInlineAsm(IRInstr):
    template: str
    declared_clobbers: tuple[str, ...]
    resolved_clobbers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class IRVolatileLoad(IRInstr):
    dst: str
    ptr_var: str
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRVolatileStore(IRInstr):
    ptr_var: str
    src_var: str
    value_type: IRType


@dataclass(frozen=True, slots=True)
class IRFnPtr(IRInstr):
    dst: str
    fn_name: str


@dataclass(frozen=True, slots=True)
class IRCallExternal(IRInstr):
    library: str
    function_name: str
    convention: CallingConvention
    arg_vars: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    into_var: str | None


@dataclass(frozen=True, slots=True)
class IRTaskSpawn(IRInstr):
    dst: str
    fn_name: str
    arg_vars: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    result_type: IRType


@dataclass(frozen=True, slots=True)
class IRTaskAwait(IRInstr):
    dst: str | None
    task_var: str
    result_type: IRType


@dataclass(frozen=True, slots=True)
class IRDynNew(IRInstr):
    dst: str
    data_var: str
    data_type: IRType
    record_name: str
    contract_name: str
    wrapper_names: tuple[str, ...]
    dyn_type: IRDyn


@dataclass(frozen=True, slots=True)
class IRDynCall(IRInstr):
    dst: str | None
    dyn_var: str
    method_index: int
    arg_vars: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    return_type: IRType


@dataclass(frozen=True, slots=True)
class IRCInlineStmt(IRInstr):
    code: str


@dataclass(frozen=True, slots=True)
class IRCInlineExpr(IRInstr):
    dst: str
    code: str
    ir_type: IRType


@dataclass(frozen=True, slots=True)
class IRExternalLibCall(IRInstr):
    """Call to an imported Python or Rust library function."""

    lang: str
    target: str
    function_name: str
    arg_vars: tuple[str, ...]
    arg_types: tuple[IRType, ...]
    dst: str
    return_type: IRType


@dataclass(slots=True)
class IRFunction:
    """Lowered function body and signature."""

    name: str
    params: tuple[tuple[str, IRType], ...]
    return_type: IRType
    mode: CoreMode
    instructions: list[IRInstr]
    span: SourceSpan
    is_export: bool = False
    is_constructor: bool = False
    is_async: bool = False
    section: str | None = None


@dataclass(slots=True)
class IRModule:
    """Complete lowered CORE module (single or multi-file)."""

    mode: CoreMode
    functions: list[IRFunction]
    structs: dict[str, IRCStruct]
    unions: dict[str, IRCUnion]
    string_pool: list[str]
    entry_function: str | None = None
    test_names: list[str] = field(default_factory=list)
    includes: list[tuple[str, bool]] = field(default_factory=list)
    c_preludes: list[str] = field(default_factory=list)
    dyn_vtables: list[tuple[str, str, tuple[str, ...]]] = field(default_factory=list)
