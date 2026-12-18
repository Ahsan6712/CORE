"""Typed, immutable AST node definitions for CORE (#HIGH and #LOW)."""

from __future__ import annotations

from dataclasses import dataclass

from src.frontend.tokens import CallingConvention, CoreMode, SourceSpan


@dataclass(frozen=True, slots=True)
class ASTNode:
    """Base AST node carrying source span information."""

    span: SourceSpan


# ---------------------------------------------------------------------------
# Type Nodes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TypeNode(ASTNode):
    """Base class for type annotations."""


@dataclass(frozen=True, slots=True)
class PrimitiveType(TypeNode):
    """Built-in scalar type (Box, Float, Text, Truth, Byte, Int8..UInt64, CString)."""

    name: str


@dataclass(frozen=True, slots=True)
class ListType(TypeNode):
    """#HIGH dynamic list type: List<T>."""

    elem_type: TypeNode


@dataclass(frozen=True, slots=True)
class MapType(TypeNode):
    """#HIGH associative map type: Map<K, V>."""

    key_type: TypeNode
    value_type: TypeNode


@dataclass(frozen=True, slots=True)
class ArrayType(TypeNode):
    """Fixed-length array type: Array<T, N>."""

    elem_type: TypeNode
    size: int


@dataclass(frozen=True, slots=True)
class OptionType(TypeNode):
    """Optional value type: Option<T>."""

    inner: TypeNode


@dataclass(frozen=True, slots=True)
class ResultType(TypeNode):
    """Fallible value type: Result<T, E>."""

    ok_type: TypeNode
    err_type: TypeNode


@dataclass(frozen=True, slots=True)
class MutexType(TypeNode):
    """Thread-safe mutex type: Mutex<T>."""

    inner: TypeNode


@dataclass(frozen=True, slots=True)
class TaskType(TypeNode):
    """Async task handle type: Task<T>."""

    inner: TypeNode


@dataclass(frozen=True, slots=True)
class DynType(TypeNode):
    """Dynamic dispatch contract object type: Dyn ContractName."""

    contract_name: str


@dataclass(frozen=True, slots=True)
class ChannelType(TypeNode):
    """Thread-safe MPMC channel type: Channel<T>."""

    inner: TypeNode


@dataclass(frozen=True, slots=True)
class FnType(TypeNode):
    """First-class function/closure type: Fn(T1, ...) [Returns R]."""

    param_types: tuple[TypeNode, ...]
    return_type: TypeNode | None = None


@dataclass(frozen=True, slots=True)
class PointerType(TypeNode):
    """#LOW typed pointer: Pointer<T> or Pointer<mut T>."""

    pointee: TypeNode
    mutable: bool = False


@dataclass(frozen=True, slots=True)
class NamedType(TypeNode):
    """User-defined Record, Choice, CStruct, or CUnion type reference."""

    name: str
    type_args: tuple[TypeNode, ...] = ()


@dataclass(frozen=True, slots=True)
class TypeParam(ASTNode):
    """Generic type parameter with optional Contract bounds: T or T Follows C."""

    name: str
    bounds: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Expression Nodes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Expr(ASTNode):
    """Base class for value-producing expressions."""


@dataclass(frozen=True, slots=True)
class IntLit(Expr):
    """Integer literal."""

    value: int


@dataclass(frozen=True, slots=True)
class FloatLit(Expr):
    """Floating-point literal."""

    value: float


@dataclass(frozen=True, slots=True)
class TextLit(Expr):
    """String/Text literal."""

    value: str


@dataclass(frozen=True, slots=True)
class InterpolatedText(Expr):
    """Interpolated f-string: f"Hello {Name}"."""

    parts: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class OptionSome(Expr):
    """Option<T> Some(value) constructor."""

    value: Expr


@dataclass(frozen=True, slots=True)
class OptionNone(Expr):
    """Option<T> None constructor."""


@dataclass(frozen=True, slots=True)
class ResultOk(Expr):
    """Result<T, E> Ok(value) constructor."""

    value: Expr


@dataclass(frozen=True, slots=True)
class ResultErr(Expr):
    """Result<T, E> Err(error) constructor."""

    value: Expr


