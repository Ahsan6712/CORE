"""Recursive-descent Parser for CORE (#HIGH and #LOW modes)."""

from __future__ import annotations

from src.frontend import ast_nodes as ast
from src.frontend.tokens import (
    CallingConvention,
    CoreCompilerError,
    CoreMode,
    Token,
    TokenType,
)


class ParseError(CoreCompilerError):
    """Raised when the token stream violates the CORE grammar."""


class ModeDirectiveError(ParseError):
    """Raised when #HIGH/#LOW is missing, duplicated, or misplaced."""


_PRIMITIVE_TYPE_TOKENS: frozenset[TokenType] = frozenset(
    {
        TokenType.BOX,
        TokenType.FLOAT,
        TokenType.TEXT,
        TokenType.TRUTH,
        TokenType.JSON_VALUE,
        TokenType.BYTE,
        TokenType.INT8,
        TokenType.INT16,
        TokenType.INT32,
        TokenType.INT64,
        TokenType.UINT8,
        TokenType.UINT16,
        TokenType.UINT32,
        TokenType.UINT64,
        TokenType.CSTRING,
    }
)

_CONTAINER_TYPE_TOKENS: frozenset[TokenType] = frozenset(
    {
        TokenType.POINTER,
        TokenType.LIST,
        TokenType.MAP,
        TokenType.ARRAY,
        TokenType.OPTION,
        TokenType.RESULT,
        TokenType.MUTEX,
        TokenType.CHANNEL,
        TokenType.TASK,
        TokenType.DYN,
    }
)

_RELATIONAL_TOKENS: dict[TokenType, str] = {
    TokenType.IS_GREATER_THAN: "Is Greater Than",
    TokenType.IS_LESS_THAN: "Is Less Than",
    TokenType.IS_AT_LEAST: "Is At Least",
    TokenType.IS_AT_MOST: "Is At Most",
    TokenType.IS_EQUAL_TO: "Is Equal To",
    TokenType.IS_NOT_EQUAL_TO: "Is Not Equal To",
    TokenType.LT: "Is Less Than",
    TokenType.GT: "Is Greater Than",
}


