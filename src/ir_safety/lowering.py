"""AST -> Typed Linear IR lowering pass enforcing #HIGH / #LOW mode rules and multi-file imports."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.frontend import ast_nodes as ast
from src.frontend.module_loader import LoadedUnit
from src.frontend.tokens import CoreCompilerError, CoreMode, SourceSpan
from src.ir_safety import ir_nodes as ir


class SemanticError(CoreCompilerError):
    """Base error for semantic, mode, and type-checking failures."""


class ModeViolationError(SemanticError):
    """Raised when #LOW features are used in a #HIGH file."""


class TypeCheckError(SemanticError):
    """Raised on type mismatches, undefined symbols, or invalid arity."""


_PRIMITIVE_TYPES: dict[str, ir.IRType] = {
    "Box": ir.IRBox(),
    "Float": ir.IRFloat(),
    "Float64": ir.IRFloat(),
    "Text": ir.IRText(),
    "Truth": ir.IRTruth(),
    "JsonValue": ir.IRJsonValue(),
    "Byte": ir.IRFixedInt(name="Byte", byte_size=1, alignment=1, signed=False),
    "Int8": ir.IRFixedInt(name="Int8", byte_size=1, alignment=1, signed=True),
    "Int16": ir.IRFixedInt(name="Int16", byte_size=2, alignment=2, signed=True),
    "Int32": ir.IRFixedInt(name="Int32", byte_size=4, alignment=4, signed=True),
    "Int64": ir.IRFixedInt(name="Int64", byte_size=8, alignment=8, signed=True),
    "UInt8": ir.IRFixedInt(name="UInt8", byte_size=1, alignment=1, signed=False),
    "UInt16": ir.IRFixedInt(name="UInt16", byte_size=2, alignment=2, signed=False),
    "UInt32": ir.IRFixedInt(name="UInt32", byte_size=4, alignment=4, signed=False),
    "UInt64": ir.IRFixedInt(name="UInt64", byte_size=8, alignment=8, signed=False),
    "CString": ir.IRCString(),
}


@dataclass(slots=True)
class _VarSymbol:
    name: str
    ir_type: ir.IRType
    scope_id: int


@dataclass(frozen=True, slots=True)
class _ActionSig:
    name: str
    mangled_name: str
    params: tuple[tuple[str, ir.IRType], ...]
    return_type: ir.IRType
    origin_mode: CoreMode


def _is_int_type(t: ir.IRType) -> bool:
    return isinstance(t, (ir.IRBox, ir.IRFixedInt))


