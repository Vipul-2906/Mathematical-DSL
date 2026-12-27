from dataclasses import dataclass
import math
import re

from diagnostics import Diagnostic, Span


KEYWORDS = {"input", "let", "print", "if", "else", "solve", "where", "find"}
MAX_TOKENS = 4096
TOKEN_PATTERN = re.compile(
    r"(?P<NEWLINE>\r\n|\r|\n)|(?P<SPACE>[^\S\r\n]+)|(?P<COMMENT>#[^\r\n]*)|"
    r"(?P<NUMBER>(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)|"
    r"(?P<NAME>[^\W\d]\w*)|(?P<SYMBOL>==|!=|<=|>=|[=<>+\-*/^(),;{}])"
)


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    text: str
    span: Span

    def __str__(self):
        return f"{self.span.line}:{self.span.column:<3} {self.kind:<9} {self.text}"


class Lexer:
    def __init__(self, source: str):
        self.source = source
        self.tokens: list[Token] = []

    def tokenize(self) -> list[Token]:
        self.tokens.clear()
        offset, line, column = 0, 1, 1
        while offset < len(self.source):
            match = TOKEN_PATTERN.match(self.source, offset)
            if match is None:
                span = Span(offset, offset + 1, line, column)
                raise Diagnostic("lex", "L001", f"Unexpected character {self.source[offset]!r}", span)

            kind = match.lastgroup
            value = match[0]
            span = Span(offset, match.end(), line, column)
            offset = match.end()
            if kind == "NEWLINE":
                line += 1
                column = 1
                continue
            column += len(value)
            if kind in {"SPACE", "COMMENT"}:
                continue
            if len(self.tokens) >= MAX_TOKENS:
                raise Diagnostic("lex", "L003", f"Programs may contain at most {MAX_TOKENS} tokens", span)
            if kind == "NUMBER" and not math.isfinite(float(value)):
                raise Diagnostic("lex", "L002", "Number is outside the finite numeric range", span)
            if kind == "NAME" and value in KEYWORDS:
                kind = "KEYWORD"
            self.tokens.append(Token(kind, value, span))

        self.tokens.append(Token("EOF", "", Span(offset, offset, line, column)))
        return self.tokens