class Parser:
    """Recursive-descent parser converting CORE tokens into a typed Program AST."""

    def __init__(self, tokens: list[Token]) -> None:
        self._tokens = tokens
        self._pos = 0

    def _peek(self, offset: int = 0) -> Token:
        idx = self._pos + offset
        if idx >= len(self._tokens):
            return self._tokens[-1]
        return self._tokens[idx]

    def _advance(self) -> Token:
        tok = self._peek()
        if tok.type != TokenType.EOF:
            self._pos += 1
        return tok

    def _match(self, *types: TokenType) -> Token | None:
        if self._peek().type in types:
            return self._advance()
        return None

    def _expect(self, tok_type: TokenType, message: str | None = None) -> Token:
        tok = self._peek()
        if tok.type != tok_type:
            msg = message or f"Expected {tok_type.value}, got {tok.type.value} ({tok.lexeme!r})"
            raise ParseError(msg, tok.span)
        return self._advance()

    def _consume_newlines(self) -> None:
        while self._peek().type == TokenType.NEWLINE:
            self._advance()

    # ------------------------------------------------------------------
    # Top-Level Program
    # ------------------------------------------------------------------

    def parse_program(self) -> ast.Program:
        """Parse an entire CORE module, requiring #HIGH or #LOW at the very beginning."""
        self._consume_newlines()
        first = self._peek()
        has_directive = False
        if first.type == TokenType.ATTR_HIGH:
            mode = CoreMode.HIGH
            self._advance()
            has_directive = True
        elif first.type == TokenType.ATTR_LOW:
            mode = CoreMode.LOW
            self._advance()
            has_directive = True
        else:
            mode = CoreMode.HIGH

        if has_directive and self._peek().type != TokenType.EOF:
            self._expect(TokenType.NEWLINE, "Expected newline after file mode attribute (#HIGH / #LOW)")
        self._consume_newlines()

        items: list[ast.Stmt] = []
        while self._peek().type != TokenType.EOF:
            items.append(self._parse_top_item())
            self._consume_newlines()
        return ast.Program(span=first.span, mode=mode, items=tuple(items))

    def _parse_top_item(self) -> ast.Stmt:
        tok = self._peek()
        if tok.type in (TokenType.ATTR_HIGH, TokenType.ATTR_LOW):
            raise ModeDirectiveError(
                "Mode attribute '#HIGH'/'#LOW' may only appear once at the very beginning of the file",
                tok.span,
            )
        if tok.type == TokenType.IMPORT:
            return self._parse_import_stmt()
        if tok.type == TokenType.IDENT and tok.lexeme == "Include":
            return self._parse_include_stmt()
        if tok.type == TokenType.IDENT and tok.lexeme == "CInline" and self._peek(1).type == TokenType.STRING_LIT:
            ci_tok = self._advance()
            code_tok = self._expect(TokenType.STRING_LIT, "Expected C/C++ code string after CInline")
            self._expect(TokenType.NEWLINE, "Expected newline after CInline")
            return ast.CInlineStmt(span=ci_tok.span, code=str(code_tok.literal))
        section_name: str | None = None
        if tok.type == TokenType.IDENT and tok.lexeme == "Section" and self._peek(1).type == TokenType.STRING_LIT:
            self._advance()
            section_name = str(self._advance().literal)
            tok = self._peek()
        if tok.type == TokenType.ASYNC and self._peek(1).type == TokenType.ACTION:
            self._advance()
            return self._parse_action_decl(is_async=True, section=section_name)
        if tok.type == TokenType.ACTION:
            return self._parse_action_decl(section=section_name)
        if tok.type == TokenType.IDENT and tok.lexeme == "Export" and self._peek(1).type == TokenType.ACTION:
            self._advance()
            return self._parse_action_decl(is_export=True, section=section_name)
        if tok.type == TokenType.IDENT and tok.lexeme == "Constructor" and self._peek(1).type == TokenType.ACTION:
            self._advance()
            return self._parse_action_decl(is_constructor=True, section=section_name)
        if section_name is not None:
            raise ParseError("Expected Action, Export Action, or Constructor Action after Section \"...\"", tok.span)
        if tok.type == TokenType.RECORD:
            return self._parse_record_decl()
        if tok.type == TokenType.CHOICE:
            return self._parse_choice_decl()
        if tok.type in (TokenType.CSTRUCT, TokenType.CUNION):
            return self._parse_c_layout_decl()
        if tok.type == TokenType.CONTRACT:
            return self._parse_contract_decl()
        if tok.type == TokenType.IDENT and tok.lexeme == "Test" and self._peek(1).type == TokenType.STRING_LIT:
            return self._parse_test_decl()
        return self._parse_statement()

    # ------------------------------------------------------------------
    # Declarations & Blocks
    # ------------------------------------------------------------------

    def _parse_import_stmt(self) -> ast.ImportStmt | ast.ImportExternalLibStmt:
        imp_tok = self._expect(TokenType.IMPORT)
        if self._peek().type == TokenType.IDENT and self._peek().lexeme.lower() in ("python", "rust"):
            lang = self._advance().lexeme.lower()
            if self._peek().type == TokenType.IDENT and self._peek().lexeme.lower() == "lib":
                self._advance()
            self._expect(TokenType.LBRACKET, f"Expected '[' after 'Import {lang.capitalize()} lib'")
            target_tok = self._peek()
            if target_tok.type == TokenType.STRING_LIT:
                self._advance()
                target = str(target_tok.literal)
            elif target_tok.type == TokenType.IDENT:
                self._advance()
                target = target_tok.lexeme
            else:
                raise ParseError("Expected library name or path inside lib[...]", target_tok.span)
            self._expect(TokenType.RBRACKET, "Expected ']' closing lib[...]")
            default_alias = target.rstrip("/").rsplit("/", 1)[-1].split(".", 1)[0]
            alias = default_alias
            if self._match(TokenType.AS) is not None:
                alias = self._expect(TokenType.IDENT, "Expected alias identifier after 'as'").lexeme
            self._expect(TokenType.NEWLINE, "Expected newline after Import statement")
            return ast.ImportExternalLibStmt(span=imp_tok.span, lang=lang, target=target, alias=alias)

        path_tok = self._expect(TokenType.STRING_LIT, "Expected module path string literal after 'Import'")
        alias: str | None = None
        if self._match(TokenType.AS) is not None:
            alias = self._expect(TokenType.IDENT, "Expected alias identifier after 'as'").lexeme
        self._expect(TokenType.NEWLINE, "Expected newline after Import statement")
        return ast.ImportStmt(span=imp_tok.span, path=str(path_tok.literal), alias=alias)

    def _parse_type_params(self) -> tuple[ast.TypeParam, ...]:
        if self._match(TokenType.LT) is None:
            return ()
        params: list[ast.TypeParam] = []
        while True:
            tp_tok = self._expect(TokenType.IDENT, "Expected generic type parameter name")
            bounds: list[str] = []
            if self._peek().type == TokenType.IDENT and self._peek().lexeme == "Follows":
                self._advance()
                b_tok = self._expect(TokenType.IDENT, "Expected Contract name after 'Follows'")
                bounds.append(b_tok.lexeme)
            params.append(ast.TypeParam(span=tp_tok.span, name=tp_tok.lexeme, bounds=tuple(bounds)))
            if self._match(TokenType.COMMA) is None:
                break
        self._expect(TokenType.GT, "Expected '>' closing generic type parameter list")
        return tuple(params)

    def _parse_type_args(self) -> tuple[ast.TypeNode, ...]:
        self._expect(TokenType.LT, "Expected '<' starting generic type arguments")
        args: list[ast.TypeNode] = []
        while True:
            args.append(self._parse_type_ref())
            if self._match(TokenType.COMMA) is None:
                break
        self._expect(TokenType.GT, "Expected '>' closing generic type arguments")
        return tuple(args)

    def _looks_like_fn_var_decl(self) -> bool:
        if self._peek(0).type != TokenType.FN or self._peek(1).type != TokenType.LPAREN:
            return False
        depth = 0
        offset = 1
        while True:
            tok = self._peek(offset)
            if tok.type in (TokenType.EOF, TokenType.NEWLINE):
                return False
            if tok.type == TokenType.LPAREN:
                depth += 1
            elif tok.type == TokenType.RPAREN:
                depth -= 1
                if depth == 0:
                    return self._peek(offset + 1).type != TokenType.FAT_ARROW
            offset += 1

    def _looks_like_generic_expr_call(self) -> bool:
        if self._peek(0).type != TokenType.LT:
            return False
        depth = 0
        offset = 0
        while True:
            tok = self._peek(offset)
            if tok.type in (TokenType.EOF, TokenType.NEWLINE, TokenType.COLON):
                return False
            if tok.type == TokenType.LT:
                depth += 1
            elif tok.type == TokenType.GT:
                depth -= 1
                if depth == 0:
                    return self._peek(offset + 1).type in (TokenType.LPAREN, TokenType.DOT)
            offset += 1

    def _looks_like_generic_var_decl(self) -> bool:
        if self._peek(0).type != TokenType.IDENT or self._peek(1).type != TokenType.LT:
            return False
        depth = 0
        offset = 1
        while True:
            tok = self._peek(offset)
            if tok.type in (TokenType.EOF, TokenType.NEWLINE):
                return False
            if tok.type == TokenType.LT:
                depth += 1
            elif tok.type == TokenType.GT:
                depth -= 1
                if depth == 0:
                    after = self._peek(offset + 1)
                    after2 = self._peek(offset + 2)
                    return after.type == TokenType.IDENT and after2.type in (TokenType.ASSIGN, TokenType.NEWLINE)
            offset += 1

    def _parse_contract_decl(self) -> ast.ContractDecl:
        c_tok = self._expect(TokenType.CONTRACT)
        name_tok = self._expect(TokenType.IDENT, "Expected Contract name")
        self._expect(TokenType.COLON, f"Expected ':' after Contract {name_tok.lexeme}")
        self._expect(TokenType.NEWLINE, "Expected newline before Contract methods")
        self._expect(TokenType.INDENT, f"Expected indented method signatures inside Contract {name_tok.lexeme}")
        methods: list[ast.ContractMethodSig] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            a_tok = self._expect(TokenType.ACTION, "Expected 'Action' signature inside Contract")
            m_tok = self._expect(TokenType.IDENT, "Expected method name in Contract")
            params: list[ast.Param] = []
            if self._match(TokenType.LPAREN) is not None:
                if self._peek().type != TokenType.RPAREN:
                    while True:
                        p_type = self._parse_type_ref()
                        p_name = self._expect(TokenType.IDENT, "Expected parameter name")
                        params.append(ast.Param(span=p_type.span, type_node=p_type, name=p_name.lexeme))
                        if self._match(TokenType.COMMA) is None:
                            break
                self._expect(TokenType.RPAREN, "Expected ')' after Contract method parameters")
            ret_t: ast.TypeNode | None = None
            if self._match(TokenType.RETURNS) is not None:
                ret_t = self._parse_type_ref()
            self._expect(TokenType.NEWLINE, "Expected newline after Contract method signature")
            methods.append(ast.ContractMethodSig(span=a_tok.span, name=m_tok.lexeme, params=tuple(params), return_type=ret_t))
        self._expect(TokenType.DEDENT, f"Expected dedent closing Contract {name_tok.lexeme}")
        if not methods:
            raise ParseError(f"Contract '{name_tok.lexeme}' must declare at least one Action signature", c_tok.span)
        return ast.ContractDecl(span=c_tok.span, name=name_tok.lexeme, methods=tuple(methods))

    def _parse_test_decl(self) -> ast.TestDecl:
        t_tok = self._advance()  # 'Test'
        name_tok = self._expect(TokenType.STRING_LIT, "Expected test name string literal after 'Test'")
        body = self._parse_block()
        return ast.TestDecl(span=t_tok.span, name=str(name_tok.literal), body=body)

    def _parse_include_stmt(self) -> ast.IncludeStmt:
        inc_tok = self._advance()  # Include
        tok = self._peek()
        if tok.type == TokenType.STRING_LIT:
            self._advance()
            header = str(tok.literal)
            self._expect(TokenType.NEWLINE, "Expected newline after Include")
            return ast.IncludeStmt(span=inc_tok.span, header=header, is_system=False)
        if tok.type == TokenType.LT:
            self._advance()
            parts: list[str] = []
            while self._peek().type not in (TokenType.GT, TokenType.NEWLINE, TokenType.EOF):
                parts.append(self._advance().lexeme)
            self._expect(TokenType.GT, "Expected '>' closing Include <...>")
            self._expect(TokenType.NEWLINE, "Expected newline after Include <...>")
            return ast.IncludeStmt(span=inc_tok.span, header="".join(parts), is_system=True)
        raise ParseError("Expected \"header.h\" or <header.h> after Include", tok.span)

    def _parse_action_decl(
        self,
        *,
        is_export: bool = False,
        is_constructor: bool = False,
        is_async: bool = False,
        section: str | None = None,
    ) -> ast.ActionDecl:
        start_tok = self._expect(TokenType.ACTION)
        name_tok = self._expect(TokenType.IDENT, "Expected Action name")
        type_params = self._parse_type_params()

        params: list[ast.Param] = []
        if self._match(TokenType.LPAREN) is not None:
            if self._peek().type != TokenType.RPAREN:
                while True:
                    p_type = self._parse_type_ref()
                    p_name = self._expect(TokenType.IDENT, "Expected parameter name")
                    params.append(ast.Param(span=p_type.span, type_node=p_type, name=p_name.lexeme))
                    if self._match(TokenType.COMMA) is None:
                        break
            self._expect(TokenType.RPAREN, "Expected ')' after parameter list")

        return_type: ast.TypeNode | None = None
        if self._match(TokenType.RETURNS) is not None:
            return_type = self._parse_type_ref()

        if self._match(TokenType.FAT_ARROW) is not None:
            ret_expr = self._parse_expr()
            self._expect(TokenType.NEWLINE, "Expected newline after one-line Action body")
            body: tuple[ast.Stmt, ...] = (ast.ReturnStmt(span=ret_expr.span, value=ret_expr),)
        else:
            body = self._parse_block()
        return ast.ActionDecl(
            span=start_tok.span,
            name=name_tok.lexeme,
            params=tuple(params),
            return_type=return_type,
            body=body,
            type_params=type_params,
            is_export=is_export,
            is_constructor=is_constructor,
            is_async=is_async,
            section=section,
        )

    def _parse_c_layout_decl(self) -> ast.CStructDecl | ast.CUnionDecl:
        kw_tok = self._advance()
        is_union = kw_tok.type == TokenType.CUNION
        name_tok = self._expect(TokenType.IDENT, f"Expected name after {kw_tok.lexeme}")
        self._expect(TokenType.COLON, f"Expected ':' after {kw_tok.lexeme} {name_tok.lexeme}")
        self._expect(TokenType.NEWLINE, "Expected newline before field declarations")
        self._expect(TokenType.INDENT, f"Expected indented field block inside {kw_tok.lexeme}")

        fields: list[ast.StructField] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            f_type = self._parse_type_ref()
            f_name = self._expect(TokenType.IDENT, "Expected field identifier")
            self._expect(TokenType.NEWLINE, "Expected newline after field declaration")
            fields.append(ast.StructField(span=f_type.span, type_node=f_type, name=f_name.lexeme))

        self._expect(TokenType.DEDENT, f"Expected dedent closing {kw_tok.lexeme} {name_tok.lexeme}")
        if not fields:
            raise ParseError(f"{kw_tok.lexeme} '{name_tok.lexeme}' must declare at least one field", kw_tok.span)

        if is_union:
            return ast.CUnionDecl(span=kw_tok.span, name=name_tok.lexeme, fields=tuple(fields))
        return ast.CStructDecl(span=kw_tok.span, name=name_tok.lexeme, fields=tuple(fields))

    def _parse_record_decl(self) -> ast.RecordDecl:
        rec_tok = self._expect(TokenType.RECORD)
        name_tok = self._expect(TokenType.IDENT, "Expected Record name")
        type_params = self._parse_type_params()
        contracts: list[str] = []
        if self._peek().type == TokenType.IDENT and self._peek().lexeme == "Follows":
            self._advance()
            while True:
                c_tok = self._expect(TokenType.IDENT, "Expected Contract name after 'Follows'")
                contracts.append(c_tok.lexeme)
                if self._match(TokenType.COMMA) is None:
                    break
        self._expect(TokenType.COLON, f"Expected ':' after Record {name_tok.lexeme}")
        self._expect(TokenType.NEWLINE, "Expected newline before Record body")
        self._expect(TokenType.INDENT, f"Expected indented body inside Record {name_tok.lexeme}")

        fields: list[ast.StructField] = []
        methods: list[ast.ActionDecl] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            if self._peek().type == TokenType.ACTION:
                methods.append(self._parse_action_decl())
            else:
                f_type = self._parse_type_ref()
                f_name = self._expect(TokenType.IDENT, "Expected field identifier in Record")
                self._expect(TokenType.NEWLINE, "Expected newline after Record field")
                fields.append(ast.StructField(span=f_type.span, type_node=f_type, name=f_name.lexeme))

        self._expect(TokenType.DEDENT, f"Expected dedent closing Record {name_tok.lexeme}")
        if not fields and not methods:
            raise ParseError(f"Record '{name_tok.lexeme}' cannot be empty", rec_tok.span)
        return ast.RecordDecl(
            span=rec_tok.span,
            name=name_tok.lexeme,
            fields=tuple(fields),
            methods=tuple(methods),
            type_params=type_params,
            contracts=tuple(contracts),
        )

    def _parse_choice_decl(self) -> ast.ChoiceDecl:
        ch_tok = self._expect(TokenType.CHOICE)
        name_tok = self._expect(TokenType.IDENT, "Expected Choice name")
        type_params = self._parse_type_params()
        self._expect(TokenType.COLON, f"Expected ':' after Choice {name_tok.lexeme}")
        self._expect(TokenType.NEWLINE, "Expected newline before Choice variants")
        self._expect(TokenType.INDENT, f"Expected indented variant block inside Choice {name_tok.lexeme}")

        variants: list[ast.ChoiceVariant] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            v_tok = self._expect(TokenType.IDENT, "Expected variant name inside Choice")
            v_fields: list[ast.StructField] = []
            if self._match(TokenType.LPAREN) is not None:
                if self._peek().type != TokenType.RPAREN:
                    idx_f = 0
                    while True:
                        f_type = self._parse_type_ref()
                        if self._peek().type == TokenType.IDENT:
                            f_name = self._advance().lexeme
                        else:
                            f_name = f"_{idx_f}"
                        v_fields.append(ast.StructField(span=f_type.span, type_node=f_type, name=f_name))
                        idx_f += 1
                        if self._match(TokenType.COMMA) is None:
                            break
                self._expect(TokenType.RPAREN, f"Expected ')' closing variant '{v_tok.lexeme}'")
            self._expect(TokenType.NEWLINE, f"Expected newline after variant '{v_tok.lexeme}'")
            variants.append(ast.ChoiceVariant(span=v_tok.span, name=v_tok.lexeme, fields=tuple(v_fields)))

        self._expect(TokenType.DEDENT, f"Expected dedent closing Choice {name_tok.lexeme}")
        if not variants:
            raise ParseError(f"Choice '{name_tok.lexeme}' must declare at least one variant", ch_tok.span)
        return ast.ChoiceDecl(span=ch_tok.span, name=name_tok.lexeme, variants=tuple(variants), type_params=type_params)

    def _parse_block(self) -> tuple[ast.Stmt, ...]:
        self._expect(TokenType.COLON, "Expected ':' to start block")
        self._expect(TokenType.NEWLINE, "Expected newline after ':'")
        self._expect(TokenType.INDENT, "Expected indented block")

        stmts: list[ast.Stmt] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            stmts.append(self._parse_statement())

        self._expect(TokenType.DEDENT, "Expected dedent at end of block")
        if not stmts:
            raise ParseError("Block cannot be empty", self._peek().span)
        return tuple(stmts)

    # ------------------------------------------------------------------
    # Types
    # ------------------------------------------------------------------

    def _parse_type_ref(self) -> ast.TypeNode:
        tok = self._peek()
        if tok.type == TokenType.POINTER:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Pointer'")
            mutable = self._match(TokenType.MUT) is not None
            pointee = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Pointer<...>")
            return ast.PointerType(span=tok.span, pointee=pointee, mutable=mutable)
        if tok.type == TokenType.LIST:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'List'")
            elem = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing List<...>")
            return ast.ListType(span=tok.span, elem_type=elem)
        if tok.type == TokenType.MAP:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Map'")
            key_t = self._parse_type_ref()
            self._expect(TokenType.COMMA, "Expected ',' between Map key and value types")
            val_t = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Map<...>")
            return ast.MapType(span=tok.span, key_type=key_t, value_type=val_t)
        if tok.type == TokenType.ARRAY:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Array'")
            elem = self._parse_type_ref()
            self._expect(TokenType.COMMA, "Expected ',' between Array element type and size")
            size_tok = self._expect(TokenType.INT_LIT, "Expected positive integer size in Array<Type, N>")
            size_val = int(size_tok.literal)  # type: ignore[arg-type]
            if size_val <= 0:
                raise ParseError("Array size must be greater than 0", size_tok.span)
            self._expect(TokenType.GT, "Expected '>' closing Array<...>")
            return ast.ArrayType(span=tok.span, elem_type=elem, size=size_val)
        if tok.type == TokenType.OPTION:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Option'")
            inner = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Option<...>")
            return ast.OptionType(span=tok.span, inner=inner)
        if tok.type == TokenType.RESULT:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Result'")
            ok_t = self._parse_type_ref()
            self._expect(TokenType.COMMA, "Expected ',' between Result Ok and Err types")
            err_t = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Result<...>")
            return ast.ResultType(span=tok.span, ok_type=ok_t, err_type=err_t)
        if tok.type == TokenType.MUTEX:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Mutex'")
            inner = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Mutex<...>")
            return ast.MutexType(span=tok.span, inner=inner)
        if tok.type == TokenType.CHANNEL:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Channel'")
            inner = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Channel<...>")
            return ast.ChannelType(span=tok.span, inner=inner)
        if tok.type == TokenType.TASK:
            self._advance()
            self._expect(TokenType.LT, "Expected '<' after 'Task'")
            inner = self._parse_type_ref()
            self._expect(TokenType.GT, "Expected '>' closing Task<...>")
            return ast.TaskType(span=tok.span, inner=inner)
        if tok.type == TokenType.DYN:
            self._advance()
            c_tok = self._expect(TokenType.IDENT, "Expected Contract name after 'Dyn'")
            return ast.DynType(span=tok.span, contract_name=c_tok.lexeme)
        if tok.type == TokenType.FN:
            self._advance()
            self._expect(TokenType.LPAREN, "Expected '(' after 'Fn' in type")
            p_types: list[ast.TypeNode] = []
            if self._peek().type != TokenType.RPAREN:
                while True:
                    p_types.append(self._parse_type_ref())
                    if self._match(TokenType.COMMA) is None:
                        break
            self._expect(TokenType.RPAREN, "Expected ')' closing Fn(...) type")
            ret_t: ast.TypeNode | None = None
            if self._match(TokenType.RETURNS) is not None:
                ret_t = self._parse_type_ref()
            return ast.FnType(span=tok.span, param_types=tuple(p_types), return_type=ret_t)
        if tok.type in _PRIMITIVE_TYPE_TOKENS:
            self._advance()
            return ast.PrimitiveType(span=tok.span, name="Box" if tok.type == TokenType.BOX else tok.lexeme)
        if tok.type == TokenType.IDENT:
            self._advance()
            type_args = self._parse_type_args() if self._peek().type == TokenType.LT else ()
            return ast.NamedType(span=tok.span, name=tok.lexeme, type_args=type_args)
        raise ParseError(f"Expected type name, got {tok.type.value}", tok.span)

    # ------------------------------------------------------------------
    # Statements
    # ------------------------------------------------------------------

    def _parse_statement(self) -> ast.Stmt:
        tok = self._peek()
        if tok.type in (TokenType.ATTR_HIGH, TokenType.ATTR_LOW):
            raise ModeDirectiveError(
                "Mode attribute '#HIGH'/'#LOW' may only appear once at the very beginning of the file",
                tok.span,
            )
        if tok.type == TokenType.IMPORT:
            raise ParseError("Import statements must appear at top-level before statements/Actions", tok.span)
        match tok.type:
            case TokenType.IF:
                return self._parse_if_stmt()
            case TokenType.LOOP:
                return self._parse_loop_times_stmt()
            case TokenType.WHILE:
                return self._parse_while_stmt()
            case TokenType.FOR:
                return self._parse_for_in_stmt()
            case TokenType.BREAK:
                b_tok = self._advance()
                self._expect(TokenType.NEWLINE, "Expected newline after Break")
                return ast.BreakStmt(span=b_tok.span)
            case TokenType.CONTINUE:
                c_tok = self._advance()
                self._expect(TokenType.NEWLINE, "Expected newline after Continue")
                return ast.ContinueStmt(span=c_tok.span)
            case TokenType.PASS:
                p_tok = self._advance()
                self._expect(TokenType.NEWLINE, "Expected newline after Pass")
                return ast.PassStmt(span=p_tok.span)
            case TokenType.LET:
                l_tok = self._advance()
                n_tok = self._expect(TokenType.IDENT, "Expected variable name after 'Let'")
                self._expect(TokenType.ASSIGN, "Expected '=' after variable name in 'Let'")
                init_e = self._parse_expr()
                self._expect(TokenType.NEWLINE, "Expected newline after 'Let' declaration")
                return ast.VarDecl(span=l_tok.span, type_node=None, name=n_tok.lexeme, initializer=init_e)
            case TokenType.MATCH:
                return self._parse_match_stmt()
            case TokenType.RETURN:
                return self._parse_return_stmt()
            case TokenType.FREE:
                return self._parse_free_stmt()
            case TokenType.START:
                return self._parse_start_worker_stmt()
            case TokenType.JOIN:
                return self._parse_join_worker_stmt()
            case TokenType.INSERT:
                return self._parse_inline_asm_stmt()
            case TokenType.CALL_EXTERNAL:
                return self._parse_call_external_stmt()
            case TokenType.CSTRUCT | TokenType.CUNION:
                return self._parse_c_layout_decl()
            case TokenType.ASSERT:
                a_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Assert")
                cond_e = self._parse_expr()
                msg_e: ast.Expr | None = None
                if self._match(TokenType.COMMA) is not None:
                    msg_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Assert(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after Assert(...)")
                return ast.AssertStmt(span=a_tok.span, condition=cond_e, message=msg_e)
            case TokenType.ASSERT_EQUAL:
                ae_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after AssertEqual")
                act_e = self._parse_expr()
                self._expect(TokenType.COMMA, "Expected ',' between actual and expected in AssertEqual")
                exp_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing AssertEqual(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after AssertEqual(...)")
                return ast.AssertEqualStmt(span=ae_tok.span, actual=act_e, expected=exp_e)
            case _ if tok.type in _PRIMITIVE_TYPE_TOKENS or tok.type in _CONTAINER_TYPE_TOKENS:
                return self._parse_var_decl_stmt()
            case TokenType.FN if self._looks_like_fn_var_decl():
                return self._parse_var_decl_stmt()
            case TokenType.IDENT if tok.lexeme in ("show", "Show") and self._peek(1).type == TokenType.SEMICOLON:
                self._advance()
                self._advance()
                show_args = self._parse_show_brackets()
                self._expect(TokenType.NEWLINE, "Expected newline after show;[...]")
                return ast.ExprStmt(
                    span=tok.span,
                    expr=ast.MethodCall(
                        span=tok.span,
                        receiver=ast.VarRef(span=tok.span, name="Screen"),
                        method="Write",
                        args=show_args,
                    ),
                )
            case TokenType.IDENT if tok.lexeme in ("show", "Show") and self._peek(1).type == TokenType.LBRACKET:
                self._advance()
                show_args = self._parse_show_brackets()
                self._expect(TokenType.NEWLINE, "Expected newline after show[...]")
                return ast.ExprStmt(
                    span=tok.span,
                    expr=ast.MethodCall(
                        span=tok.span,
                        receiver=ast.VarRef(span=tok.span, name="Screen"),
                        method="Write",
                        args=show_args,
                    ),
                )
            case TokenType.IDENT if tok.lexeme in ("show", "Show") and self._peek(1).type == TokenType.COLON:
                self._advance()
                self._advance()
                out_expr = self._parse_expr()
                self._expect(TokenType.NEWLINE, "Expected newline after show statement")
                return ast.ExprStmt(
                    span=tok.span,
                    expr=ast.MethodCall(
                        span=tok.span,
                        receiver=ast.VarRef(span=tok.span, name="Screen"),
                        method="Write",
                        args=(out_expr,),
                    ),
                )
            case TokenType.IDENT if tok.lexeme == "Check" and self._peek(1).type == TokenType.LPAREN:
                a_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Check")
                cond_e = self._parse_expr()
                msg_e = None
                if self._match(TokenType.COMMA) is not None:
                    msg_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Check(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after Check(...)")
                return ast.AssertStmt(span=a_tok.span, condition=cond_e, message=msg_e)
            case TokenType.IDENT if tok.lexeme == "CInline" and self._peek(1).type == TokenType.STRING_LIT:
                ci_tok = self._advance()
                code_tok = self._expect(TokenType.STRING_LIT, "Expected C/C++ code string after CInline")
                self._expect(TokenType.NEWLINE, "Expected newline after CInline")
                return ast.CInlineStmt(span=ci_tok.span, code=str(code_tok.literal))
            case TokenType.IDENT if tok.lexeme == "VolatileWrite" and self._peek(1).type == TokenType.LPAREN:
                vw_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after VolatileWrite")
                ptr_e = self._parse_expr()
                self._expect(TokenType.COMMA, "Expected ',' between pointer and value in VolatileWrite")
                val_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing VolatileWrite(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after VolatileWrite(...)")
                return ast.VolatileWrite(span=vw_tok.span, pointer=ptr_e, value=val_e)
            case TokenType.IDENT if tok.lexeme == "Extern" and self._peek(1).type == TokenType.STRING_LIT:
                return self._parse_extern_short_stmt()
            case TokenType.IDENT if (
                tok.lexeme not in ("show", "Show")
                and self._peek(1).type == TokenType.LBRACKET
                and self._short_collection_kind() is not None
            ):
                return self._parse_short_collection_decl()
            case TokenType.IDENT if tok.lexeme == "Check" and self._peek(1).type == TokenType.LPAREN:
                a_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Check")
                cond_e = self._parse_expr()
                msg_e = None
                if self._match(TokenType.COMMA) is not None:
                    msg_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Check(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after Check(...)")
                return ast.AssertStmt(span=a_tok.span, condition=cond_e, message=msg_e)
            case TokenType.IDENT if tok.lexeme == "CInline" and self._peek(1).type == TokenType.STRING_LIT:
                ci_tok = self._advance()
                code_tok = self._expect(TokenType.STRING_LIT, "Expected C/C++ code string after CInline")
                self._expect(TokenType.NEWLINE, "Expected newline after CInline")
                return ast.CInlineStmt(span=ci_tok.span, code=str(code_tok.literal))
            case TokenType.IDENT if tok.lexeme == "VolatileWrite" and self._peek(1).type == TokenType.LPAREN:
                vw_tok = self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after VolatileWrite")
                ptr_e = self._parse_expr()
                self._expect(TokenType.COMMA, "Expected ',' between pointer and value in VolatileWrite")
                val_e = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing VolatileWrite(...)")
                self._expect(TokenType.NEWLINE, "Expected newline after VolatileWrite(...)")
                return ast.VolatileWrite(span=vw_tok.span, pointer=ptr_e, value=val_e)
            case TokenType.IDENT if tok.lexeme == "Extern" and self._peek(1).type == TokenType.STRING_LIT:
                return self._parse_extern_short_stmt()
            case TokenType.IDENT if tok.lexeme == "def":
                raise ParseError("Use 'Action' instead of 'def' in CORE", tok.span)
            case TokenType.IDENT if self._peek(1).type == TokenType.IS or (
                self._peek(1).type == TokenType.IDENT and self._peek(1).lexeme.lower() == "is"
            ):
                name_tok = self._advance()
                self._advance()
                val_expr = self._parse_expr()
                self._expect(TokenType.NEWLINE, "Expected newline after 'is' binding")
                return ast.NaturalBind(span=name_tok.span, name=name_tok.lexeme, value=val_expr)
            case TokenType.IDENT if (
                (self._peek(1).type == TokenType.IDENT and self._peek(2).type in (TokenType.ASSIGN, TokenType.NEWLINE))
                or self._looks_like_generic_var_decl()
            ):
                return self._parse_var_decl_stmt()
            case _:
                return self._parse_expr_or_assign_stmt()

    def _parse_show_brackets(self) -> tuple[ast.Expr, ...]:
        self._expect(TokenType.LBRACKET, "Expected '[' after 'show'")
        args: list[ast.Expr] = []
        if self._peek().type != TokenType.RBRACKET:
            first = self._parse_expr()
            if self._peek().type == TokenType.STRING_LIT and self._peek(1).type == TokenType.RBRACKET:
                u_tok = self._advance()
                args.append(ast.QuantityLit(span=first.span, value=first, unit=str(u_tok.literal), explicit_type=None))
            else:
                args.append(first)
                while self._match(TokenType.COMMA) is not None:
                    args.append(self._parse_expr())
        self._expect(TokenType.RBRACKET, "Expected ']' closing show[...]")
        return tuple(args)

    def _short_collection_kind(self) -> str | None:
        """Detect statement-level minimal-symbol Map/List declarations: Ages[alex[28] bob[22]] or Nums[10 20 30]."""
        if self._peek(1).type != TokenType.LBRACKET or self._peek(2).type == TokenType.RBRACKET:
            return None
        depth = 0
        offset = 1
        while True:
            t = self._peek(offset)
            if t.type == TokenType.EOF:
                return None
            if t.type == TokenType.LBRACKET:
                depth += 1
            elif t.type == TokenType.RBRACKET:
                depth -= 1
                if depth == 0:
                    if self._peek(offset + 1).type != TokenType.NEWLINE:
                        return None
                    break
            offset += 1
        if self._peek(2).type == TokenType.IDENT and self._peek(3).type == TokenType.LBRACKET:
            return "map"
        return "list"

    def _parse_short_collection_decl(self) -> ast.VarDecl:
        kind = self._short_collection_kind()
        name_tok = self._advance()
        if kind == "map":
            self._expect(TokenType.LBRACKET)
            entries: list[tuple[ast.Expr, ast.Expr]] = []
            while self._peek().type != TokenType.RBRACKET:
                key_tok = self._expect(TokenType.IDENT, "Expected key identifier in Map shorthand")
                self._expect(TokenType.LBRACKET, "Expected '[' after Map key")
                val_expr = self._parse_expr()
                self._expect(TokenType.RBRACKET, "Expected ']' after Map value")
                self._match(TokenType.COMMA)
                entries.append((ast.TextLit(span=key_tok.span, value=key_tok.lexeme), val_expr))
            self._expect(TokenType.RBRACKET, "Expected ']' closing Map shorthand")
            self._expect(TokenType.NEWLINE, "Expected newline after Map shorthand")
            return ast.VarDecl(
                span=name_tok.span,
                type_node=None,
                name=name_tok.lexeme,
                initializer=ast.MapLit(span=name_tok.span, entries=tuple(entries)),
            )
        list_expr = self._parse_primary()
        self._expect(TokenType.NEWLINE, "Expected newline after List shorthand")
        return ast.VarDecl(
            span=name_tok.span,
            type_node=None,
            name=name_tok.lexeme,
            initializer=list_expr,
        )

    def _parse_var_decl_stmt(self) -> ast.VarDecl:
        type_node = self._parse_type_ref()
        name_tok = self._expect(TokenType.IDENT, "Expected variable identifier")
        init_expr: ast.Expr | None = None
        if self._match(TokenType.ASSIGN) is not None:
            init_expr = self._parse_expr()
        self._expect(TokenType.NEWLINE, "Expected newline after variable declaration")
        return ast.VarDecl(span=type_node.span, type_node=type_node, name=name_tok.lexeme, initializer=init_expr)

    def _parse_if_stmt(self) -> ast.IfStmt:
        if_tok = self._expect(TokenType.IF)
        cond = self._parse_expr()
        body = self._parse_block()
        branches: list[ast.IfBranch] = [ast.IfBranch(span=if_tok.span, condition=cond, body=body)]

        while self._peek().type in (TokenType.OTHERWISE, TokenType.ELIF):
            ow_tok = self._advance()
            if ow_tok.type == TokenType.OTHERWISE:
                self._expect(TokenType.IF, "Expected 'If' after 'Otherwise'")
            ow_cond = self._parse_expr()
            ow_body = self._parse_block()
            branches.append(ast.IfBranch(span=ow_tok.span, condition=ow_cond, body=ow_body))

        else_body: tuple[ast.Stmt, ...] | None = None
        if self._match(TokenType.ELSE) is not None:
            else_body = self._parse_block()

        return ast.IfStmt(span=if_tok.span, branches=tuple(branches), else_body=else_body)

    def _parse_loop_times_stmt(self) -> ast.LoopTimesStmt:
        loop_tok = self._expect(TokenType.LOOP)
        count_expr = self._parse_expr()
        self._expect(TokenType.TIMES, "Expected 'Times' after Loop count expression")
        loop_var: str | None = None
        if self._match(TokenType.AS) is not None:
            loop_var = self._expect(TokenType.IDENT, "Expected loop variable name after 'as'").lexeme
        body = self._parse_block()
        return ast.LoopTimesStmt(span=loop_tok.span, count=count_expr, loop_var=loop_var, body=body)

    def _parse_while_stmt(self) -> ast.WhileStmt:
        while_tok = self._expect(TokenType.WHILE)
        cond = self._parse_expr()
        body = self._parse_block()
        return ast.WhileStmt(span=while_tok.span, condition=cond, body=body)

    def _parse_for_in_stmt(self) -> ast.ForInStmt:
        for_tok = self._expect(TokenType.FOR)
        item_tok = self._expect(TokenType.IDENT, "Expected loop variable name after 'For'")
        self._expect(TokenType.IN, "Expected 'in' after For loop variable")
        iterable = self._parse_expr()
        body = self._parse_block()
        return ast.ForInStmt(span=for_tok.span, item_var=item_tok.lexeme, iterable=iterable, body=body)

    def _parse_match_stmt(self) -> ast.MatchStmt:
        m_tok = self._expect(TokenType.MATCH)
        subject = self._parse_expr()
        self._expect(TokenType.COLON, "Expected ':' after Match expression")
        self._expect(TokenType.NEWLINE, "Expected newline after Match ':'")
        self._expect(TokenType.INDENT, "Expected indented Case arms inside Match")

        cases: list[ast.MatchCase] = []
        while self._peek().type not in (TokenType.DEDENT, TokenType.EOF):
            self._consume_newlines()
            if self._peek().type in (TokenType.DEDENT, TokenType.EOF):
                break
            if self._peek().type == TokenType.DEFAULT:
                d_tok = self._advance()
                d_body = self._parse_block()
                cases.append(
                    ast.MatchCase(
                        span=d_tok.span,
                        pattern_kind="default",
                        variant_name=None,
                        bindings=(),
                        literal_expr=None,
                        body=d_body,
                    )
                )
                continue

            c_tok = self._expect(TokenType.CASE, "Expected 'Case' or 'Default' inside Match")
            pat_tok = self._peek()
            if pat_tok.type in (TokenType.SOME, TokenType.NONE, TokenType.OK, TokenType.ERR, TokenType.IDENT):
                self._advance()
                v_name = pat_tok.lexeme
                if self._match(TokenType.DOT) is not None:
                    sub_tok = self._expect(TokenType.IDENT, "Expected variant name after '.'")
                    v_name = sub_tok.lexeme
                bindings: list[str] = []
                if self._match(TokenType.LPAREN) is not None:
                    if self._peek().type != TokenType.RPAREN:
                        while True:
                            b_tok = self._expect(TokenType.IDENT, "Expected binding variable name in Case pattern")
                            bindings.append(b_tok.lexeme)
                            if self._match(TokenType.COMMA) is None:
                                break
                    self._expect(TokenType.RPAREN, "Expected ')' closing Case pattern")
                c_body = self._parse_block()
                cases.append(
                    ast.MatchCase(
                        span=c_tok.span,
                        pattern_kind="variant",
                        variant_name=v_name,
                        bindings=tuple(bindings),
                        literal_expr=None,
                        body=c_body,
                    )
                )
            elif pat_tok.type in (TokenType.INT_LIT, TokenType.STRING_LIT, TokenType.BOOL_LIT, TokenType.MINUS):
                if pat_tok.type == TokenType.MINUS:
                    self._advance()
                    num_tok = self._expect(TokenType.INT_LIT, "Expected integer after '-' in Case")
                    lit_expr: ast.Expr = ast.IntLit(span=pat_tok.span, value=-int(num_tok.literal))  # type: ignore[arg-type]
                elif pat_tok.type == TokenType.INT_LIT:
                    self._advance()
                    lit_expr = ast.IntLit(span=pat_tok.span, value=int(pat_tok.literal))  # type: ignore[arg-type]
                elif pat_tok.type == TokenType.STRING_LIT:
                    self._advance()
                    lit_expr = ast.TextLit(span=pat_tok.span, value=str(pat_tok.literal))
                else:
                    self._advance()
                    lit_expr = ast.BoolLit(span=pat_tok.span, value=bool(pat_tok.literal))
                c_body = self._parse_block()
                cases.append(
                    ast.MatchCase(
                        span=c_tok.span,
                        pattern_kind="literal",
                        variant_name=None,
                        bindings=(),
                        literal_expr=lit_expr,
                        body=c_body,
                    )
                )
            else:
                raise ParseError(f"Invalid Case pattern starting with {pat_tok.type.value}", pat_tok.span)

        self._expect(TokenType.DEDENT, "Expected dedent closing Match")
        if not cases:
            raise ParseError("Match must contain at least one Case or Default arm", m_tok.span)
        return ast.MatchStmt(span=m_tok.span, subject=subject, cases=tuple(cases))

    def _parse_return_stmt(self) -> ast.ReturnStmt:
        ret_tok = self._expect(TokenType.RETURN)
        val: ast.Expr | None = None
        if self._peek().type != TokenType.NEWLINE:
            val = self._parse_expr()
        self._expect(TokenType.NEWLINE, "Expected newline after Return")
        return ast.ReturnStmt(span=ret_tok.span, value=val)

    def _parse_free_stmt(self) -> ast.FreeStmt:
        free_tok = self._expect(TokenType.FREE)
        self._expect(TokenType.LPAREN, "Expected '(' after Free")
        ptr_expr = self._parse_expr()
        self._expect(TokenType.RPAREN, "Expected ')' closing Free(...)")
        self._expect(TokenType.NEWLINE, "Expected newline after Free statement")
        return ast.FreeStmt(span=free_tok.span, pointer=ptr_expr)

    def _parse_start_worker_stmt(self) -> ast.StartWorkerStmt:
        start_tok = self._advance()
        self._match(TokenType.ACTION)
        action_tok = self._expect(TokenType.IDENT, "Expected Action name to start")
        args: tuple[ast.Expr, ...] = ()
        if self._match(TokenType.LPAREN) is not None:
            args = self._parse_arg_list()
            self._expect(TokenType.RPAREN, "Expected ')' after worker arguments")
        self._expect(TokenType.AS, "Expected 'as' before Worker_ID")
        worker_tok = self._expect(TokenType.IDENT, "Expected Worker_ID identifier")
        self._expect(TokenType.NEWLINE, "Expected newline after Start Action statement")
        return ast.StartWorkerStmt(
            span=start_tok.span,
            action_name=action_tok.lexeme,
            args=args,
            worker_id=worker_tok.lexeme,
        )

    def _parse_join_worker_stmt(self) -> ast.JoinWorkerStmt:
        join_tok = self._expect(TokenType.JOIN)
        worker_tok = self._expect(TokenType.IDENT, "Expected Worker_ID after 'Join'")
        self._expect(TokenType.NEWLINE, "Expected newline after Join statement")
        return ast.JoinWorkerStmt(span=join_tok.span, worker_id=worker_tok.lexeme)

    def _parse_inline_asm_stmt(self) -> ast.InlineAsmStmt:
        ins_tok = self._expect(TokenType.INSERT)
        asm_tok = self._expect(TokenType.STRING_LIT, "Expected assembly string literal after 'Insert'")
        clobbers: list[str] = []
        if self._match(TokenType.CLOBBERS) is not None:
            self._expect(TokenType.LBRACKET, "Expected '[' after 'Clobbers'")
            if self._peek().type != TokenType.RBRACKET:
                while True:
                    reg_tok = self._expect(TokenType.STRING_LIT, "Expected register name string in Clobbers list")
                    clobbers.append(str(reg_tok.literal))
                    if self._match(TokenType.COMMA) is None:
                        break
            self._expect(TokenType.RBRACKET, "Expected ']' closing Clobbers list")
        self._expect(TokenType.NEWLINE, "Expected newline after Insert statement")
        return ast.InlineAsmStmt(
            span=ins_tok.span,
            template=str(asm_tok.literal),
            declared_clobbers=tuple(clobbers),
        )

    def _parse_extern_short_stmt(self) -> ast.CallExternalStmt:
        call_tok = self._advance()  # 'Extern'
        lib_tok = self._expect(TokenType.STRING_LIT, "Expected library string literal after 'Extern'")
        fn_tok = self._expect(TokenType.STRING_LIT, "Expected function name string literal")
        self._expect(TokenType.LPAREN, "Expected '(' after Extern function name")
        args = self._parse_arg_list()
        self._expect(TokenType.RPAREN, "Expected ')' after Extern arguments")
        into_target: str | None = None
        if self._match(TokenType.INTO) is not None:
            into_target = self._expect(TokenType.IDENT, "Expected destination variable after 'Into'").lexeme
        self._expect(TokenType.NEWLINE, "Expected newline after Extern statement")
        return ast.CallExternalStmt(
            span=call_tok.span,
            library=str(lib_tok.literal),
            function_name=str(fn_tok.literal),
            convention=CallingConvention.CDECL,
            args=args,
            into_target=into_target,
        )

    def _parse_call_external_stmt(self) -> ast.CallExternalStmt:
        call_tok = self._expect(TokenType.CALL_EXTERNAL)
        lib_tok = self._expect(TokenType.STRING_LIT, "Expected library string literal after 'CallExternal'")
        self._expect(TokenType.FUNCTION, "Expected 'Function' keyword")
        fn_tok = self._expect(TokenType.STRING_LIT, "Expected function name string literal after 'Function'")

        convention = CallingConvention.CDECL
        if self._match(TokenType.CONVENTION) is not None:
            conv_tok = self._expect(TokenType.IDENT, "Expected calling convention (cdecl, stdcall, fastcall)")
            try:
                convention = CallingConvention(conv_tok.lexeme.lower())
            except ValueError as exc:
                raise ParseError(
                    f"Unsupported calling convention '{conv_tok.lexeme}'; expected cdecl, stdcall, or fastcall",
                    conv_tok.span,
                ) from exc

        args: tuple[ast.Expr, ...] = ()
        if self._match(TokenType.WITH) is not None:
            self._expect(TokenType.LPAREN, "Expected '(' after 'With'")
            args = self._parse_arg_list()
            self._expect(TokenType.RPAREN, "Expected ')' after CallExternal arguments")

        into_target: str | None = None
        if self._match(TokenType.INTO) is not None:
            into_target = self._expect(TokenType.IDENT, "Expected destination variable after 'Into'").lexeme

        self._expect(TokenType.NEWLINE, "Expected newline after CallExternal statement")
        return ast.CallExternalStmt(
            span=call_tok.span,
            library=str(lib_tok.literal),
            function_name=str(fn_tok.literal),
            convention=convention,
            args=args,
            into_target=into_target,
        )

    @staticmethod
    def _build_assign_stmt(expr: ast.Expr, rhs: ast.Expr) -> ast.Stmt:
        if isinstance(expr, ast.VarRef):
            return ast.Assign(span=expr.span, target=expr.name, value=rhs)
        if isinstance(expr, ast.FieldAccess) and isinstance(expr.base, ast.VarRef):
            return ast.FieldAssign(
                span=expr.span,
                target=expr.base.name,
                field_name=expr.field_name,
                value=rhs,
            )
        if isinstance(expr, ast.IndexAccess):
            return ast.IndexAssign(
                span=expr.span,
                target=expr.collection,
                index=expr.index,
                value=rhs,
            )
        if isinstance(expr, ast.Deref):
            return ast.DerefAssign(span=expr.span, pointer=expr.pointer, value=rhs)
        raise ParseError("Invalid assignment target", expr.span)

    def _parse_expr_or_assign_stmt(self) -> ast.Stmt:
        expr = self._parse_expr()
        if self._match(TokenType.ASSIGN) is not None:
            rhs = self._parse_expr()
            self._expect(TokenType.NEWLINE, "Expected newline after assignment")
            return self._build_assign_stmt(expr, rhs)

        compound_ops = {
            TokenType.PLUS_ASSIGN: "+",
            TokenType.MINUS_ASSIGN: "-",
            TokenType.STAR_ASSIGN: "*",
            TokenType.SLASH_ASSIGN: "/",
            TokenType.PERCENT_ASSIGN: "%",
        }
        if self._peek().type in compound_ops:
            op_sym = compound_ops[self._advance().type]
            rhs = self._parse_expr()
            self._expect(TokenType.NEWLINE, "Expected newline after compound assignment")
            return self._build_assign_stmt(expr, ast.BinaryOp(span=expr.span, op=op_sym, left=expr, right=rhs))

        if self._peek().type == TokenType.IS or (
            self._peek().type == TokenType.IDENT and self._peek().lexeme.lower() == "is"
        ):
            self._advance()
            target_tok = self._expect(TokenType.IDENT, "Expected target variable name after 'is'")
            self._expect(TokenType.NEWLINE, "Expected newline after 'is' assignment")
            return ast.NaturalBind(span=expr.span, name=target_tok.lexeme, value=expr)

        self._expect(TokenType.NEWLINE, "Expected newline after expression")
        return ast.ExprStmt(span=expr.span, expr=expr)

    # ------------------------------------------------------------------
    # Expressions (Precedence Climbing)
    # ------------------------------------------------------------------

    def _parse_expr(self) -> ast.Expr:
        return self._parse_or()

    def _parse_or(self) -> ast.Expr:
        left = self._parse_and()
        while self._match(TokenType.OR) is not None:
            right = self._parse_and()
            left = ast.BinaryOp(span=left.span, op="Or", left=left, right=right)
        return left

    def _parse_and(self) -> ast.Expr:
        left = self._parse_comparison()
        while self._match(TokenType.AND) is not None:
            right = self._parse_comparison()
            left = ast.BinaryOp(span=left.span, op="And", left=left, right=right)
        return left

    def _parse_comparison(self) -> ast.Expr:
        left = self._parse_bit_or()
        if self._match(TokenType.CONTAINS) is not None:
            right = self._parse_bit_or()
            return ast.MethodCall(
                span=left.span,
                receiver=ast.VarRef(span=left.span, name="Text"),
                method="Contains",
                args=(left, right),
            )
        if self._peek().type in _RELATIONAL_TOKENS:
            op_tok = self._advance()
            right = self._parse_bit_or()
            return ast.BinaryOp(span=left.span, op=_RELATIONAL_TOKENS[op_tok.type], left=left, right=right)
        return left

    def _parse_bit_or(self) -> ast.Expr:
        left = self._parse_bit_xor()
        while self._match(TokenType.BIT_OR) is not None:
            right = self._parse_bit_xor()
            left = ast.BinaryOp(span=left.span, op="BitOr", left=left, right=right)
        return left

    def _parse_bit_xor(self) -> ast.Expr:
        left = self._parse_bit_and()
        while self._match(TokenType.BIT_XOR) is not None:
            right = self._parse_bit_and()
            left = ast.BinaryOp(span=left.span, op="BitXor", left=left, right=right)
        return left

    def _parse_bit_and(self) -> ast.Expr:
        left = self._parse_shift()
        while self._match(TokenType.BIT_AND) is not None:
            right = self._parse_shift()
            left = ast.BinaryOp(span=left.span, op="BitAnd", left=left, right=right)
        return left

    def _parse_shift(self) -> ast.Expr:
        left = self._parse_additive()
        while self._peek().type in (TokenType.SHIFT_LEFT, TokenType.SHIFT_RIGHT):
            op_tok = self._advance()
            right = self._parse_additive()
            left = ast.BinaryOp(span=left.span, op=op_tok.lexeme, left=left, right=right)
        return left

    def _parse_additive(self) -> ast.Expr:
        left = self._parse_multiplicative()
        while True:
            tok = self._peek()
            if tok.type in (TokenType.PLUS, TokenType.MINUS):
                op_tok = self._advance()
                op_sym = "+" if op_tok.type == TokenType.PLUS else "-"
                right = self._parse_multiplicative()
                left = ast.BinaryOp(span=left.span, op=op_sym, left=left, right=right)
            elif tok.type == TokenType.IDENT and tok.lexeme.lower() in ("plus", "minus"):
                op_tok = self._advance()
                op_sym = "+" if op_tok.lexeme.lower() == "plus" else "-"
                right = self._parse_multiplicative()
                left = ast.BinaryOp(span=left.span, op=op_sym, left=left, right=right)
            else:
                break
        return left

    def _parse_multiplicative(self) -> ast.Expr:
        left = self._parse_unary()
        while True:
            tok = self._peek()
            if tok.type in (TokenType.STAR, TokenType.SLASH, TokenType.PERCENT) or (
                tok.type == TokenType.TIMES and self._peek(1).type not in (TokenType.COLON, TokenType.AS)
            ):
                op_tok = self._advance()
                op_str = "*" if op_tok.type == TokenType.TIMES else ("/" if op_tok.type == TokenType.SLASH else op_tok.lexeme)
                right = self._parse_unary()
                left = ast.BinaryOp(span=left.span, op=op_str, left=left, right=right)
            elif tok.type == TokenType.IDENT and tok.lexeme.lower() == "times":
                self._advance()
                right = self._parse_unary()
                left = ast.BinaryOp(span=left.span, op="*", left=left, right=right)
            elif (
                tok.type == TokenType.IDENT
                and tok.lexeme.lower() == "divided"
                and self._peek(1).type == TokenType.IDENT
                and self._peek(1).lexeme.lower() == "by"
            ):
                self._advance()
                self._advance()
                right = self._parse_unary()
                left = ast.BinaryOp(span=left.span, op="/", left=left, right=right)
            else:
                break
        return left

    def _parse_unary(self) -> ast.Expr:
        tok = self._peek()
        if tok.type in (TokenType.MINUS, TokenType.NOT):
            self._advance()
            op_str = "Not" if tok.type == TokenType.NOT else "-"
            operand = self._parse_unary()
            return ast.UnaryOp(span=tok.span, op=op_str, operand=operand)
        if tok.type == TokenType.TRY:
            self._advance()
            inner = self._parse_unary()
            return ast.TryExpr(span=tok.span, expr=inner)
        if tok.type == TokenType.AWAIT:
            self._advance()
            inner = self._parse_unary()
            return ast.AwaitExpr(span=tok.span, expr=inner)
        return self._parse_postfix()

    def _parse_postfix(self) -> ast.Expr:
        expr = self._parse_primary()
        while True:
            if self._match(TokenType.DOT) is not None:
                if self._peek().type == TokenType.IDENT or self._peek().lexeme.isidentifier():
                    member_tok = self._advance()
                else:
                    raise ParseError("Expected member name after '.'", self._peek().span)
                if self._match(TokenType.LPAREN) is not None:
                    args = self._parse_arg_list()
                    self._expect(TokenType.RPAREN, "Expected ')' after method arguments")
                    expr = ast.MethodCall(
                        span=expr.span,
                        receiver=expr,
                        method=member_tok.lexeme,
                        args=args,
                    )
                else:
                    expr = ast.FieldAccess(span=expr.span, base=expr, field_name=member_tok.lexeme)
            elif self._match(TokenType.LBRACKET) is not None:
                if self._match(TokenType.COLON) is not None:
                    start_e: ast.Expr = ast.IntLit(span=expr.span, value=0)
                    if self._match(TokenType.RBRACKET) is not None:
                        end_e: ast.Expr = ast.MethodCall(span=expr.span, receiver=expr, method="Length", args=())
                    else:
                        end_e = self._parse_expr()
                        self._expect(TokenType.RBRACKET, "Expected ']' after slice end")
                    expr = ast.MethodCall(span=expr.span, receiver=expr, method="Slice", args=(start_e, end_e))
                else:
                    idx = self._parse_expr()
                    if self._match(TokenType.COLON) is not None:
                        if self._match(TokenType.RBRACKET) is not None:
                            end_e = ast.MethodCall(span=expr.span, receiver=expr, method="Length", args=())
                        else:
                            end_e = self._parse_expr()
                            self._expect(TokenType.RBRACKET, "Expected ']' after slice end")
                        expr = ast.MethodCall(span=expr.span, receiver=expr, method="Slice", args=(idx, end_e))
                    else:
                        self._expect(TokenType.RBRACKET, "Expected ']' after index expression")
                        expr = ast.IndexAccess(span=expr.span, collection=expr, index=idx)
            else:
                break
        return expr

    def _parse_primary(self) -> ast.Expr:
        tok = self._peek()
        qty_type_map = {
            "float": "Float",
            "box": "Box",
            "num": "Box",
            "int": "Box",
            "text": "Text",
            "truth": "Truth",
        }
        if (
            (tok.type == TokenType.IDENT and tok.lexeme.lower() in qty_type_map)
            or tok.type in (TokenType.FLOAT, TokenType.BOX, TokenType.TEXT, TokenType.TRUTH)
        ) and self._peek(1).type == TokenType.LBRACKET:
            self._advance()
            self._advance()
            val_expr = self._parse_expr()
            unit_str: str | None = None
            if self._peek().type == TokenType.STRING_LIT:
                unit_str = str(self._advance().literal)
            self._expect(TokenType.RBRACKET, "Expected ']' closing quantity literal")
            return ast.QuantityLit(
                span=tok.span,
                value=val_expr,
                unit=unit_str,
                explicit_type=qty_type_map[tok.lexeme.lower()],
            )
        match tok.type:
            case TokenType.INT_LIT:
                self._advance()
                return ast.IntLit(span=tok.span, value=int(tok.literal))  # type: ignore[arg-type]
            case TokenType.FLOAT_LIT:
                self._advance()
                return ast.FloatLit(span=tok.span, value=float(tok.literal))  # type: ignore[arg-type]
            case TokenType.STRING_LIT:
                self._advance()
                return ast.TextLit(span=tok.span, value=str(tok.literal))
            case TokenType.FSTRING_LIT:
                self._advance()
                return self._parse_fstring(tok)
            case TokenType.BOOL_LIT:
                self._advance()
                return ast.BoolLit(span=tok.span, value=bool(tok.literal))
            case TokenType.TEXT:
                self._advance()
                return ast.VarRef(span=tok.span, name="Text")
            case TokenType.CSTRING:
                self._advance()
                return ast.VarRef(span=tok.span, name="CString")
            case TokenType.FLOAT if self._peek(1).type == TokenType.LPAREN:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Float")
                args = self._parse_arg_list()
                self._expect(TokenType.RPAREN, "Expected ')' after Float(...) arguments")
                return ast.ActionCall(span=tok.span, callee="Float", args=args)
            case TokenType.JOIN if self._peek(1).type == TokenType.LPAREN:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Join")
                args = self._parse_arg_list()
                self._expect(TokenType.RPAREN, "Expected ')' after Join(...) arguments")
                return ast.ActionCall(span=tok.span, callee="Join", args=args)
            case TokenType.LIST:
                self._advance()
                return ast.VarRef(span=tok.span, name="List")
            case TokenType.MAP:
                self._advance()
                return ast.VarRef(span=tok.span, name="Map")
            case TokenType.MUTEX:
                self._advance()
                if self._peek().type == TokenType.LT and self._looks_like_generic_expr_call():
                    return ast.GenericTypeRef(span=tok.span, name="Mutex", type_args=self._parse_type_args())
                return ast.VarRef(span=tok.span, name="Mutex")
            case TokenType.CHANNEL:
                self._advance()
                if self._peek().type == TokenType.LT and self._looks_like_generic_expr_call():
                    return ast.GenericTypeRef(span=tok.span, name="Channel", type_args=self._parse_type_args())
                return ast.VarRef(span=tok.span, name="Channel")
            case TokenType.SOME:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Some")
                val = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Some(...)")
                return ast.OptionSome(span=tok.span, value=val)
            case TokenType.NONE:
                self._advance()
                return ast.OptionNone(span=tok.span)
            case TokenType.OK:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Ok")
                val = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Ok(...)")
                return ast.ResultOk(span=tok.span, value=val)
            case TokenType.ERR:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Err")
                val = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Err(...)")
                return ast.ResultErr(span=tok.span, value=val)
            case TokenType.RANGE:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Range")
                first_arg = self._parse_expr()
                if self._match(TokenType.COMMA) is not None:
                    second_arg = self._parse_expr()
                    self._expect(TokenType.RPAREN, "Expected ')' closing Range(...)")
                    return ast.RangeExpr(span=tok.span, start=first_arg, end=second_arg)
                self._expect(TokenType.RPAREN, "Expected ')' closing Range(...)")
                return ast.RangeExpr(
                    span=tok.span,
                    start=ast.IntLit(span=tok.span, value=0),
                    end=first_arg,
                )
            case TokenType.LBRACKET:
                self._advance()
                elements: list[ast.Expr] = []
                while self._peek().type != TokenType.RBRACKET:
                    elem = self._parse_expr()
                    if not elements and self._peek().type == TokenType.STRING_LIT and self._peek(1).type == TokenType.RBRACKET:
                        unit_str = str(self._advance().literal)
                        self._advance()
                        return ast.QuantityLit(span=tok.span, value=elem, unit=unit_str, explicit_type=None)
                    elements.append(elem)
                    self._match(TokenType.COMMA)
                self._expect(TokenType.RBRACKET, "Expected ']' closing list literal")
                return ast.ListLit(span=tok.span, elements=tuple(elements))
            case TokenType.LBRACE:
                self._advance()
                entries: list[tuple[ast.Expr, ast.Expr]] = []
                if self._peek().type != TokenType.RBRACE:
                    while True:
                        k = self._parse_expr()
                        self._expect(TokenType.COLON, "Expected ':' between Map key and value")
                        v = self._parse_expr()
                        entries.append((k, v))
                        if self._match(TokenType.COMMA) is None:
                            break
                        if self._peek().type == TokenType.RBRACE:
                            break
                self._expect(TokenType.RBRACE, "Expected '}' closing map literal")
                return ast.MapLit(span=tok.span, entries=tuple(entries))
            case TokenType.ADDRESS_OF | TokenType.ADDRESS_OF_MUT:
                mutable = tok.type == TokenType.ADDRESS_OF_MUT
                self._advance()
                self._expect(TokenType.LPAREN, f"Expected '(' after {tok.lexeme}")
                target_tok = self._expect(TokenType.IDENT, f"Expected variable name inside {tok.lexeme}(...)")
                self._expect(TokenType.RPAREN, f"Expected ')' closing {tok.lexeme}(...)")
                return ast.AddressOf(span=tok.span, target=target_tok.lexeme, mutable=mutable)
            case TokenType.DEREF:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Deref")
                ptr_expr = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing Deref(...)")
                return ast.Deref(span=tok.span, pointer=ptr_expr)
            case TokenType.ALLOCATE:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after Allocate")
                elem_type = self._parse_type_ref()
                self._expect(TokenType.RPAREN, "Expected ')' closing Allocate(...)")
                return ast.AllocateExpr(span=tok.span, elem_type=elem_type, count=None)
            case TokenType.ALLOCATE_ARRAY:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after AllocateArray")
                elem_type = self._parse_type_ref()
                self._expect(TokenType.COMMA, "Expected ',' between type and count in AllocateArray(Type, Count)")
                count_expr = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing AllocateArray(...)")
                return ast.AllocateExpr(span=tok.span, elem_type=elem_type, count=count_expr)
            case TokenType.BYTE_SIZE_OF:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after ByteSizeOf")
                target_type = self._parse_type_ref()
                self._expect(TokenType.RPAREN, "Expected ')' closing ByteSizeOf(...)")
                return ast.ByteSizeOfExpr(span=tok.span, target_type=target_type)
            case TokenType.FN:
                self._advance()
                self._expect(TokenType.LPAREN, "Expected '(' after 'Fn'")
                l_params: list[ast.LambdaParam] = []
                if self._peek().type != TokenType.RPAREN:
                    while True:
                        if self._peek(0).type == TokenType.IDENT and self._peek(1).type in (TokenType.COMMA, TokenType.RPAREN):
                            p_tok = self._advance()
                            l_params.append(ast.LambdaParam(span=p_tok.span, name=p_tok.lexeme, type_node=None))
                        else:
                            p_type = self._parse_type_ref()
                            p_tok = self._expect(TokenType.IDENT, "Expected lambda parameter name")
                            l_params.append(ast.LambdaParam(span=p_type.span, name=p_tok.lexeme, type_node=p_type))
                        if self._match(TokenType.COMMA) is None:
                            break
                self._expect(TokenType.RPAREN, "Expected ')' after lambda parameters")
                self._expect(TokenType.FAT_ARROW, "Expected '=>' after lambda parameter list")
                body_expr = self._parse_expr()
                return ast.LambdaExpr(span=tok.span, params=tuple(l_params), body=body_expr)
            case TokenType.IDENT if tok.lexeme.lower() == "ask" and self._peek(1).type in (TokenType.COLON, TokenType.LBRACKET):
                self._advance()
                if self._match(TokenType.COLON) is not None:
                    prompt_expr = self._parse_expr()
                else:
                    self._expect(TokenType.LBRACKET)
                    prompt_expr = self._parse_expr()
                    self._expect(TokenType.RBRACKET, "Expected ']' closing ask[...]")
                return ast.MethodCall(
                    span=tok.span,
                    receiver=ast.VarRef(span=tok.span, name="Screen"),
                    method="Read",
                    args=(prompt_expr,),
                )
            case TokenType.IDENT:
                self._advance()
                if tok.lexeme == "CInline" and self._peek().type == TokenType.LT:
                    t_args = self._parse_type_args()
                    if len(t_args) != 1:
                        raise ParseError("CInline<T>(...) expects exactly 1 type argument", tok.span)
                    self._expect(TokenType.LPAREN, "Expected '(' after CInline<T>")
                    code_tok = self._expect(TokenType.STRING_LIT, "Expected C/C++ expression string inside CInline<T>(...)")
                    self._expect(TokenType.RPAREN, "Expected ')' closing CInline<T>(...)")
                    return ast.CInlineExpr(span=tok.span, type_node=t_args[0], code=str(code_tok.literal))
                if tok.lexeme == "VolatileRead" and self._match(TokenType.LPAREN) is not None:
                    ptr_e = self._parse_expr()
                    self._expect(TokenType.RPAREN, "Expected ')' closing VolatileRead(...)")
                    return ast.VolatileRead(span=tok.span, pointer=ptr_e)
                if tok.lexeme == "FnPtr" and self._match(TokenType.LPAREN) is not None:
                    fn_tok = self._expect(TokenType.IDENT, "Expected Action name inside FnPtr(...)")
                    self._expect(TokenType.RPAREN, "Expected ')' closing FnPtr(...)")
                    return ast.FnPtrExpr(span=tok.span, action_name=fn_tok.lexeme)
                if tok.lexeme == "Val" and self._match(TokenType.LPAREN) is not None:
                    ptr_expr = self._parse_expr()
                    self._expect(TokenType.RPAREN, "Expected ')' closing Val(...)")
                    return ast.Deref(span=tok.span, pointer=ptr_expr)
                if self._peek().type == TokenType.LT and self._looks_like_generic_expr_call():
                    t_args = self._parse_type_args()
                    if self._match(TokenType.LPAREN) is not None:
                        args = self._parse_arg_list()
                        self._expect(TokenType.RPAREN, "Expected ')' after Action call arguments")
                        return ast.ActionCall(span=tok.span, callee=tok.lexeme, args=args, type_args=t_args)
                    return ast.GenericTypeRef(span=tok.span, name=tok.lexeme, type_args=t_args)
                if self._match(TokenType.LPAREN) is not None:
                    args = self._parse_arg_list()
                    self._expect(TokenType.RPAREN, "Expected ')' after Action call arguments")
                    return ast.ActionCall(span=tok.span, callee=tok.lexeme, args=args)
                return ast.VarRef(span=tok.span, name=tok.lexeme)
            case TokenType.LPAREN:
                self._advance()
                inner = self._parse_expr()
                self._expect(TokenType.RPAREN, "Expected ')' closing grouped expression")
                return inner
            case _:
                raise ParseError(f"Unexpected token {tok.type.value} ({tok.lexeme!r}) in expression", tok.span)

    def _parse_fstring(self, tok: Token) -> ast.InterpolatedText:
        from src.frontend.lexer import Lexer

        template = str(tok.literal)
        parts: list[ast.Expr] = []
        lit_buf: list[str] = []
        i = 0
        n = len(template)

        while i < n:
            ch = template[i]
            if ch == "{":
                if i + 1 < n and template[i + 1] == "{":
                    lit_buf.append("{")
                    i += 2
                    continue
                if lit_buf:
                    parts.append(ast.TextLit(span=tok.span, value="".join(lit_buf)))
                    lit_buf.clear()
                depth = 1
                j = i + 1
                in_str = False
                while j < n and depth > 0:
                    c = template[j]
                    if c == '"' and (j == 0 or template[j - 1] != "\\"):
                        in_str = not in_str
                    elif not in_str:
                        if c == "{":
                            depth += 1
                        elif c == "}":
                            depth -= 1
                    j += 1
                if depth != 0:
                    raise ParseError("Unclosed '{' in interpolated f-string", tok.span)
                inner_src = template[i + 1 : j - 1].strip()
                if not inner_src:
                    raise ParseError("Empty '{}' interpolation in f-string", tok.span)
                inner_tokens = Lexer(inner_src, filename=tok.span.filename).tokenize()
                expr = Parser(inner_tokens)._parse_expr()
                parts.append(expr)
                i = j
            elif ch == "}":
                if i + 1 < n and template[i + 1] == "}":
                    lit_buf.append("}")
                    i += 2
                    continue
                raise ParseError("Unmatched '}' in interpolated f-string", tok.span)
            else:
                lit_buf.append(ch)
                i += 1

        if lit_buf or not parts:
            parts.append(ast.TextLit(span=tok.span, value="".join(lit_buf)))
        return ast.InterpolatedText(span=tok.span, parts=tuple(parts))

    def _parse_arg_list(self) -> tuple[ast.Expr, ...]:
        if self._peek().type == TokenType.RPAREN:
            return ()
        args: list[ast.Expr] = [self._parse_expr()]
        while self._match(TokenType.COMMA) is not None:
            args.append(self._parse_expr())
        return tuple(args)