class ASTLowerer:
    """Lowers single-file or multi-file CORE ASTs into a typed IRModule."""

    def __init__(self) -> None:
        self._mode: CoreMode = CoreMode.HIGH
        self._structs: dict[str, ir.IRCStruct] = {}
        self._unions: dict[str, ir.IRCUnion] = {}
        self._records: dict[str, ir.IRRecord] = {}
        self._choices: dict[str, ir.IRChoice] = {}
        self._variant_lookup: dict[str, tuple[ir.IRChoice, ir.IRChoiceVariant]] = {}
        self._record_methods: dict[str, dict[str, _ActionSig]] = {}
        self._contracts: dict[str, ast.ContractDecl] = {}
        self._record_contracts: dict[str, set[str]] = {}
        self._generic_records: dict[str, tuple[ast.RecordDecl, str, CoreMode]] = {}
        self._generic_choices: dict[str, tuple[ast.ChoiceDecl, str, CoreMode]] = {}
        self._generic_actions: dict[str, tuple[ast.ActionDecl, str, CoreMode]] = {}
        self._generic_choice_origins: dict[str, str] = {}
        self._type_env: dict[str, ir.IRType] = {}
        self._pending_monomorphs: list[tuple[ast.ActionDecl, _ActionSig, dict[str, ir.IRType], CoreMode]] = []
        self._monomorph_actions_seen: set[str] = set()
        self._closure_counter = 0
        self._synthesized_closures: list[ir.IRFunction] = []
        self._actions: dict[str, _ActionSig] = {}
        self._aliased_actions: dict[str, dict[str, _ActionSig]] = {}
        self._external_libs: dict[str, tuple[str, str]] = {}
        self._aliased_records: dict[str, dict[str, ir.IRRecord]] = {}
        self._aliased_choices: dict[str, dict[str, ir.IRChoice]] = {}
        self._loop_stack: list[tuple[str, str, int]] = []
        self._string_pool: list[str] = []
        self._string_index: dict[str, int] = {}
        self._temp_counter = 0
        self._label_counter = 0
        self._scope_counter = 0
        self._scopes: list[dict[str, _VarSymbol]] = []
        self._scope_ids: list[int] = []
        self._current_return_type: ir.IRType = ir.IRVoid()
        self._instrs: list[ir.IRInstr] = []
        self._expr_units: dict[str, dict[str, int]] = {}
        self._includes: list[tuple[str, bool]] = []
        self._c_preludes: list[str] = []
        self._dyn_vtables: list[tuple[str, str, tuple[str, ...]]] = []
        self._dyn_vtables_seen: set[tuple[str, str]] = set()
        self._async_actions: dict[str, ir.IRType] = {}

    def _new_temp(self) -> str:
        self._temp_counter += 1
        return f"%t{self._temp_counter}"

    def _new_label(self, prefix: str) -> str:
        self._label_counter += 1
        return f".L_{prefix}_{self._label_counter}"

    def _intern_string(self, value: str) -> None:
        if value not in self._string_index:
            self._string_index[value] = len(self._string_pool)
            self._string_pool.append(value)

    @property
    def _current_scope_id(self) -> int:
        return self._scope_ids[-1] if self._scope_ids else 0

    def _enter_scope(self, span: SourceSpan) -> int:
        parent_id = self._scope_ids[-1] if self._scope_ids else None
        self._scope_counter += 1
        sid = self._scope_counter
        self._scopes.append({})
        self._scope_ids.append(sid)
        self._instrs.append(ir.IRScopeEnter(span=span, scope_id=sid, parent_scope_id=parent_id, mode=self._mode))
        return sid

    def _exit_scope(self, span: SourceSpan) -> None:
        sid = self._scope_ids.pop()
        self._scopes.pop()
        self._instrs.append(ir.IRScopeExit(span=span, scope_id=sid))

    def _declare_var(self, name: str, ir_type: ir.IRType, span: SourceSpan) -> _VarSymbol:
        if name in self._scopes[-1]:
            raise TypeCheckError(f"Variable '{name}' is already declared in this scope", span)
        sym = _VarSymbol(name=name, ir_type=ir_type, scope_id=self._current_scope_id)
        self._scopes[-1][name] = sym
        self._instrs.append(
            ir.IRAlloca(span=span, scope_id=self._current_scope_id, var_name=name, ir_type=ir_type)
        )
        return sym

    def _lookup_var(self, name: str, span: SourceSpan | None = None) -> _VarSymbol | None:
        for scope in reversed(self._scopes):
            if name in scope:
                return scope[name]
        return None

    def _require_var(self, name: str, span: SourceSpan) -> _VarSymbol:
        sym = self._lookup_var(name, span)
        if sym is None:
            raise TypeCheckError(f"Undefined variable '{name}'", span)
        return sym

    def _require_low(self, feature: str, span: SourceSpan) -> None:
        if self._mode != CoreMode.LOW:
            raise ModeViolationError(
                f"Low-level feature '{feature}' is not allowed in #HIGH mode; start the file with '#LOW'",
                span,
            )

    def _resolve_type(self, type_node: ast.TypeNode) -> ir.IRType:
        allow_low = self._mode == CoreMode.LOW
        if isinstance(type_node, ast.PrimitiveType):
            ir_t = _PRIMITIVE_TYPES.get(type_node.name)
            if ir_t is None:
                raise TypeCheckError(f"Unknown primitive type '{type_node.name}'", type_node.span)
            if ir_t.is_low_only and not allow_low:
                raise ModeViolationError(
                    f"Low-level type '{type_node.name}' is not allowed in #HIGH mode; start the file with '#LOW'",
                    type_node.span,
                )
            return ir_t
        if isinstance(type_node, ast.ListType):
            return ir.IRList(elem_type=self._resolve_type(type_node.elem_type))
        if isinstance(type_node, ast.MapType):
            key_t = self._resolve_type(type_node.key_type)
            if not (isinstance(key_t, ir.IRText) or _is_int_type(key_t)):
                raise TypeCheckError(f"Map key type must be Text or Box/integer, got '{key_t.name}'", type_node.key_type.span)
            val_t = self._resolve_type(type_node.value_type)
            return ir.IRMap(key_type=key_t, value_type=val_t)
        if isinstance(type_node, ast.ArrayType):
            return ir.IRArray(elem_type=self._resolve_type(type_node.elem_type), length=type_node.size)
        if isinstance(type_node, ast.OptionType):
            return ir.IROption(inner=self._resolve_type(type_node.inner))
        if isinstance(type_node, ast.ResultType):
            return ir.IRResult(
                ok_type=self._resolve_type(type_node.ok_type),
                err_type=self._resolve_type(type_node.err_type),
            )
        if isinstance(type_node, ast.MutexType):
            return ir.IRMutex(inner=self._resolve_type(type_node.inner))
        if isinstance(type_node, ast.ChannelType):
            return ir.IRChannel(inner=self._resolve_type(type_node.inner))
        if isinstance(type_node, ast.TaskType):
            return ir.IRTask(inner=self._resolve_type(type_node.inner))
        if isinstance(type_node, ast.DynType):
            c_decl = self._contracts.get(type_node.contract_name)
            if c_decl is None:
                raise TypeCheckError(f"Unknown Contract '{type_node.contract_name}' in Dyn", type_node.span)
            m_list: list[tuple[str, tuple[ir.IRType, ...], ir.IRType]] = []
            for ms in c_decl.methods:
                pts = tuple(self._resolve_type(p.type_node) for p in ms.params)
                rt = self._resolve_type(ms.return_type) if ms.return_type is not None else ir.IRVoid()
                m_list.append((ms.name, pts, rt))
            return ir.IRDyn(name=f"Dyn<{type_node.contract_name}>", contract_name=type_node.contract_name, methods=tuple(m_list))
        if isinstance(type_node, ast.FnType):
            p_ts = tuple(self._resolve_type(p) for p in type_node.param_types)
            r_t = self._resolve_type(type_node.return_type) if type_node.return_type is not None else ir.IRVoid()
            return ir.IRFn(param_types=p_ts, return_type=r_t)
        if isinstance(type_node, ast.PointerType):
            if not allow_low:
                raise ModeViolationError(
                    "Low-level type 'Pointer<...>' is not allowed in #HIGH mode; start the file with '#LOW'",
                    type_node.span,
                )
            pointee = self._resolve_type(type_node.pointee)
            return ir.IRPointer(pointee=pointee, mutable=type_node.mutable)
        if isinstance(type_node, ast.NamedType):
            if type_node.name in self._type_env:
                if type_node.type_args:
                    raise TypeCheckError(f"Type parameter '{type_node.name}' cannot take type arguments", type_node.span)
                return self._type_env[type_node.name]
            if type_node.type_args:
                concrete_args = tuple(self._resolve_type(a) for a in type_node.type_args)
                if type_node.name in self._generic_records:
                    return self._instantiate_record(type_node.name, concrete_args, type_node.span)
                if type_node.name in self._generic_choices:
                    return self._instantiate_choice(type_node.name, concrete_args, type_node.span)
                raise TypeCheckError(f"Type '{type_node.name}' does not accept generic type arguments", type_node.span)
            if type_node.name in self._generic_records or type_node.name in self._generic_choices:
                raise TypeCheckError(f"Generic type '{type_node.name}' requires type arguments", type_node.span)
            if type_node.name in self._records:
                return self._records[type_node.name]
            if type_node.name in self._choices:
                return self._choices[type_node.name]
            if type_node.name in self._structs:
                st: ir.IRType = self._structs[type_node.name]
            elif type_node.name in self._unions:
                st = self._unions[type_node.name]
            else:
                raise TypeCheckError(f"Unknown type '{type_node.name}'", type_node.span)
            if st.is_low_only and not allow_low:
                raise ModeViolationError(
                    f"Low-level layout type '{type_node.name}' is not allowed in #HIGH mode",
                    type_node.span,
                )
            return st
        raise TypeCheckError(f"Unsupported type node: {type_node}", type_node.span)

    def _types_compatible(self, expected: ir.IRType, actual: ir.IRType) -> bool:
        if expected == actual:
            return True
        if isinstance(expected, ir.IRDyn) and isinstance(actual, ir.IRRecord):
            return expected.contract_name in self._record_contracts.get(actual.name, set())
        if isinstance(expected, ir.IRTask) and isinstance(actual, ir.IRTask):
            return self._types_compatible(expected.inner, actual.inner)
        if isinstance(expected, ir.IRPointer) and isinstance(actual, ir.IRPointer):
            if isinstance(actual.pointee, ir.IRVoid) or isinstance(expected.pointee, ir.IRVoid):
                return not expected.mutable or actual.mutable
            if expected.pointee != actual.pointee:
                return False
            return not expected.mutable or actual.mutable
        if _is_int_type(expected) and _is_int_type(actual):
            return True
        if isinstance(expected, ir.IRList) and isinstance(actual, ir.IRList):
            return self._types_compatible(expected.elem_type, actual.elem_type)
        if isinstance(expected, ir.IRArray) and isinstance(actual, ir.IRArray):
            return expected.length == actual.length and self._types_compatible(expected.elem_type, actual.elem_type)
        if isinstance(expected, ir.IRMap) and isinstance(actual, ir.IRMap):
            return self._types_compatible(expected.key_type, actual.key_type) and self._types_compatible(
                expected.value_type, actual.value_type
            )
        if isinstance(expected, ir.IROption) and isinstance(actual, ir.IROption):
            return isinstance(actual.inner, ir.IRVoid) or self._types_compatible(expected.inner, actual.inner)
        if isinstance(expected, ir.IRResult) and isinstance(actual, ir.IRResult):
            ok_match = isinstance(actual.ok_type, ir.IRVoid) or self._types_compatible(expected.ok_type, actual.ok_type)
            err_match = isinstance(actual.err_type, ir.IRVoid) or self._types_compatible(expected.err_type, actual.err_type)
            return ok_match and err_match
        if isinstance(expected, ir.IRMutex) and isinstance(actual, ir.IRMutex):
            return self._types_compatible(expected.inner, actual.inner)
        if isinstance(expected, ir.IRChannel) and isinstance(actual, ir.IRChannel):
            return isinstance(actual.inner, ir.IRVoid) or self._types_compatible(expected.inner, actual.inner)
        if isinstance(expected, ir.IRFn) and isinstance(actual, ir.IRFn):
            if len(expected.param_types) != len(actual.param_types):
                return False
            return all(
                self._types_compatible(ep, ap) for ep, ap in zip(expected.param_types, actual.param_types, strict=True)
            ) and self._types_compatible(expected.return_type, actual.return_type)
        return False

    # ------------------------------------------------------------------
    # Module Lowering (Single-Unit & Multi-Unit)
    # ------------------------------------------------------------------

    def lower(self, program: ast.Program, *, test_mode: bool = False) -> ir.IRModule:
        """Lower a single CORE Program AST into an IRModule."""
        unit = LoadedUnit(
            path=Path(program.span.filename),
            name=Path(program.span.filename).stem,
            program=program,
            imports=(),
            is_root=True,
        )
        return self.lower_units([unit], test_mode=test_mode)

    def lower_units(self, units: list[LoadedUnit], *, test_mode: bool = False) -> ir.IRModule:
        """Lower topologically ordered compilation units into a unified IRModule."""
        all_functions: list[ir.IRFunction] = []
        all_structs: dict[str, ir.IRCStruct] = {}
        all_unions: dict[str, ir.IRCUnion] = {}
        test_names: list[str] = []

        unit_exports: dict[Path, dict[str, _ActionSig]] = {}
        unit_structs: dict[Path, dict[str, ir.IRCStruct]] = {}
        unit_unions: dict[Path, dict[str, ir.IRCUnion]] = {}
        unit_records: dict[Path, dict[str, ir.IRRecord]] = {}
        unit_choices: dict[Path, dict[str, ir.IRChoice]] = {}
        unit_rec_methods: dict[Path, dict[str, dict[str, _ActionSig]]] = {}
        unit_contracts: dict[Path, dict[str, ast.ContractDecl]] = {}
        unit_rec_contracts: dict[Path, dict[str, set[str]]] = {}
        unit_gen_records: dict[Path, dict[str, tuple[ast.RecordDecl, str, CoreMode]]] = {}
        unit_gen_choices: dict[Path, dict[str, tuple[ast.ChoiceDecl, str, CoreMode]]] = {}
        unit_gen_actions: dict[Path, dict[str, tuple[ast.ActionDecl, str, CoreMode]]] = {}
        root_entry: str | None = None
        root_mode = units[-1].program.mode
        self._pending_monomorphs = []
        self._monomorph_actions_seen = set()
        self._synthesized_closures = []

        for unit_idx, unit in enumerate(units):
            self._mode = unit.program.mode
            self._structs = {}
            self._unions = {}
            self._records = {}
            self._choices = {}
            self._variant_lookup = {}
            self._record_methods = {}
            self._contracts = {}
            self._record_contracts = {}
            self._generic_records = {}
            self._generic_choices = {}
            self._generic_actions = {}
            self._generic_choice_origins = {}
            self._type_env = {}
            self._actions = {}
            self._aliased_actions = {}
            self._external_libs = {}
            self._aliased_records = {}
            self._aliased_choices = {}

            # Bind imported symbols from already-processed dependencies
            for dep_path, alias in unit.imports:
                dep_actions = unit_exports.get(dep_path, {})
                dep_recs = unit_records.get(dep_path, {})
                dep_choices = unit_choices.get(dep_path, {})
                dep_rmethods = unit_rec_methods.get(dep_path, {})
                if alias is not None:
                    self._aliased_actions[alias] = dict(dep_actions)
                    self._aliased_records[alias] = dict(dep_recs)
                    self._aliased_choices[alias] = dict(dep_choices)
                else:
                    self._actions.update(dep_actions)
                    self._records.update(dep_recs)
                    self._choices.update(dep_choices)
                    for ch in dep_choices.values():
                        for v in ch.variants:
                            self._variant_lookup[v.name] = (ch, v)
                self._record_methods.update(dep_rmethods)
                self._contracts.update(unit_contracts.get(dep_path, {}))
                self._record_contracts.update(unit_rec_contracts.get(dep_path, {}))
                self._generic_records.update(unit_gen_records.get(dep_path, {}))
                self._generic_choices.update(unit_gen_choices.get(dep_path, {}))
                self._generic_actions.update(unit_gen_actions.get(dep_path, {}))
                if self._mode == CoreMode.LOW:
                    self._structs.update(unit_structs.get(dep_path, {}))
                    self._unions.update(unit_unions.get(dep_path, {}))

            actions: list[ast.ActionDecl] = []
            records: list[ast.RecordDecl] = []
            choices: list[ast.ChoiceDecl] = []
            contracts: list[ast.ContractDecl] = []
            tests: list[ast.TestDecl] = []
            top_stmts: list[ast.Stmt] = []
            for item in unit.program.items:
                if isinstance(item, ast.ImportStmt):
                    continue
                if isinstance(item, ast.ImportExternalLibStmt):
                    self._external_libs[item.alias] = (item.lang, item.target)
                    continue
                if isinstance(item, ast.IncludeStmt):
                    self._require_low("Include", item.span)
                    inc_entry = (item.header, item.is_system)
                    if inc_entry not in self._includes:
                        self._includes.append(inc_entry)
                    continue
                if isinstance(item, ast.CInlineStmt):
                    self._require_low("CInline", item.span)
                    self._c_preludes.append(item.code)
                    continue
                if isinstance(item, (ast.CStructDecl, ast.CUnionDecl)):
                    self._require_low(type(item).__name__[:-4], item.span)
                    self._register_c_layout(item)
                elif isinstance(item, ast.ContractDecl):
                    contracts.append(item)
                elif isinstance(item, ast.TestDecl):
                    tests.append(item)
                elif isinstance(item, ast.RecordDecl):
                    records.append(item)
                elif isinstance(item, ast.ChoiceDecl):
                    choices.append(item)
                elif isinstance(item, ast.ActionDecl):
                    actions.append(item)
                else:
                    top_stmts.append(item)

            prefix = "" if unit.is_root else f"mod_{unit_idx}_"
            for c_decl in contracts:
                self._register_contract_decl(c_decl)

            concrete_records: list[ast.RecordDecl] = []
            for rec in records:
                if rec.type_params:
                    if rec.name in self._generic_records or rec.name in self._records:
                        raise TypeCheckError(f"Duplicate type declaration '{rec.name}'", rec.span)
                    self._generic_records[rec.name] = (rec, prefix, self._mode)
                else:
                    self._register_record_decl(rec)
                    concrete_records.append(rec)

            for ch in choices:
                if ch.type_params:
                    if ch.name in self._generic_choices or ch.name in self._choices:
                        raise TypeCheckError(f"Duplicate type declaration '{ch.name}'", ch.span)
                    self._generic_choices[ch.name] = (ch, prefix, self._mode)
                else:
                    self._register_choice_decl(ch)

            local_exports: dict[str, _ActionSig] = {}
            concrete_actions: list[ast.ActionDecl] = []
            for act in actions:
                if act.type_params:
                    self._generic_actions[act.name] = (act, prefix, self._mode)
                else:
                    sig = self._register_action_sig(act, mangled_name=f"{prefix}{act.name}")
                    local_exports[act.name] = sig
                    concrete_actions.append(act)

            for rec in concrete_records:
                ir_rec = self._records[rec.name]
                m_sigs: dict[str, _ActionSig] = {}
                for m_act in rec.methods:
                    m_sig = self._register_record_method_sig(rec.name, ir_rec, m_act, mangled_name=f"{prefix}{rec.name}__{m_act.name}")
                    m_sigs[m_act.name] = m_sig
                self._record_methods[rec.name] = m_sigs
                self._verify_record_contracts(rec, ir_rec, m_sigs)

            for act in concrete_actions:
                sig = local_exports[act.name]
                all_functions.append(self._lower_action(act, sig))

            for rec in concrete_records:
                m_sigs = self._record_methods[rec.name]
                for m_act in rec.methods:
                    all_functions.append(self._lower_action(m_act, m_sigs[m_act.name]))

            if top_stmts and unit.is_root:
                synth_name = "__core_main"
                synth_act = ast.ActionDecl(
                    span=unit.program.span,
                    name=synth_name,
                    params=(),
                    return_type=None,
                    body=tuple(top_stmts),
                )
                synth_sig = _ActionSig(
                    name=synth_name,
                    mangled_name=synth_name,
                    params=(),
                    return_type=ir.IRVoid(),
                    origin_mode=self._mode,
                )
                all_functions.append(self._lower_action(synth_act, synth_sig))

            if unit.is_root and tests:
                for t_idx, t_decl in enumerate(tests):
                    t_fn_name = f"__core_test_{t_idx}"
                    t_act = ast.ActionDecl(
                        span=t_decl.span,
                        name=t_fn_name,
                        params=(),
                        return_type=None,
                        body=t_decl.body,
                    )
                    t_sig = _ActionSig(
                        name=t_fn_name,
                        mangled_name=t_fn_name,
                        params=(),
                        return_type=ir.IRVoid(),
                        origin_mode=self._mode,
                    )
                    all_functions.append(self._lower_action(t_act, t_sig))
                    test_names.append(t_decl.name)

            while self._pending_monomorphs:
                m_act, m_sig, m_env, m_mode = self._pending_monomorphs.pop(0)
                prev_env = self._type_env
                prev_mode = self._mode
                self._type_env = m_env
                self._mode = m_mode
                try:
                    all_functions.append(self._lower_action(m_act, m_sig))
                finally:
                    self._type_env = prev_env
                    self._mode = prev_mode

            if unit.is_root:
                if test_mode and test_names:
                    all_functions.append(self._build_test_runner_fn(len(test_names), unit.program.span, root_mode))
                    root_entry = "__core_test_runner"
                elif "Main" in local_exports:
                    root_entry = "Main"
                elif top_stmts:
                    root_entry = "__core_main"
                elif concrete_actions:
                    root_entry = local_exports[concrete_actions[0].name].mangled_name

            unit_exports[unit.path] = local_exports
            unit_structs[unit.path] = dict(self._structs)
            unit_unions[unit.path] = dict(self._unions)
            unit_records[unit.path] = dict(self._records)
            unit_choices[unit.path] = dict(self._choices)
            unit_rec_methods[unit.path] = dict(self._record_methods)
            unit_contracts[unit.path] = dict(self._contracts)
            unit_rec_contracts[unit.path] = dict(self._record_contracts)
            unit_gen_records[unit.path] = dict(self._generic_records)
            unit_gen_choices[unit.path] = dict(self._generic_choices)
            unit_gen_actions[unit.path] = dict(self._generic_actions)
            all_structs.update(self._structs)
            all_unions.update(self._unions)

        all_functions.extend(self._synthesized_closures)
        self._synthesized_closures = []

        return ir.IRModule(
            mode=root_mode,
            functions=all_functions,
            structs=all_structs,
            unions=all_unions,
            string_pool=list(self._string_pool),
            entry_function=root_entry,
            test_names=test_names,
            includes=list(self._includes),
            c_preludes=list(self._c_preludes),
            dyn_vtables=list(self._dyn_vtables),
        )

    def _register_c_layout(self, decl: ast.CStructDecl | ast.CUnionDecl) -> None:
        if decl.name in self._structs or decl.name in self._unions:
            raise TypeCheckError(f"Duplicate C layout declaration '{decl.name}'", decl.span)
        raw_fields: list[tuple[str, ir.IRType]] = []
        seen: set[str] = set()
        for field in decl.fields:
            if field.name in seen:
                raise TypeCheckError(f"Duplicate field '{field.name}' in '{decl.name}'", field.span)
            seen.add(field.name)
            f_type = self._resolve_type(field.type_node)
            raw_fields.append((field.name, f_type))
        if isinstance(decl, ast.CStructDecl):
            self._structs[decl.name] = ir.build_cstruct_type(decl.name, raw_fields)
        else:
            self._unions[decl.name] = ir.build_cunion_type(decl.name, raw_fields)

    def _register_action_sig(self, act: ast.ActionDecl, *, mangled_name: str) -> _ActionSig:
        params: list[tuple[str, ir.IRType]] = []
        for p in act.params:
            p_type = self._resolve_type(p.type_node)
            params.append((p.name, p_type))
        ret_type: ir.IRType = ir.IRVoid()
        if act.return_type is not None:
            ret_type = self._resolve_type(act.return_type)
        sig = _ActionSig(
            name=act.name,
            mangled_name=mangled_name,
            params=tuple(params),
            return_type=ret_type,
            origin_mode=self._mode,
        )
        if act.is_async:
            self._async_actions[act.name] = ret_type
        self._actions[act.name] = sig
        return sig

    def _register_record_decl(self, decl: ast.RecordDecl) -> None:
        if decl.name in self._records or decl.name in self._choices:
            raise TypeCheckError(f"Duplicate type declaration '{decl.name}'", decl.span)
        fields: list[tuple[str, ir.IRType]] = []
        seen: set[str] = set()
        for f in decl.fields:
            if f.name in seen:
                raise TypeCheckError(f"Duplicate field '{f.name}' in Record '{decl.name}'", f.span)
            seen.add(f.name)
            fields.append((f.name, self._resolve_type(f.type_node)))
        self._records[decl.name] = ir.IRRecord(name=decl.name, fields=tuple(fields))

    def _register_record_method_sig(
        self,
        rec_name: str,
        ir_rec: ir.IRRecord,
        act: ast.ActionDecl,
        *,
        mangled_name: str,
    ) -> _ActionSig:
        params: list[tuple[str, ir.IRType]] = [("Self", ir_rec)]
        for p in act.params:
            params.append((p.name, self._resolve_type(p.type_node)))
        ret_type: ir.IRType = ir.IRVoid()
        if act.return_type is not None:
            ret_type = self._resolve_type(act.return_type)
        return _ActionSig(
            name=f"{rec_name}.{act.name}",
            mangled_name=mangled_name,
            params=tuple(params),
            return_type=ret_type,
            origin_mode=self._mode,
        )

    def _register_choice_decl(self, decl: ast.ChoiceDecl) -> None:
        if decl.name in self._choices or decl.name in self._records:
            raise TypeCheckError(f"Duplicate type declaration '{decl.name}'", decl.span)
        ir_variants: list[ir.IRChoiceVariant] = []
        seen_v: set[str] = set()
        for tag, var in enumerate(decl.variants):
            if var.name in seen_v:
                raise TypeCheckError(f"Duplicate variant '{var.name}' in Choice '{decl.name}'", var.span)
            seen_v.add(var.name)
            v_fields: list[tuple[str, ir.IRType]] = []
            for f in var.fields:
                v_fields.append((f.name, self._resolve_type(f.type_node)))
            ir_variants.append(ir.IRChoiceVariant(name=var.name, tag=tag, fields=tuple(v_fields)))
        ir_choice = ir.IRChoice(name=decl.name, variants=tuple(ir_variants))
        self._choices[decl.name] = ir_choice
        for ir_v in ir_variants:
            self._variant_lookup[ir_v.name] = (ir_choice, ir_v)

    def _register_contract_decl(self, decl: ast.ContractDecl) -> None:
        if decl.name in self._contracts:
            raise TypeCheckError(f"Duplicate Contract declaration '{decl.name}'", decl.span)
        self._contracts[decl.name] = decl

    def _verify_record_contracts(
        self,
        decl: ast.RecordDecl,
        ir_rec: ir.IRRecord,
        m_sigs: dict[str, _ActionSig],
    ) -> None:
        if not decl.contracts:
            return
        impl_set = self._record_contracts.setdefault(ir_rec.name, set())
        for c_name in decl.contracts:
            c_decl = self._contracts.get(c_name)
            if c_decl is None:
                raise TypeCheckError(f"Unknown Contract '{c_name}' on Record '{decl.name}'", decl.span)
            for cm in c_decl.methods:
                m_sig = m_sigs.get(cm.name)
                if m_sig is None:
                    raise TypeCheckError(
                        f"Record '{decl.name}' does not implement method '{cm.name}' required by Contract '{c_name}'",
                        decl.span,
                    )
                if len(m_sig.params) - 1 != len(cm.params):
                    raise TypeCheckError(
                        f"Method '{decl.name}.{cm.name}' has {len(m_sig.params) - 1} param(s), Contract '{c_name}' expects {len(cm.params)}",
                        decl.span,
                    )
                for idx_p, ((_pn, pt), cp) in enumerate(zip(m_sig.params[1:], cm.params, strict=True)):
                    exp_pt = self._resolve_type(cp.type_node)
                    if not self._types_compatible(exp_pt, pt):
                        raise TypeCheckError(
                            f"Method '{decl.name}.{cm.name}' param {idx_p + 1} expects '{exp_pt.name}', got '{pt.name}'",
                            decl.span,
                        )
                exp_ret = self._resolve_type(cm.return_type) if cm.return_type is not None else ir.IRVoid()
                if not self._types_compatible(exp_ret, m_sig.return_type):
                    raise TypeCheckError(
                        f"Method '{decl.name}.{cm.name}' return type '{m_sig.return_type.name}' does not match Contract '{c_name}' ('{exp_ret.name}')",
                        decl.span,
                    )
            impl_set.add(c_name)

    def _mangle_type(self, t: ir.IRType) -> str:
        if isinstance(t, ir.IRList):
            return f"List_{self._mangle_type(t.elem_type)}"
        if isinstance(t, ir.IRMap):
            return f"Map_{self._mangle_type(t.key_type)}_{self._mangle_type(t.value_type)}"
        if isinstance(t, ir.IRArray):
            return f"Arr_{self._mangle_type(t.elem_type)}_{t.length}"
        if isinstance(t, ir.IROption):
            return f"Opt_{self._mangle_type(t.inner)}"
        if isinstance(t, ir.IRResult):
            return f"Res_{self._mangle_type(t.ok_type)}_{self._mangle_type(t.err_type)}"
        if isinstance(t, ir.IRMutex):
            return f"Mut_{self._mangle_type(t.inner)}"
        if isinstance(t, ir.IRChannel):
            return f"Chan_{self._mangle_type(t.inner)}"
        if isinstance(t, ir.IRFn):
            ps = "_".join(self._mangle_type(p) for p in t.param_types)
            return f"Fn_{ps}_R_{self._mangle_type(t.return_type)}"
        if isinstance(t, ir.IRPointer):
            mut = "mut_" if t.mutable else ""
            return f"Ptr_{mut}{self._mangle_type(t.pointee)}"
        return "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in t.name)

    def _check_type_param_bounds(
        self,
        type_params: tuple[ast.TypeParam, ...],
        concrete_args: tuple[ir.IRType, ...],
        span: SourceSpan,
    ) -> None:
        for tp, arg_t in zip(type_params, concrete_args, strict=True):
            for bound in tp.bounds:
                if bound not in self._contracts:
                    raise TypeCheckError(f"Unknown Contract bound '{bound}' on type parameter '{tp.name}'", span)
                if not (isinstance(arg_t, ir.IRRecord) and bound in self._record_contracts.get(arg_t.name, set())):
                    raise TypeCheckError(
                        f"Type '{arg_t.name}' does not satisfy Contract bound '{bound}' for '{tp.name}'",
                        span,
                    )

    def _unify_type(
        self,
        param_node: ast.TypeNode,
        actual: ir.IRType,
        tp_names: set[str],
        bindings: dict[str, ir.IRType],
        span: SourceSpan,
    ) -> None:
        if isinstance(param_node, ast.NamedType) and param_node.name in tp_names:
            if param_node.name in bindings:
                if not self._types_compatible(bindings[param_node.name], actual):
                    raise TypeCheckError(
                        f"Conflicting inferred types for '{param_node.name}': '{bindings[param_node.name].name}' vs '{actual.name}'",
                        span,
                    )
            else:
                bindings[param_node.name] = actual
            return
        if isinstance(param_node, ast.ListType) and isinstance(actual, ir.IRList):
            self._unify_type(param_node.elem_type, actual.elem_type, tp_names, bindings, span)
        elif isinstance(param_node, ast.MapType) and isinstance(actual, ir.IRMap):
            self._unify_type(param_node.key_type, actual.key_type, tp_names, bindings, span)
            self._unify_type(param_node.value_type, actual.value_type, tp_names, bindings, span)
        elif isinstance(param_node, ast.ArrayType) and isinstance(actual, ir.IRArray):
            self._unify_type(param_node.elem_type, actual.elem_type, tp_names, bindings, span)
        elif isinstance(param_node, ast.OptionType) and isinstance(actual, ir.IROption):
            if not isinstance(actual.inner, ir.IRVoid):
                self._unify_type(param_node.inner, actual.inner, tp_names, bindings, span)
        elif isinstance(param_node, ast.ResultType) and isinstance(actual, ir.IRResult):
            if not isinstance(actual.ok_type, ir.IRVoid):
                self._unify_type(param_node.ok_type, actual.ok_type, tp_names, bindings, span)
            if not isinstance(actual.err_type, ir.IRVoid):
                self._unify_type(param_node.err_type, actual.err_type, tp_names, bindings, span)
        elif isinstance(param_node, ast.PointerType) and isinstance(actual, ir.IRPointer):
            self._unify_type(param_node.pointee, actual.pointee, tp_names, bindings, span)
        elif isinstance(param_node, ast.MutexType) and isinstance(actual, ir.IRMutex):
            self._unify_type(param_node.inner, actual.inner, tp_names, bindings, span)
        elif isinstance(param_node, ast.ChannelType) and isinstance(actual, ir.IRChannel):
            self._unify_type(param_node.inner, actual.inner, tp_names, bindings, span)
        elif isinstance(param_node, ast.FnType) and isinstance(actual, ir.IRFn):
            for pp, ap in zip(param_node.param_types, actual.param_types, strict=True):
                self._unify_type(pp, ap, tp_names, bindings, span)
            if param_node.return_type is not None:
                self._unify_type(param_node.return_type, actual.return_type, tp_names, bindings, span)

    def _instantiate_record(
        self,
        name: str,
        concrete_args: tuple[ir.IRType, ...],
        span: SourceSpan,
    ) -> ir.IRRecord:
        decl, prefix, origin_mode = self._generic_records[name]
        if len(concrete_args) != len(decl.type_params):
            raise TypeCheckError(
                f"Generic Record '{name}' expects {len(decl.type_params)} type argument(s), got {len(concrete_args)}",
                span,
            )
        self._check_type_param_bounds(decl.type_params, concrete_args, span)
        mangled = f"{name}__{'__'.join(self._mangle_type(a) for a in concrete_args)}"
        if mangled in self._records:
            return self._records[mangled]

        prev_env = self._type_env
        prev_mode = self._mode
        new_env = dict(prev_env)
        for tp, arg_t in zip(decl.type_params, concrete_args, strict=True):
            new_env[tp.name] = arg_t
        self._type_env = new_env
        self._mode = origin_mode
        try:
            fields = [(f.name, self._resolve_type(f.type_node)) for f in decl.fields]
            ir_rec = ir.IRRecord(name=mangled, fields=tuple(fields))
            self._records[mangled] = ir_rec
            m_sigs: dict[str, _ActionSig] = {}
            for m_act in decl.methods:
                m_sig = self._register_record_method_sig(
                    mangled, ir_rec, m_act, mangled_name=f"{prefix}{mangled}__{m_act.name}"
                )
                m_sigs[m_act.name] = m_sig
                self._pending_monomorphs.append((m_act, m_sig, dict(new_env), origin_mode))
            self._record_methods[mangled] = m_sigs
            self._verify_record_contracts(decl, ir_rec, m_sigs)
            return ir_rec
        finally:
            self._type_env = prev_env
            self._mode = prev_mode

    def _instantiate_choice(
        self,
        name: str,
        concrete_args: tuple[ir.IRType, ...],
        span: SourceSpan,
    ) -> ir.IRChoice:
        decl, _prefix, origin_mode = self._generic_choices[name]
        if len(concrete_args) != len(decl.type_params):
            raise TypeCheckError(
                f"Generic Choice '{name}' expects {len(decl.type_params)} type argument(s), got {len(concrete_args)}",
                span,
            )
        self._check_type_param_bounds(decl.type_params, concrete_args, span)
        mangled = f"{name}__{'__'.join(self._mangle_type(a) for a in concrete_args)}"
        if mangled in self._choices:
            return self._choices[mangled]

        prev_env = self._type_env
        prev_mode = self._mode
        new_env = dict(prev_env)
        for tp, arg_t in zip(decl.type_params, concrete_args, strict=True):
            new_env[tp.name] = arg_t
        self._type_env = new_env
        self._mode = origin_mode
        try:
            ir_variants: list[ir.IRChoiceVariant] = []
            for tag, var in enumerate(decl.variants):
                v_fields = [(f.name, self._resolve_type(f.type_node)) for f in var.fields]
                ir_variants.append(ir.IRChoiceVariant(name=var.name, tag=tag, fields=tuple(v_fields)))
            ir_choice = ir.IRChoice(name=mangled, variants=tuple(ir_variants))
            self._choices[mangled] = ir_choice
            self._generic_choice_origins[mangled] = name
            return ir_choice
        finally:
            self._type_env = prev_env
            self._mode = prev_mode

    def _instantiate_action(
        self,
        name: str,
        concrete_args: tuple[ir.IRType, ...],
        span: SourceSpan,
    ) -> _ActionSig:
        decl, prefix, origin_mode = self._generic_actions[name]
        if len(concrete_args) != len(decl.type_params):
            raise TypeCheckError(
                f"Generic Action '{name}' expects {len(decl.type_params)} type argument(s), got {len(concrete_args)}",
                span,
            )
        self._check_type_param_bounds(decl.type_params, concrete_args, span)
        mangled = f"{prefix}{name}__{'__'.join(self._mangle_type(a) for a in concrete_args)}"
        if mangled in self._actions:
            return self._actions[mangled]

        prev_env = self._type_env
        prev_mode = self._mode
        new_env = dict(prev_env)
        for tp, arg_t in zip(decl.type_params, concrete_args, strict=True):
            new_env[tp.name] = arg_t
        self._type_env = new_env
        self._mode = origin_mode
        try:
            params = tuple((p.name, self._resolve_type(p.type_node)) for p in decl.params)
            ret_t = self._resolve_type(decl.return_type) if decl.return_type is not None else ir.IRVoid()
            sig = _ActionSig(
                name=name,
                mangled_name=mangled,
                params=params,
                return_type=ret_t,
                origin_mode=origin_mode,
            )
            self._actions[mangled] = sig
            if mangled not in self._monomorph_actions_seen:
                self._monomorph_actions_seen.add(mangled)
                self._pending_monomorphs.append((decl, sig, dict(new_env), origin_mode))
            return sig
        finally:
            self._type_env = prev_env
            self._mode = prev_mode

    def _build_test_runner_fn(self, num_tests: int, span: SourceSpan, mode: CoreMode) -> ir.IRFunction:
        self._instrs = []
        self._scopes = []
        self._scope_ids = []
        self._mode = mode
        self._enter_scope(span)
        idx_v = self._new_temp()
        self._instrs.append(
            ir.IRRuntimeCall(
                span=span,
                scope_id=self._current_scope_id,
                runtime_fn="core_rt_test_index",
                args=(),
                arg_types=(),
                dst=idx_v,
                return_type=ir.IRBox(),
            )
        )
        neg_one = self._new_temp()
        self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=neg_one, value=-1, ir_type=ir.IRBox()))
        is_all = self._new_temp()
        self._instrs.append(
            ir.IRCompare(span=span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_all, lhs=idx_v, rhs=neg_one, operand_type=ir.IRBox())
        )
        for i in range(num_tests):
            i_const = self._new_temp()
            is_i = self._new_temp()
            run_cond = self._new_temp()
            run_lbl = self._new_label(f"test_run_{i}")
            skip_lbl = self._new_label(f"test_skip_{i}")
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=i_const, value=i, ir_type=ir.IRBox()))
            self._instrs.append(
                ir.IRCompare(span=span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_i, lhs=idx_v, rhs=i_const, operand_type=ir.IRBox())
            )
            self._instrs.append(
                ir.IRLogicOp(span=span, scope_id=self._current_scope_id, op="Or", dst=run_cond, operands=(is_all, is_i))
            )
            self._instrs.append(
                ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=run_cond, true_label=run_lbl, false_label=skip_lbl)
            )
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=run_lbl))
            self._instrs.append(
                ir.IRCall(span=span, scope_id=self._current_scope_id, callee=f"__core_test_{i}", args=(), dst=None, return_type=ir.IRVoid())
            )
            self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=skip_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=skip_lbl))
        self._instrs.append(ir.IRReturn(span=span, scope_id=self._current_scope_id, value_var=None, return_type=ir.IRVoid()))
        self._exit_scope(span)
        return ir.IRFunction(
            name="__core_test_runner",
            params=(),
            return_type=ir.IRVoid(),
            mode=mode,
            instructions=list(self._instrs),
            span=span,
        )

    @staticmethod
    def _parse_unit_expr(unit_str: str) -> dict[str, int]:
        raw = unit_str.strip().lower()
        if not raw:
            return {}
        # Support "per km", "km/h", "km per h", "m*s", etc.
        parts: dict[str, int] = {}
        if raw.startswith("per "):
            num_str, den_str = "", raw[4:].strip()
        elif " per " in raw:
            num_str, den_str = raw.split(" per ", 1)
        elif "/" in raw:
            num_str, den_str = raw.split("/", 1)
        else:
            num_str, den_str = raw, ""
        for tok in num_str.replace("*", " ").split():
            if tok:
                parts[tok] = parts.get(tok, 0) + 1
        for tok in den_str.replace("*", " ").split():
            if tok:
                parts[tok] = parts.get(tok, 0) - 1
        return {k: v for k, v in parts.items() if v != 0}

    @staticmethod
    def _format_unit(unit: dict[str, int]) -> str:
        if not unit:
            return "unitless"
        num = [k if v == 1 else f"{k}^{v}" for k, v in sorted(unit.items()) if v > 0]
        den = [k if v == -1 else f"{k}^{-v}" for k, v in sorted(unit.items()) if v < 0]
        if num and den:
            return f"{'*'.join(num)}/{'*'.join(den)}"
        if num:
            return "*".join(num)
        return f"per {'*'.join(den)}"

    @classmethod
    def _combine_units(
        cls,
        op: str,
        u_l: dict[str, int],
        u_r: dict[str, int],
        span: SourceSpan,
    ) -> dict[str, int]:
        if op == "*":
            res = dict(u_l)
            for k, v in u_r.items():
                res[k] = res.get(k, 0) + v
            return {k: v for k, v in res.items() if v != 0}
        if op == "/":
            res = dict(u_l)
            for k, v in u_r.items():
                res[k] = res.get(k, 0) - v
            return {k: v for k, v in res.items() if v != 0}
        if op in ("+", "-"):
            if u_l and u_r and u_l != u_r:
                raise TypeCheckError(
                    f"Incompatible units for '{op}': '{cls._format_unit(u_l)}' vs '{cls._format_unit(u_r)}'",
                    span,
                )
            return dict(u_l or u_r)
        return {}

    def _lower_action(self, act: ast.ActionDecl, sig: _ActionSig) -> ir.IRFunction:
        if act.is_export:
            self._require_low("Export Action", act.span)
        if act.is_constructor:
            self._require_low("Constructor Action", act.span)
        self._instrs = []
        self._scopes = []
        self._scope_ids = []
        self._expr_units = {}
        prev_ret = self._current_return_type
        self._current_return_type = sig.return_type

        self._enter_scope(act.span)
        for p_name, p_type in sig.params:
            self._declare_var(p_name, p_type, act.span)

        for stmt in act.body:
            self._lower_stmt(stmt)

        self._exit_scope(act.span)
        self._current_return_type = prev_ret

        return ir.IRFunction(
            name=sig.mangled_name,
            params=sig.params,
            return_type=sig.return_type,
            mode=self._mode,
            instructions=list(self._instrs),
            span=act.span,
            is_export=act.is_export,
            is_constructor=act.is_constructor,
            is_async=act.is_async,
            section=act.section,
        )

    # ------------------------------------------------------------------
    # Statements
    # ------------------------------------------------------------------

    def _lower_stmt(self, stmt: ast.Stmt) -> None:
        match stmt:
            case ast.VarDecl():
                self._lower_var_decl(stmt)
            case ast.NaturalBind():
                self._lower_natural_bind(stmt)
            case ast.Assign():
                self._lower_assign(stmt)
            case ast.FieldAssign():
                self._lower_field_assign(stmt)
            case ast.IndexAssign():
                self._lower_index_assign(stmt)
            case ast.DerefAssign():
                self._lower_deref_assign(stmt)
            case ast.CInlineStmt():
                self._require_low("CInline", stmt.span)
                self._instrs.append(ir.IRCInlineStmt(span=stmt.span, scope_id=self._current_scope_id, code=stmt.code))
            case ast.VolatileWrite():
                self._require_low("VolatileWrite", stmt.span)
                pv, pt = self._lower_expr(stmt.pointer)
                if not isinstance(pt, ir.IRPointer):
                    raise TypeCheckError(f"VolatileWrite expects Pointer<T>, got '{pt.name}'", stmt.pointer.span)
                vv, vt = self._lower_expr(stmt.value, expected_type=pt.pointee)
                val_t = vt if isinstance(pt.pointee, ir.IRVoid) else pt.pointee
                self._instrs.append(
                    ir.IRVolatileStore(span=stmt.span, scope_id=self._current_scope_id, ptr_var=pv, src_var=vv, value_type=val_t)
                )
            case ast.FreeStmt():
                self._lower_free(stmt)
            case ast.IfStmt():
                self._lower_if(stmt)
            case ast.LoopTimesStmt():
                self._lower_loop_times(stmt)
            case ast.WhileStmt():
                self._lower_while(stmt)
            case ast.ForInStmt():
                self._lower_for_in(stmt)
            case ast.BreakStmt():
                self._lower_break_or_continue(is_break=True, span=stmt.span)
            case ast.ContinueStmt():
                self._lower_break_or_continue(is_break=False, span=stmt.span)
            case ast.PassStmt():
                pass
            case ast.MatchStmt():
                self._lower_match(stmt)
            case ast.ReturnStmt():
                self._lower_return(stmt)
            case ast.ExprStmt():
                self._lower_expr(stmt.expr)
            case ast.AssertStmt():
                cv, ct = self._lower_expr(stmt.condition)
                if not isinstance(ct, ir.IRTruth):
                    raise TypeCheckError(f"Assert condition must be Truth, got '{ct.name}'", stmt.condition.span)
                if stmt.message is not None:
                    mv, mt = self._lower_expr(stmt.message)
                    if not isinstance(mt, ir.IRText):
                        raise TypeCheckError("Assert message must be Text", stmt.message.span)
                else:
                    msg = "assertion failed"
                    self._intern_string(msg)
                    mv = self._new_temp()
                    self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=mv, value=msg, ir_type=ir.IRText()))
                self._instrs.append(
                    ir.IRRuntimeCall(span=stmt.span, scope_id=self._current_scope_id, runtime_fn="core_rt_assert", args=(cv, mv), arg_types=(ir.IRTruth(), ir.IRText()), dst=None, return_type=ir.IRVoid())
                )
            case ast.AssertEqualStmt():
                lv, lt = self._lower_expr(stmt.actual)
                rv, rt = self._lower_expr(stmt.expected, expected_type=lt)
                if not self._types_compatible(lt, rt):
                    raise TypeCheckError(f"AssertEqual type mismatch: '{lt.name}' vs '{rt.name}'", stmt.span)
                eq_v = self._new_temp()
                self._instrs.append(
                    ir.IRCompare(span=stmt.span, scope_id=self._current_scope_id, op="Is Equal To", dst=eq_v, lhs=lv, rhs=rv, operand_type=lt)
                )
                l_txt = self._new_temp()
                r_txt = self._new_temp()
                self._instrs.append(ir.IRConvert(span=stmt.span, scope_id=self._current_scope_id, dst=l_txt, src=lv, src_type=lt, dst_type=ir.IRText()))
                self._instrs.append(ir.IRConvert(span=stmt.span, scope_id=self._current_scope_id, dst=r_txt, src=rv, src_type=rt, dst_type=ir.IRText()))
                msg_p1 = "AssertEqual failed: "
                msg_p2 = " != "
                self._intern_string(msg_p1)
                self._intern_string(msg_p2)
                c1 = self._new_temp()
                c2 = self._new_temp()
                c3 = self._new_temp()
                c4 = self._new_temp()
                c5 = self._new_temp()
                self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=c1, value=msg_p1, ir_type=ir.IRText()))
                self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=c2, value=msg_p2, ir_type=ir.IRText()))
                self._instrs.append(ir.IRTextConcat(span=stmt.span, scope_id=self._current_scope_id, dst=c3, lhs=c1, rhs=l_txt))
                self._instrs.append(ir.IRTextConcat(span=stmt.span, scope_id=self._current_scope_id, dst=c4, lhs=c3, rhs=c2))
                self._instrs.append(ir.IRTextConcat(span=stmt.span, scope_id=self._current_scope_id, dst=c5, lhs=c4, rhs=r_txt))
                self._instrs.append(
                    ir.IRRuntimeCall(span=stmt.span, scope_id=self._current_scope_id, runtime_fn="core_rt_assert", args=(eq_v, c5), arg_types=(ir.IRTruth(), ir.IRText()), dst=None, return_type=ir.IRVoid())
                )
            case ast.CStructDecl() | ast.CUnionDecl():
                self._require_low(type(stmt).__name__[:-4], stmt.span)
                self._register_c_layout(stmt)
            case ast.StartWorkerStmt():
                self._lower_start_worker(stmt)
            case ast.JoinWorkerStmt():
                self._require_low("Join", stmt.span)
                self._instrs.append(
                    ir.IRJoinWorker(span=stmt.span, scope_id=self._current_scope_id, worker_id=stmt.worker_id)
                )
            case ast.InlineAsmStmt():
                self._require_low("Insert", stmt.span)
                self._instrs.append(
                    ir.IRInlineAsm(
                        span=stmt.span,
                        scope_id=self._current_scope_id,
                        template=stmt.template,
                        declared_clobbers=stmt.declared_clobbers,
                    )
                )
            case ast.CallExternalStmt():
                self._lower_call_external(stmt)
            case _:
                raise TypeCheckError(f"Unsupported statement {type(stmt).__name__}", stmt.span)

    def _lower_var_decl(self, stmt: ast.VarDecl) -> None:
        if stmt.type_node is None:
            if stmt.initializer is None:
                raise TypeCheckError(f"Inferred variable '{stmt.name}' requires an initializer", stmt.span)
            rhs_var, rhs_type = self._lower_expr(stmt.initializer)
            self._declare_var(stmt.name, rhs_type, stmt.span)
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.name, src=rhs_var, ir_type=rhs_type)
            )
            return

        var_type = self._resolve_type(stmt.type_node)
        self._declare_var(stmt.name, var_type, stmt.span)

        if stmt.initializer is None:
            if not isinstance(var_type, (ir.IRCStruct, ir.IRCUnion)):
                raise TypeCheckError(f"Variable '{stmt.name}' of type '{var_type.name}' requires an initializer", stmt.span)
            return

        if isinstance(stmt.initializer, ast.AddressOf):
            self._require_low("AddressOfMut" if stmt.initializer.mutable else "AddressOf", stmt.initializer.span)
            if not isinstance(var_type, ir.IRPointer):
                raise TypeCheckError(f"Cannot assign address to non-pointer '{stmt.name}'", stmt.span)
            target_sym = self._require_var(stmt.initializer.target, stmt.initializer.span)
            expected_ptr = ir.IRPointer(pointee=target_sym.ir_type, mutable=stmt.initializer.mutable)
            if not self._types_compatible(var_type, expected_ptr):
                raise TypeCheckError(
                    f"Pointer type mismatch: expected Pointer<{var_type.pointee.name}>, got AddressOf({target_sym.ir_type.name})",
                    stmt.span,
                )
            self._instrs.append(
                ir.IRBorrow(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    dst_ptr=stmt.name,
                    target_var=target_sym.name,
                    mutable=stmt.initializer.mutable,
                )
            )
            return

        if isinstance(stmt.initializer, ast.AllocateExpr):
            self._require_low("AllocateArray" if stmt.initializer.count else "Allocate", stmt.initializer.span)
            if not isinstance(var_type, ir.IRPointer):
                raise TypeCheckError(f"Allocation result must be assigned to Pointer<...>, not '{var_type.name}'", stmt.span)
            elem_type = self._resolve_type(stmt.initializer.elem_type)
            alloc_ptr = ir.IRPointer(pointee=elem_type, mutable=True)
            if not self._types_compatible(var_type, alloc_ptr):
                raise TypeCheckError(
                    f"Allocation type mismatch: expected '{var_type.pointee.name}', got '{elem_type.name}'",
                    stmt.span,
                )
            count_var: str | None = None
            if stmt.initializer.count is not None:
                c_var, c_type = self._lower_expr(stmt.initializer.count)
                if not _is_int_type(c_type):
                    raise TypeCheckError("AllocateArray count must be an integer", stmt.initializer.count.span)
                count_var = c_var
            self._instrs.append(
                ir.IRHeapAlloc(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    dst_ptr=stmt.name,
                    elem_type=elem_type,
                    count_var=count_var,
                )
            )
            return

        if isinstance(stmt.initializer, ast.ListLit) and isinstance(var_type, (ir.IRList, ir.IRArray)):
            rhs_var, rhs_type = self._lower_list_lit(stmt.initializer, expected_type=var_type)
        elif isinstance(stmt.initializer, ast.MapLit) and isinstance(var_type, ir.IRMap):
            rhs_var, rhs_type = self._lower_map_lit(stmt.initializer, expected_type=var_type)
        else:
            rhs_var, rhs_type = self._lower_expr(stmt.initializer, expected_type=var_type)

        if not self._types_compatible(var_type, rhs_type):
            raise TypeCheckError(
                f"Cannot initialize '{stmt.name}' ({var_type.name}) with '{rhs_type.name}'",
                stmt.span,
            )
        if isinstance(var_type, ir.IRPointer):
            self._instrs.append(
                ir.IRPtrCopy(span=stmt.span, scope_id=self._current_scope_id, dst_ptr=stmt.name, src_ptr=rhs_var)
            )
        elif isinstance(var_type, ir.IRDyn) and isinstance(rhs_type, ir.IRRecord):
            dyn_v = self._box_to_dyn(rhs_var, rhs_type, var_type, stmt.span)
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.name, src=dyn_v, ir_type=var_type)
            )
        else:
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.name, src=rhs_var, ir_type=var_type)
            )
        if rhs_var in self._expr_units:
            self._expr_units[stmt.name] = dict(self._expr_units[rhs_var])

    def _lower_natural_bind(self, stmt: ast.NaturalBind) -> None:
        existing = self._lookup_var(stmt.name, stmt.span)
        rhs_var, rhs_type = self._lower_expr(
            stmt.value,
            expected_type=existing.ir_type if existing is not None else None,
        )
        if existing is None:
            self._declare_var(stmt.name, rhs_type, stmt.span)
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.name, src=rhs_var, ir_type=rhs_type)
            )
        else:
            if isinstance(existing.ir_type, ir.IRFloat) and _is_int_type(rhs_type):
                conv_v = self._new_temp()
                self._instrs.append(
                    ir.IRConvert(
                        span=stmt.span,
                        scope_id=self._current_scope_id,
                        dst=conv_v,
                        src=rhs_var,
                        src_type=rhs_type,
                        dst_type=ir.IRFloat(),
                    )
                )
                rhs_var = conv_v
                rhs_type = ir.IRFloat()
            elif not self._types_compatible(existing.ir_type, rhs_type):
                raise TypeCheckError(
                    f"Cannot bind '{stmt.name}' ({existing.ir_type.name}) to '{rhs_type.name}'",
                    stmt.span,
                )
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.name, src=rhs_var, ir_type=existing.ir_type)
            )
        if rhs_var in self._expr_units:
            self._expr_units[stmt.name] = dict(self._expr_units[rhs_var])
        else:
            self._expr_units.pop(stmt.name, None)

    def _lower_assign(self, stmt: ast.Assign) -> None:
        sym = self._require_var(stmt.target, stmt.span)
        if isinstance(stmt.value, ast.AddressOf):
            self._require_low("AddressOf", stmt.value.span)
            if not isinstance(sym.ir_type, ir.IRPointer):
                raise TypeCheckError(f"Cannot assign address to non-pointer '{stmt.target}'", stmt.span)
            target_sym = self._require_var(stmt.value.target, stmt.value.span)
            expected_ptr = ir.IRPointer(pointee=target_sym.ir_type, mutable=stmt.value.mutable)
            if not self._types_compatible(sym.ir_type, expected_ptr):
                raise TypeCheckError("Pointer type mismatch in assignment", stmt.span)
            self._instrs.append(
                ir.IRBorrow(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    dst_ptr=sym.name,
                    target_var=target_sym.name,
                    mutable=stmt.value.mutable,
                )
            )
            return

        if isinstance(stmt.value, ast.AllocateExpr):
            self._require_low("AllocateArray" if stmt.value.count else "Allocate", stmt.value.span)
            if not isinstance(sym.ir_type, ir.IRPointer):
                raise TypeCheckError(f"Allocation result must be assigned to Pointer<...>, not '{sym.ir_type.name}'", stmt.span)
            elem_type = self._resolve_type(stmt.value.elem_type)
            alloc_ptr = ir.IRPointer(pointee=elem_type, mutable=True)
            if not self._types_compatible(sym.ir_type, alloc_ptr):
                raise TypeCheckError(
                    f"Allocation type mismatch: expected '{sym.ir_type.pointee.name}', got '{elem_type.name}'",
                    stmt.span,
                )
            count_var: str | None = None
            if stmt.value.count is not None:
                c_var, c_type = self._lower_expr(stmt.value.count)
                if not _is_int_type(c_type):
                    raise TypeCheckError("AllocateArray count must be an integer", stmt.value.count.span)
                count_var = c_var
            self._instrs.append(
                ir.IRHeapAlloc(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    dst_ptr=sym.name,
                    elem_type=elem_type,
                    count_var=count_var,
                )
            )
            return

        if isinstance(stmt.value, ast.ListLit) and isinstance(sym.ir_type, (ir.IRList, ir.IRArray)):
            rhs_var, rhs_type = self._lower_list_lit(stmt.value, expected_type=sym.ir_type)
        elif isinstance(stmt.value, ast.MapLit) and isinstance(sym.ir_type, ir.IRMap):
            rhs_var, rhs_type = self._lower_map_lit(stmt.value, expected_type=sym.ir_type)
        else:
            rhs_var, rhs_type = self._lower_expr(stmt.value, expected_type=sym.ir_type)

        if not self._types_compatible(sym.ir_type, rhs_type):
            raise TypeCheckError(
                f"Cannot assign '{rhs_type.name}' to '{sym.name}' ({sym.ir_type.name})",
                stmt.span,
            )
        if isinstance(sym.ir_type, ir.IRPointer):
            self._instrs.append(
                ir.IRPtrCopy(span=stmt.span, scope_id=self._current_scope_id, dst_ptr=sym.name, src_ptr=rhs_var)
            )
        else:
            self._instrs.append(
                ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=sym.name, src=rhs_var, ir_type=sym.ir_type)
            )

    def _lower_field_assign(self, stmt: ast.FieldAssign) -> None:
        sym = self._require_var(stmt.target, stmt.span)
        if isinstance(sym.ir_type, ir.IRRecord):
            field_idx = -1
            field_type: ir.IRType | None = None
            for idx, (fn, ft) in enumerate(sym.ir_type.fields):
                if fn == stmt.field_name:
                    field_idx = idx
                    field_type = ft
                    break
            if field_type is None:
                raise TypeCheckError(f"Record '{sym.ir_type.name}' has no field '{stmt.field_name}'", stmt.span)
            rhs_var, rhs_type = self._lower_expr(stmt.value, expected_type=field_type)
            if not self._types_compatible(field_type, rhs_type):
                raise TypeCheckError(f"Field '{stmt.field_name}' expects '{field_type.name}', got '{rhs_type.name}'", stmt.span)
            self._instrs.append(
                ir.IRObjSet(span=stmt.span, scope_id=self._current_scope_id, obj_var=sym.name, field_index=field_idx, val_var=rhs_var, field_type=field_type)
            )
            return
        if not isinstance(sym.ir_type, (ir.IRCStruct, ir.IRCUnion)):
            raise TypeCheckError(f"'{stmt.target}' is not a Record, CStruct, or CUnion", stmt.span)
        fmap = sym.ir_type.field_map()
        if stmt.field_name not in fmap:
            raise TypeCheckError(f"'{sym.ir_type.name}' has no field '{stmt.field_name}'", stmt.span)
        field_layout = fmap[stmt.field_name]
        rhs_var, rhs_type = self._lower_expr(stmt.value)
        if not self._types_compatible(field_layout.ir_type, rhs_type):
            raise TypeCheckError(
                f"Field '{stmt.field_name}' expects '{field_layout.ir_type.name}', got '{rhs_type.name}'",
                stmt.span,
            )
        self._instrs.append(
            ir.IRFieldStore(
                span=stmt.span,
                scope_id=self._current_scope_id,
                base_var=sym.name,
                field_name=stmt.field_name,
                offset=field_layout.offset,
                src=rhs_var,
                ir_type=field_layout.ir_type,
            )
        )

    def _lower_index_assign(self, stmt: ast.IndexAssign) -> None:
        col_var, col_type = self._lower_expr(stmt.target)
        idx_var, idx_type = self._lower_expr(stmt.index)
        rhs_var, rhs_type = self._lower_expr(stmt.value)

        if isinstance(col_type, ir.IRList):
            if not _is_int_type(idx_type):
                raise TypeCheckError("List index must be Box/integer", stmt.index.span)
            if not self._types_compatible(col_type.elem_type, rhs_type):
                raise TypeCheckError(f"List element expects '{col_type.elem_type.name}', got '{rhs_type.name}'", stmt.span)
            self._instrs.append(
                ir.IRListSet(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    list_var=col_var,
                    index_var=idx_var,
                    val_var=rhs_var,
                    elem_type=col_type.elem_type,
                    bounds_checked=(self._mode == CoreMode.HIGH),
                )
            )
            return

        if isinstance(col_type, ir.IRArray):
            if not _is_int_type(idx_type):
                raise TypeCheckError("Array index must be Box/integer", stmt.index.span)
            if not self._types_compatible(col_type.elem_type, rhs_type):
                raise TypeCheckError(f"Array element expects '{col_type.elem_type.name}', got '{rhs_type.name}'", stmt.span)
            self._instrs.append(
                ir.IRArraySet(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    arr_var=col_var,
                    index_var=idx_var,
                    val_var=rhs_var,
                    elem_type=col_type.elem_type,
                    bounds_checked=(self._mode == CoreMode.HIGH),
                )
            )
            return

        if isinstance(col_type, ir.IRMap):
            if not self._types_compatible(col_type.key_type, idx_type):
                raise TypeCheckError(f"Map key expects '{col_type.key_type.name}', got '{idx_type.name}'", stmt.index.span)
            if not self._types_compatible(col_type.value_type, rhs_type):
                raise TypeCheckError(f"Map value expects '{col_type.value_type.name}', got '{rhs_type.name}'", stmt.span)
            self._instrs.append(
                ir.IRMapSet(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    map_var=col_var,
                    key_var=idx_var,
                    val_var=rhs_var,
                    key_type=col_type.key_type,
                    value_type=col_type.value_type,
                )
            )
            return

        if isinstance(col_type, ir.IRPointer):
            self._require_low("Indexed pointer write", stmt.span)
            if not col_type.mutable:
                raise TypeCheckError("Cannot write through shared Pointer<T>[i]; requires Pointer<mut T>", stmt.span)
            if not _is_int_type(idx_type):
                raise TypeCheckError("Pointer index must be an integer", stmt.index.span)
            if not self._types_compatible(col_type.pointee, rhs_type):
                raise TypeCheckError(
                    f"Indexed write expects '{col_type.pointee.name}', got '{rhs_type.name}'",
                    stmt.span,
                )
            self._instrs.append(
                ir.IRPtrIndexStore(
                    span=stmt.span,
                    scope_id=self._current_scope_id,
                    ptr_var=col_var,
                    index_var=idx_var,
                    src_var=rhs_var,
                    elem_type=col_type.pointee,
                )
            )
            return

        raise TypeCheckError(f"Indexed assignment not supported on '{col_type.name}'", stmt.span)

    def _lower_deref_assign(self, stmt: ast.DerefAssign) -> None:
        self._require_low("Deref assignment", stmt.span)
        ptr_var, ptr_type = self._lower_expr(stmt.pointer)
        if not isinstance(ptr_type, ir.IRPointer):
            raise TypeCheckError("Deref target must be a Pointer<...>", stmt.span)
        if not ptr_type.mutable:
            raise TypeCheckError("Cannot write through shared Pointer<T>; requires Pointer<mut T>", stmt.span)
        rhs_var, rhs_type = self._lower_expr(stmt.value)
        if not self._types_compatible(ptr_type.pointee, rhs_type):
            raise TypeCheckError(
                f"Deref assignment expects '{ptr_type.pointee.name}', got '{rhs_type.name}'",
                stmt.span,
            )
        self._instrs.append(
            ir.IRPtrStore(
                span=stmt.span,
                scope_id=self._current_scope_id,
                ptr_var=ptr_var,
                src_var=rhs_var,
                value_type=ptr_type.pointee,
            )
        )

    def _lower_free(self, stmt: ast.FreeStmt) -> None:
        self._require_low("Free", stmt.span)
        ptr_var, ptr_type = self._lower_expr(stmt.pointer)
        if not isinstance(ptr_type, ir.IRPointer):
            raise TypeCheckError(f"Free(...) requires a Pointer<...>, got '{ptr_type.name}'", stmt.span)
        self._instrs.append(ir.IRHeapFree(span=stmt.span, scope_id=self._current_scope_id, ptr_var=ptr_var))

    def _lower_if(self, stmt: ast.IfStmt) -> None:
        end_label = self._new_label("if_end")
        for idx, branch in enumerate(stmt.branches):
            cond_var, cond_type = self._lower_expr(branch.condition)
            if not isinstance(cond_type, ir.IRTruth):
                raise TypeCheckError(f"If condition must evaluate to Truth, got '{cond_type.name}'", branch.condition.span)
            true_label = self._new_label(f"if_then_{idx}")
            false_label = self._new_label(f"if_next_{idx}")
            self._instrs.append(
                ir.IRCondBranch(
                    span=branch.span,
                    scope_id=self._current_scope_id,
                    cond_var=cond_var,
                    true_label=true_label,
                    false_label=false_label,
                )
            )
            self._instrs.append(ir.IRLabel(span=branch.span, scope_id=self._current_scope_id, name=true_label))
            self._enter_scope(branch.span)
            for inner in branch.body:
                self._lower_stmt(inner)
            self._exit_scope(branch.span)
            self._instrs.append(ir.IRJump(span=branch.span, scope_id=self._current_scope_id, target_label=end_label))
            self._instrs.append(ir.IRLabel(span=branch.span, scope_id=self._current_scope_id, name=false_label))

        if stmt.else_body is not None:
            self._enter_scope(stmt.span)
            for inner in stmt.else_body:
                self._lower_stmt(inner)
            self._exit_scope(stmt.span)

        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=end_label))

    def _lower_loop_times(self, stmt: ast.LoopTimesStmt) -> None:
        count_var, count_type = self._lower_expr(stmt.count)
        if not _is_int_type(count_type):
            raise TypeCheckError(f"Loop count must be Box/integer, got '{count_type.name}'", stmt.count.span)

        self._enter_scope(stmt.span)
        idx_name = stmt.loop_var or self._new_temp()
        if stmt.loop_var is not None:
            self._declare_var(stmt.loop_var, ir.IRBox(), stmt.span)
        zero_var = self._new_temp()
        one_var = self._new_temp()
        cond_var = self._new_temp()
        self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=zero_var, value=0, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=one_var, value=1, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=idx_name, src=zero_var, ir_type=ir.IRBox()))

        head_lbl = self._new_label("loop_head")
        body_lbl = self._new_label("loop_body")
        cont_lbl = self._new_label("loop_cont")
        exit_lbl = self._new_label("loop_exit")
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=head_lbl))
        self._instrs.append(
            ir.IRCompare(
                span=stmt.span,
                scope_id=self._current_scope_id,
                op="Is Less Than",
                dst=cond_var,
                lhs=idx_name,
                rhs=count_var,
                operand_type=ir.IRBox(),
            )
        )
        self._instrs.append(
            ir.IRCondBranch(
                span=stmt.span,
                scope_id=self._current_scope_id,
                cond_var=cond_var,
                true_label=body_lbl,
                false_label=exit_lbl,
            )
        )
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=body_lbl))
        self._loop_stack.append((cont_lbl, exit_lbl, len(self._scope_ids)))
        self._enter_scope(stmt.span)
        try:
            for inner in stmt.body:
                self._lower_stmt(inner)
        finally:
            self._exit_scope(stmt.span)
            self._loop_stack.pop()
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=cont_lbl))
        self._instrs.append(
            ir.IRCheckedArith(
                span=stmt.span,
                scope_id=self._current_scope_id,
                op="+",
                dst=idx_name,
                lhs=idx_name,
                rhs=one_var,
                overflow_checked=(self._mode == CoreMode.HIGH),
            )
        )
        self._instrs.append(ir.IRJump(span=stmt.span, scope_id=self._current_scope_id, target_label=head_lbl))
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=exit_lbl))
        self._exit_scope(stmt.span)

    def _lower_while(self, stmt: ast.WhileStmt) -> None:
        head_lbl = self._new_label("while_head")
        body_lbl = self._new_label("while_body")
        exit_lbl = self._new_label("while_exit")
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=head_lbl))
        cond_var, cond_type = self._lower_expr(stmt.condition)
        if not isinstance(cond_type, ir.IRTruth):
            raise TypeCheckError(f"While condition must evaluate to Truth, got '{cond_type.name}'", stmt.condition.span)
        self._instrs.append(
            ir.IRCondBranch(
                span=stmt.span,
                scope_id=self._current_scope_id,
                cond_var=cond_var,
                true_label=body_lbl,
                false_label=exit_lbl,
            )
        )
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=body_lbl))
        self._loop_stack.append((head_lbl, exit_lbl, len(self._scope_ids)))
        self._enter_scope(stmt.span)
        try:
            for inner in stmt.body:
                self._lower_stmt(inner)
        finally:
            self._exit_scope(stmt.span)
            self._loop_stack.pop()
        self._instrs.append(ir.IRJump(span=stmt.span, scope_id=self._current_scope_id, target_label=head_lbl))
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=exit_lbl))

    def _lower_break_or_continue(self, *, is_break: bool, span: SourceSpan) -> None:
        if not self._loop_stack:
            kw = "Break" if is_break else "Continue"
            raise TypeCheckError(f"'{kw}' can only be used inside a Loop, While, or For loop", span)
        cont_lbl, break_lbl, loop_depth = self._loop_stack[-1]
        for sid in reversed(self._scope_ids[loop_depth:]):
            self._instrs.append(ir.IRScopeExit(span=span, scope_id=sid))
        target = break_lbl if is_break else cont_lbl
        self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=target))

    def _lower_for_in(self, stmt: ast.ForInStmt) -> None:
        self._enter_scope(stmt.span)
        idx_var = self._new_temp()
        one_var = self._new_temp()
        cond_var = self._new_temp()
        self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=one_var, value=1, ir_type=ir.IRBox()))

        is_range = isinstance(stmt.iterable, ast.RangeExpr)
        if is_range:
            assert isinstance(stmt.iterable, ast.RangeExpr)
            start_v, start_t = self._lower_expr(stmt.iterable.start)
            end_v, end_t = self._lower_expr(stmt.iterable.end)
            if not (_is_int_type(start_t) and _is_int_type(end_t)):
                raise TypeCheckError("Range(...) bounds must be Box/integer", stmt.iterable.span)
            self._instrs.append(ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=idx_var, src=start_v, ir_type=ir.IRBox()))
            limit_var = end_v
            col_var = ""
            col_type: ir.IRType = ir.IRBox()
            elem_type: ir.IRType = ir.IRBox()
        else:
            col_var, col_type = self._lower_expr(stmt.iterable)
            zero_var = self._new_temp()
            self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=zero_var, value=0, ir_type=ir.IRBox()))
            self._instrs.append(ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=idx_var, src=zero_var, ir_type=ir.IRBox()))
            limit_var = self._new_temp()
            if isinstance(col_type, ir.IRList):
                self._instrs.append(ir.IRListLen(span=stmt.span, scope_id=self._current_scope_id, dst=limit_var, list_var=col_var))
                elem_type = col_type.elem_type
            elif isinstance(col_type, ir.IRArray):
                self._instrs.append(ir.IRConst(span=stmt.span, scope_id=self._current_scope_id, dst=limit_var, value=col_type.length, ir_type=ir.IRBox()))
                elem_type = col_type.elem_type
            elif isinstance(col_type, ir.IRText):
                self._instrs.append(ir.IRTextLen(span=stmt.span, scope_id=self._current_scope_id, dst=limit_var, text_var=col_var))
                elem_type = ir.IRText()
            else:
                raise TypeCheckError(f"Cannot iterate over '{col_type.name}' in For..in", stmt.iterable.span)

        head_lbl = self._new_label("for_head")
        body_lbl = self._new_label("for_body")
        cont_lbl = self._new_label("for_cont")
        exit_lbl = self._new_label("for_exit")

        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=head_lbl))
        self._instrs.append(ir.IRCompare(span=stmt.span, scope_id=self._current_scope_id, op="Is Less Than", dst=cond_var, lhs=idx_var, rhs=limit_var, operand_type=ir.IRBox()))
        self._instrs.append(ir.IRCondBranch(span=stmt.span, scope_id=self._current_scope_id, cond_var=cond_var, true_label=body_lbl, false_label=exit_lbl))
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=body_lbl))

        self._loop_stack.append((cont_lbl, exit_lbl, len(self._scope_ids)))
        self._enter_scope(stmt.span)
        try:
            self._declare_var(stmt.item_var, elem_type, stmt.span)
            if is_range:
                self._instrs.append(ir.IRCopy(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.item_var, src=idx_var, ir_type=ir.IRBox()))
            elif isinstance(col_type, ir.IRList):
                self._instrs.append(ir.IRListGet(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.item_var, list_var=col_var, index_var=idx_var, elem_type=elem_type, bounds_checked=False))
            elif isinstance(col_type, ir.IRArray):
                self._instrs.append(ir.IRArrayGet(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.item_var, arr_var=col_var, index_var=idx_var, elem_type=elem_type, bounds_checked=False))
            elif isinstance(col_type, ir.IRText):
                self._instrs.append(ir.IRIndexLoad(span=stmt.span, scope_id=self._current_scope_id, dst=stmt.item_var, collection_var=col_var, index_var=idx_var, elem_type=ir.IRText()))

            for inner in stmt.body:
                self._lower_stmt(inner)
        finally:
            self._exit_scope(stmt.span)
            self._loop_stack.pop()

        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=cont_lbl))
        self._instrs.append(ir.IRCheckedArith(span=stmt.span, scope_id=self._current_scope_id, op="+", dst=idx_var, lhs=idx_var, rhs=one_var, overflow_checked=False))
        self._instrs.append(ir.IRJump(span=stmt.span, scope_id=self._current_scope_id, target_label=head_lbl))
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=exit_lbl))
        self._exit_scope(stmt.span)

    def _lower_match(self, stmt: ast.MatchStmt) -> None:
        subj_var, subj_type = self._lower_expr(stmt.subject)
        end_lbl = self._new_label("match_end")
        has_default = any(c.pattern_kind == "default" for c in stmt.cases)

        if isinstance(subj_type, (ir.IRChoice, ir.IROption, ir.IRResult)):
            if isinstance(subj_type, ir.IRChoice):
                variant_specs: dict[str, tuple[int, tuple[ir.IRType, ...]]] = {
                    v.name: (v.tag, tuple(ft for _, ft in v.fields)) for v in subj_type.variants
                }
            elif isinstance(subj_type, ir.IROption):
                variant_specs = {
                    "None": (0, ()),
                    "Some": (1, (subj_type.inner,)),
                }
            else:
                variant_specs = {
                    "Ok": (0, (subj_type.ok_type,)),
                    "Err": (1, (subj_type.err_type,)),
                }

            tag_var = self._new_temp()
            self._instrs.append(ir.IREnumTag(span=stmt.span, scope_id=self._current_scope_id, dst=tag_var, enum_var=subj_var))

            seen_variants: set[str] = set()
            for idx, arm in enumerate(stmt.cases):
                if arm.pattern_kind == "default":
                    if idx != len(stmt.cases) - 1:
                        raise TypeCheckError("'Default:' must be the final arm in Match", arm.span)
                    self._enter_scope(arm.span)
                    for inner in arm.body:
                        self._lower_stmt(inner)
                    self._exit_scope(arm.span)
                    break

                if arm.pattern_kind != "variant" or arm.variant_name not in variant_specs:
                    raise TypeCheckError(f"Unknown variant '{arm.variant_name}' for Match on '{subj_type.name}'", arm.span)
                if arm.variant_name in seen_variants:
                    raise TypeCheckError(f"Duplicate Case '{arm.variant_name}' in Match", arm.span)
                seen_variants.add(arm.variant_name)

                expected_tag, payload_types = variant_specs[arm.variant_name]
                if len(arm.bindings) != len(payload_types):
                    raise TypeCheckError(
                        f"Case '{arm.variant_name}' expects {len(payload_types)} binding(s), got {len(arm.bindings)}",
                        arm.span,
                    )

                tag_const = self._new_temp()
                cmp_var = self._new_temp()
                arm_lbl = self._new_label(f"match_arm_{idx}")
                next_lbl = self._new_label(f"match_next_{idx}")
                self._instrs.append(ir.IRConst(span=arm.span, scope_id=self._current_scope_id, dst=tag_const, value=expected_tag, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=arm.span, scope_id=self._current_scope_id, op="Is Equal To", dst=cmp_var, lhs=tag_var, rhs=tag_const, operand_type=ir.IRBox()))
                self._instrs.append(ir.IRCondBranch(span=arm.span, scope_id=self._current_scope_id, cond_var=cmp_var, true_label=arm_lbl, false_label=next_lbl))
                self._instrs.append(ir.IRLabel(span=arm.span, scope_id=self._current_scope_id, name=arm_lbl))

                self._enter_scope(arm.span)
                for b_idx, (b_name, b_type) in enumerate(zip(arm.bindings, payload_types, strict=True)):
                    self._declare_var(b_name, b_type, arm.span)
                    self._instrs.append(
                        ir.IREnumGet(span=arm.span, scope_id=self._current_scope_id, dst=b_name, enum_var=subj_var, field_index=b_idx, field_type=b_type)
                    )
                for inner in arm.body:
                    self._lower_stmt(inner)
                self._exit_scope(arm.span)
                self._instrs.append(ir.IRJump(span=arm.span, scope_id=self._current_scope_id, target_label=end_lbl))
                self._instrs.append(ir.IRLabel(span=arm.span, scope_id=self._current_scope_id, name=next_lbl))

            missing = sorted(set(variant_specs) - seen_variants)
            if missing and not has_default:
                raise TypeCheckError(
                    f"Non-exhaustive Match on '{subj_type.name}'; missing Case(s): {', '.join(missing)} (or add 'Default:')",
                    stmt.span,
                )
            self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=end_lbl))
            return

        # Scalar Match (Box, Text, Truth, Int*)
        for idx, arm in enumerate(stmt.cases):
            if arm.pattern_kind == "default":
                if idx != len(stmt.cases) - 1:
                    raise TypeCheckError("'Default:' must be the final arm in Match", arm.span)
                self._enter_scope(arm.span)
                for inner in arm.body:
                    self._lower_stmt(inner)
                self._exit_scope(arm.span)
                break
            if arm.pattern_kind != "literal" or arm.literal_expr is None:
                raise TypeCheckError(f"Scalar Match on '{subj_type.name}' requires literal Case patterns or Default:", arm.span)
            lit_v, lit_t = self._lower_expr(arm.literal_expr)
            if not self._types_compatible(subj_type, lit_t):
                raise TypeCheckError(f"Case literal type '{lit_t.name}' incompatible with '{subj_type.name}'", arm.span)
            cmp_var = self._new_temp()
            arm_lbl = self._new_label(f"match_arm_{idx}")
            next_lbl = self._new_label(f"match_next_{idx}")
            self._instrs.append(ir.IRCompare(span=arm.span, scope_id=self._current_scope_id, op="Is Equal To", dst=cmp_var, lhs=subj_var, rhs=lit_v, operand_type=subj_type))
            self._instrs.append(ir.IRCondBranch(span=arm.span, scope_id=self._current_scope_id, cond_var=cmp_var, true_label=arm_lbl, false_label=next_lbl))
            self._instrs.append(ir.IRLabel(span=arm.span, scope_id=self._current_scope_id, name=arm_lbl))
            self._enter_scope(arm.span)
            for inner in arm.body:
                self._lower_stmt(inner)
            self._exit_scope(arm.span)
            self._instrs.append(ir.IRJump(span=arm.span, scope_id=self._current_scope_id, target_label=end_lbl))
            self._instrs.append(ir.IRLabel(span=arm.span, scope_id=self._current_scope_id, name=next_lbl))
        self._instrs.append(ir.IRLabel(span=stmt.span, scope_id=self._current_scope_id, name=end_lbl))

    def _lower_return(self, stmt: ast.ReturnStmt) -> None:
        if stmt.value is None:
            if not isinstance(self._current_return_type, ir.IRVoid):
                raise TypeCheckError(f"Expected Return value of type '{self._current_return_type.name}'", stmt.span)
            self._instrs.append(ir.IRReturn(span=stmt.span, scope_id=self._current_scope_id, value_var=None, return_type=ir.IRVoid()))
            return
        val_var, val_type = self._lower_expr(stmt.value, expected_type=self._current_return_type)
        if not self._types_compatible(self._current_return_type, val_type):
            raise TypeCheckError(
                f"Return type mismatch: expected '{self._current_return_type.name}', got '{val_type.name}'",
                stmt.span,
            )
        self._instrs.append(
            ir.IRReturn(span=stmt.span, scope_id=self._current_scope_id, value_var=val_var, return_type=val_type)
        )

    def _lower_start_worker(self, stmt: ast.StartWorkerStmt) -> None:
        self._require_low("Start Action", stmt.span)
        sig = self._actions.get(stmt.action_name)
        if sig is None:
            raise TypeCheckError(f"Undefined Action '{stmt.action_name}' in Start Action", stmt.span)
        if len(stmt.args) != len(sig.params):
            raise TypeCheckError(
                f"Action '{stmt.action_name}' expects {len(sig.params)} arguments, got {len(stmt.args)}",
                stmt.span,
            )

        arg_vars: list[str] = []
        arg_borrows: list[tuple[str, bool]] = []
        for idx, arg_expr in enumerate(stmt.args):
            param_type = sig.params[idx][1]
            if isinstance(arg_expr, ast.AddressOf):
                target_sym = self._require_var(arg_expr.target, arg_expr.span)
                expected_ptr = ir.IRPointer(pointee=target_sym.ir_type, mutable=arg_expr.mutable)
                if not self._types_compatible(param_type, expected_ptr):
                    raise TypeCheckError(f"Worker argument {idx + 1} type mismatch", arg_expr.span)
                tmp_ptr = self._new_temp()
                self._instrs.append(
                    ir.IRBorrow(
                        span=arg_expr.span,
                        scope_id=self._current_scope_id,
                        dst_ptr=tmp_ptr,
                        target_var=target_sym.name,
                        mutable=arg_expr.mutable,
                    )
                )
                arg_vars.append(tmp_ptr)
                arg_borrows.append((target_sym.name, arg_expr.mutable))
            else:
                v_name, v_type = self._lower_expr(arg_expr)
                if not self._types_compatible(param_type, v_type):
                    raise TypeCheckError(f"Worker argument {idx + 1} type mismatch", arg_expr.span)
                arg_vars.append(v_name)
                if isinstance(v_type, ir.IRPointer):
                    arg_borrows.append((v_name, v_type.mutable))

        self._instrs.append(
            ir.IRSpawnWorker(
                span=stmt.span,
                scope_id=self._current_scope_id,
                worker_id=stmt.worker_id,
                action_name=sig.mangled_name,
                arg_vars=tuple(arg_vars),
                arg_borrows=tuple(arg_borrows),
            )
        )

    def _lower_call_external(self, stmt: ast.CallExternalStmt) -> None:
        self._require_low("CallExternal", stmt.span)
        arg_vars: list[str] = []
        arg_types: list[ir.IRType] = []
        for arg_expr in stmt.args:
            v_name, v_type = self._lower_expr(arg_expr)
            if isinstance(v_type, ir.IRTruth):
                raise TypeCheckError("'Truth' cannot be passed directly to C ABI FFI", arg_expr.span)
            arg_vars.append(v_name)
            arg_types.append(v_type)
        if stmt.into_target is not None:
            self._require_var(stmt.into_target, stmt.span)
        self._instrs.append(
            ir.IRCallExternal(
                span=stmt.span,
                scope_id=self._current_scope_id,
                library=stmt.library,
                function_name=stmt.function_name,
                convention=stmt.convention,
                arg_vars=tuple(arg_vars),
                arg_types=tuple(arg_types),
                into_var=stmt.into_target,
            )
        )

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _lower_list_lit(
        self,
        expr: ast.ListLit,
        *,
        expected_type: ir.IRList | ir.IRArray | None = None,
    ) -> tuple[str, ir.IRType]:
        elem_vars: list[str] = []
        elem_types: list[ir.IRType] = []
        for el in expr.elements:
            ev, et = self._lower_expr(el)
            elem_vars.append(ev)
            elem_types.append(et)

        if isinstance(expected_type, ir.IRArray):
            if len(elem_vars) != expected_type.length:
                raise TypeCheckError(
                    f"Array<{expected_type.elem_type.name}, {expected_type.length}> requires {expected_type.length} elements, got {len(elem_vars)}",
                    expr.span,
                )
            for idx, et in enumerate(elem_types):
                if not self._types_compatible(expected_type.elem_type, et):
                    raise TypeCheckError(f"Array element {idx} expects '{expected_type.elem_type.name}', got '{et.name}'", expr.span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRArrayNew(
                    span=expr.span,
                    scope_id=self._current_scope_id,
                    dst=dst,
                    elem_type=expected_type.elem_type,
                    length=expected_type.length,
                    init_vars=tuple(elem_vars),
                )
            )
            return dst, expected_type

        if isinstance(expected_type, ir.IRList):
            for idx, et in enumerate(elem_types):
                if not self._types_compatible(expected_type.elem_type, et):
                    raise TypeCheckError(f"List element {idx} expects '{expected_type.elem_type.name}', got '{et.name}'", expr.span)
                if isinstance(expected_type.elem_type, ir.IRDyn) and isinstance(et, ir.IRRecord):
                    elem_vars[idx] = self._box_to_dyn(elem_vars[idx], et, expected_type.elem_type, expr.span)
                    elem_types[idx] = expected_type.elem_type
            dst = self._new_temp()
            self._instrs.append(
                ir.IRListNew(
                    span=expr.span,
                    scope_id=self._current_scope_id,
                    dst=dst,
                    elem_type=expected_type.elem_type,
                    init_vars=tuple(elem_vars),
                )
            )
            return dst, expected_type

        if not elem_types:
            raise TypeCheckError("Empty '[]' literal requires an explicit List<T> variable declaration", expr.span)
        inferred = elem_types[0]
        for et in elem_types[1:]:
            if not self._types_compatible(inferred, et):
                raise TypeCheckError(f"Inconsistent list literal element types '{inferred.name}' and '{et.name}'", expr.span)
        dst = self._new_temp()
        list_t = ir.IRList(elem_type=inferred)
        self._instrs.append(
            ir.IRListNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, elem_type=inferred, init_vars=tuple(elem_vars))
        )
        return dst, list_t

    def _lower_map_lit(
        self,
        expr: ast.MapLit,
        *,
        expected_type: ir.IRMap | None = None,
    ) -> tuple[str, ir.IRType]:
        pairs: list[tuple[str, str]] = []
        key_types: list[ir.IRType] = []
        val_types: list[ir.IRType] = []
        for k_expr, v_expr in expr.entries:
            kv, kt = self._lower_expr(k_expr)
            vv, vt = self._lower_expr(v_expr)
            pairs.append((kv, vv))
            key_types.append(kt)
            val_types.append(vt)

        if expected_type is not None:
            for kt, vt in zip(key_types, val_types, strict=True):
                if not self._types_compatible(expected_type.key_type, kt):
                    raise TypeCheckError(f"Map key expects '{expected_type.key_type.name}', got '{kt.name}'", expr.span)
                if not self._types_compatible(expected_type.value_type, vt):
                    raise TypeCheckError(f"Map value expects '{expected_type.value_type.name}', got '{vt.name}'", expr.span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRMapNew(
                    span=expr.span,
                    scope_id=self._current_scope_id,
                    dst=dst,
                    key_type=expected_type.key_type,
                    value_type=expected_type.value_type,
                    init_pairs=tuple(pairs),
                )
            )
            return dst, expected_type

        if not pairs:
            raise TypeCheckError("Empty '{}' literal requires an explicit Map<K, V> variable declaration", expr.span)
        kt0, vt0 = key_types[0], val_types[0]
        dst = self._new_temp()
        map_t = ir.IRMap(key_type=kt0, value_type=vt0)
        self._instrs.append(
            ir.IRMapNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, key_type=kt0, value_type=vt0, init_pairs=tuple(pairs))
        )
        return dst, map_t

    def _box_to_dyn(self, data_var: str, rec_type: ir.IRRecord, dyn_type: ir.IRDyn, span: SourceSpan) -> str:
        rec_methods = self._record_methods.get(rec_type.name, {})
        wrappers: list[str] = []
        for m_name, _pts, _rt in dyn_type.methods:
            m_sig = rec_methods.get(m_name)
            if m_sig is None:
                raise TypeCheckError(f"Record '{rec_type.name}' missing method '{m_name}' for Contract '{dyn_type.contract_name}'", span)
            wrappers.append(m_sig.mangled_name)
        key = (rec_type.name, dyn_type.contract_name)
        if key not in self._dyn_vtables_seen:
            self._dyn_vtables_seen.add(key)
            self._dyn_vtables.append((rec_type.name, dyn_type.contract_name, tuple(wrappers)))
        dst = self._new_temp()
        self._instrs.append(
            ir.IRDynNew(
                span=span,
                scope_id=self._current_scope_id,
                dst=dst,
                data_var=data_var,
                data_type=rec_type,
                record_name=rec_type.name,
                contract_name=dyn_type.contract_name,
                wrapper_names=tuple(wrappers),
                dyn_type=dyn_type,
            )
        )
        return dst

    def _lower_action_call(self, sig: _ActionSig, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if self._mode == CoreMode.HIGH and sig.origin_mode == CoreMode.LOW:
            if sig.return_type.is_low_only or any(pt.is_low_only for _, pt in sig.params):
                raise ModeViolationError(
                    f"#HIGH code cannot call #LOW Action '{sig.name}' whose signature uses #LOW-only types",
                    span,
                )
        if len(args) != len(sig.params):
            raise TypeCheckError(
                f"Action '{sig.name}' expects {len(sig.params)} arguments, got {len(args)}",
                span,
            )
        arg_vars: list[str] = []
        arg_types: list[ir.IRType] = []
        for idx, arg in enumerate(args):
            av, at = self._lower_expr(arg, expected_type=sig.params[idx][1])
            if not self._types_compatible(sig.params[idx][1], at):
                raise TypeCheckError(f"Argument {idx + 1} type mismatch calling '{sig.name}'", arg.span)
            if isinstance(sig.params[idx][1], ir.IRDyn) and isinstance(at, ir.IRRecord):
                av = self._box_to_dyn(av, at, sig.params[idx][1], arg.span)
                at = sig.params[idx][1]
            arg_vars.append(av)
            arg_types.append(at)
        if sig.name in self._async_actions:
            dst = self._new_temp()
            task_t = ir.IRTask(inner=sig.return_type)
            self._instrs.append(
                ir.IRTaskSpawn(
                    span=span,
                    scope_id=self._current_scope_id,
                    dst=dst,
                    fn_name=sig.mangled_name,
                    arg_vars=tuple(arg_vars),
                    arg_types=tuple(arg_types),
                    result_type=sig.return_type,
                )
            )
            return dst, task_t
        dst_opt = None if isinstance(sig.return_type, ir.IRVoid) else self._new_temp()
        self._instrs.append(
            ir.IRCall(
                span=span,
                scope_id=self._current_scope_id,
                callee=sig.mangled_name,
                args=tuple(arg_vars),
                dst=dst_opt,
                return_type=sig.return_type,
            )
        )
        return (dst_opt or ""), sig.return_type

    def _lower_expr(self, expr: ast.Expr, expected_type: ir.IRType | None = None) -> tuple[str, ir.IRType]:
        match expr:
            case ast.IntLit():
                dst = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=dst, value=expr.value, ir_type=ir.IRBox()))
                return dst, ir.IRBox()
            case ast.FloatLit():
                dst = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=dst, value=expr.value, ir_type=ir.IRFloat()))
                return dst, ir.IRFloat()
            case ast.TextLit():
                self._intern_string(expr.value)
                dst = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=dst, value=expr.value, ir_type=ir.IRText()))
                return dst, ir.IRText()
            case ast.InterpolatedText():
                acc_var = ""
                for idx_p, part in enumerate(expr.parts):
                    pv, pt = self._lower_expr(part)
                    if not isinstance(pt, ir.IRText):
                        tv = self._new_temp()
                        self._instrs.append(ir.IRConvert(span=part.span, scope_id=self._current_scope_id, dst=tv, src=pv, src_type=pt, dst_type=ir.IRText()))
                        pv = tv
                    if idx_p == 0:
                        acc_var = pv
                    else:
                        joined = self._new_temp()
                        self._instrs.append(ir.IRTextConcat(span=part.span, scope_id=self._current_scope_id, dst=joined, lhs=acc_var, rhs=pv))
                        acc_var = joined
                return acc_var, ir.IRText()
            case ast.OptionSome():
                inner_exp = expected_type.inner if isinstance(expected_type, ir.IROption) else None
                vv, vt = self._lower_expr(expr.value, expected_type=inner_exp)
                opt_t = expected_type if isinstance(expected_type, ir.IROption) else ir.IROption(inner=vt)
                dst = self._new_temp()
                self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=opt_t, tag=1, payload_vars=(vv,), payload_types=(vt,)))
                return dst, opt_t
            case ast.OptionNone():
                opt_t = expected_type if isinstance(expected_type, ir.IROption) else ir.IROption(inner=ir.IRVoid())
                dst = self._new_temp()
                self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=opt_t, tag=0, payload_vars=(), payload_types=()))
                return dst, opt_t
            case ast.ResultOk():
                ok_exp = expected_type.ok_type if isinstance(expected_type, ir.IRResult) else None
                vv, vt = self._lower_expr(expr.value, expected_type=ok_exp)
                res_t = expected_type if isinstance(expected_type, ir.IRResult) else ir.IRResult(ok_type=vt, err_type=ir.IRVoid())
                dst = self._new_temp()
                self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=res_t, tag=0, payload_vars=(vv,), payload_types=(vt,)))
                return dst, res_t
            case ast.ResultErr():
                err_exp = expected_type.err_type if isinstance(expected_type, ir.IRResult) else None
                vv, vt = self._lower_expr(expr.value, expected_type=err_exp)
                res_t = expected_type if isinstance(expected_type, ir.IRResult) else ir.IRResult(ok_type=ir.IRVoid(), err_type=vt)
                dst = self._new_temp()
                self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=res_t, tag=1, payload_vars=(vv,), payload_types=(vt,)))
                return dst, res_t
            case ast.BoolLit():
                dst = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=dst, value=expr.value, ir_type=ir.IRTruth()))
                return dst, ir.IRTruth()
            case ast.ListLit():
                exp_la = expected_type if isinstance(expected_type, (ir.IRList, ir.IRArray)) else None
                return self._lower_list_lit(expr, expected_type=exp_la)
            case ast.MapLit():
                exp_m = expected_type if isinstance(expected_type, ir.IRMap) else None
                return self._lower_map_lit(expr, expected_type=exp_m)
            case ast.VarRef():
                sym = self._lookup_var(expr.name, expr.span)
                if sym is not None:
                    return sym.name, sym.ir_type
                if isinstance(expected_type, ir.IRFn) and expr.name in self._actions:
                    return self._synthesize_action_wrapper(self._actions[expr.name], expr.span)
                if expr.name in ("Pi", "pi"):
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_math_pi", args=(), arg_types=(), dst=dst, return_type=ir.IRFloat()))
                    return dst, ir.IRFloat()
                if expr.name in self._variant_lookup:
                    ch_t, var_desc = self._variant_lookup[expr.name]
                    if var_desc.fields:
                        raise TypeCheckError(f"Choice variant '{expr.name}' requires {len(var_desc.fields)} argument(s)", expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=var_desc.tag, payload_vars=(), payload_types=()))
                    return dst, ch_t
                raise TypeCheckError(f"Undefined variable '{expr.name}'", expr.span)
            case ast.LambdaExpr():
                return self._lower_lambda_expr(expr, expected_type=expected_type)
            case ast.AddressOf():
                self._require_low("AddressOfMut" if expr.mutable else "AddressOf", expr.span)
                target_sym = self._require_var(expr.target, expr.span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRBorrow(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst_ptr=dst,
                        target_var=target_sym.name,
                        mutable=expr.mutable,
                    )
                )
                return dst, ir.IRPointer(pointee=target_sym.ir_type, mutable=expr.mutable)
            case ast.Deref():
                self._require_low("Deref", expr.span)
                ptr_var, ptr_type = self._lower_expr(expr.pointer)
                if not isinstance(ptr_type, ir.IRPointer):
                    raise TypeCheckError("Deref(...) requires a Pointer<...> argument", expr.span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRPtrLoad(span=expr.span, scope_id=self._current_scope_id, dst=dst, ptr_var=ptr_var, value_type=ptr_type.pointee)
                )
                return dst, ptr_type.pointee
            case ast.AllocateExpr():
                self._require_low("AllocateArray" if expr.count else "Allocate", expr.span)
                elem_type = self._resolve_type(expr.elem_type)
                count_var: str | None = None
                if expr.count is not None:
                    c_var, c_type = self._lower_expr(expr.count)
                    if not _is_int_type(c_type):
                        raise TypeCheckError("AllocateArray count must be an integer", expr.count.span)
                    count_var = c_var
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRHeapAlloc(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst_ptr=dst,
                        elem_type=elem_type,
                        count_var=count_var,
                    )
                )
                return dst, ir.IRPointer(pointee=elem_type, mutable=True)
            case ast.ByteSizeOfExpr():
                self._require_low("ByteSizeOf", expr.span)
                target_type = self._resolve_type(expr.target_type)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRConst(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst=dst,
                        value=target_type.byte_size,
                        ir_type=ir.IRBox(),
                    )
                )
                return dst, ir.IRBox()
            case ast.FieldAccess():
                if isinstance(expr.base, ast.GenericTypeRef) and expr.base.name in self._generic_choices:
                    c_args = tuple(self._resolve_type(a) for a in expr.base.type_args)
                    ch_t = self._instantiate_choice(expr.base.name, c_args, expr.base.span)
                    for v_desc in ch_t.variants:
                        if v_desc.name == expr.field_name:
                            if v_desc.fields:
                                raise TypeCheckError(f"Choice variant '{expr.base.name}.{expr.field_name}' requires arguments", expr.span)
                            dst = self._new_temp()
                            self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=v_desc.tag, payload_vars=(), payload_types=()))
                            return dst, ch_t
                    raise TypeCheckError(f"Choice '{expr.base.name}' has no variant '{expr.field_name}'", expr.span)
                if isinstance(expr.base, ast.VarRef) and expr.base.name in self._generic_choices and isinstance(expected_type, ir.IRChoice) and self._generic_choice_origins.get(expected_type.name) == expr.base.name:
                    ch_t = expected_type
                    for v_desc in ch_t.variants:
                        if v_desc.name == expr.field_name:
                            if v_desc.fields:
                                raise TypeCheckError(f"Choice variant '{expr.base.name}.{expr.field_name}' requires arguments", expr.span)
                            dst = self._new_temp()
                            self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=v_desc.tag, payload_vars=(), payload_types=()))
                            return dst, ch_t
                    raise TypeCheckError(f"Choice '{expr.base.name}' has no variant '{expr.field_name}'", expr.span)
                if isinstance(expr.base, ast.VarRef) and expr.base.name in self._choices:
                    ch_t = self._choices[expr.base.name]
                    for v_desc in ch_t.variants:
                        if v_desc.name == expr.field_name:
                            if v_desc.fields:
                                raise TypeCheckError(f"Choice variant '{expr.base.name}.{expr.field_name}' requires arguments", expr.span)
                            dst = self._new_temp()
                            self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=v_desc.tag, payload_vars=(), payload_types=()))
                            return dst, ch_t
                    raise TypeCheckError(f"Choice '{expr.base.name}' has no variant '{expr.field_name}'", expr.span)
                if isinstance(expr.base, ast.VarRef) and expr.base.name == "Math" and expr.field_name == "Pi":
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_math_pi", args=(), arg_types=(), dst=dst, return_type=ir.IRFloat()))
                    return dst, ir.IRFloat()
                base_var, base_type = self._lower_expr(expr.base)
                if isinstance(base_type, ir.IRRecord):
                    for f_idx, (fn, ft) in enumerate(base_type.fields):
                        if fn == expr.field_name:
                            dst = self._new_temp()
                            self._instrs.append(ir.IRObjGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, obj_var=base_var, field_index=f_idx, field_type=ft))
                            return dst, ft
                    raise TypeCheckError(f"Record '{base_type.name}' has no field '{expr.field_name}'", expr.span)
                if not isinstance(base_type, (ir.IRCStruct, ir.IRCUnion)):
                    raise TypeCheckError(f"Cannot access field '.{expr.field_name}' on non-struct type '{base_type.name}'", expr.span)
                fmap = base_type.field_map()
                if expr.field_name not in fmap:
                    raise TypeCheckError(f"'{base_type.name}' has no field '{expr.field_name}'", expr.span)
                layout = fmap[expr.field_name]
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRFieldLoad(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst=dst,
                        base_var=base_var,
                        field_name=expr.field_name,
                        offset=layout.offset,
                        ir_type=layout.ir_type,
                    )
                )
                return dst, layout.ir_type
            case ast.IndexAccess():
                if isinstance(expr.collection, ast.VarRef) and expr.collection.name in ("Show", "show"):
                    return self._emit_screen_write((expr.index,), expr.span)
                col_var, col_type = self._lower_expr(expr.collection)
                if (
                    isinstance(col_type, ir.IRMap)
                    and isinstance(col_type.key_type, ir.IRText)
                    and isinstance(expr.index, ast.VarRef)
                    and self._lookup_var(expr.index.name) is None
                ):
                    idx_var, idx_type = self._lower_expr(ast.TextLit(span=expr.index.span, value=expr.index.name))
                else:
                    idx_var, idx_type = self._lower_expr(expr.index)
                if isinstance(col_type, ir.IRText):
                    if not _is_int_type(idx_type):
                        raise TypeCheckError("Text index must be Box/integer", expr.index.span)
                    self._instrs.append(ir.IRBoundsCheck(span=expr.span, scope_id=self._current_scope_id, collection_var=col_var, index_var=idx_var))
                    dst = self._new_temp()
                    self._instrs.append(
                        ir.IRIndexLoad(span=expr.span, scope_id=self._current_scope_id, dst=dst, collection_var=col_var, index_var=idx_var, elem_type=ir.IRText())
                    )
                    return dst, ir.IRText()
                if isinstance(col_type, ir.IRList):
                    if not _is_int_type(idx_type):
                        raise TypeCheckError("List index must be Box/integer", expr.index.span)
                    dst = self._new_temp()
                    self._instrs.append(
                        ir.IRListGet(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            list_var=col_var,
                            index_var=idx_var,
                            elem_type=col_type.elem_type,
                            bounds_checked=(self._mode == CoreMode.HIGH),
                        )
                    )
                    return dst, col_type.elem_type
                if isinstance(col_type, ir.IRArray):
                    if not _is_int_type(idx_type):
                        raise TypeCheckError("Array index must be Box/integer", expr.index.span)
                    dst = self._new_temp()
                    self._instrs.append(
                        ir.IRArrayGet(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            arr_var=col_var,
                            index_var=idx_var,
                            elem_type=col_type.elem_type,
                            bounds_checked=(self._mode == CoreMode.HIGH),
                        )
                    )
                    return dst, col_type.elem_type
                if isinstance(col_type, ir.IRMap):
                    if not self._types_compatible(col_type.key_type, idx_type):
                        raise TypeCheckError(f"Map key expects '{col_type.key_type.name}', got '{idx_type.name}'", expr.index.span)
                    dst = self._new_temp()
                    self._instrs.append(
                        ir.IRMapGet(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            map_var=col_var,
                            key_var=idx_var,
                            key_type=col_type.key_type,
                            value_type=col_type.value_type,
                        )
                    )
                    return dst, col_type.value_type
                if isinstance(col_type, ir.IRPointer):
                    self._require_low("Pointer indexing", expr.span)
                    if not _is_int_type(idx_type):
                        raise TypeCheckError("Pointer index must be Box/integer", expr.index.span)
                    dst = self._new_temp()
                    self._instrs.append(
                        ir.IRPtrIndexLoad(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            ptr_var=col_var,
                            index_var=idx_var,
                            elem_type=col_type.pointee,
                        )
                    )
                    return dst, col_type.pointee
                raise TypeCheckError(f"Indexing not supported on '{col_type.name}'", expr.span)
            case ast.UnaryOp():
                op_var, op_type = self._lower_expr(expr.operand)
                dst = self._new_temp()
                if expr.op == "-":
                    if isinstance(op_type, ir.IRFloat):
                        zero_var = self._new_temp()
                        self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_var, value=0.0, ir_type=ir.IRFloat()))
                        self._instrs.append(ir.IRFloatArith(span=expr.span, scope_id=self._current_scope_id, op="-", dst=dst, lhs=zero_var, rhs=op_var, checked_div_zero=False))
                        return dst, ir.IRFloat()
                    if not _is_int_type(op_type):
                        raise TypeCheckError("Unary '-' requires Box, Float, or integer", expr.span)
                    zero_var = self._new_temp()
                    self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_var, value=0, ir_type=ir.IRBox()))
                    self._instrs.append(
                        ir.IRCheckedArith(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            op="-",
                            dst=dst,
                            lhs=zero_var,
                            rhs=op_var,
                            overflow_checked=(self._mode == CoreMode.HIGH),
                        )
                    )
                    return dst, op_type
                if expr.op == "Not":
                    if not isinstance(op_type, ir.IRTruth):
                        raise TypeCheckError("'Not' requires Truth", expr.span)
                    self._instrs.append(ir.IRLogicOp(span=expr.span, scope_id=self._current_scope_id, op="Not", dst=dst, operands=(op_var,)))
                    return dst, ir.IRTruth()
                raise TypeCheckError(f"Unknown unary op '{expr.op}'", expr.span)
            case ast.AwaitExpr():
                tv, tt = self._lower_expr(expr.expr)
                if not isinstance(tt, ir.IRTask):
                    raise TypeCheckError(f"'Await' expects Task<T>, got '{tt.name}'", expr.expr.span)
                dst = None if isinstance(tt.inner, ir.IRVoid) else self._new_temp()
                self._instrs.append(
                    ir.IRTaskAwait(span=expr.span, scope_id=self._current_scope_id, dst=dst, task_var=tv, result_type=tt.inner)
                )
                return (dst or ""), tt.inner
            case ast.CInlineExpr():
                self._require_low("CInline", expr.span)
                res_t = self._resolve_type(expr.type_node)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRCInlineExpr(span=expr.span, scope_id=self._current_scope_id, dst=dst, code=expr.code, ir_type=res_t)
                )
                return dst, res_t
            case ast.VolatileRead():
                self._require_low("VolatileRead", expr.span)
                pv, pt = self._lower_expr(expr.pointer)
                if not isinstance(pt, ir.IRPointer):
                    raise TypeCheckError(f"VolatileRead expects Pointer<T>, got '{pt.name}'", expr.pointer.span)
                val_t = ir.IRBox() if isinstance(pt.pointee, ir.IRVoid) else pt.pointee
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRVolatileLoad(span=expr.span, scope_id=self._current_scope_id, dst=dst, ptr_var=pv, value_type=val_t)
                )
                return dst, val_t
            case ast.FnPtrExpr():
                self._require_low("FnPtr", expr.span)
                sig = self._actions.get(expr.action_name)
                if sig is None:
                    raise TypeCheckError(f"Unknown Action '{expr.action_name}' in FnPtr(...)", expr.span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRFnPtr(span=expr.span, scope_id=self._current_scope_id, dst=dst, fn_name=sig.mangled_name)
                )
                return dst, ir.IRPointer(pointee=ir.IRVoid())
            case ast.QuantityLit():
                val_v, val_t = self._lower_expr(expr.value)
                orig_unit = self._expr_units.get(val_v, {})
                if expr.explicit_type is not None:
                    target_t = _PRIMITIVE_TYPES.get(expr.explicit_type)
                    if target_t is not None and val_t != target_t:
                        conv_v = self._new_temp()
                        self._instrs.append(
                            ir.IRConvert(
                                span=expr.span,
                                scope_id=self._current_scope_id,
                                dst=conv_v,
                                src=val_v,
                                src_type=val_t,
                                dst_type=target_t,
                            )
                        )
                        val_v, val_t = conv_v, target_t
                if expr.unit is not None:
                    self._expr_units[val_v] = self._parse_unit_expr(expr.unit)
                elif orig_unit:
                    self._expr_units[val_v] = dict(orig_unit)
                return val_v, val_t
            case ast.BinaryOp():
                return self._lower_binary(expr)
            case ast.TryExpr():
                val_v, val_t = self._lower_expr(expr.expr)
                if isinstance(val_t, ir.IRResult):
                    if not isinstance(self._current_return_type, ir.IRResult):
                        raise TypeCheckError("'Try' on Result<...> requires enclosing Action to return Result<...>", expr.span)
                    if not self._types_compatible(self._current_return_type.err_type, val_t.err_type):
                        raise TypeCheckError(
                            f"'Try' error type '{val_t.err_type.name}' is incompatible with Action error type '{self._current_return_type.err_type.name}'",
                            expr.span,
                        )
                    tag_v = self._new_temp()
                    zero_v = self._new_temp()
                    is_ok = self._new_temp()
                    ok_lbl = self._new_label("try_ok")
                    err_lbl = self._new_label("try_err")
                    self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=val_v))
                    self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
                    self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_ok, lhs=tag_v, rhs=zero_v, operand_type=ir.IRBox()))
                    self._instrs.append(ir.IRCondBranch(span=expr.span, scope_id=self._current_scope_id, cond_var=is_ok, true_label=ok_lbl, false_label=err_lbl))
                    self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=err_lbl))
                    err_payload = self._new_temp()
                    err_wrap = self._new_temp()
                    self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=err_payload, enum_var=val_v, field_index=0, field_type=val_t.err_type))
                    self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=err_wrap, enum_type=self._current_return_type, tag=1, payload_vars=(err_payload,), payload_types=(val_t.err_type,)))
                    self._instrs.append(ir.IRReturn(span=expr.span, scope_id=self._current_scope_id, value_var=err_wrap, return_type=self._current_return_type))
                    self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=ok_lbl))
                    ok_val = self._new_temp()
                    self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=ok_val, enum_var=val_v, field_index=0, field_type=val_t.ok_type))
                    return ok_val, val_t.ok_type
                if isinstance(val_t, ir.IROption):
                    if not isinstance(self._current_return_type, ir.IROption):
                        raise TypeCheckError("'Try' on Option<...> requires enclosing Action to return Option<...>", expr.span)
                    tag_v = self._new_temp()
                    one_v = self._new_temp()
                    is_some = self._new_temp()
                    some_lbl = self._new_label("try_some")
                    none_lbl = self._new_label("try_none")
                    self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=val_v))
                    self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=one_v, value=1, ir_type=ir.IRBox()))
                    self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_some, lhs=tag_v, rhs=one_v, operand_type=ir.IRBox()))
                    self._instrs.append(ir.IRCondBranch(span=expr.span, scope_id=self._current_scope_id, cond_var=is_some, true_label=some_lbl, false_label=none_lbl))
                    self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=none_lbl))
                    none_wrap = self._new_temp()
                    self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=none_wrap, enum_type=self._current_return_type, tag=0, payload_vars=(), payload_types=()))
                    self._instrs.append(ir.IRReturn(span=expr.span, scope_id=self._current_scope_id, value_var=none_wrap, return_type=self._current_return_type))
                    self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=some_lbl))
                    some_val = self._new_temp()
                    self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=some_val, enum_var=val_v, field_index=0, field_type=val_t.inner))
                    return some_val, val_t.inner
                raise TypeCheckError(f"'Try' can only be used on Result<...> or Option<...>, got '{val_t.name}'", expr.span)
            case ast.MethodCall():
                return self._lower_method_call(expr, expected_type=expected_type)
            case ast.ActionCall():
                if expr.callee in ("Show", "show", "Print", "print"):
                    return self._emit_screen_write(expr.args, expr.span)
                fn_sym = self._lookup_var(expr.callee, expr.span)
                if fn_sym is not None and isinstance(fn_sym.ir_type, ir.IRFn):
                    fn_t = fn_sym.ir_type
                    if len(expr.args) != len(fn_t.param_types):
                        raise TypeCheckError(
                            f"Closure '{expr.callee}' expects {len(fn_t.param_types)} argument(s), got {len(expr.args)}",
                            expr.span,
                        )
                    if len(expr.args) > 5:
                        raise TypeCheckError("Closures support at most 5 arguments", expr.span)
                    call_vars: list[str] = []
                    for idx_a, (arg_e, pt) in enumerate(zip(expr.args, fn_t.param_types, strict=True)):
                        av, at = self._lower_expr(arg_e, expected_type=pt)
                        if not self._types_compatible(pt, at):
                            raise TypeCheckError(f"Argument {idx_a + 1} type mismatch calling '{expr.callee}'", arg_e.span)
                        call_vars.append(av)
                    dst = None if isinstance(fn_t.return_type, ir.IRVoid) else self._new_temp()
                    self._instrs.append(
                        ir.IRClosureCall(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            fn_var=fn_sym.name,
                            arg_vars=tuple(call_vars),
                            arg_types=fn_t.param_types,
                            return_type=fn_t.return_type,
                        )
                    )
                    return (dst or ""), fn_t.return_type
                if expr.callee not in self._actions and not expr.type_args:
                    builtin_res = self._try_lower_simple_builtin(expr.callee, expr.args, expr.span)
                    if builtin_res is not None:
                        return builtin_res
                if expr.callee in self._generic_actions:
                    decl, _prefix, _omode = self._generic_actions[expr.callee]
                    if expr.type_args:
                        c_args = tuple(self._resolve_type(a) for a in expr.type_args)
                        sig = self._instantiate_action(expr.callee, c_args, expr.span)
                        return self._lower_action_call(sig, expr.args, expr.span)
                    if len(expr.args) != len(decl.params):
                        raise TypeCheckError(f"Action '{expr.callee}' expects {len(decl.params)} argument(s), got {len(expr.args)}", expr.span)
                    lowered_args = [self._lower_expr(a) for a in expr.args]
                    tp_names = {tp.name for tp in decl.type_params}
                    bindings: dict[str, ir.IRType] = {}
                    for (_av, at), p in zip(lowered_args, decl.params, strict=True):
                        self._unify_type(p.type_node, at, tp_names, bindings, expr.span)
                    for tp in decl.type_params:
                        if tp.name not in bindings:
                            raise TypeCheckError(f"Could not infer generic type parameter '{tp.name}' for '{expr.callee}'", expr.span)
                    c_args = tuple(bindings[tp.name] for tp in decl.type_params)
                    sig = self._instantiate_action(expr.callee, c_args, expr.span)
                    for idx_a, ((av, at), (_pn, pt)) in enumerate(zip(lowered_args, sig.params, strict=True)):
                        if not self._types_compatible(pt, at):
                            raise TypeCheckError(f"Argument {idx_a + 1} type mismatch calling '{expr.callee}': expected '{pt.name}', got '{at.name}'", expr.args[idx_a].span)
                    dst = None if isinstance(sig.return_type, ir.IRVoid) else self._new_temp()
                    self._instrs.append(
                        ir.IRCall(span=expr.span, scope_id=self._current_scope_id, callee=sig.mangled_name, args=tuple(av for av, _ in lowered_args), dst=dst, return_type=sig.return_type)
                    )
                    return (dst or ""), sig.return_type
                if expr.callee in self._generic_records:
                    decl, _prefix, _omode = self._generic_records[expr.callee]
                    if expr.type_args:
                        c_args = tuple(self._resolve_type(a) for a in expr.type_args)
                        rec_t = self._instantiate_record(expr.callee, c_args, expr.span)
                        if len(expr.args) != len(rec_t.fields):
                            raise TypeCheckError(f"Record '{expr.callee}' expects {len(rec_t.fields)} field(s), got {len(expr.args)}", expr.span)
                        init_vars: list[str] = []
                        for idx_f, ((_fn, ft), arg_e) in enumerate(zip(rec_t.fields, expr.args, strict=True)):
                            av, at = self._lower_expr(arg_e, expected_type=ft)
                            if not self._types_compatible(ft, at):
                                raise TypeCheckError(f"Record '{rec_t.name}' field {idx_f + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                            init_vars.append(av)
                        dst = self._new_temp()
                        self._instrs.append(ir.IRObjNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, record_type=rec_t, init_vars=tuple(init_vars)))
                        return dst, rec_t
                    if len(expr.args) != len(decl.fields):
                        raise TypeCheckError(f"Record '{expr.callee}' expects {len(decl.fields)} field(s), got {len(expr.args)}", expr.span)
                    lowered_fields = [self._lower_expr(a) for a in expr.args]
                    tp_names = {tp.name for tp in decl.type_params}
                    bindings = {}
                    for (_av, at), f in zip(lowered_fields, decl.fields, strict=True):
                        self._unify_type(f.type_node, at, tp_names, bindings, expr.span)
                    for tp in decl.type_params:
                        if tp.name not in bindings:
                            raise TypeCheckError(f"Could not infer generic type parameter '{tp.name}' for Record '{expr.callee}'", expr.span)
                    c_args = tuple(bindings[tp.name] for tp in decl.type_params)
                    rec_t = self._instantiate_record(expr.callee, c_args, expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRObjNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, record_type=rec_t, init_vars=tuple(av for av, _ in lowered_fields)))
                    return dst, rec_t
                sig = self._actions.get(expr.callee)
                if sig is not None:
                    return self._lower_action_call(sig, expr.args, expr.span)
                if expr.callee in self._records:
                    rec_t = self._records[expr.callee]
                    if len(expr.args) != len(rec_t.fields):
                        raise TypeCheckError(f"Record '{rec_t.name}' expects {len(rec_t.fields)} field(s), got {len(expr.args)}", expr.span)
                    init_vars: list[str] = []
                    for idx_f, ((_fn, ft), arg_e) in enumerate(zip(rec_t.fields, expr.args, strict=True)):
                        av, at = self._lower_expr(arg_e, expected_type=ft)
                        if not self._types_compatible(ft, at):
                            raise TypeCheckError(f"Record '{rec_t.name}' field {idx_f + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                        init_vars.append(av)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRObjNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, record_type=rec_t, init_vars=tuple(init_vars)))
                    return dst, rec_t
                if expr.callee in self._variant_lookup:
                    ch_t, var_desc = self._variant_lookup[expr.callee]
                    if len(expr.args) != len(var_desc.fields):
                        raise TypeCheckError(f"Choice variant '{var_desc.name}' expects {len(var_desc.fields)} argument(s), got {len(expr.args)}", expr.span)
                    p_vars: list[str] = []
                    p_types: list[ir.IRType] = []
                    for idx_p, ((_fn, ft), arg_e) in enumerate(zip(var_desc.fields, expr.args, strict=True)):
                        av, at = self._lower_expr(arg_e, expected_type=ft)
                        if not self._types_compatible(ft, at):
                            raise TypeCheckError(f"Variant '{var_desc.name}' arg {idx_p + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                        p_vars.append(av)
                        p_types.append(ft)
                    dst = self._new_temp()
                    self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=var_desc.tag, payload_vars=tuple(p_vars), payload_types=tuple(p_types)))
                    return dst, ch_t
                raise TypeCheckError(f"Undefined Action, Record, or Variant '{expr.callee}'", expr.span)
            case _:
                raise TypeCheckError(f"Unsupported expression {type(expr).__name__}", expr.span)

    def _expr_to_text_with_unit(self, arg: ast.Expr, span: SourceSpan) -> str:
        val_v, val_t = self._lower_expr(arg)
        if not isinstance(val_t, ir.IRText):
            txt_v = self._new_temp()
            self._instrs.append(
                ir.IRConvert(
                    span=span,
                    scope_id=self._current_scope_id,
                    dst=txt_v,
                    src=val_v,
                    src_type=val_t,
                    dst_type=ir.IRText(),
                )
            )
            val_v = txt_v
        if isinstance(arg, ast.QuantityLit) and arg.unit:
            unit_lit = f" {arg.unit}"
            self._intern_string(unit_lit)
            u_v = self._new_temp()
            self._instrs.append(
                ir.IRConst(span=span, scope_id=self._current_scope_id, dst=u_v, value=unit_lit, ir_type=ir.IRText())
            )
            joined_v = self._new_temp()
            self._instrs.append(
                ir.IRTextConcat(span=span, scope_id=self._current_scope_id, dst=joined_v, lhs=val_v, rhs=u_v)
            )
            return joined_v
        return val_v

    def _emit_screen_write(self, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if len(args) == 0:
            self._intern_string("")
            empty_v = self._new_temp()
            self._instrs.append(
                ir.IRConst(span=span, scope_id=self._current_scope_id, dst=empty_v, value="", ir_type=ir.IRText())
            )
            self._instrs.append(
                ir.IRScreenWrite(span=span, scope_id=self._current_scope_id, arg_var=empty_v, arg_type=ir.IRText())
            )
            return empty_v, ir.IRVoid()

        if len(args) == 1 and not (isinstance(args[0], ast.QuantityLit) and args[0].unit):
            arg_var, arg_type = self._lower_expr(args[0])
            self._instrs.append(
                ir.IRScreenWrite(span=span, scope_id=self._current_scope_id, arg_var=arg_var, arg_type=arg_type)
            )
            return arg_var, ir.IRVoid()

        parts = [self._expr_to_text_with_unit(arg, span) for arg in args]
        acc = parts[0]
        if len(parts) > 1:
            self._intern_string(" ")
            sp_v = self._new_temp()
            self._instrs.append(
                ir.IRConst(span=span, scope_id=self._current_scope_id, dst=sp_v, value=" ", ir_type=ir.IRText())
            )
            for p in parts[1:]:
                with_sp = self._new_temp()
                self._instrs.append(
                    ir.IRTextConcat(span=span, scope_id=self._current_scope_id, dst=with_sp, lhs=acc, rhs=sp_v)
                )
                acc = self._new_temp()
                self._instrs.append(
                    ir.IRTextConcat(span=span, scope_id=self._current_scope_id, dst=acc, lhs=with_sp, rhs=p)
                )
        self._instrs.append(
            ir.IRScreenWrite(span=span, scope_id=self._current_scope_id, arg_var=acc, arg_type=ir.IRText())
        )
        return acc, ir.IRVoid()

    def _lower_method_call(self, expr: ast.MethodCall, expected_type: ir.IRType | None = None) -> tuple[str, ir.IRType]:
        meth, args = expr.method, expr.args

        if isinstance(expr.receiver, ast.GenericTypeRef):
            g_name = expr.receiver.name
            if g_name == "Mutex" and meth == "New" and len(args) == 1:
                if len(expr.receiver.type_args) != 1:
                    raise TypeCheckError("Mutex<T>.New(val) requires 1 type argument", expr.receiver.span)
                elem_t = self._resolve_type(expr.receiver.type_args[0])
                iv, it = self._lower_expr(args[0], expected_type=elem_t)
                if not self._types_compatible(elem_t, it):
                    raise TypeCheckError(f"Mutex<{elem_t.name}>.New expects '{elem_t.name}', got '{it.name}'", args[0].span)
                dst = self._new_temp()
                m_t = ir.IRMutex(inner=elem_t)
                self._instrs.append(ir.IRMutexNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, init_var=iv, inner_type=elem_t))
                return dst, m_t
            if g_name == "Channel" and meth == "New" and len(args) == 0:
                if len(expr.receiver.type_args) != 1:
                    raise TypeCheckError("Channel<T>.New() requires 1 type argument", expr.receiver.span)
                elem_t = self._resolve_type(expr.receiver.type_args[0])
                is_arc_v = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=is_arc_v, value=1 if ir.is_arc_type(elem_t) else 0, ir_type=ir.IRBox()))
                dst = self._new_temp()
                ch_ret = ir.IRChannel(inner=elem_t)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_new", args=(is_arc_v,), arg_types=(ir.IRBox(),), dst=dst, return_type=ch_ret))
                return dst, ch_ret
            if g_name in self._generic_choices:
                c_args = tuple(self._resolve_type(a) for a in expr.receiver.type_args)
                ch_t = self._instantiate_choice(g_name, c_args, expr.receiver.span)
                for var_desc in ch_t.variants:
                    if var_desc.name == meth:
                        if len(args) != len(var_desc.fields):
                            raise TypeCheckError(f"Choice variant '{g_name}.{meth}' expects {len(var_desc.fields)} argument(s), got {len(args)}", expr.span)
                        p_vars: list[str] = []
                        p_types: list[ir.IRType] = []
                        for idx_p, ((_fn, ft), arg_e) in enumerate(zip(var_desc.fields, args, strict=True)):
                            av, at = self._lower_expr(arg_e, expected_type=ft)
                            if not self._types_compatible(ft, at):
                                raise TypeCheckError(f"Variant '{g_name}.{meth}' arg {idx_p + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                            p_vars.append(av)
                            p_types.append(ft)
                        dst = self._new_temp()
                        self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=var_desc.tag, payload_vars=tuple(p_vars), payload_types=tuple(p_types)))
                        return dst, ch_t
                raise TypeCheckError(f"Choice '{g_name}' has no variant '{meth}'", expr.span)
            raise TypeCheckError(f"Unknown generic receiver '{g_name}'", expr.receiver.span)

        if isinstance(expr.receiver, ast.VarRef):
            rec = expr.receiver.name
            # Aliased imported module call: Alias.ActionName(...)
            if rec in self._aliased_actions:
                mod_actions = self._aliased_actions[rec]
                sig = mod_actions.get(meth)
                if sig is None:
                    raise TypeCheckError(f"Module '{rec}' has no Action '{meth}'", expr.span)
                return self._lower_action_call(sig, args, expr.span)

            if rec in self._external_libs:
                lang, target = self._external_libs[rec]
                arg_vars: list[str] = []
                arg_types: list[ir.IRType] = []
                for arg in args:
                    av, at = self._lower_expr(arg)
                    arg_vars.append(av)
                    arg_types.append(at)
                if lang == "python":
                    ret_type: ir.IRType = (
                        expected_type
                        if isinstance(expected_type, (ir.IRBox, ir.IRFloat, ir.IRTruth, ir.IRText))
                        else ir.IRText()
                    )
                else:
                    ret_type = expected_type if expected_type is not None and not isinstance(expected_type, ir.IRVoid) else ir.IRBox()
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRExternalLibCall(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        lang=lang,
                        target=target,
                        function_name=meth,
                        arg_vars=tuple(arg_vars),
                        arg_types=tuple(arg_types),
                        dst=dst,
                        return_type=ret_type,
                    )
                )
                return dst, ret_type

            if rec == "Py":
                return self._lower_py_call(meth, args, expr.span)
            if rec == "ObjC":
                return self._lower_objc_call(meth, args, expr.span)
            if rec == "Screen" and meth == "Write":
                return self._emit_screen_write(args, expr.span)
            if rec == "Screen" and meth == "ReadAll" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_input_read_all", args=(), arg_types=(), dst=dst, return_type=ir.IRText())
                )
                return dst, ir.IRText()
            if rec == "CString" and meth == "ToText" and len(args) == 1:
                self._require_low("CString.ToText", expr.span)
                cv, ct = self._lower_expr(args[0])
                if not isinstance(ct, ir.IRCString):
                    raise TypeCheckError(f"CString.ToText expects CString, got '{ct.name}'", args[0].span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_cstring_to_text", args=(cv,), arg_types=(ir.IRCString(),), dst=dst, return_type=ir.IRText())
                )
                return dst, ir.IRText()

            if rec == "Text":
                if meth == "Length" and len(args) == 1:
                    av, at = self._lower_expr(args[0])
                    if not isinstance(at, ir.IRText):
                        raise TypeCheckError(f"Text.Length expects Text, got '{at.name}'", args[0].span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRTextLen(span=expr.span, scope_id=self._current_scope_id, dst=dst, text_var=av))
                    return dst, ir.IRBox()
                if meth == "Contains" and len(args) == 2:
                    hv, ht = self._lower_expr(args[0])
                    nv, nt = self._lower_expr(args[1])
                    if not (isinstance(ht, ir.IRText) and isinstance(nt, ir.IRText)):
                        raise TypeCheckError("Text.Contains expects (Text, Text)", expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRTextOp(span=expr.span, scope_id=self._current_scope_id, op="Contains", dst=dst, args=(hv, nv)))
                    return dst, ir.IRTruth()
                if meth == "Slice" and len(args) == 3:
                    tv, tt = self._lower_expr(args[0])
                    sv, st = self._lower_expr(args[1])
                    ev, et = self._lower_expr(args[2])
                    if not isinstance(tt, ir.IRText) or not (_is_int_type(st) and _is_int_type(et)):
                        raise TypeCheckError("Text.Slice expects (Text, Box, Box)", expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRTextOp(span=expr.span, scope_id=self._current_scope_id, op="Slice", dst=dst, args=(tv, sv, ev)))
                    return dst, ir.IRText()
                if meth in ("Trim", "Upper", "Lower") and len(args) == 1:
                    av, at = self._lower_expr(args[0])
                    if not isinstance(at, ir.IRText):
                        raise TypeCheckError(f"Text.{meth} expects Text", args[0].span)
                    rt_fn = {"Trim": "core_rt_text_trim", "Upper": "core_rt_text_upper", "Lower": "core_rt_text_lower"}[meth]
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(av,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRText()))
                    return dst, ir.IRText()
                if meth == "Replace" and len(args) == 3:
                    sv, st = self._lower_expr(args[0])
                    ov, ot = self._lower_expr(args[1])
                    nv, nt = self._lower_expr(args[2])
                    if not (isinstance(st, ir.IRText) and isinstance(ot, ir.IRText) and isinstance(nt, ir.IRText)):
                        raise TypeCheckError("Text.Replace expects (Text, Text, Text)", expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_replace", args=(sv, ov, nv), arg_types=(ir.IRText(), ir.IRText(), ir.IRText()), dst=dst, return_type=ir.IRText()))
                    return dst, ir.IRText()
                if meth in ("StartsWith", "EndsWith", "Find") and len(args) == 2:
                    av, at = self._lower_expr(args[0])
                    bv, bt = self._lower_expr(args[1])
                    if not (isinstance(at, ir.IRText) and isinstance(bt, ir.IRText)):
                        raise TypeCheckError(f"Text.{meth} expects (Text, Text)", expr.span)
                    rt_fn = {"StartsWith": "core_rt_text_starts_with", "EndsWith": "core_rt_text_ends_with", "Find": "core_rt_text_find"}[meth]
                    ret_t: ir.IRType = ir.IRBox() if meth == "Find" else ir.IRTruth()
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(av, bv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
                    return dst, ret_t
                if meth == "Split" and len(args) == 2:
                    sv, st = self._lower_expr(args[0])
                    sepv, sept = self._lower_expr(args[1])
                    if not (isinstance(st, ir.IRText) and isinstance(sept, ir.IRText)):
                        raise TypeCheckError("Text.Split expects (Text, Text)", expr.span)
                    dst = self._new_temp()
                    ret_l = ir.IRList(elem_type=ir.IRText())
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_split", args=(sv, sepv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_l))
                    return dst, ret_l
                if meth == "Join" and len(args) == 2:
                    lv, lt = self._lower_expr(args[0])
                    sepv, sept = self._lower_expr(args[1])
                    if not (isinstance(lt, ir.IRList) and isinstance(lt.elem_type, ir.IRText) and isinstance(sept, ir.IRText)):
                        raise TypeCheckError("Text.Join expects (List<Text>, Text)", expr.span)
                    dst = self._new_temp()
                    self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_join", args=(lv, sepv), arg_types=(lt, ir.IRText()), dst=dst, return_type=ir.IRText()))
                    return dst, ir.IRText()
                raise TypeCheckError(f"Invalid Text.{meth} call or argument count", expr.span)

        if isinstance(expr.receiver, ast.VarRef):
            rec = expr.receiver.name
            if rec == "Convert":
                if len(args) != 1:
                    raise TypeCheckError(f"Convert.{meth} expects exactly 1 argument", expr.span)
                av, at = self._lower_expr(args[0])
                dst = self._new_temp()
                if meth == "ToBox":
                    if not (isinstance(at, (ir.IRBox, ir.IRFloat, ir.IRText, ir.IRTruth)) or _is_int_type(at)):
                        raise TypeCheckError(f"Cannot convert '{at.name}' to Box", expr.span)
                    self._instrs.append(ir.IRConvert(span=expr.span, scope_id=self._current_scope_id, dst=dst, src=av, src_type=at, dst_type=ir.IRBox()))
                    return dst, ir.IRBox()
                if meth == "ToFloat":
                    if not (isinstance(at, (ir.IRBox, ir.IRFloat, ir.IRText)) or _is_int_type(at)):
                        raise TypeCheckError(f"Cannot convert '{at.name}' to Float", expr.span)
                    self._instrs.append(ir.IRConvert(span=expr.span, scope_id=self._current_scope_id, dst=dst, src=av, src_type=at, dst_type=ir.IRFloat()))
                    return dst, ir.IRFloat()
                if meth == "ToText":
                    if not (isinstance(at, (ir.IRBox, ir.IRFloat, ir.IRText, ir.IRTruth)) or _is_int_type(at)):
                        raise TypeCheckError(f"Cannot convert '{at.name}' to Text", expr.span)
                    self._instrs.append(ir.IRConvert(span=expr.span, scope_id=self._current_scope_id, dst=dst, src=av, src_type=at, dst_type=ir.IRText()))
                    return dst, ir.IRText()
                raise TypeCheckError(f"Unknown Convert method '{meth}'", expr.span)

            if (rec == "Input" and meth == "ReadLine") or (rec == "Screen" and meth == "Read"):
                if len(args) == 0:
                    pv = self._new_temp()
                    self._intern_string("")
                    self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=pv, value="", ir_type=ir.IRText()))
                elif len(args) == 1:
                    pv, pt = self._lower_expr(args[0])
                    if not isinstance(pt, ir.IRText):
                        raise TypeCheckError("Input.ReadLine prompt must be Text", args[0].span)
                else:
                    raise TypeCheckError("Input.ReadLine expects 0 or 1 Text argument", expr.span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRRuntimeCall(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        runtime_fn="core_rt_input_readline",
                        args=(pv,),
                        arg_types=(ir.IRText(),),
                        dst=dst,
                        return_type=ir.IRText(),
                    )
                )
                return dst, ir.IRText()

            if rec == "File":
                return self._lower_file_call(meth, args, expr.span)

            if rec == "Net":
                return self._lower_net_call(meth, args, expr.span)

            if rec == "Math":
                return self._lower_math_call(meth, args, expr.span)

            if rec == "Json":
                return self._lower_json_call(meth, args, expr.span)

            if rec == "Time":
                return self._lower_time_call(meth, args, expr.span)

            if rec == "Random":
                return self._lower_random_call(meth, args, expr.span)

            if rec == "Sys":
                return self._lower_sys_call(meth, args, expr.span)

            if rec == "Dir":
                return self._lower_dir_call(meth, args, expr.span)

            if rec == "Mem" and meth == "LiveObjects" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_mem_live_objects", args=(), arg_types=(), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()

            if rec == "Regex":
                return self._lower_regex_call(meth, args, expr.span)

            if rec == "Mutex" and meth == "New" and len(args) == 1:
                inner_exp = expected_type.inner if isinstance(expected_type, ir.IRMutex) else None
                iv, it = self._lower_expr(args[0], expected_type=inner_exp)
                dst = self._new_temp()
                m_t = ir.IRMutex(inner=it)
                self._instrs.append(ir.IRMutexNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, init_var=iv, inner_type=it))
                return dst, m_t

            if rec == "Channel" and meth == "New" and len(args) == 0:
                elem_t = expected_type.inner if isinstance(expected_type, ir.IRChannel) else ir.IRBox()
                is_arc_v = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=is_arc_v, value=1 if ir.is_arc_type(elem_t) else 0, ir_type=ir.IRBox()))
                dst = self._new_temp()
                ch_ret = ir.IRChannel(inner=elem_t)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_new", args=(is_arc_v,), arg_types=(ir.IRBox(),), dst=dst, return_type=ch_ret))
                return dst, ch_ret

            if rec in self._generic_choices and isinstance(expected_type, ir.IRChoice) and self._generic_choice_origins.get(expected_type.name) == rec:
                ch_t = expected_type
                for var_desc in ch_t.variants:
                    if var_desc.name == meth:
                        if len(args) != len(var_desc.fields):
                            raise TypeCheckError(f"Choice variant '{rec}.{meth}' expects {len(var_desc.fields)} argument(s), got {len(args)}", expr.span)
                        p_vars_g: list[str] = []
                        p_types_g: list[ir.IRType] = []
                        for idx_p, ((_fn, ft), arg_e) in enumerate(zip(var_desc.fields, args, strict=True)):
                            av, at = self._lower_expr(arg_e, expected_type=ft)
                            if not self._types_compatible(ft, at):
                                raise TypeCheckError(f"Variant '{rec}.{meth}' arg {idx_p + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                            p_vars_g.append(av)
                            p_types_g.append(ft)
                        dst = self._new_temp()
                        self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=var_desc.tag, payload_vars=tuple(p_vars_g), payload_types=tuple(p_types_g)))
                        return dst, ch_t
                raise TypeCheckError(f"Choice '{rec}' has no variant '{meth}'", expr.span)

            # Choice.Variant(...) payload constructor
            if rec in self._choices:
                ch_t = self._choices[rec]
                for var_desc in ch_t.variants:
                    if var_desc.name == meth:
                        if len(args) != len(var_desc.fields):
                            raise TypeCheckError(f"Choice variant '{rec}.{meth}' expects {len(var_desc.fields)} argument(s), got {len(args)}", expr.span)
                        p_vars = []
                        p_types = []
                        for idx_p, ((_fn, ft), arg_e) in enumerate(zip(var_desc.fields, args, strict=True)):
                            av, at = self._lower_expr(arg_e, expected_type=ft)
                            if not self._types_compatible(ft, at):
                                raise TypeCheckError(f"Variant '{rec}.{meth}' arg {idx_p + 1} expects '{ft.name}', got '{at.name}'", arg_e.span)
                            p_vars.append(av)
                            p_types.append(ft)
                        dst = self._new_temp()
                        self._instrs.append(ir.IREnumNew(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_type=ch_t, tag=var_desc.tag, payload_vars=tuple(p_vars), payload_types=tuple(p_types)))
                        return dst, ch_t
                raise TypeCheckError(f"Choice '{rec}' has no variant '{meth}'", expr.span)

        # Instance methods on any receiver expression (variables, chained calls, literals)
        recv_var, recv_type = self._lower_expr(expr.receiver)
        if isinstance(recv_type, ir.IRRecord):
            m_sigs = self._record_methods.get(recv_type.name, {})
            m_sig = m_sigs.get(meth)
            if m_sig is not None:
                expected_args = m_sig.params[1:]
                if len(args) != len(expected_args):
                    raise TypeCheckError(f"Method '{recv_type.name}.{meth}' expects {len(expected_args)} argument(s), got {len(args)}", expr.span)
                call_vars = [recv_var]
                for idx_a, (arg_e, (_pn, pt)) in enumerate(zip(args, expected_args, strict=True)):
                    av, at = self._lower_expr(arg_e, expected_type=pt)
                    if not self._types_compatible(pt, at):
                        raise TypeCheckError(f"Argument {idx_a + 1} type mismatch calling '{recv_type.name}.{meth}'", arg_e.span)
                    call_vars.append(av)
                dst = None if isinstance(m_sig.return_type, ir.IRVoid) else self._new_temp()
                self._instrs.append(
                    ir.IRCall(span=expr.span, scope_id=self._current_scope_id, callee=m_sig.mangled_name, args=tuple(call_vars), dst=dst, return_type=m_sig.return_type)
                )
                return (dst or ""), m_sig.return_type
        if isinstance(recv_type, ir.IRDyn):
            for m_idx, (m_name, m_pts, m_rt) in enumerate(recv_type.methods):
                if m_name == meth:
                    if len(args) != len(m_pts):
                        raise TypeCheckError(f"Dyn method '{recv_type.contract_name}.{meth}' expects {len(m_pts)} argument(s), got {len(args)}", expr.span)
                    c_vars: list[str] = []
                    for a_i, (a_e, p_t) in enumerate(zip(args, m_pts, strict=True)):
                        av, at = self._lower_expr(a_e, expected_type=p_t)
                        if not self._types_compatible(p_t, at):
                            raise TypeCheckError(f"Arg {a_i + 1} type mismatch calling '{recv_type.contract_name}.{meth}'", a_e.span)
                        c_vars.append(av)
                    dst = None if isinstance(m_rt, ir.IRVoid) else self._new_temp()
                    self._instrs.append(
                        ir.IRDynCall(
                            span=expr.span,
                            scope_id=self._current_scope_id,
                            dst=dst,
                            dyn_var=recv_var,
                            method_index=m_idx,
                            arg_vars=tuple(c_vars),
                            arg_types=m_pts,
                            return_type=m_rt,
                        )
                    )
                    return (dst or ""), m_rt
            raise TypeCheckError(f"Contract '{recv_type.contract_name}' has no method '{meth}'", expr.span)
        if isinstance(recv_type, ir.IRText):
            if meth in ("Length", "Len") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRTextLen(span=expr.span, scope_id=self._current_scope_id, dst=dst, text_var=recv_var))
                return dst, ir.IRBox()
            if meth in ("Trim", "Upper", "Lower") and len(args) == 0:
                rt_fn = {"Trim": "core_rt_text_trim", "Upper": "core_rt_text_upper", "Lower": "core_rt_text_lower"}[meth]
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(recv_var,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRText()))
                return dst, ir.IRText()
            if meth == "Replace" and len(args) == 2:
                ov, ot = self._lower_expr(args[0])
                nv, nt = self._lower_expr(args[1])
                if not (isinstance(ot, ir.IRText) and isinstance(nt, ir.IRText)):
                    raise TypeCheckError("Text.Replace expects (Text, Text)", expr.span)
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_replace", args=(recv_var, ov, nv), arg_types=(ir.IRText(), ir.IRText(), ir.IRText()), dst=dst, return_type=ir.IRText()))
                return dst, ir.IRText()
            if meth in ("Contains", "Has") and len(args) == 1:
                nv, nt = self._lower_expr(args[0])
                if not isinstance(nt, ir.IRText):
                    raise TypeCheckError("Text.Contains expects Text", args[0].span)
                dst = self._new_temp()
                self._instrs.append(ir.IRTextOp(span=expr.span, scope_id=self._current_scope_id, op="Contains", dst=dst, args=(recv_var, nv)))
                return dst, ir.IRTruth()
            if meth in ("StartsWith", "Starts", "EndsWith", "Ends", "Find") and len(args) == 1:
                bv, bt = self._lower_expr(args[0])
                if not isinstance(bt, ir.IRText):
                    raise TypeCheckError(f"Text.{meth} expects Text", args[0].span)
                rt_fn = {
                    "StartsWith": "core_rt_text_starts_with",
                    "Starts": "core_rt_text_starts_with",
                    "EndsWith": "core_rt_text_ends_with",
                    "Ends": "core_rt_text_ends_with",
                    "Find": "core_rt_text_find",
                }[meth]
                ret_t = ir.IRBox() if meth == "Find" else ir.IRTruth()
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(recv_var, bv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
                return dst, ret_t
            if meth == "Split" and len(args) == 1:
                sepv, sept = self._lower_expr(args[0])
                if not isinstance(sept, ir.IRText):
                    raise TypeCheckError("Text.Split expects Text separator", args[0].span)
                dst = self._new_temp()
                ret_l = ir.IRList(elem_type=ir.IRText())
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_split", args=(recv_var, sepv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_l))
                return dst, ret_l
            if meth == "ToCString" and len(args) == 0:
                self._require_low("Text.ToCString", expr.span)
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_to_cstring", args=(recv_var,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRCString()))
                return dst, ir.IRCString()
            if meth == "Slice" and len(args) == 2:
                sv, st = self._lower_expr(args[0])
                ev, et = self._lower_expr(args[1])
                if not (_is_int_type(st) and _is_int_type(et)):
                    raise TypeCheckError("Text.Slice expects (Box, Box)", expr.span)
                dst = self._new_temp()
                self._instrs.append(ir.IRTextOp(span=expr.span, scope_id=self._current_scope_id, op="Slice", dst=dst, args=(recv_var, sv, ev)))
                return dst, ir.IRText()
        if isinstance(recv_type, ir.IROption):
            if meth in ("IsSome", "HasValue", "IsNone", "IsEmpty") and len(args) == 0:
                tag_v = self._new_temp()
                one_v = self._new_temp()
                dst = self._new_temp()
                self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=recv_var))
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=one_v, value=1 if meth in ("IsSome", "HasValue") else 0, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=dst, lhs=tag_v, rhs=one_v, operand_type=ir.IRBox()))
                return dst, ir.IRTruth()
            if meth in ("Unwrap", "Get") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_option_unwrap", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_var=recv_var, field_index=0, field_type=recv_type.inner))
                return dst, recv_type.inner
            if meth in ("UnwrapOr", "Or") and len(args) == 1:
                dv, dt = self._lower_expr(args[0], expected_type=recv_type.inner)
                if not self._types_compatible(recv_type.inner, dt):
                    raise TypeCheckError("Option.UnwrapOr default type mismatch", args[0].span)
                tag_v = self._new_temp()
                one_v = self._new_temp()
                is_some = self._new_temp()
                dst = self._new_temp()
                some_lbl = self._new_label("opt_some")
                none_lbl = self._new_label("opt_none")
                end_lbl = self._new_label("opt_end")
                self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=recv_var))
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=one_v, value=1, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_some, lhs=tag_v, rhs=one_v, operand_type=ir.IRBox()))
                self._instrs.append(ir.IRCondBranch(span=expr.span, scope_id=self._current_scope_id, cond_var=is_some, true_label=some_lbl, false_label=none_lbl))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=some_lbl))
                self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_var=recv_var, field_index=0, field_type=recv_type.inner))
                self._instrs.append(ir.IRJump(span=expr.span, scope_id=self._current_scope_id, target_label=end_lbl))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=none_lbl))
                self._instrs.append(ir.IRCopy(span=expr.span, scope_id=self._current_scope_id, dst=dst, src=dv, ir_type=recv_type.inner))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=end_lbl))
                return dst, recv_type.inner
        if isinstance(recv_type, ir.IRResult):
            if meth in ("IsOk", "IsErr") and len(args) == 0:
                tag_v = self._new_temp()
                zero_v = self._new_temp()
                dst = self._new_temp()
                self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=recv_var))
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_v, value=0 if meth == "IsOk" else 1, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=dst, lhs=tag_v, rhs=zero_v, operand_type=ir.IRBox()))
                return dst, ir.IRTruth()
            if meth in ("Unwrap", "Get") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_result_unwrap", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_var=recv_var, field_index=0, field_type=recv_type.ok_type))
                return dst, recv_type.ok_type
            if meth in ("UnwrapErr", "GetErr") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_result_unwrap_err", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_var=recv_var, field_index=0, field_type=recv_type.err_type))
                return dst, recv_type.err_type
            if meth in ("UnwrapOr", "Or") and len(args) == 1:
                dv, dt = self._lower_expr(args[0], expected_type=recv_type.ok_type)
                if not self._types_compatible(recv_type.ok_type, dt):
                    raise TypeCheckError("Result.UnwrapOr default type mismatch", args[0].span)
                tag_v = self._new_temp()
                zero_v = self._new_temp()
                is_ok = self._new_temp()
                dst = self._new_temp()
                ok_lbl = self._new_label("res_ok")
                err_lbl = self._new_label("res_err")
                end_lbl = self._new_label("res_end")
                self._instrs.append(ir.IREnumTag(span=expr.span, scope_id=self._current_scope_id, dst=tag_v, enum_var=recv_var))
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=is_ok, lhs=tag_v, rhs=zero_v, operand_type=ir.IRBox()))
                self._instrs.append(ir.IRCondBranch(span=expr.span, scope_id=self._current_scope_id, cond_var=is_ok, true_label=ok_lbl, false_label=err_lbl))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=ok_lbl))
                self._instrs.append(ir.IREnumGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, enum_var=recv_var, field_index=0, field_type=recv_type.ok_type))
                self._instrs.append(ir.IRJump(span=expr.span, scope_id=self._current_scope_id, target_label=end_lbl))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=err_lbl))
                self._instrs.append(ir.IRCopy(span=expr.span, scope_id=self._current_scope_id, dst=dst, src=dv, ir_type=recv_type.ok_type))
                self._instrs.append(ir.IRLabel(span=expr.span, scope_id=self._current_scope_id, name=end_lbl))
                return dst, recv_type.ok_type
        if isinstance(recv_type, ir.IRList):
            if meth == "Push" and len(args) == 1:
                vv, vt = self._lower_expr(args[0])
                if not self._types_compatible(recv_type.elem_type, vt):
                    raise TypeCheckError(f"List.Push expects '{recv_type.elem_type.name}', got '{vt.name}'", args[0].span)
                self._instrs.append(ir.IRListPush(span=expr.span, scope_id=self._current_scope_id, list_var=recv_var, val_var=vv, elem_type=recv_type.elem_type))
                return "", ir.IRVoid()
            if meth == "Pop" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRListPop(span=expr.span, scope_id=self._current_scope_id, dst=dst, list_var=recv_var, elem_type=recv_type.elem_type))
                return dst, recv_type.elem_type
            if meth in ("Length", "Len") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRListLen(span=expr.span, scope_id=self._current_scope_id, dst=dst, list_var=recv_var))
                return dst, ir.IRBox()
            if meth in ("Contains", "Has") and len(args) == 1:
                vv, vt = self._lower_expr(args[0], expected_type=recv_type.elem_type)
                if not self._types_compatible(recv_type.elem_type, vt):
                    raise TypeCheckError("List.Contains element type mismatch", args[0].span)
                is_txt = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=is_txt, value=1 if isinstance(recv_type.elem_type, ir.IRText) else 0, ir_type=ir.IRBox()))
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_list_contains", args=(recv_var, vv, is_txt), arg_types=(recv_type, recv_type.elem_type, ir.IRBox()), dst=dst, return_type=ir.IRTruth()))
                return dst, ir.IRTruth()
            if meth == "Reverse" and len(args) == 0:
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_list_reverse", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth == "Sort" and len(args) == 0:
                kind = 2 if isinstance(recv_type.elem_type, ir.IRText) else (1 if isinstance(recv_type.elem_type, ir.IRFloat) else 0)
                kv = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=kv, value=kind, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_list_sort", args=(recv_var, kv), arg_types=(recv_type, ir.IRBox()), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth in ("RemoveAt", "Drop") and len(args) == 1:
                iv, it = self._lower_expr(args[0])
                if not _is_int_type(it):
                    raise TypeCheckError("List.RemoveAt index must be Box", args[0].span)
                chk = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=chk, value=1 if self._mode == CoreMode.HIGH else 0, ir_type=ir.IRBox()))
                dst = self._new_temp()
                self._instrs.append(ir.IRListGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, list_var=recv_var, index_var=iv, elem_type=recv_type.elem_type, bounds_checked=(self._mode == CoreMode.HIGH)))
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_list_remove_at", args=(recv_var, iv, chk), arg_types=(recv_type, ir.IRBox(), ir.IRBox()), dst=None, return_type=ir.IRVoid()))
                return dst, recv_type.elem_type
            if meth == "Clear" and len(args) == 0:
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_list_clear", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth in ("Map", "Filter", "Any", "All") and len(args) == 1:
                return self._lower_list_higher_order(recv_var, recv_type, meth, args[0], expr.span)
            if meth == "Reduce" and len(args) == 2:
                return self._lower_list_reduce(recv_var, recv_type, args[0], args[1], expr.span)
        if isinstance(recv_type, ir.IRArray):
            if meth in ("Length", "Len") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=dst, value=recv_type.length, ir_type=ir.IRBox()))
                return dst, ir.IRBox()
        if isinstance(recv_type, ir.IRMap):
            if meth == "Set" and len(args) == 2:
                kv, kt = self._lower_expr(args[0])
                vv, vt = self._lower_expr(args[1])
                if not self._types_compatible(recv_type.key_type, kt) or not self._types_compatible(recv_type.value_type, vt):
                    raise TypeCheckError("Map.Set key/value type mismatch", expr.span)
                self._instrs.append(
                    ir.IRMapSet(span=expr.span, scope_id=self._current_scope_id, map_var=recv_var, key_var=kv, val_var=vv, key_type=recv_type.key_type, value_type=recv_type.value_type)
                )
                return "", ir.IRVoid()
            if meth == "Get" and len(args) == 1:
                kv, kt = self._lower_expr(args[0])
                if not self._types_compatible(recv_type.key_type, kt):
                    raise TypeCheckError("Map.Get key type mismatch", expr.span)
                dst = self._new_temp()
                self._instrs.append(
                    ir.IRMapGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, map_var=recv_var, key_var=kv, key_type=recv_type.key_type, value_type=recv_type.value_type)
                )
                return dst, recv_type.value_type
            if meth == "Has" and len(args) == 1:
                kv, kt = self._lower_expr(args[0])
                if not self._types_compatible(recv_type.key_type, kt):
                    raise TypeCheckError("Map.Has key type mismatch", expr.span)
                dst = self._new_temp()
                self._instrs.append(ir.IRMapHas(span=expr.span, scope_id=self._current_scope_id, dst=dst, map_var=recv_var, key_var=kv, key_type=recv_type.key_type))
                return dst, ir.IRTruth()
            if meth in ("Remove", "Drop") and len(args) == 1:
                kv, kt = self._lower_expr(args[0])
                if not self._types_compatible(recv_type.key_type, kt):
                    raise TypeCheckError("Map.Remove key type mismatch", expr.span)
                dst = self._new_temp()
                self._instrs.append(ir.IRMapRemove(span=expr.span, scope_id=self._current_scope_id, dst=dst, map_var=recv_var, key_var=kv, key_type=recv_type.key_type))
                return dst, ir.IRTruth()
            if meth in ("Length", "Len") and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRMapLen(span=expr.span, scope_id=self._current_scope_id, dst=dst, map_var=recv_var))
                return dst, ir.IRBox()
            if meth == "Keys" and len(args) == 0:
                dst = self._new_temp()
                ret_l = ir.IRList(elem_type=recv_type.key_type)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_map_keys", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ret_l))
                return dst, ret_l
            if meth == "Clear" and len(args) == 0:
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_map_clear", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
        if isinstance(recv_type, ir.IRJsonValue):
            if meth in ("IsNull", "IsTruth", "IsNumber", "IsText", "IsArray", "IsObject") and len(args) == 0:
                want_kind = {"IsNull": 0, "IsTruth": 1, "IsNumber": 2, "IsText": 3, "IsArray": 4, "IsObject": 5}[meth]
                kv = self._new_temp()
                cv = self._new_temp()
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_kind", args=(recv_var,), arg_types=(recv_type,), dst=kv, return_type=ir.IRBox()))
                self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=cv, value=want_kind, ir_type=ir.IRBox()))
                self._instrs.append(ir.IRCompare(span=expr.span, scope_id=self._current_scope_id, op="Is Equal To", dst=dst, lhs=kv, rhs=cv, operand_type=ir.IRBox()))
                return dst, ir.IRTruth()
            if meth == "AsTruth" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_as_truth", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRTruth()))
                return dst, ir.IRTruth()
            if meth == "AsBox" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_as_box", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()
            if meth == "AsFloat" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_as_f64", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRFloat()))
                return dst, ir.IRFloat()
            if meth == "AsText" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_as_text", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRText()))
                return dst, ir.IRText()
            if meth == "Length" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_len", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()
            if meth == "Get" and len(args) == 1:
                kv, kt = self._lower_expr(args[0])
                if not isinstance(kt, ir.IRText):
                    raise TypeCheckError("JsonValue.Get expects Text key", args[0].span)
                dst = self._new_temp()
                ret_opt = ir.IROption(inner=ir.IRJsonValue())
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_obj_get", args=(recv_var, kv), arg_types=(recv_type, ir.IRText()), dst=dst, return_type=ret_opt))
                return dst, ret_opt
            if meth == "At" and len(args) == 1:
                iv, it = self._lower_expr(args[0])
                if not _is_int_type(it):
                    raise TypeCheckError("JsonValue.At expects Box index", args[0].span)
                dst = self._new_temp()
                ret_opt = ir.IROption(inner=ir.IRJsonValue())
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_arr_at", args=(recv_var, iv), arg_types=(recv_type, ir.IRBox()), dst=dst, return_type=ret_opt))
                return dst, ret_opt
            if meth == "Keys" and len(args) == 0:
                dst = self._new_temp()
                ret_l = ir.IRList(elem_type=ir.IRText())
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_keys", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ret_l))
                return dst, ret_l
            if meth == "Set" and len(args) == 2:
                kv, kt = self._lower_expr(args[0])
                vv, vt = self._lower_expr(args[1])
                if not (isinstance(kt, ir.IRText) and isinstance(vt, ir.IRJsonValue)):
                    raise TypeCheckError("JsonValue.Set expects (Text, JsonValue)", expr.span)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_obj_set", args=(recv_var, kv, vv), arg_types=(recv_type, ir.IRText(), ir.IRJsonValue()), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth == "Push" and len(args) == 1:
                vv, vt = self._lower_expr(args[0])
                if not isinstance(vt, ir.IRJsonValue):
                    raise TypeCheckError("JsonValue.Push expects JsonValue", args[0].span)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_arr_push", args=(recv_var, vv), arg_types=(recv_type, ir.IRJsonValue()), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth == "Stringify" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_stringify", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRText()))
                return dst, ir.IRText()
        if isinstance(recv_type, ir.IRMutex):
            if meth == "Get" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRMutexGet(span=expr.span, scope_id=self._current_scope_id, dst=dst, mutex_var=recv_var, inner_type=recv_type.inner, locked=True))
                return dst, recv_type.inner
            if meth == "Set" and len(args) == 1:
                vv, vt = self._lower_expr(args[0], expected_type=recv_type.inner)
                if not self._types_compatible(recv_type.inner, vt):
                    raise TypeCheckError("Mutex.Set value type mismatch", args[0].span)
                self._instrs.append(ir.IRMutexSet(span=expr.span, scope_id=self._current_scope_id, mutex_var=recv_var, val_var=vv, inner_type=recv_type.inner, locked=True))
                return "", ir.IRVoid()
            if meth == "Update" and len(args) == 1:
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_mutex_lock", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                cur_v = self._new_temp()
                self._instrs.append(ir.IRMutexGet(span=expr.span, scope_id=self._current_scope_id, dst=cur_v, mutex_var=recv_var, inner_type=recv_type.inner, locked=False))
                new_v, new_t = self._lower_callback(args[0], (cur_v,), (recv_type.inner,), expr.span)
                if not self._types_compatible(recv_type.inner, new_t):
                    raise TypeCheckError(f"Mutex.Update callback must return '{recv_type.inner.name}', got '{new_t.name}'", args[0].span)
                self._instrs.append(ir.IRMutexSet(span=expr.span, scope_id=self._current_scope_id, mutex_var=recv_var, val_var=new_v, inner_type=recv_type.inner, locked=False))
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_mutex_unlock", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
        if isinstance(recv_type, ir.IRChannel):
            if meth == "Send" and len(args) == 1:
                vv, vt = self._lower_expr(args[0], expected_type=recv_type.inner)
                if not self._types_compatible(recv_type.inner, vt):
                    raise TypeCheckError("Channel.Send element type mismatch", args[0].span)
                self._instrs.append(ir.IRChanSend(span=expr.span, scope_id=self._current_scope_id, chan_var=recv_var, val_var=vv, elem_type=recv_type.inner))
                return "", ir.IRVoid()
            if meth == "Recv" and len(args) == 0:
                dst = self._new_temp()
                ret_opt = ir.IROption(inner=recv_type.inner)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_recv", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ret_opt))
                return dst, ret_opt
            if meth == "TryRecv" and len(args) == 0:
                dst = self._new_temp()
                ret_opt = ir.IROption(inner=recv_type.inner)
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_try_recv", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ret_opt))
                return dst, ret_opt
            if meth == "Close" and len(args) == 0:
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_close", args=(recv_var,), arg_types=(recv_type,), dst=None, return_type=ir.IRVoid()))
                return "", ir.IRVoid()
            if meth == "Length" and len(args) == 0:
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=expr.span, scope_id=self._current_scope_id, runtime_fn="core_rt_chan_len", args=(recv_var,), arg_types=(recv_type,), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()

        raise TypeCheckError(f"Unknown method '{recv_type.name}.{meth}'", expr.span)

    def _try_lower_simple_builtin(
        self,
        name: str,
        args: tuple[ast.Expr, ...],
        span: SourceSpan,
    ) -> tuple[str, ir.IRType] | None:
        key = name.lower()
        if key in ("ask", "input"):
            if len(args) == 0:
                pv = self._new_temp()
                self._intern_string("")
                self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=pv, value="", ir_type=ir.IRText()))
            elif len(args) == 1:
                pv, pt = self._lower_expr(args[0])
                if not isinstance(pt, ir.IRText):
                    raise TypeCheckError("Ask prompt must be Text", args[0].span)
            else:
                raise TypeCheckError("Ask expects 0 or 1 Text argument", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(
                    span=span,
                    scope_id=self._current_scope_id,
                    runtime_fn="core_rt_input_readline",
                    args=(pv,),
                    arg_types=(ir.IRText(),),
                    dst=dst,
                    return_type=ir.IRText(),
                )
            )
            return dst, ir.IRText()

        conv_map = {"int": ir.IRBox(), "float": ir.IRFloat(), "num": ir.IRFloat(), "str": ir.IRText()}
        if key in conv_map:
            if len(args) != 1:
                raise TypeCheckError(f"{name} expects exactly 1 argument", span)
            av, at = self._lower_expr(args[0])
            target_t = conv_map[key]
            dst = self._new_temp()
            self._instrs.append(ir.IRConvert(span=span, scope_id=self._current_scope_id, dst=dst, src=av, src_type=at, dst_type=target_t))
            return dst, target_t

        if key == "len":
            if len(args) != 1:
                raise TypeCheckError("Len expects exactly 1 argument", span)
            av, at = self._lower_expr(args[0])
            dst = self._new_temp()
            if isinstance(at, ir.IRText):
                self._instrs.append(ir.IRTextLen(span=span, scope_id=self._current_scope_id, dst=dst, text_var=av))
            elif isinstance(at, ir.IRList):
                self._instrs.append(ir.IRListLen(span=span, scope_id=self._current_scope_id, dst=dst, list_var=av))
            elif isinstance(at, ir.IRArray):
                self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=dst, value=at.length, ir_type=ir.IRBox()))
            elif isinstance(at, ir.IRMap):
                self._instrs.append(ir.IRMapLen(span=span, scope_id=self._current_scope_id, dst=dst, map_var=av))
            else:
                raise TypeCheckError(f"Len is not supported on '{at.name}'", args[0].span)
            return dst, ir.IRBox()

        if key == "join":
            if len(args) != 2:
                raise TypeCheckError("Join expects (List<Text>, Text)", span)
            lv, lt = self._lower_expr(args[0])
            sepv, sept = self._lower_expr(args[1])
            if not (isinstance(lt, ir.IRList) and isinstance(lt.elem_type, ir.IRText) and isinstance(sept, ir.IRText)):
                raise TypeCheckError("Join expects (List<Text>, Text)", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_text_join", args=(lv, sepv), arg_types=(lt, ir.IRText()), dst=dst, return_type=ir.IRText())
            )
            return dst, ir.IRText()

        math_map = {
            "sqrt": "Sqrt", "pow": "Pow", "abs": "Abs", "floor": "Floor",
            "ceil": "Ceil", "round": "Round", "sin": "Sin", "cos": "Cos",
            "tan": "Tan", "log": "Log", "min": "Min", "max": "Max", "clamp": "Clamp",
        }
        if key in math_map:
            return self._lower_math_call(math_map[key], args, span)

        json_map = {"parsejson": "ParseObject", "tojson": "StringifyMap", "jsonget": "Get"}
        if key in json_map:
            return self._lower_json_call(json_map[key], args, span)

        file_map = {"readfile": "Read", "writefile": "Write", "appendfile": "Append", "hasfile": "Exists", "deletefile": "Delete"}
        if key in file_map:
            return self._lower_file_call(file_map[key], args, span)

        dir_map = {"hasdir": "Exists", "makedir": "Create", "listdir": "List"}
        if key in dir_map:
            return self._lower_dir_call(dir_map[key], args, span)

        net_map = {
            "listen": "TcpListen", "port": "LocalPort", "accept": "TcpAccept",
            "connect": "TcpConnect", "send": "Send", "recv": "Receive",
            "close": "Close", "httpget": "HttpGet",
        }
        if key in net_map:
            return self._lower_net_call(net_map[key], args, span)

        time_map = {"now": "NowMs", "sleep": "SleepMs"}
        if key in time_map:
            return self._lower_time_call(time_map[key], args, span)

        rand_map = {"seed": "Seed", "randint": "Int", "randfloat": "Float"}
        if key in rand_map:
            return self._lower_random_call(rand_map[key], args, span)

        sys_map = {"args": "Args", "env": "Env", "exit": "Exit", "runcmd": "Exec"}
        if key in sys_map:
            return self._lower_sys_call(sys_map[key], args, span)

        return None

    def _collect_free_vars(self, expr: ast.Expr, bound: set[str]) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()

        def visit(node: ast.Expr, cur_bound: set[str]) -> None:
            match node:
                case ast.VarRef():
                    if node.name not in cur_bound and node.name not in seen:
                        if self._lookup_var(node.name, node.span) is not None:
                            seen.add(node.name)
                            found.append(node.name)
                case ast.UnaryOp():
                    visit(node.operand, cur_bound)
                case ast.QuantityLit():
                    visit(node.value, cur_bound)
                case ast.BinaryOp():
                    visit(node.left, cur_bound)
                    visit(node.right, cur_bound)
                case ast.InterpolatedText():
                    for p in node.parts:
                        visit(p, cur_bound)
                case ast.ListLit():
                    for e in node.elements:
                        visit(e, cur_bound)
                case ast.MapLit():
                    for k, v in node.entries:
                        visit(k, cur_bound)
                        visit(v, cur_bound)
                case ast.OptionSome() | ast.ResultOk() | ast.ResultErr():
                    visit(node.value, cur_bound)
                case ast.TryExpr():
                    visit(node.expr, cur_bound)
                case ast.RangeExpr():
                    visit(node.start, cur_bound)
                    visit(node.end, cur_bound)
                case ast.IndexAccess():
                    visit(node.collection, cur_bound)
                    visit(node.index, cur_bound)
                case ast.FieldAccess():
                    visit(node.base, cur_bound)
                case ast.MethodCall():
                    visit(node.receiver, cur_bound)
                    for a in node.args:
                        visit(a, cur_bound)
                case ast.ActionCall():
                    if node.callee not in cur_bound and node.callee not in seen and self._lookup_var(node.callee, node.span) is not None:
                        seen.add(node.callee)
                        found.append(node.callee)
                    for a in node.args:
                        visit(a, cur_bound)
                case ast.LambdaExpr():
                    inner_bound = set(cur_bound) | {p.name for p in node.params}
                    visit(node.body, inner_bound)
                case _:
                    pass

        visit(expr, bound)
        return found

    def _synthesize_action_wrapper(self, sig: _ActionSig, span: SourceSpan) -> tuple[str, ir.IRType]:
        self._closure_counter += 1
        fn_name = f"__core_closure_{self._closure_counter}"
        saved = (self._instrs, self._scopes, self._scope_ids, self._current_return_type, self._mode)
        self._instrs = []
        self._scopes = []
        self._scope_ids = []
        self._current_return_type = ir.IRBox()
        self._enter_scope(span)
        for pn, pt in sig.params:
            self._declare_var(pn, pt, span)
        for idx_p, (pn, pt) in enumerate(sig.params):
            self._instrs.append(ir.IRSlotLoad(span=span, scope_id=self._current_scope_id, dst=pn, arr_var="__args", index=idx_p, value_type=pt))
        if isinstance(sig.return_type, ir.IRVoid):
            self._instrs.append(ir.IRCall(span=span, scope_id=self._current_scope_id, callee=sig.mangled_name, args=tuple(pn for pn, _ in sig.params), dst=None, return_type=ir.IRVoid()))
            zero_v = self._new_temp()
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
            self._instrs.append(ir.IRReturn(span=span, scope_id=self._current_scope_id, value_var=zero_v, return_type=ir.IRBox()))
        else:
            res_v = self._new_temp()
            packed_v = self._new_temp()
            self._instrs.append(ir.IRCall(span=span, scope_id=self._current_scope_id, callee=sig.mangled_name, args=tuple(pn for pn, _ in sig.params), dst=res_v, return_type=sig.return_type))
            self._instrs.append(ir.IRSlotPack(span=span, scope_id=self._current_scope_id, dst=packed_v, src_var=res_v, src_type=sig.return_type))
            self._instrs.append(ir.IRReturn(span=span, scope_id=self._current_scope_id, value_var=packed_v, return_type=ir.IRBox()))
        self._exit_scope(span)
        c_fn = ir.IRFunction(
            name=fn_name,
            params=(("__env", ir.IRPointer(pointee=ir.IRBox())), ("__args", ir.IRPointer(pointee=ir.IRBox()))),
            return_type=ir.IRBox(),
            mode=sig.origin_mode,
            instructions=list(self._instrs),
            span=span,
        )
        self._synthesized_closures.append(c_fn)
        self._instrs, self._scopes, self._scope_ids, self._current_return_type, self._mode = saved
        fn_t = ir.IRFn(param_types=tuple(pt for _, pt in sig.params), return_type=sig.return_type)
        dst = self._new_temp()
        self._instrs.append(ir.IRClosureNew(span=span, scope_id=self._current_scope_id, dst=dst, fn_name=fn_name, capture_vars=(), capture_types=(), fn_type=fn_t))
        return dst, fn_t

    def _lower_lambda_expr(self, expr: ast.LambdaExpr, expected_type: ir.IRType | None = None) -> tuple[str, ir.IRType]:
        if len(expr.params) > 5:
            raise TypeCheckError("Closures support at most 5 parameters", expr.span)
        exp_fn = expected_type if isinstance(expected_type, ir.IRFn) else None
        if exp_fn is not None and len(exp_fn.param_types) != len(expr.params):
            raise TypeCheckError(
                f"Lambda has {len(expr.params)} parameter(s), expected {len(exp_fn.param_types)}",
                expr.span,
            )
        param_types: list[ir.IRType] = []
        for idx_p, lp in enumerate(expr.params):
            if lp.type_node is not None:
                param_types.append(self._resolve_type(lp.type_node))
            elif exp_fn is not None:
                param_types.append(exp_fn.param_types[idx_p])
            else:
                raise TypeCheckError(
                    f"Lambda parameter '{lp.name}' requires a type annotation when not inferred",
                    lp.span,
                )

        cap_names = self._collect_free_vars(expr.body, {p.name for p in expr.params})
        cap_vars: list[str] = []
        cap_types: list[ir.IRType] = []
        for cn in cap_names:
            sym = self._lookup_var(cn, expr.span)
            assert sym is not None
            cap_vars.append(sym.name)
            cap_types.append(sym.ir_type)

        self._closure_counter += 1
        fn_name = f"__core_closure_{self._closure_counter}"
        saved = (self._instrs, self._scopes, self._scope_ids, self._current_return_type, self._mode)
        self._instrs = []
        self._scopes = []
        self._scope_ids = []
        self._current_return_type = ir.IRBox()
        self._enter_scope(expr.span)
        for idx_c, (cn, ct) in enumerate(zip(cap_names, cap_types, strict=True)):
            self._declare_var(cn, ct, expr.span)
            self._instrs.append(ir.IRSlotLoad(span=expr.span, scope_id=self._current_scope_id, dst=cn, arr_var="__env", index=idx_c, value_type=ct))
        for idx_p, (lp, pt) in enumerate(zip(expr.params, param_types, strict=True)):
            self._declare_var(lp.name, pt, lp.span)
            self._instrs.append(ir.IRSlotLoad(span=lp.span, scope_id=self._current_scope_id, dst=lp.name, arr_var="__args", index=idx_p, value_type=pt))

        ret_exp = exp_fn.return_type if exp_fn is not None else None
        body_v, body_t = self._lower_expr(expr.body, expected_type=ret_exp)
        if exp_fn is not None and not self._types_compatible(exp_fn.return_type, body_t):
            raise TypeCheckError(
                f"Lambda returns '{body_t.name}', expected '{exp_fn.return_type.name}'",
                expr.body.span,
            )
        if isinstance(body_t, ir.IRVoid):
            zero_v = self._new_temp()
            self._instrs.append(ir.IRConst(span=expr.span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
            self._instrs.append(ir.IRReturn(span=expr.span, scope_id=self._current_scope_id, value_var=zero_v, return_type=ir.IRBox()))
        else:
            packed_v = self._new_temp()
            self._instrs.append(ir.IRSlotPack(span=expr.span, scope_id=self._current_scope_id, dst=packed_v, src_var=body_v, src_type=body_t))
            self._instrs.append(ir.IRReturn(span=expr.span, scope_id=self._current_scope_id, value_var=packed_v, return_type=ir.IRBox()))
        self._exit_scope(expr.span)
        c_fn = ir.IRFunction(
            name=fn_name,
            params=(("__env", ir.IRPointer(pointee=ir.IRBox())), ("__args", ir.IRPointer(pointee=ir.IRBox()))),
            return_type=ir.IRBox(),
            mode=saved[4],
            instructions=list(self._instrs),
            span=expr.span,
        )
        self._synthesized_closures.append(c_fn)
        self._instrs, self._scopes, self._scope_ids, self._current_return_type, self._mode = saved

        fn_t = ir.IRFn(param_types=tuple(param_types), return_type=body_t)
        dst = self._new_temp()
        self._instrs.append(
            ir.IRClosureNew(
                span=expr.span,
                scope_id=self._current_scope_id,
                dst=dst,
                fn_name=fn_name,
                capture_vars=tuple(cap_vars),
                capture_types=tuple(cap_types),
                fn_type=fn_t,
            )
        )
        return dst, fn_t

    def _lower_callback(
        self,
        cb_expr: ast.Expr,
        arg_vars: tuple[str, ...],
        arg_types: tuple[ir.IRType, ...],
        span: SourceSpan,
    ) -> tuple[str, ir.IRType]:
        if isinstance(cb_expr, ast.LambdaExpr):
            if len(cb_expr.params) != len(arg_types):
                raise TypeCheckError(
                    f"Lambda expects {len(cb_expr.params)} parameter(s), got {len(arg_types)}",
                    cb_expr.span,
                )
            outer_sid = self._current_scope_id
            out_v = self._new_temp()
            self._enter_scope(cb_expr.span)
            try:
                for lp, av, at in zip(cb_expr.params, arg_vars, arg_types, strict=True):
                    if lp.type_node is not None:
                        exp_t = self._resolve_type(lp.type_node)
                        if not self._types_compatible(exp_t, at):
                            raise TypeCheckError(
                                f"Lambda parameter '{lp.name}' expects '{exp_t.name}', got '{at.name}'",
                                lp.span,
                            )
                    self._declare_var(lp.name, at, lp.span)
                    self._instrs.append(ir.IRCopy(span=lp.span, scope_id=self._current_scope_id, dst=lp.name, src=av, ir_type=at))
                res_v, res_t = self._lower_expr(cb_expr.body)
                if not isinstance(res_t, ir.IRVoid):
                    self._instrs.append(ir.IRCopy(span=cb_expr.span, scope_id=outer_sid, dst=out_v, src=res_v, ir_type=res_t))
                return (out_v if not isinstance(res_t, ir.IRVoid) else ""), res_t
            finally:
                self._exit_scope(cb_expr.span)
        if isinstance(cb_expr, ast.VarRef) and cb_expr.name in self._actions and self._lookup_var(cb_expr.name, cb_expr.span) is None:
            sig = self._actions[cb_expr.name]
            if len(sig.params) != len(arg_types):
                raise TypeCheckError(
                    f"Action '{sig.name}' expects {len(sig.params)} parameter(s), got {len(arg_types)}",
                    cb_expr.span,
                )
            for (_pn, pt), at in zip(sig.params, arg_types, strict=True):
                if not self._types_compatible(pt, at):
                    raise TypeCheckError(f"Action '{sig.name}' parameter type mismatch: expected '{pt.name}', got '{at.name}'", cb_expr.span)
            dst = None if isinstance(sig.return_type, ir.IRVoid) else self._new_temp()
            self._instrs.append(
                ir.IRCall(span=span, scope_id=self._current_scope_id, callee=sig.mangled_name, args=arg_vars, dst=dst, return_type=sig.return_type)
            )
            return (dst or ""), sig.return_type
        fn_v, fn_t = self._lower_expr(cb_expr)
        if isinstance(fn_t, ir.IRFn):
            if len(fn_t.param_types) != len(arg_types):
                raise TypeCheckError(
                    f"Closure expects {len(fn_t.param_types)} parameter(s), got {len(arg_types)}",
                    cb_expr.span,
                )
            for pt, at in zip(fn_t.param_types, arg_types, strict=True):
                if not self._types_compatible(pt, at):
                    raise TypeCheckError(f"Closure parameter type mismatch: expected '{pt.name}', got '{at.name}'", cb_expr.span)
            dst = None if isinstance(fn_t.return_type, ir.IRVoid) else self._new_temp()
            self._instrs.append(
                ir.IRClosureCall(span=span, scope_id=self._current_scope_id, dst=dst, fn_var=fn_v, arg_vars=arg_vars, arg_types=arg_types, return_type=fn_t.return_type)
            )
            return (dst or ""), fn_t.return_type
        raise TypeCheckError("Callback must be a Fn(...) => ... lambda, Fn value, or Action name", cb_expr.span)

    def _lower_list_higher_order(
        self,
        list_var: str,
        list_type: ir.IRList,
        meth: str,
        cb_expr: ast.Expr,
        span: SourceSpan,
    ) -> tuple[str, ir.IRType]:
        len_v = self._new_temp()
        idx_v = self._new_temp()
        zero_v = self._new_temp()
        one_v = self._new_temp()
        self._instrs.append(ir.IRListLen(span=span, scope_id=self._current_scope_id, dst=len_v, list_var=list_var))
        self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=one_v, value=1, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=idx_v, src=zero_v, ir_type=ir.IRBox()))

        if meth == "Any":
            res_v = self._new_temp()
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=res_v, value=False, ir_type=ir.IRTruth()))
            res_t: ir.IRType = ir.IRTruth()
        elif meth == "All":
            res_v = self._new_temp()
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=res_v, value=True, ir_type=ir.IRTruth()))
            res_t = ir.IRTruth()
        elif meth == "Filter":
            res_v = self._new_temp()
            res_t = list_type
            self._instrs.append(ir.IRListNew(span=span, scope_id=self._current_scope_id, dst=res_v, elem_type=list_type.elem_type, init_vars=()))
        else:
            res_v = self._new_temp()
            res_t = list_type

        head_lbl = self._new_label("ho_head")
        body_lbl = self._new_label("ho_body")
        exit_lbl = self._new_label("ho_exit")

        map_alloc_idx = len(self._instrs)
        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=head_lbl))
        cond_v = self._new_temp()
        self._instrs.append(ir.IRCompare(span=span, scope_id=self._current_scope_id, op="Is Less Than", dst=cond_v, lhs=idx_v, rhs=len_v, operand_type=ir.IRBox()))
        self._instrs.append(ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=cond_v, true_label=body_lbl, false_label=exit_lbl))
        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=body_lbl))

        elem_v = self._new_temp()
        self._instrs.append(ir.IRListGet(span=span, scope_id=self._current_scope_id, dst=elem_v, list_var=list_var, index_var=idx_v, elem_type=list_type.elem_type, bounds_checked=False))

        cb_v, cb_t = self._lower_callback(cb_expr, (elem_v,), (list_type.elem_type,), span)

        if meth == "Map":
            res_t = ir.IRList(elem_type=cb_t)
            self._instrs.insert(
                map_alloc_idx,
                ir.IRListNew(span=span, scope_id=self._current_scope_id, dst=res_v, elem_type=cb_t, init_vars=()),
            )
            self._instrs.append(ir.IRListPush(span=span, scope_id=self._current_scope_id, list_var=res_v, val_var=cb_v, elem_type=cb_t))
        elif meth == "Filter":
            if not isinstance(cb_t, ir.IRTruth):
                raise TypeCheckError("List.Filter callback must return Truth", cb_expr.span)
            keep_lbl = self._new_label("ho_keep")
            skip_lbl = self._new_label("ho_skip")
            self._instrs.append(ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=cb_v, true_label=keep_lbl, false_label=skip_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=keep_lbl))
            self._instrs.append(ir.IRListPush(span=span, scope_id=self._current_scope_id, list_var=res_v, val_var=elem_v, elem_type=list_type.elem_type))
            self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=skip_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=skip_lbl))
        elif meth == "Any":
            if not isinstance(cb_t, ir.IRTruth):
                raise TypeCheckError("List.Any callback must return Truth", cb_expr.span)
            hit_lbl = self._new_label("ho_any_hit")
            cont_lbl = self._new_label("ho_any_cont")
            self._instrs.append(ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=cb_v, true_label=hit_lbl, false_label=cont_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=hit_lbl))
            t_const = self._new_temp()
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=t_const, value=True, ir_type=ir.IRTruth()))
            self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=res_v, src=t_const, ir_type=ir.IRTruth()))
            self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=exit_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=cont_lbl))
        elif meth == "All":
            if not isinstance(cb_t, ir.IRTruth):
                raise TypeCheckError("List.All callback must return Truth", cb_expr.span)
            ok_lbl = self._new_label("ho_all_ok")
            fail_lbl = self._new_label("ho_all_fail")
            self._instrs.append(ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=cb_v, true_label=ok_lbl, false_label=fail_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=fail_lbl))
            f_const = self._new_temp()
            self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=f_const, value=False, ir_type=ir.IRTruth()))
            self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=res_v, src=f_const, ir_type=ir.IRTruth()))
            self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=exit_lbl))
            self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=ok_lbl))

        self._instrs.append(ir.IRCheckedArith(span=span, scope_id=self._current_scope_id, op="+", dst=idx_v, lhs=idx_v, rhs=one_v, overflow_checked=False))
        self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=head_lbl))
        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=exit_lbl))
        return res_v, res_t

    def _lower_list_reduce(
        self,
        list_var: str,
        list_type: ir.IRList,
        init_expr: ast.Expr,
        cb_expr: ast.Expr,
        span: SourceSpan,
    ) -> tuple[str, ir.IRType]:
        init_v, acc_t = self._lower_expr(init_expr)
        acc_v = self._new_temp()
        self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=acc_v, src=init_v, ir_type=acc_t))

        len_v = self._new_temp()
        idx_v = self._new_temp()
        zero_v = self._new_temp()
        one_v = self._new_temp()
        self._instrs.append(ir.IRListLen(span=span, scope_id=self._current_scope_id, dst=len_v, list_var=list_var))
        self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=zero_v, value=0, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRConst(span=span, scope_id=self._current_scope_id, dst=one_v, value=1, ir_type=ir.IRBox()))
        self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=idx_v, src=zero_v, ir_type=ir.IRBox()))

        head_lbl = self._new_label("red_head")
        body_lbl = self._new_label("red_body")
        exit_lbl = self._new_label("red_exit")

        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=head_lbl))
        cond_v = self._new_temp()
        self._instrs.append(ir.IRCompare(span=span, scope_id=self._current_scope_id, op="Is Less Than", dst=cond_v, lhs=idx_v, rhs=len_v, operand_type=ir.IRBox()))
        self._instrs.append(ir.IRCondBranch(span=span, scope_id=self._current_scope_id, cond_var=cond_v, true_label=body_lbl, false_label=exit_lbl))
        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=body_lbl))

        elem_v = self._new_temp()
        self._instrs.append(ir.IRListGet(span=span, scope_id=self._current_scope_id, dst=elem_v, list_var=list_var, index_var=idx_v, elem_type=list_type.elem_type, bounds_checked=False))
        cb_v, cb_t = self._lower_callback(cb_expr, (acc_v, elem_v), (acc_t, list_type.elem_type), span)
        if not self._types_compatible(acc_t, cb_t):
            raise TypeCheckError(f"List.Reduce callback must return '{acc_t.name}', got '{cb_t.name}'", cb_expr.span)
        self._instrs.append(ir.IRCopy(span=span, scope_id=self._current_scope_id, dst=acc_v, src=cb_v, ir_type=acc_t))

        self._instrs.append(ir.IRCheckedArith(span=span, scope_id=self._current_scope_id, op="+", dst=idx_v, lhs=idx_v, rhs=one_v, overflow_checked=False))
        self._instrs.append(ir.IRJump(span=span, scope_id=self._current_scope_id, target_label=head_lbl))
        self._instrs.append(ir.IRLabel(span=span, scope_id=self._current_scope_id, name=exit_lbl))
        return acc_v, acc_t

    def _lower_py_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "Eval" and len(args) == 1:
            cv, ct = self._lower_expr(args[0])
            if not isinstance(ct, ir.IRText):
                raise TypeCheckError("Py.Eval expects Text expression", args[0].span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRExternalLibCall(
                    span=span,
                    scope_id=self._current_scope_id,
                    lang="python",
                    target="__core_py__",
                    function_name="eval",
                    arg_vars=(cv,),
                    arg_types=(ir.IRText(),),
                    dst=dst,
                    return_type=ir.IRText(),
                )
            )
            return dst, ir.IRText()
        if meth == "Exec" and len(args) == 1:
            cv, ct = self._lower_expr(args[0])
            if not isinstance(ct, ir.IRText):
                raise TypeCheckError("Py.Exec expects Text code", args[0].span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRExternalLibCall(
                    span=span,
                    scope_id=self._current_scope_id,
                    lang="python",
                    target="__core_py__",
                    function_name="exec",
                    arg_vars=(cv,),
                    arg_types=(ir.IRText(),),
                    dst=dst,
                    return_type=ir.IRTruth(),
                )
            )
            return dst, ir.IRTruth()
        raise TypeCheckError(f"Invalid Py.{meth} call or argument count", span)

    def _lower_objc_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        self._require_low(f"ObjC.{meth}", span)
        void_ptr = ir.IRPointer(pointee=ir.IRFixedInt(name="Byte", byte_size=1, alignment=1, is_low_only=True, signed=False))
        if meth in ("Class", "Sel") and len(args) == 1:
            nv, nt = self._lower_expr(args[0])
            if not isinstance(nt, ir.IRText):
                raise TypeCheckError(f"ObjC.{meth} expects Text", args[0].span)
            fn_n = "core_objc_class" if meth == "Class" else "core_objc_sel"
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=fn_n, args=(nv,), arg_types=(ir.IRText(),), dst=dst, return_type=void_ptr))
            return dst, void_ptr
        if meth == "NSString" and len(args) == 1:
            tv, tt = self._lower_expr(args[0])
            if not isinstance(tt, ir.IRText):
                raise TypeCheckError("ObjC.NSString expects Text", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_nsstring", args=(tv,), arg_types=(ir.IRText(),), dst=dst, return_type=void_ptr))
            return dst, void_ptr
        if meth == "ToText" and len(args) == 1:
            ov, ot = self._lower_expr(args[0])
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_to_text", args=(ov,), arg_types=(void_ptr,), dst=dst, return_type=ir.IRText()))
            return dst, ir.IRText()
        if meth == "Msg0" and len(args) == 2:
            ov, _ = self._lower_expr(args[0])
            sv, _ = self._lower_expr(args[1])
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_msg0", args=(ov, sv), arg_types=(void_ptr, void_ptr), dst=dst, return_type=void_ptr))
            return dst, void_ptr
        if meth == "Msg1" and len(args) == 3:
            ov, _ = self._lower_expr(args[0])
            sv, _ = self._lower_expr(args[1])
            a0, _ = self._lower_expr(args[2])
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_msg1", args=(ov, sv, a0), arg_types=(void_ptr, void_ptr, void_ptr), dst=dst, return_type=void_ptr))
            return dst, void_ptr
        if meth == "Msg2" and len(args) == 4:
            ov, _ = self._lower_expr(args[0])
            sv, _ = self._lower_expr(args[1])
            a0, _ = self._lower_expr(args[2])
            a1, _ = self._lower_expr(args[3])
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_msg2", args=(ov, sv, a0, a1), arg_types=(void_ptr, void_ptr, void_ptr, void_ptr), dst=dst, return_type=void_ptr))
            return dst, void_ptr
        if meth == "AddMethod" and len(args) == 4:
            cv, _ = self._lower_expr(args[0])
            sv, _ = self._lower_expr(args[1])
            iv, _ = self._lower_expr(args[2])
            tv, tt = self._lower_expr(args[3])
            if not isinstance(tt, ir.IRText):
                raise TypeCheckError("ObjC.AddMethod types arg must be Text", args[3].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_objc_add_method", args=(cv, sv, iv, tv), arg_types=(void_ptr, void_ptr, void_ptr, ir.IRText()), dst=dst, return_type=ir.IRTruth()))
            return dst, ir.IRTruth()
        raise TypeCheckError(f"Invalid ObjC.{meth} call or argument count", span)

    def _lower_file_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "ReadBytes" and len(args) == 1:
            pv, pt = self._lower_expr(args[0])
            if not isinstance(pt, ir.IRText):
                raise TypeCheckError("File.ReadBytes path must be Text", args[0].span)
            dst = self._new_temp()
            ret_t = ir.IRList(elem_type=ir.IRBox())
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_file_read_bytes", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t)
            )
            return dst, ret_t
        if meth == "WriteBytes" and len(args) == 2:
            pv, pt = self._lower_expr(args[0])
            bv, bt = self._lower_expr(args[1])
            if not isinstance(pt, ir.IRText) or not isinstance(bt, ir.IRList):
                raise TypeCheckError("File.WriteBytes expects (Text, List<Box>)", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_file_write_bytes", args=(pv, bv), arg_types=(ir.IRText(), bt), dst=dst, return_type=ir.IRTruth())
            )
            return dst, ir.IRTruth()
        if meth in ("Read", "Exists", "Delete") and len(args) == 1:
            pv, pt = self._lower_expr(args[0])
            if not isinstance(pt, ir.IRText):
                raise TypeCheckError(f"File.{meth} path must be Text", args[0].span)
            rt_fn = {"Read": "core_rt_file_read", "Exists": "core_rt_file_exists", "Delete": "core_rt_file_delete"}[meth]
            ret_t: ir.IRType = ir.IRText() if meth == "Read" else ir.IRTruth()
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t)
            )
            return dst, ret_t
        if meth in ("Write", "Append") and len(args) == 2:
            pv, pt = self._lower_expr(args[0])
            cv, ct = self._lower_expr(args[1])
            if not (isinstance(pt, ir.IRText) and isinstance(ct, ir.IRText)):
                raise TypeCheckError(f"File.{meth} expects (Text, Text)", span)
            rt_fn = "core_rt_file_write" if meth == "Write" else "core_rt_file_append"
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(pv, cv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ir.IRTruth())
            )
            return dst, ir.IRTruth()
        raise TypeCheckError(f"Invalid File.{meth} call or argument count", span)

    def _lower_net_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth in ("TcpListen", "TcpConnect") and len(args) == 2:
            hv, ht = self._lower_expr(args[0])
            pv, pt = self._lower_expr(args[1])
            if not isinstance(ht, ir.IRText) or not _is_int_type(pt):
                raise TypeCheckError(f"Net.{meth} expects (Text, Box)", span)
            rt_fn = "core_rt_net_tcp_listen" if meth == "TcpListen" else "core_rt_net_tcp_connect"
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(hv, pv), arg_types=(ir.IRText(), ir.IRBox()), dst=dst, return_type=ir.IRBox())
            )
            return dst, ir.IRBox()
        if meth in ("LocalPort", "TcpAccept") and len(args) == 1:
            fv, ft = self._lower_expr(args[0])
            if not _is_int_type(ft):
                raise TypeCheckError(f"Net.{meth} expects Box socket fd", args[0].span)
            rt_fn = "core_rt_net_local_port" if meth == "LocalPort" else "core_rt_net_tcp_accept"
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt_fn, args=(fv,), arg_types=(ir.IRBox(),), dst=dst, return_type=ir.IRBox())
            )
            return dst, ir.IRBox()
        if meth == "Send" and len(args) == 2:
            fv, ft = self._lower_expr(args[0])
            dv, dt = self._lower_expr(args[1])
            if not _is_int_type(ft) or not isinstance(dt, ir.IRText):
                raise TypeCheckError("Net.Send expects (Box, Text)", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_net_send", args=(fv, dv), arg_types=(ir.IRBox(), ir.IRText()), dst=dst, return_type=ir.IRBox())
            )
            return dst, ir.IRBox()
        if meth == "Receive" and len(args) == 2:
            fv, ft = self._lower_expr(args[0])
            nv, nt = self._lower_expr(args[1])
            if not (_is_int_type(ft) and _is_int_type(nt)):
                raise TypeCheckError("Net.Receive expects (Box, Box)", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_net_receive", args=(fv, nv), arg_types=(ir.IRBox(), ir.IRBox()), dst=dst, return_type=ir.IRText())
            )
            return dst, ir.IRText()
        if meth == "Close" and len(args) == 1:
            fv, ft = self._lower_expr(args[0])
            if not _is_int_type(ft):
                raise TypeCheckError("Net.Close expects Box socket fd", args[0].span)
            self._instrs.append(
                ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_net_close", args=(fv,), arg_types=(ir.IRBox(),), dst=None, return_type=ir.IRVoid())
            )
            return "", ir.IRVoid()
        if meth == "HttpGet" and len(args) == 3:
            hv, ht = self._lower_expr(args[0])
            pv, pt = self._lower_expr(args[1])
            pathv, patht = self._lower_expr(args[2])
            if not isinstance(ht, ir.IRText) or not _is_int_type(pt) or not isinstance(patht, ir.IRText):
                raise TypeCheckError("Net.HttpGet expects (Text, Box, Text)", span)
            dst = self._new_temp()
            self._instrs.append(
                ir.IRRuntimeCall(
                    span=span,
                    scope_id=self._current_scope_id,
                    runtime_fn="core_rt_net_http_get",
                    args=(hv, pv, pathv),
                    arg_types=(ir.IRText(), ir.IRBox(), ir.IRText()),
                    dst=dst,
                    return_type=ir.IRText(),
                )
            )
            return dst, ir.IRText()
        if meth == "HttpsGet" and len(args) == 1:
            uv, ut = self._lower_expr(args[0])
            if not isinstance(ut, ir.IRText):
                raise TypeCheckError("Net.HttpsGet expects Text URL", args[0].span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRText(), err_type=ir.IRText())
            self._instrs.append(
                ir.IRRuntimeCall(
                    span=span,
                    scope_id=self._current_scope_id,
                    runtime_fn="core_rt_net_https_get",
                    args=(uv,),
                    arg_types=(ir.IRText(),),
                    dst=dst,
                    return_type=ret_t,
                )
            )
            return dst, ret_t
        raise TypeCheckError(f"Invalid Net.{meth} call or argument count", span)

    def _lower_math_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        unary_float = {
            "Sqrt": "core_rt_math_sqrt",
            "Floor": "core_rt_math_floor",
            "Ceil": "core_rt_math_ceil",
            "Round": "core_rt_math_round",
            "Sin": "core_rt_math_sin",
            "Cos": "core_rt_math_cos",
            "Tan": "core_rt_math_tan",
            "Log": "core_rt_math_log",
        }
        if meth in unary_float and len(args) == 1:
            av, at = self._lower_expr(args[0])
            if not isinstance(at, ir.IRFloat):
                if _is_int_type(at):
                    fv = self._new_temp()
                    self._instrs.append(ir.IRConvert(span=args[0].span, scope_id=self._current_scope_id, dst=fv, src=av, src_type=at, dst_type=ir.IRFloat()))
                    av = fv
                else:
                    raise TypeCheckError(f"Math.{meth} expects Float", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=unary_float[meth], args=(av,), arg_types=(ir.IRFloat(),), dst=dst, return_type=ir.IRFloat()))
            return dst, ir.IRFloat()
        if meth == "Abs" and len(args) == 1:
            av, at = self._lower_expr(args[0])
            dst = self._new_temp()
            if isinstance(at, ir.IRFloat):
                self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_math_abs", args=(av,), arg_types=(ir.IRFloat(),), dst=dst, return_type=ir.IRFloat()))
                return dst, ir.IRFloat()
            if _is_int_type(at):
                self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_math_abs_i64", args=(av,), arg_types=(ir.IRBox(),), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()
            raise TypeCheckError("Math.Abs expects Float or Box", args[0].span)
        if meth in ("Pow", "Min", "Max") and len(args) == 2:
            av, at = self._lower_expr(args[0])
            bv, bt = self._lower_expr(args[1])
            if meth in ("Min", "Max") and _is_int_type(at) and _is_int_type(bt):
                rt = "core_rt_math_min_i64" if meth == "Min" else "core_rt_math_max_i64"
                dst = self._new_temp()
                self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt, args=(av, bv), arg_types=(ir.IRBox(), ir.IRBox()), dst=dst, return_type=ir.IRBox()))
                return dst, ir.IRBox()
            for idx_a, (v, t) in enumerate([(av, at), (bv, bt)]):
                if not isinstance(t, ir.IRFloat):
                    if _is_int_type(t):
                        fv = self._new_temp()
                        self._instrs.append(ir.IRConvert(span=span, scope_id=self._current_scope_id, dst=fv, src=v, src_type=t, dst_type=ir.IRFloat()))
                        if idx_a == 0:
                            av = fv
                        else:
                            bv = fv
                    else:
                        raise TypeCheckError(f"Math.{meth} expects numeric arguments", span)
            rt = {"Pow": "core_rt_math_pow", "Min": "core_rt_math_min", "Max": "core_rt_math_max"}[meth]
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn=rt, args=(av, bv), arg_types=(ir.IRFloat(), ir.IRFloat()), dst=dst, return_type=ir.IRFloat()))
            return dst, ir.IRFloat()
        if meth == "Clamp" and len(args) == 3:
            vals: list[str] = []
            for a in args:
                v, t = self._lower_expr(a)
                if not isinstance(t, ir.IRFloat):
                    if _is_int_type(t):
                        fv = self._new_temp()
                        self._instrs.append(ir.IRConvert(span=a.span, scope_id=self._current_scope_id, dst=fv, src=v, src_type=t, dst_type=ir.IRFloat()))
                        v = fv
                    else:
                        raise TypeCheckError("Math.Clamp expects numeric arguments", a.span)
                vals.append(v)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_math_clamp", args=tuple(vals), arg_types=(ir.IRFloat(), ir.IRFloat(), ir.IRFloat()), dst=dst, return_type=ir.IRFloat()))
            return dst, ir.IRFloat()
        raise TypeCheckError(f"Invalid Math.{meth} call or argument count", span)

    def _lower_json_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "ParseObject" and len(args) == 1:
            rv, rt = self._lower_expr(args[0])
            if not isinstance(rt, ir.IRText):
                raise TypeCheckError("Json.ParseObject expects Text", args[0].span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRMap(key_type=ir.IRText(), value_type=ir.IRText()), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_parse_object", args=(rv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "StringifyMap" and len(args) == 1:
            mv, mt = self._lower_expr(args[0])
            if not (isinstance(mt, ir.IRMap) and isinstance(mt.key_type, ir.IRText) and isinstance(mt.value_type, ir.IRText)):
                raise TypeCheckError("Json.StringifyMap expects Map<Text, Text>", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_stringify_map", args=(mv,), arg_types=(mt,), dst=dst, return_type=ir.IRText()))
            return dst, ir.IRText()
        if meth == "Get" and len(args) == 2:
            rv, rt = self._lower_expr(args[0])
            kv, kt = self._lower_expr(args[1])
            if not (isinstance(rt, ir.IRText) and isinstance(kt, ir.IRText)):
                raise TypeCheckError("Json.Get expects (Text, Text)", span)
            dst = self._new_temp()
            ret_t = ir.IROption(inner=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_get", args=(rv, kv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Parse" and len(args) == 1:
            rv, rt = self._lower_expr(args[0])
            if not isinstance(rt, ir.IRText):
                raise TypeCheckError("Json.Parse expects Text", args[0].span)
            dst = self._new_temp()
            ret_res = ir.IRResult(ok_type=ir.IRJsonValue(), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_parse", args=(rv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_res))
            return dst, ret_res
        if meth == "Null" and len(args) == 0:
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_null", args=(), arg_types=(), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "EmptyObject" and len(args) == 0:
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_empty_object", args=(), arg_types=(), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "EmptyArray" and len(args) == 0:
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_empty_array", args=(), arg_types=(), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "FromText" and len(args) == 1:
            av, at = self._lower_expr(args[0])
            if not isinstance(at, ir.IRText):
                raise TypeCheckError("Json.FromText expects Text", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_from_text", args=(av,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "FromBox" and len(args) == 1:
            av, at = self._lower_expr(args[0])
            if not _is_int_type(at):
                raise TypeCheckError("Json.FromBox expects Box", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_from_box", args=(av,), arg_types=(ir.IRBox(),), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "FromFloat" and len(args) == 1:
            av, at = self._lower_expr(args[0])
            if not isinstance(at, ir.IRFloat):
                raise TypeCheckError("Json.FromFloat expects Float", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_from_f64", args=(av,), arg_types=(ir.IRFloat(),), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        if meth == "FromTruth" and len(args) == 1:
            av, at = self._lower_expr(args[0])
            if not isinstance(at, ir.IRTruth):
                raise TypeCheckError("Json.FromTruth expects Truth", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_json_from_truth", args=(av,), arg_types=(ir.IRTruth(),), dst=dst, return_type=ir.IRJsonValue()))
            return dst, ir.IRJsonValue()
        raise TypeCheckError(f"Invalid Json.{meth} call or argument count", span)

    def _lower_regex_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "IsMatch" and len(args) == 2:
            pv, pt = self._lower_expr(args[0])
            tv, tt = self._lower_expr(args[1])
            if not (isinstance(pt, ir.IRText) and isinstance(tt, ir.IRText)):
                raise TypeCheckError("Regex.IsMatch expects (Text, Text)", span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRTruth(), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_regex_is_match", args=(pv, tv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Find" and len(args) == 2:
            pv, pt = self._lower_expr(args[0])
            tv, tt = self._lower_expr(args[1])
            if not (isinstance(pt, ir.IRText) and isinstance(tt, ir.IRText)):
                raise TypeCheckError("Regex.Find expects (Text, Text)", span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IROption(inner=ir.IRText()), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_regex_find", args=(pv, tv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "FindAll" and len(args) == 2:
            pv, pt = self._lower_expr(args[0])
            tv, tt = self._lower_expr(args[1])
            if not (isinstance(pt, ir.IRText) and isinstance(tt, ir.IRText)):
                raise TypeCheckError("Regex.FindAll expects (Text, Text)", span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRList(elem_type=ir.IRText()), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_regex_find_all", args=(pv, tv), arg_types=(ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Replace" and len(args) == 3:
            pv, pt = self._lower_expr(args[0])
            tv, tt = self._lower_expr(args[1])
            rv, rt = self._lower_expr(args[2])
            if not (isinstance(pt, ir.IRText) and isinstance(tt, ir.IRText) and isinstance(rt, ir.IRText)):
                raise TypeCheckError("Regex.Replace expects (Text, Text, Text)", span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRText(), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_regex_replace", args=(pv, tv, rv), arg_types=(ir.IRText(), ir.IRText(), ir.IRText()), dst=dst, return_type=ret_t))
            return dst, ret_t
        raise TypeCheckError(f"Invalid Regex.{meth} call or argument count", span)

    def _lower_time_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "NowMs" and len(args) == 0:
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_time_now_ms", args=(), arg_types=(), dst=dst, return_type=ir.IRBox()))
            return dst, ir.IRBox()
        if meth == "SleepMs" and len(args) == 1:
            mv, mt = self._lower_expr(args[0])
            if not _is_int_type(mt):
                raise TypeCheckError("Time.SleepMs expects Box milliseconds", args[0].span)
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_time_sleep_ms", args=(mv,), arg_types=(ir.IRBox(),), dst=None, return_type=ir.IRVoid()))
            return "", ir.IRVoid()
        raise TypeCheckError(f"Invalid Time.{meth} call or argument count", span)

    def _lower_random_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "Seed" and len(args) == 1:
            sv, st = self._lower_expr(args[0])
            if not _is_int_type(st):
                raise TypeCheckError("Random.Seed expects Box seed", args[0].span)
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_random_seed", args=(sv,), arg_types=(ir.IRBox(),), dst=None, return_type=ir.IRVoid()))
            return "", ir.IRVoid()
        if meth == "Int" and len(args) == 2:
            lv, lt = self._lower_expr(args[0])
            hv, ht = self._lower_expr(args[1])
            if not (_is_int_type(lt) and _is_int_type(ht)):
                raise TypeCheckError("Random.Int expects (Box, Box)", span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_random_int", args=(lv, hv), arg_types=(ir.IRBox(), ir.IRBox()), dst=dst, return_type=ir.IRBox()))
            return dst, ir.IRBox()
        if meth == "Float" and len(args) == 0:
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_random_float", args=(), arg_types=(), dst=dst, return_type=ir.IRFloat()))
            return dst, ir.IRFloat()
        raise TypeCheckError(f"Invalid Random.{meth} call or argument count", span)

    def _lower_sys_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if meth == "Args" and len(args) == 0:
            dst = self._new_temp()
            ret_t = ir.IRList(elem_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_args", args=(), arg_types=(), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Env" and len(args) == 1:
            nv, nt = self._lower_expr(args[0])
            if not isinstance(nt, ir.IRText):
                raise TypeCheckError("Sys.Env expects Text variable name", args[0].span)
            dst = self._new_temp()
            ret_t = ir.IROption(inner=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_env", args=(nv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Exit" and len(args) == 1:
            cv, ct = self._lower_expr(args[0])
            if not _is_int_type(ct):
                raise TypeCheckError("Sys.Exit expects Box exit code", args[0].span)
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_exit", args=(cv,), arg_types=(ir.IRBox(),), dst=None, return_type=ir.IRVoid()))
            return "", ir.IRVoid()
        if meth == "Exec" and len(args) == 1:
            cv, ct = self._lower_expr(args[0])
            if not isinstance(ct, ir.IRText):
                raise TypeCheckError("Sys.Exec expects Text command", args[0].span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_exec", args=(cv,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRBox()))
            return dst, ir.IRBox()
        if meth == "ExecOutput" and len(args) == 1:
            cv, ct = self._lower_expr(args[0])
            if not isinstance(ct, ir.IRText):
                raise TypeCheckError("Sys.ExecOutput expects Text command", args[0].span)
            dst = self._new_temp()
            ret_t = ir.IRResult(ok_type=ir.IRText(), err_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_exec_output", args=(cv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "ExecReplace" and len(args) == 2:
            self._require_low("Sys.ExecReplace", span)
            pv, pt = self._lower_expr(args[0])
            av, at = self._lower_expr(args[1])
            if not isinstance(pt, ir.IRText) or not isinstance(at, ir.IRList):
                raise TypeCheckError("Sys.ExecReplace expects (Text, List<Text>)", span)
            dst = self._new_temp()
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_sys_exec_replace", args=(pv, av), arg_types=(ir.IRText(), at), dst=dst, return_type=ir.IRBox()))
            return dst, ir.IRBox()
        raise TypeCheckError(f"Invalid Sys.{meth} call or argument count", span)

    def _lower_dir_call(self, meth: str, args: tuple[ast.Expr, ...], span: SourceSpan) -> tuple[str, ir.IRType]:
        if len(args) != 1:
            raise TypeCheckError(f"Dir.{meth} expects 1 Text path argument", span)
        pv, pt = self._lower_expr(args[0])
        if not isinstance(pt, ir.IRText):
            raise TypeCheckError(f"Dir.{meth} path must be Text", args[0].span)
        dst = self._new_temp()
        if meth == "Exists":
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_dir_exists", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRTruth()))
            return dst, ir.IRTruth()
        if meth == "IsDir":
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_dir_is_dir", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRTruth()))
            return dst, ir.IRTruth()
        if meth == "Create":
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_dir_create", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ir.IRTruth()))
            return dst, ir.IRTruth()
        if meth == "List":
            ret_t = ir.IRList(elem_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_dir_list", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t))
            return dst, ret_t
        if meth == "Walk":
            ret_t = ir.IRList(elem_type=ir.IRText())
            self._instrs.append(ir.IRRuntimeCall(span=span, scope_id=self._current_scope_id, runtime_fn="core_rt_dir_walk", args=(pv,), arg_types=(ir.IRText(),), dst=dst, return_type=ret_t))
            return dst, ret_t
        raise TypeCheckError(f"Invalid Dir.{meth} call", span)

    def _lower_binary(self, expr: ast.BinaryOp) -> tuple[str, ir.IRType]:
        lhs_var, lhs_type = self._lower_expr(expr.left)
        rhs_var, rhs_type = self._lower_expr(expr.right)
        dst = self._new_temp()

        if expr.op == "+" and isinstance(lhs_type, ir.IRText) and isinstance(rhs_type, ir.IRText):
            self._instrs.append(ir.IRTextConcat(span=expr.span, scope_id=self._current_scope_id, dst=dst, lhs=lhs_var, rhs=rhs_var))
            return dst, ir.IRText()

        if expr.op in ("+", "-", "*", "/") and (
            (isinstance(lhs_type, ir.IRFloat) and _is_int_type(rhs_type))
            or (_is_int_type(lhs_type) and isinstance(rhs_type, ir.IRFloat))
        ):
            if not isinstance(lhs_type, ir.IRFloat):
                conv_l = self._new_temp()
                self._instrs.append(
                    ir.IRConvert(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst=conv_l,
                        src=lhs_var,
                        src_type=lhs_type,
                        dst_type=ir.IRFloat(),
                    )
                )
                if lhs_var in self._expr_units:
                    self._expr_units[conv_l] = dict(self._expr_units[lhs_var])
                lhs_var, lhs_type = conv_l, ir.IRFloat()
            else:
                conv_r = self._new_temp()
                self._instrs.append(
                    ir.IRConvert(
                        span=expr.span,
                        scope_id=self._current_scope_id,
                        dst=conv_r,
                        src=rhs_var,
                        src_type=rhs_type,
                        dst_type=ir.IRFloat(),
                    )
                )
                if rhs_var in self._expr_units:
                    self._expr_units[conv_r] = dict(self._expr_units[rhs_var])
                rhs_var, rhs_type = conv_r, ir.IRFloat()

        if expr.op in ("+", "-", "*", "/") and isinstance(lhs_type, ir.IRFloat) and isinstance(rhs_type, ir.IRFloat):
            self._instrs.append(
                ir.IRFloatArith(
                    span=expr.span,
                    scope_id=self._current_scope_id,
                    op=expr.op,
                    dst=dst,
                    lhs=lhs_var,
                    rhs=rhs_var,
                    checked_div_zero=(self._mode == CoreMode.HIGH),
                )
            )
            res_unit = self._combine_units(
                expr.op,
                self._expr_units.get(lhs_var, {}),
                self._expr_units.get(rhs_var, {}),
                expr.span,
            )
            if res_unit:
                self._expr_units[dst] = res_unit
            return dst, ir.IRFloat()

        if expr.op in ("+", "-", "*", "/", "%"):
            if not (_is_int_type(lhs_type) and _is_int_type(rhs_type)):
                raise TypeCheckError(f"Arithmetic operator '{expr.op}' requires matching Box/Float/integer operands", expr.span)
            res_type = lhs_type if isinstance(lhs_type, ir.IRFixedInt) else rhs_type
            self._instrs.append(
                ir.IRCheckedArith(
                    span=expr.span,
                    scope_id=self._current_scope_id,
                    op=expr.op,
                    dst=dst,
                    lhs=lhs_var,
                    rhs=rhs_var,
                    overflow_checked=(self._mode == CoreMode.HIGH),
                )
            )
            res_unit = self._combine_units(
                expr.op,
                self._expr_units.get(lhs_var, {}),
                self._expr_units.get(rhs_var, {}),
                expr.span,
            )
            if res_unit:
                self._expr_units[dst] = res_unit
            return dst, res_type

        if expr.op in ("BitAnd", "BitOr", "BitXor", "ShiftLeft", "ShiftRight"):
            self._require_low(expr.op, expr.span)
            if not (_is_int_type(lhs_type) and _is_int_type(rhs_type)):
                raise TypeCheckError(f"Bitwise operator '{expr.op}' requires integer operands", expr.span)
            res_type = lhs_type if isinstance(lhs_type, ir.IRFixedInt) else rhs_type
            self._instrs.append(
                ir.IRBitOp(span=expr.span, scope_id=self._current_scope_id, op=expr.op, dst=dst, lhs=lhs_var, rhs=rhs_var, ir_type=res_type)
            )
            return dst, res_type

        if expr.op in ("And", "Or"):
            if not (isinstance(lhs_type, ir.IRTruth) and isinstance(rhs_type, ir.IRTruth)):
                raise TypeCheckError(f"Logical operator '{expr.op}' requires Truth operands", expr.span)
            self._instrs.append(
                ir.IRLogicOp(span=expr.span, scope_id=self._current_scope_id, op=expr.op, dst=dst, operands=(lhs_var, rhs_var))
            )
            return dst, ir.IRTruth()

        if not self._types_compatible(lhs_type, rhs_type):
            raise TypeCheckError(f"Cannot compare '{lhs_type.name}' and '{rhs_type.name}'", expr.span)
        self._instrs.append(
            ir.IRCompare(
                span=expr.span,
                scope_id=self._current_scope_id,
                op=expr.op,
                dst=dst,
                lhs=lhs_var,
                rhs=rhs_var,
                operand_type=lhs_type,
            )
        )
        return dst, ir.IRTruth()
