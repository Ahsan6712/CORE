"""Indentation-aware Lexer for CORE (#HIGH and #LOW modes)."""

from __future__ import annotations

from src.frontend.tokens import (
    CI_KEYWORDS,
    KEYWORDS,
    CoreCompilerError,
    SourceSpan,
    Token,
    TokenType,
)


class LexerError(CoreCompilerError):
    """Raised on invalid characters, malformed strings, or bad indentation."""


_SINGLE_CHAR_TOKENS: dict[str, TokenType] = {
    ":": TokenType.COLON,
    ";": TokenType.SEMICOLON,
    ",": TokenType.COMMA,
    ".": TokenType.DOT,
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "[": TokenType.LBRACKET,
    "]": TokenType.RBRACKET,
    "{": TokenType.LBRACE,
    "}": TokenType.RBRACE,
    "<": TokenType.LT,
    ">": TokenType.GT,
    "=": TokenType.ASSIGN,
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
}

# Longest-match multi-word English relational operators
_MULTI_WORD_OPS: tuple[tuple[tuple[str, ...], TokenType], ...] = (
    (("Is", "Greater", "Than", "Or", "Equal", "To"), TokenType.IS_AT_LEAST),
    (("Is", "Less", "Than", "Or", "Equal", "To"), TokenType.IS_AT_MOST),
    (("Is", "At", "Least"), TokenType.IS_AT_LEAST),
    (("Is", "At", "Most"), TokenType.IS_AT_MOST),
    (("Is", "Greater", "Than"), TokenType.IS_GREATER_THAN),
    (("Is", "Less", "Than"), TokenType.IS_LESS_THAN),
    (("Is", "Not", "Equal", "To"), TokenType.IS_NOT_EQUAL_TO),
    (("Is", "Equal", "To"), TokenType.IS_EQUAL_TO),
    (("Equals",), TokenType.IS_EQUAL_TO),
    (("Divided", "By"), TokenType.SLASH),
)

_STRING_ESCAPES: dict[str, str] = {
    '"': '"',
    "'": "'",
    "\\": "\\",
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "0": "\0",
}


