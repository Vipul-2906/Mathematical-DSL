from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from time import perf_counter

from ast_nodes import ast_tree
from codegen import Bytecode, lower
from diagnostics import Diagnostic, Span
from lexer import Lexer, Token
from optimizer import optimize
from parse_tree import ParseTreeNode
from parser import Parser
from semantic import analyze
from vm import Output, TraceStep, VirtualMachine


MAX_SOURCE_LENGTH = 32_768
MAX_CASES = 8


@dataclass(slots=True)
class Compilation:
    optimization_enabled: bool
    tokens: list[Token] = field(default_factory=list)
    parse_trace: list[str] = field(default_factory=list)
    parse_tree: ParseTreeNode | None = None
    ast: ParseTreeNode | None = None
    optimized_ast: ParseTreeNode | None = None
    bytecode: Bytecode | None = None
    outputs: list[Output] = field(default_factory=list)
    rewrites: int = 0
    steps: int = 0
    peak_stack: int = 0
    execution_trace: list[TraceStep] = field(default_factory=list)
    diagnostic: Diagnostic | None = None
    stages_ms: dict[str, float] = field(default_factory=dict)
    time_ms: float = 0.0

    @contextmanager
    def measure(self, stage):
        start = perf_counter()
        try:
            yield
        finally:
            self.stages_ms[stage] = round((perf_counter() - start) * 1000, 3)

    def execution_report(self) -> dict:
        return {
            "result": "\n\n".join(output.text for output in self.outputs),
            "outputs": [asdict(output) for output in self.outputs],
            "diagnostics": [self.diagnostic.to_dict()] if self.diagnostic else [],
            "error": str(self.diagnostic) if self.diagnostic else None,
            "execution_trace": [asdict(step) for step in self.execution_trace],
            "steps": self.steps,
            "peak_stack": self.peak_stack,
            "execution_ms": self.stages_ms.get("execute"),
        }

    def report(self) -> dict:
        trees = {"parse_tree": self.parse_tree, "ast": self.ast, "optimized_ast": self.optimized_ast}
        return {
            **{name: str(tree) if tree else "" for name, tree in trees.items()},
            "trees": {name: tree.to_dict() for name, tree in trees.items() if tree is not None},
            "tokens": "\n".join(map(str, self.tokens)),
            "trace": "\n".join(self.parse_trace),
            "bytecode": self.bytecode.disassemble() if self.bytecode else "",
            "inputs": [asdict(binding) for binding in self.bytecode.inputs] if self.bytecode else [],
            **self.execution_report(),
            "optimization_enabled": self.optimization_enabled,
            "metrics": {
                "tokens": len(self.tokens),
                "instructions": len(self.bytecode.instructions) if self.bytecode else 0,
                "rewrites": self.rewrites,
                "steps": self.steps,
                "peak_stack": self.peak_stack,
                "stages_ms": self.stages_ms,
            },
            "time_ms": self.time_ms,
        }


def compile_source(source: str, *, optimize_code: bool = True, execute: bool = True,
                   inputs: dict[str, object] | None = None, debug: bool = False) -> Compilation:
    result = Compilation(optimization_enabled=optimize_code)
    start = perf_counter()
    try:
        with result.measure("lex"):
            if len(source) > MAX_SOURCE_LENGTH:
                raise Diagnostic("lex", "L004", f"Source exceeds {MAX_SOURCE_LENGTH} characters", Span(0, 1, 1, 1))
            lexer = Lexer(source)
            try:
                lexer.tokenize()
            finally:
                result.tokens = [token for token in lexer.tokens if token.kind != "EOF"]
        with result.measure("parse"):
            parser = Parser(lexer.tokens)
            result.parse_trace = parser.trace
            result.parse_tree, program = parser.parse()
        result.ast = ast_tree(program)

        with result.measure("semantic"):
            symbols = analyze(program)

        if optimize_code:
            with result.measure("optimize"):
                program, result.rewrites = optimize(program)
            result.optimized_ast = ast_tree(program)

        with result.measure("lower"):
            result.bytecode = lower(program, symbols)

    except Diagnostic as diagnostic:
        result.diagnostic = diagnostic
    finally:
        result.time_ms = round((perf_counter() - start) * 1000, 3)
    return run_compiled(result, inputs, debug=debug) if execute else result


def run_compiled(compilation: Compilation, inputs: dict[str, object] | None = None, *,
                 debug: bool = False) -> Compilation:
    """Run reusable bytecode with fresh VM state and request-local metrics."""
    if compilation.bytecode is None:
        return compilation

    stages = {name: elapsed for name, elapsed in compilation.stages_ms.items() if name != "execute"}
    compile_time = compilation.time_ms - compilation.stages_ms.get("execute", 0.0)
    result = replace(compilation, diagnostic=None, stages_ms=stages)
    vm = VirtualMachine()
    with result.measure("execute"):
        try:
            vm.run(compilation.bytecode, inputs, debug=debug)
        except Diagnostic as diagnostic:
            result.diagnostic = diagnostic
    result.outputs = vm.outputs
    result.steps = vm.steps
    result.peak_stack = vm.peak_stack
    result.execution_trace = vm.trace
    result.time_ms = round(compile_time + result.stages_ms["execute"], 3)
    return result


def report_cases(compilation: Compilation, cases: list[dict[str, object]], *, debug: bool = False) -> dict:
    payload = compilation.report()
    if compilation.bytecode is not None:
        payload["cases"] = [
            run_compiled(compilation, bindings, debug=debug).execution_report()
            for bindings in cases
        ]
    return payload