@dataclass(frozen=True, slots=True)
class RangeExpr(Expr):
    """Integer range: Range(end) or Range(start, end)."""

    start: Expr
    end: Expr


@dataclass(frozen=True, slots=True)
class BoolLit(Expr):
    """Truth literal (True / False)."""

    value: bool


@dataclass(frozen=True, slots=True)
class ListLit(Expr):
    """List or fixed Array literal: [a, b, c]."""

    elements: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class MapLit(Expr):
    """Map literal: {"a": 1, "b": 2}."""

    entries: tuple[tuple[Expr, Expr], ...]


@dataclass(frozen=True, slots=True)
class VarRef(Expr):
    """Variable identifier reference."""

    name: str


@dataclass(frozen=True, slots=True)
class UnaryOp(Expr):
    """Unary operator expression ('-' or 'Not')."""

    op: str
    operand: Expr


@dataclass(frozen=True, slots=True)
class BinaryOp(Expr):
    """Binary arithmetic, bitwise, relational, or logical operation."""

    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True, slots=True)
class AddressOf(Expr):
    """#LOW borrow expression: AddressOf(target) or AddressOfMut(target)."""

    target: str
    mutable: bool = False


@dataclass(frozen=True, slots=True)
class VolatileRead(Expr):
    """#LOW volatile MMIO read: VolatileRead(<Pointer>)."""

    pointer: Expr


@dataclass(frozen=True, slots=True)
class Deref(Expr):
    """#LOW pointer dereference expression: Deref(pointer)."""

    pointer: Expr


@dataclass(frozen=True, slots=True)
class AllocateExpr(Expr):
    """#LOW manual heap allocation: Allocate(T) or AllocateArray(T, count)."""

    elem_type: TypeNode
    count: Expr | None = None


@dataclass(frozen=True, slots=True)
class ByteSizeOfExpr(Expr):
    """#LOW compile-time byte size query: ByteSizeOf(Type)."""

    target_type: TypeNode


@dataclass(frozen=True, slots=True)
class IndexAccess(Expr):
    """Indexed collection/text/pointer access: collection[index]."""

    collection: Expr
    index: Expr


@dataclass(frozen=True, slots=True)
class FieldAccess(Expr):
    """Field access on a CStruct/CUnion value: base.field_name."""

    base: Expr
    field_name: str


@dataclass(frozen=True, slots=True)
class MethodCall(Expr):
    """Built-in namespace/object/module method call."""

    receiver: Expr
    method: str
    args: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class ActionCall(Expr):
    """Call to a CORE Action, Record constructor, or Choice variant."""

    callee: str
    args: tuple[Expr, ...]
    type_args: tuple[TypeNode, ...] = ()


@dataclass(frozen=True, slots=True)
class GenericTypeRef(Expr):
    """Generic type reference in expression position: Either<Box, Text>."""

    name: str
    type_args: tuple[TypeNode, ...]


@dataclass(frozen=True, slots=True)
class QuantityLit(Expr):
    """Bracketed quantity literal with optional explicit type and unit: float[3.23 'per km'], [532 'km']."""

    value: Expr
    unit: str | None = None
    explicit_type: str | None = None


@dataclass(frozen=True, slots=True)
class FnPtrExpr(Expr):
    """Raw C function pointer to an Action: FnPtr(ActionName)."""

    action_name: str


@dataclass(frozen=True, slots=True)
class AwaitExpr(Expr):
    """Await an async task: Await <expr>."""

    expr: Expr


@dataclass(frozen=True, slots=True)
class CInlineExpr(Expr):
    """#LOW inline C/C++ expression: CInline<T>("...")."""

    type_node: TypeNode
    code: str


@dataclass(frozen=True, slots=True)
class TryExpr(Expr):
    """Error/absence propagation expression: Try <expr>."""

    expr: Expr


@dataclass(frozen=True, slots=True)
class LambdaParam(ASTNode):
    """Parameter inside a Fn(...) => expr lambda."""

    name: str
    type_node: TypeNode | None = None


@dataclass(frozen=True, slots=True)
class LambdaExpr(Expr):
    """Anonymous single-expression lambda: Fn(X) => X * 2."""

    params: tuple[LambdaParam, ...]
    body: Expr