class Lexer:
    """Tokenizer for CORE producing #HIGH/#LOW directives, INDENT/DEDENT, and operators."""

    def __init__(self, source: str, filename: str = "<input>") -> None:
        self.source = source.replace("\r\n", "\n").replace("\r", "\n")
        self.filename = filename
        self._length = len(self.source)
        self._pos = 0
        self._line = 1
        self._col = 1

    def _span(self, line: int, col: int, end_line: int, end_col: int) -> SourceSpan:
        return SourceSpan(line=line, column=col, end_line=end_line, end_column=end_col, filename=self.filename)

    def _advance(self) -> str:
        ch = self.source[self._pos]
        self._pos += 1
        if ch == "\n":
            self._line += 1
            self._col = 1
        else:
            self._col += 1
        return ch

    def _peek(self, offset: int = 0) -> str:
        idx = self._pos + offset
        if idx >= self._length:
            return ""
        return self.source[idx]

    def _skip_comment(self) -> None:
        while self._pos < self._length and self.source[self._pos] != "\n":
            self._advance()

    def _peek_mode_directive_word(self) -> str | None:
        """Return 'high' or 'low' if current '#' starts an exact #HIGH/#LOW directive."""
        if self._peek() != "#" or not self._peek(1).isalpha():
            return None
        j = 1
        while (ch := self._peek(j)) and (ch.isalnum() or ch == "_"):
            j += 1
        word = self.source[self._pos + 1 : self._pos + j].lower()
        if word in ("high", "low"):
            return word
        return None

    def _try_read_mode_directive(self) -> Token | None:
        """Consume #HIGH or #LOW (case-insensitive) as a directive token, else return None."""
        word = self._peek_mode_directive_word()
        if word is None:
            return None
        start_line, start_col = self._line, self._col
        for _ in range(1 + len(word)):
            self._advance()
        span = self._span(start_line, start_col, self._line, self._col)
        tok_type = TokenType.ATTR_HIGH if word == "high" else TokenType.ATTR_LOW
        return Token(tok_type, f"#{word.upper()}", span)

    def _read_string(self, *, is_fstring: bool = False, quote: str = '"') -> Token:
        start_line, start_col = self._line, self._col
        if is_fstring:
            start_col = max(1, start_col - 1)
        self._advance()  # consume opening quote
        chars: list[str] = []
        while self._pos < self._length:
            ch = self._advance()
            if ch == quote:
                span = self._span(start_line, start_col, self._line, self._col)
                value = "".join(chars)
                tok_type = TokenType.FSTRING_LIT if is_fstring else TokenType.STRING_LIT
                prefix = "f" if is_fstring else ""
                return Token(tok_type, f"{prefix}{quote}{value}{quote}", span, literal=value)
            if ch == "\n":
                raise LexerError(
                    "Unterminated string literal",
                    self._span(start_line, start_col, self._line, self._col),
                )
            if ch == "\\":
                if self._pos >= self._length:
                    raise LexerError(
                        "Unterminated escape sequence in string literal",
                        self._span(start_line, start_col, self._line, self._col),
                    )
                esc = self._advance()
                if esc not in _STRING_ESCAPES:
                    raise LexerError(
                        f"Unknown string escape '\\{esc}'",
                        self._span(self._line, max(1, self._col - 2), self._line, self._col),
                    )
                chars.append(_STRING_ESCAPES[esc])
            else:
                chars.append(ch)
        raise LexerError(
            "Unterminated string literal at EOF",
            self._span(start_line, start_col, self._line, self._col),
        )

    def _read_number(self) -> Token:
        start_line, start_col = self._line, self._col
        if self._peek() == "0" and self._peek(1) in ("x", "X"):
            self._advance()
            self._advance()
            digits: list[str] = []
            while self._pos < self._length and (self.source[self._pos] in "0123456789abcdefABCDEF_"):
                ch = self._advance()
                if ch != "_":
                    digits.append(ch)
            if not digits:
                raise LexerError("Expected hexadecimal digits after '0x'", self._span(start_line, start_col, self._line, self._col))
            hex_str = "0x" + "".join(digits)
            return Token(TokenType.INT_LIT, hex_str, self._span(start_line, start_col, self._line, self._col), literal=int(hex_str, 16))
        if self._peek() == "0" and self._peek(1) in ("b", "B"):
            self._advance()
            self._advance()
            digits = []
            while self._pos < self._length and self.source[self._pos] in "01_":
                ch = self._advance()
                if ch != "_":
                    digits.append(ch)
            if not digits:
                raise LexerError("Expected binary digits after '0b'", self._span(start_line, start_col, self._line, self._col))
            bin_str = "0b" + "".join(digits)
            return Token(TokenType.INT_LIT, bin_str, self._span(start_line, start_col, self._line, self._col), literal=int(bin_str, 2))
        chars: list[str] = []
        is_float = False
        while self._pos < self._length and (self.source[self._pos].isdigit() or self.source[self._pos] == "_"):
            ch = self._advance()
            if ch != "_":
                chars.append(ch)

        if self._peek() == "." and self._peek(1).isdigit():
            is_float = True
            chars.append(self._advance())  # '.'
            while self._pos < self._length and (self.source[self._pos].isdigit() or self.source[self._pos] == "_"):
                ch = self._advance()
                if ch != "_":
                    chars.append(ch)

        if self._peek() in ("e", "E"):
            nxt = self._peek(1)
            if nxt.isdigit() or (nxt in ("+", "-") and self._peek(2).isdigit()):
                is_float = True
                chars.append(self._advance())  # e/E
                if self._peek() in ("+", "-"):
                    chars.append(self._advance())
                while self._pos < self._length and self.source[self._pos].isdigit():
                    chars.append(self._advance())

        lexeme = "".join(chars)
        span = self._span(start_line, start_col, self._line, self._col)
        if is_float:
            return Token(TokenType.FLOAT_LIT, lexeme, span, literal=float(lexeme))
        return Token(TokenType.INT_LIT, lexeme, span, literal=int(lexeme))

    def _read_word(self) -> Token:
        start_line, start_col = self._line, self._col
        chars: list[str] = []
        while self._pos < self._length and (self.source[self._pos].isalnum() or self.source[self._pos] == "_"):
            chars.append(self._advance())
        word = "".join(chars)
        span = self._span(start_line, start_col, self._line, self._col)
        low = word.lower()
        if low == "true":
            return Token(TokenType.BOOL_LIT, word, span, literal=True)
        if low == "false":
            return Token(TokenType.BOOL_LIT, word, span, literal=False)
        tok_type = KEYWORDS.get(word) or CI_KEYWORDS.get(low, TokenType.IDENT)
        return Token(tok_type, word, span)

    def tokenize(self) -> list[Token]:
        """Tokenize the entire source string into a list of Tokens ending with EOF."""
        raw_tokens: list[Token] = []
        indent_stack: list[int] = [0]
        paren_depth = 0
        at_line_start = True

        while self._pos < self._length:
            if at_line_start:
                line_start_line, line_start_col = self._line, self._col
                spaces = 0
                while self._pos < self._length and self.source[self._pos] in (" ", "\t"):
                    ch = self._advance()
                    if ch == "\t":
                        raise LexerError(
                            "Tab characters are not allowed in leading indentation; use spaces",
                            self._span(line_start_line, self._col - 1, line_start_line, self._col),
                        )
                    spaces += 1

                # Blank line or comment-only line (except #HIGH / #LOW directives): skip
                nxt = self._peek()
                is_comment_only = nxt == "#" and self._peek_mode_directive_word() is None
                if nxt == "" or nxt == "\n" or is_comment_only:
                    if is_comment_only:
                        self._skip_comment()
                    if self._peek() == "\n":
                        self._advance()
                    at_line_start = True
                    continue

                if paren_depth == 0:
                    current_indent = indent_stack[-1]
                    if spaces > current_indent:
                        indent_stack.append(spaces)
                        raw_tokens.append(
                            Token(
                                TokenType.INDENT,
                                "",
                                self._span(line_start_line, 1, line_start_line, spaces + 1),
                            )
                        )
                    elif spaces < current_indent:
                        while indent_stack[-1] > spaces:
                            indent_stack.pop()
                            raw_tokens.append(
                                Token(
                                    TokenType.DEDENT,
                                    "",
                                    self._span(line_start_line, 1, line_start_line, spaces + 1),
                                )
                            )
                        if indent_stack[-1] != spaces:
                            raise LexerError(
                                f"Inconsistent dedent to column {spaces}; expected {indent_stack[-1]}",
                                self._span(line_start_line, 1, line_start_line, spaces + 1),
                            )
                at_line_start = False

            ch = self._peek()
            if ch == "":
                break
            if ch == " ":
                self._advance()
                continue
            if ch == "\t":
                raise LexerError(
                    "Unexpected tab character in expression",
                    self._span(self._line, self._col, self._line, self._col + 1),
                )
            if ch == "#":
                directive_tok = self._try_read_mode_directive()
                if directive_tok is not None:
                    raw_tokens.append(directive_tok)
                else:
                    self._skip_comment()
                continue
            if ch == "\n":
                nl_line, nl_col = self._line, self._col
                self._advance()
                if paren_depth == 0 and raw_tokens and raw_tokens[-1].type not in (TokenType.NEWLINE, TokenType.INDENT):
                    raw_tokens.append(
                        Token(TokenType.NEWLINE, "\n", self._span(nl_line, nl_col, nl_line, nl_col + 1))
                    )
                at_line_start = True
                continue
            if ch in ('"', "'"):
                raw_tokens.append(self._read_string(quote=ch))
                continue
            if ch == "f" and self._peek(1) in ('"', "'"):
                self._advance()  # consume 'f'
                q = self._peek()
                raw_tokens.append(self._read_string(is_fstring=True, quote=q))
                continue
            if ch.isdigit():
                raw_tokens.append(self._read_number())
                continue
            if ch.isalpha() or ch == "_":
                raw_tokens.append(self._read_word())
                continue
            if ch == "=" and self._peek(1) == ">":
                s_line, s_col = self._line, self._col
                self._advance()
                self._advance()
                raw_tokens.append(
                    Token(TokenType.FAT_ARROW, "=>", self._span(s_line, s_col, self._line, self._col))
                )
                continue
            two_ch = ch + self._peek(1)
            two_char_map = {
                "==": TokenType.IS_EQUAL_TO,
                "!=": TokenType.IS_NOT_EQUAL_TO,
                "<=": TokenType.IS_AT_MOST,
                ">=": TokenType.IS_AT_LEAST,
                "+=": TokenType.PLUS_ASSIGN,
                "-=": TokenType.MINUS_ASSIGN,
                "*=": TokenType.STAR_ASSIGN,
                "/=": TokenType.SLASH_ASSIGN,
                "%=": TokenType.PERCENT_ASSIGN,
            }
            if two_ch in two_char_map:
                s_line, s_col = self._line, self._col
                self._advance()
                self._advance()
                raw_tokens.append(
                    Token(two_char_map[two_ch], two_ch, self._span(s_line, s_col, self._line, self._col))
                )
                continue
            if ch == "&" and self._peek(1) == "&":
                s_line, s_col = self._line, self._col
                self._advance()
                self._advance()
                raw_tokens.append(
                    Token(TokenType.AND, "&&", self._span(s_line, s_col, self._line, self._col))
                )
                continue
            if ch == "|" and self._peek(1) == "|":
                s_line, s_col = self._line, self._col
                self._advance()
                self._advance()
                raw_tokens.append(
                    Token(TokenType.OR, "||", self._span(s_line, s_col, self._line, self._col))
                )
                continue
            if ch == "!":
                s_line, s_col = self._line, self._col
                self._advance()
                raw_tokens.append(
                    Token(TokenType.NOT, "!", self._span(s_line, s_col, self._line, self._col))
                )
                continue
            if ch in _SINGLE_CHAR_TOKENS:
                s_line, s_col = self._line, self._col
                self._advance()
                tok_type = _SINGLE_CHAR_TOKENS[ch]
                if tok_type in (TokenType.LPAREN, TokenType.LBRACKET, TokenType.LBRACE):
                    paren_depth += 1
                elif tok_type in (TokenType.RPAREN, TokenType.RBRACKET, TokenType.RBRACE):
                    if paren_depth == 0:
                        raise LexerError(
                            f"Unmatched closing delimiter '{ch}'",
                            self._span(s_line, s_col, self._line, self._col),
                        )
                    paren_depth -= 1
                raw_tokens.append(
                    Token(tok_type, ch, self._span(s_line, s_col, self._line, self._col))
                )
                continue

            raise LexerError(
                f"Unexpected character {ch!r}",
                self._span(self._line, self._col, self._line, self._col + 1),
            )

        if paren_depth != 0:
            raise LexerError(
                "Unclosed '(', '[' or '{' delimiter before end of file",
                self._span(self._line, self._col, self._line, self._col),
            )

        if raw_tokens and raw_tokens[-1].type not in (TokenType.NEWLINE, TokenType.INDENT, TokenType.DEDENT):
            raw_tokens.append(
                Token(TokenType.NEWLINE, "\n", self._span(self._line, self._col, self._line, self._col))
            )

        while len(indent_stack) > 1:
            indent_stack.pop()
            raw_tokens.append(
                Token(TokenType.DEDENT, "", self._span(self._line, self._col, self._line, self._col))
            )

        raw_tokens.append(Token(TokenType.EOF, "", self._span(self._line, self._col, self._line, self._col)))
        return _coalesce_multi_word_ops(raw_tokens)


