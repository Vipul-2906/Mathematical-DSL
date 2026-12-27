from dataclasses import asdict, dataclass
import re


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int
    line: int
    column: int

    def through(self, other: "Span") -> "Span":
        return Span(self.start, other.end, self.line, self.column)


class Diagnostic(Exception):
    def __init__(self, phase: str, code: str, message: str, span: Span):
        super().__init__(message)
        self.phase = phase
        self.code = code
        self.span = span

    def to_dict(self):
        return {"phase": self.phase, "code": self.code, "message": str(self),
                "span": asdict(self.span)}

    def render(self, source: str) -> str:
        span = self.span
        line = re.split(r"\r\n|\r|\n", source)[span.line - 1]
        prefix = line[:span.column - 1]
        width = max(1, min(span.end - span.start, len(line) - len(prefix)))
        left = len(prefix.expandtabs(2))
        end = len(line[:len(prefix) + width].expandtabs(2))
        return (f"{self.phase} {self.code} at {span.line}:{span.column}: {self}\n"
                f"  {line.expandtabs(2)}\n"
                f"  {' ' * left}{'^' * max(1, end - left)}")