# ---------------------------------------------------------------------------
# Statement & Declaration Nodes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Stmt(ASTNode):
    """Base class for statements and top-level declarations."""


@dataclass(frozen=True, slots=True)
class ImportStmt(Stmt):
    """Multi-file import: Import "path/to/mod.core" [as Alias]."""

    path: str
    alias: str | None = None


@dataclass(frozen=True, slots=True)
class ImportExternalLibStmt(Stmt):
    """External language library import: Import Python/Rust lib[<target>] [as <alias>]."""

    lang: str
    target: str
    alias: str


@dataclass(frozen=True, slots=True)
class Param(ASTNode):
    """Typed parameter in an Action declaration."""

    type_node: TypeNode
    name: str


@dataclass(frozen=True, slots=True)
class StructField(ASTNode):
    """Typed field inside a CStruct or CUnion declaration."""

    type_node: TypeNode
    name: str


@dataclass(frozen=True, slots=True)
class VarDecl(Stmt):
    """Variable declaration: [<Type>] <Name> [= <Expr>]."""

    type_node: TypeNode | None
    name: str
    initializer: Expr | None


@dataclass(frozen=True, slots=True)
class NaturalBind(Stmt):
    """Natural-language binding: '<name> is <expr>' or '<expr> is <name>'."""

    name: str
    value: Expr


@dataclass(frozen=True, slots=True)
class Assign(Stmt):
    """Variable reassignment: <Name> = <Expr>."""

    target: str
    value: Expr


@dataclass(frozen=True, slots=True)
class FieldAssign(Stmt):
    """Struct/union field assignment: <Name>.<Field> = <Expr>."""

    target: str
    field_name: str
    value: Expr


@dataclass(frozen=True, slots=True)
class IndexAssign(Stmt):
    """Indexed write: <Target>[<Index>] = <Expr>."""

    target: Expr
    index: Expr
    value: Expr


@dataclass(frozen=True, slots=True)
class VolatileWrite(Stmt):
    """#LOW volatile MMIO write: VolatileWrite(<Pointer>, <Expr>)."""

    pointer: Expr
    value: Expr


@dataclass(frozen=True, slots=True)
class IncludeStmt(Stmt):
    """#LOW C/C++ header include: Include \"foo.h\" or Include <stdio.h>."""

    header: str
    is_system: bool = False


@dataclass(frozen=True, slots=True)
class CInlineStmt(Stmt):
    """#LOW inline C/C++ declaration or statement: CInline \"...\"."""

    code: str


@dataclass(frozen=True, slots=True)
class DerefAssign(Stmt):
    """#LOW pointer dereference write: Deref(<Expr>) = <Expr>."""

    pointer: Expr
    value: Expr


@dataclass(frozen=True, slots=True)
class FreeStmt(Stmt):
    """#LOW manual heap deallocation: Free(<Expr>)."""

    pointer: Expr


@dataclass(frozen=True, slots=True)
class IfBranch(ASTNode):
    """Single conditional branch (If or Otherwise If)."""

    condition: Expr
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class IfStmt(Stmt):
    """If / Otherwise If / Else conditional statement."""

    branches: tuple[IfBranch, ...]
    else_body: tuple[Stmt, ...] | None = None


@dataclass(frozen=True, slots=True)
class LoopTimesStmt(Stmt):
    """Bounded loop: Loop <count> Times [as <loop_var>]:."""

    count: Expr
    loop_var: str | None
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class WhileStmt(Stmt):
    """Condition-controlled loop: While <condition>:."""

    condition: Expr
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class ForInStmt(Stmt):
    """Iteration loop: For <item_var> in <iterable>:."""

    item_var: str
    iterable: Expr
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class BreakStmt(Stmt):
    """Exit the innermost enclosing loop."""


@dataclass(frozen=True, slots=True)
class ContinueStmt(Stmt):
    """Advance to the next iteration of the innermost enclosing loop."""


@dataclass(frozen=True, slots=True)
class PassStmt(Stmt):
    """No-op placeholder statement."""


@dataclass(frozen=True, slots=True)
class ChoiceVariant(ASTNode):
    """Single variant inside a Choice (tagged enum) declaration."""

    name: str
    fields: tuple[StructField, ...]


