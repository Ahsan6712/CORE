"""Token definitions, mode attributes (#HIGH/#LOW), source spans, and base compiler error types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """1-based source location span for diagnostics."""

    line: int
    column: int
    end_line: int
    end_column: int
    filename: str = "<input>"


class CoreCompilerError(Exception):
    """Base class for all CORE compiler errors with optional source span."""

    def __init__(self, message: str, span: SourceSpan | None = None) -> None:
        self.message = message
        self.span = span
        formatted = (
            f"{span.filename}:{span.line}:{span.column}: {message}"
            if span is not None
            else message
        )
        super().__init__(formatted)


class CoreMode(StrEnum):
    """File-level language mode attribute (#HIGH or #LOW)."""

    HIGH = "HIGH"
    LOW = "LOW"


class CallingConvention(StrEnum):
    """Supported C ABI calling conventions for CallExternal."""

    CDECL = "cdecl"
    STDCALL = "stdcall"
    FASTCALL = "fastcall"


class TokenType(StrEnum):
    """All lexical token types for CORE (#HIGH and #LOW)."""

    # File-level mode directives
    ATTR_HIGH = "ATTR_HIGH"
    ATTR_LOW = "ATTR_LOW"

    # Structural & punctuation
    NEWLINE = "NEWLINE"
    INDENT = "INDENT"
    DEDENT = "DEDENT"
    EOF = "EOF"
    COLON = "COLON"
    SEMICOLON = "SEMICOLON"
    COMMA = "COMMA"
    DOT = "DOT"
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACKET = "LBRACKET"
    RBRACKET = "RBRACKET"
    LBRACE = "LBRACE"
    RBRACE = "RBRACE"
    LT = "LT"
    GT = "GT"
    ASSIGN = "ASSIGN"
    PLUS_ASSIGN = "PLUS_ASSIGN"
    MINUS_ASSIGN = "MINUS_ASSIGN"
    STAR_ASSIGN = "STAR_ASSIGN"
    SLASH_ASSIGN = "SLASH_ASSIGN"
    PERCENT_ASSIGN = "PERCENT_ASSIGN"
    FAT_ARROW = "FAT_ARROW"

    # Arithmetic operators
    PLUS = "PLUS"
    MINUS = "MINUS"
    STAR = "STAR"
    SLASH = "SLASH"
    PERCENT = "PERCENT"

    # Literals & identifiers
    IDENT = "IDENT"
    INT_LIT = "INT_LIT"
    FLOAT_LIT = "FLOAT_LIT"
    STRING_LIT = "STRING_LIT"
    FSTRING_LIT = "FSTRING_LIT"
    BOOL_LIT = "BOOL_LIT"

    # Shared / #HIGH keywords & built-in types
    BOX = "BOX"
    FLOAT = "FLOAT"
    TEXT = "TEXT"
    TRUTH = "TRUTH"
    JSON_VALUE = "JSON_VALUE"
    LIST = "LIST"
    MAP = "MAP"
    ARRAY = "ARRAY"
    OPTION = "OPTION"
    RESULT = "RESULT"
    MUTEX = "MUTEX"
    CHANNEL = "CHANNEL"
    TASK = "TASK"
    DYN = "DYN"
    ASYNC = "ASYNC"
    AWAIT = "AWAIT"
    SOME = "SOME"
    NONE = "NONE"
    OK = "OK"
    ERR = "ERR"
    TRY = "TRY"
    RECORD = "RECORD"
    CHOICE = "CHOICE"
    CONTRACT = "CONTRACT"
    FN = "FN"
    MATCH = "MATCH"
    CASE = "CASE"
    DEFAULT = "DEFAULT"
    ASSERT = "ASSERT"
    ASSERT_EQUAL = "ASSERT_EQUAL"
    IMPORT = "IMPORT"
    IF = "IF"
    ELIF = "ELIF"
    OTHERWISE = "OTHERWISE"
    ELSE = "ELSE"
    LET = "LET"
    PASS = "PASS"
    ACTION = "ACTION"
    RETURNS = "RETURNS"
    RETURN = "RETURN"
    LOOP = "LOOP"
    TIMES = "TIMES"
    WHILE = "WHILE"
    FOR = "FOR"
    IN = "IN"
    BREAK = "BREAK"
    CONTINUE = "CONTINUE"
    RANGE = "RANGE"
    AND = "AND"
    OR = "OR"
    NOT = "NOT"

    # Coalesced multi-word relational operators & natural-English ops
    IS = "IS"
    CONTAINS = "CONTAINS"
    IS_GREATER_THAN = "IS_GREATER_THAN"
    IS_LESS_THAN = "IS_LESS_THAN"
    IS_AT_LEAST = "IS_AT_LEAST"
    IS_AT_MOST = "IS_AT_MOST"
    IS_EQUAL_TO = "IS_EQUAL_TO"
    IS_NOT_EQUAL_TO = "IS_NOT_EQUAL_TO"

    # #LOW systems, memory, bitwise, concurrency, asm & FFI keywords
    POINTER = "POINTER"
    MUT = "MUT"
    ADDRESS_OF = "ADDRESS_OF"
    ADDRESS_OF_MUT = "ADDRESS_OF_MUT"
    DEREF = "DEREF"
    ALLOCATE = "ALLOCATE"
    ALLOCATE_ARRAY = "ALLOCATE_ARRAY"
    FREE = "FREE"
    BYTE_SIZE_OF = "BYTE_SIZE_OF"
    BIT_AND = "BIT_AND"
    BIT_OR = "BIT_OR"
    BIT_XOR = "BIT_XOR"
    SHIFT_LEFT = "SHIFT_LEFT"
    SHIFT_RIGHT = "SHIFT_RIGHT"
    START = "START"
    AS = "AS"
    JOIN = "JOIN"
    INSERT = "INSERT"
    CLOBBERS = "CLOBBERS"
    CALL_EXTERNAL = "CALL_EXTERNAL"
    FUNCTION = "FUNCTION"
    CONVENTION = "CONVENTION"
    WITH = "WITH"
    INTO = "INTO"
    CSTRUCT = "CSTRUCT"
    CUNION = "CUNION"

    # #LOW fixed-width FFI & systems scalar types
    BYTE = "BYTE"
    INT8 = "INT8"
    INT16 = "INT16"
    INT32 = "INT32"
    INT64 = "INT64"
    UINT8 = "UINT8"
    UINT16 = "UINT16"
    UINT32 = "UINT32"
    UINT64 = "UINT64"
    CSTRING = "CSTRING"


KEYWORDS: dict[str, TokenType] = {
    "Box": TokenType.BOX,
    "Num": TokenType.BOX,
    "Float": TokenType.FLOAT,
    "Float64": TokenType.FLOAT,
    "Text": TokenType.TEXT,
    "Truth": TokenType.TRUTH,
    "JsonValue": TokenType.JSON_VALUE,
    "List": TokenType.LIST,
    "Map": TokenType.MAP,
    "Array": TokenType.ARRAY,
    "Option": TokenType.OPTION,
    "Result": TokenType.RESULT,
    "Mutex": TokenType.MUTEX,
    "Channel": TokenType.CHANNEL,
    "Task": TokenType.TASK,
    "Dyn": TokenType.DYN,
    "Async": TokenType.ASYNC,
    "Await": TokenType.AWAIT,
    "Some": TokenType.SOME,
    "None": TokenType.NONE,
    "Ok": TokenType.OK,
    "Err": TokenType.ERR,
    "Try": TokenType.TRY,
    "Record": TokenType.RECORD,
    "Choice": TokenType.CHOICE,
    "Contract": TokenType.CONTRACT,
    "Fn": TokenType.FN,
    "Match": TokenType.MATCH,
    "Case": TokenType.CASE,
    "Default": TokenType.DEFAULT,
    "Assert": TokenType.ASSERT,
    "AssertEqual": TokenType.ASSERT_EQUAL,
    "Same": TokenType.ASSERT_EQUAL,
    "Alloc": TokenType.ALLOCATE,
    "AllocArray": TokenType.ALLOCATE_ARRAY,
    "Ref": TokenType.ADDRESS_OF,
    "MutRef": TokenType.ADDRESS_OF_MUT,
    "SizeOf": TokenType.BYTE_SIZE_OF,
    "Asm": TokenType.INSERT,
    "Spawn": TokenType.START,
    "Wait": TokenType.JOIN,
    "Import": TokenType.IMPORT,
    "If": TokenType.IF,
    "Otherwise": TokenType.OTHERWISE,
    "Else": TokenType.ELSE,
    "Let": TokenType.LET,
    "Var": TokenType.LET,
    "Pass": TokenType.PASS,
    "Def": TokenType.ACTION,
    "Action": TokenType.ACTION,
    "Returns": TokenType.RETURNS,
    "Return": TokenType.RETURN,
    "Loop": TokenType.LOOP,
    "Times": TokenType.TIMES,
    "While": TokenType.WHILE,
    "For": TokenType.FOR,
    "in": TokenType.IN,
    "Break": TokenType.BREAK,
    "Continue": TokenType.CONTINUE,
    "Range": TokenType.RANGE,
    "And": TokenType.AND,
    "Or": TokenType.OR,
    "Not": TokenType.NOT,
    "Pointer": TokenType.POINTER,
    "mut": TokenType.MUT,
    "AddressOf": TokenType.ADDRESS_OF,
    "AddressOfMut": TokenType.ADDRESS_OF_MUT,
    "Deref": TokenType.DEREF,
    "Allocate": TokenType.ALLOCATE,
    "AllocateArray": TokenType.ALLOCATE_ARRAY,
    "Free": TokenType.FREE,
    "ByteSizeOf": TokenType.BYTE_SIZE_OF,
    "BitAnd": TokenType.BIT_AND,
    "BitOr": TokenType.BIT_OR,
    "BitXor": TokenType.BIT_XOR,
    "ShiftLeft": TokenType.SHIFT_LEFT,
    "ShiftRight": TokenType.SHIFT_RIGHT,
    "Start": TokenType.START,
    "as": TokenType.AS,
    "Join": TokenType.JOIN,
    "Insert": TokenType.INSERT,
    "Clobbers": TokenType.CLOBBERS,
    "CallExternal": TokenType.CALL_EXTERNAL,
    "Function": TokenType.FUNCTION,
    "Convention": TokenType.CONVENTION,
    "With": TokenType.WITH,
    "Into": TokenType.INTO,
    "CStruct": TokenType.CSTRUCT,
    "CUnion": TokenType.CUNION,
    "Byte": TokenType.BYTE,
    "Int8": TokenType.INT8,
    "Int16": TokenType.INT16,
    "Int32": TokenType.INT32,
    "Int64": TokenType.INT64,
    "UInt8": TokenType.UINT8,
    "UInt16": TokenType.UINT16,
    "UInt32": TokenType.UINT32,
    "UInt64": TokenType.UINT64,
    "CString": TokenType.CSTRING,
}

# Case-insensitive natural-language keywords
CI_KEYWORDS: dict[str, TokenType] = {
    "if": TokenType.IF,
    "elif": TokenType.ELIF,
    "otherwise": TokenType.OTHERWISE,
    "else": TokenType.ELSE,
    "loop": TokenType.LOOP,
    "times": TokenType.TIMES,
    "while": TokenType.WHILE,
    "for": TokenType.FOR,
    "in": TokenType.IN,
    "break": TokenType.BREAK,
    "continue": TokenType.CONTINUE,
    "action": TokenType.ACTION,
    "returns": TokenType.RETURNS,
    "return": TokenType.RETURN,
    "and": TokenType.AND,
    "or": TokenType.OR,
    "not": TokenType.NOT,
    "plus": TokenType.PLUS,
    "minus": TokenType.MINUS,
    "contains": TokenType.CONTAINS,
    "let": TokenType.LET,
    "var": TokenType.LET,
    "pass": TokenType.PASS,
    "def": TokenType.ACTION,
    "record": TokenType.RECORD,
    "choice": TokenType.CHOICE,
    "match": TokenType.MATCH,
    "case": TokenType.CASE,
    "default": TokenType.DEFAULT,
}


@dataclass(frozen=True, slots=True)
class Token:
    """Single lexical token emitted by the CORE Lexer."""

    type: TokenType
    lexeme: str
    span: SourceSpan
    literal: int | float | str | bool | None = None