def _coalesce_multi_word_ops(tokens: list[Token]) -> list[Token]:
    """Coalesce multi-word English relational/math operators on the same logical line."""
    word_types = (TokenType.IDENT, TokenType.OR, TokenType.NOT)
    result: list[Token] = []
    i = 0
    n = len(tokens)
    while i < n:
        matched = False
        # `t/f` written together (no spaces) is the true/false type name (same as Truth)
        if (
            i + 2 < n
            and tokens[i].type == TokenType.IDENT
            and tokens[i].lexeme.lower() == "t"
            and tokens[i + 1].type == TokenType.SLASH
            and tokens[i + 2].type == TokenType.IDENT
            and tokens[i + 2].lexeme.lower() == "f"
            and tokens[i].span.line == tokens[i + 2].span.line
            and tokens[i].span.end_column == tokens[i + 1].span.column
            and tokens[i + 1].span.end_column == tokens[i + 2].span.column
        ):
            first, last = tokens[i], tokens[i + 2]
            span = SourceSpan(
                line=first.span.line,
                column=first.span.column,
                end_line=last.span.end_line,
                end_column=last.span.end_column,
                filename=first.span.filename,
            )
            result.append(Token(TokenType.TRUTH, "Truth", span))
            i += 3
            continue
        if tokens[i].type == TokenType.IDENT:
            for words, op_type in _MULTI_WORD_OPS:
                k = len(words)
                if i + k <= n:
                    slice_toks = tokens[i : i + k]
                    if all(
                        t.type in word_types
                        and t.lexeme.lower() == words[idx].lower()
                        and t.span.line == slice_toks[0].span.line
                        for idx, t in enumerate(slice_toks)
                    ):
                        first, last = slice_toks[0], slice_toks[-1]
                        span = SourceSpan(
                            line=first.span.line,
                            column=first.span.column,
                            end_line=last.span.end_line,
                            end_column=last.span.end_column,
                            filename=first.span.filename,
                        )
                        result.append(Token(op_type, " ".join(words), span))
                        i += k
                        matched = True
                        break
        if not matched:
            tok = tokens[i]
            if tok.type == TokenType.IDENT and tok.lexeme.lower() == "is":
                tok = Token(TokenType.IS, tok.lexeme, tok.span)
            result.append(tok)
            i += 1
    return result