@dataclass(frozen=True, slots=True)
class ChoiceDecl(Stmt):
    """Tagged enum declaration: Choice <Name>[<T>]:."""

    name: str
    variants: tuple[ChoiceVariant, ...]
    type_params: tuple[TypeParam, ...] = ()


@dataclass(frozen=True, slots=True)
class RecordDecl(Stmt):
    """User-defined Record with fields, Contracts, and Self-receiving Actions."""

    name: str
    fields: tuple[StructField, ...]
    methods: tuple[ActionDecl, ...]
    type_params: tuple[TypeParam, ...] = ()
    contracts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ContractMethodSig(ASTNode):
    """Method signature inside a Contract declaration."""

    name: str
    params: tuple[Param, ...]
    return_type: TypeNode | None


@dataclass(frozen=True, slots=True)
class ContractDecl(Stmt):
    """Interface/trait declaration: Contract <Name>:."""

    name: str
    methods: tuple[ContractMethodSig, ...]


@dataclass(frozen=True, slots=True)
class AssertStmt(Stmt):
    """Runtime assertion: Assert(cond [, msg])."""

    condition: Expr
    message: Expr | None = None


@dataclass(frozen=True, slots=True)
class AssertEqualStmt(Stmt):
    """Runtime equality assertion: AssertEqual(actual, expected)."""

    actual: Expr
    expected: Expr


@dataclass(frozen=True, slots=True)
class TestDecl(Stmt):
    """Embedded test block: Test "name":."""

    name: str
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class MatchCase(ASTNode):
    """Single Case or Default arm inside a Match statement."""

    pattern_kind: str  # "variant" | "literal" | "default"
    variant_name: str | None
    bindings: tuple[str, ...]
    literal_expr: Expr | None
    body: tuple[Stmt, ...]


@dataclass(frozen=True, slots=True)
class MatchStmt(Stmt):
    """Pattern-matching statement: Match <subject>:."""

    subject: Expr
    cases: tuple[MatchCase, ...]


@dataclass(frozen=True, slots=True)
class ReturnStmt(Stmt):
    """Return statement inside an Action."""

    value: Expr | None = None


@dataclass(frozen=True, slots=True)
class ExprStmt(Stmt):
    """Expression evaluated for side effects (e.g. Screen.Write(...))."""

    expr: Expr


@dataclass(frozen=True, slots=True)
class StartWorkerStmt(Stmt):
    """#LOW deterministic concurrency spawn: Start Action Fn(...) as Worker_ID."""

    action_name: str
    args: tuple[Expr, ...]
    worker_id: str


@dataclass(frozen=True, slots=True)
class JoinWorkerStmt(Stmt):
    """#LOW deterministic worker synchronization: Join Worker_ID."""

    worker_id: str


@dataclass(frozen=True, slots=True)
class InlineAsmStmt(Stmt):
    """#LOW register-aware inline assembly: Insert "..." [Clobbers [...]]."""

    template: str
    declared_clobbers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CallExternalStmt(Stmt):
    """#LOW C ABI FFI call."""

    library: str
    function_name: str
    convention: CallingConvention
    args: tuple[Expr, ...]
    into_target: str | None = None


@dataclass(frozen=True, slots=True)
class CStructDecl(Stmt):
    """#LOW C ABI struct layout declaration."""

    name: str
    fields: tuple[StructField, ...]


@dataclass(frozen=True, slots=True)
class CUnionDecl(Stmt):
    """#LOW C ABI union layout declaration."""

    name: str
    fields: tuple[StructField, ...]


@dataclass(frozen=True, slots=True)
class ActionDecl(Stmt):
    """Procedure declaration."""

    name: str
    params: tuple[Param, ...]
    return_type: TypeNode | None
    body: tuple[Stmt, ...]
    type_params: tuple[TypeParam, ...] = ()
    is_export: bool = False
    is_constructor: bool = False
    is_async: bool = False
    section: str | None = None


@dataclass(frozen=True, slots=True)
class Program(ASTNode):
    """Root AST node for a CORE compilation unit with file-level mode."""

    mode: CoreMode
    items: tuple[Stmt, ...]
