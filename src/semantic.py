from dataclasses import dataclass

from ast_nodes import Binary, Call, Expression, If, Input, Let, Name, Print, Program, SolveNode, Statement, Unary
from diagnostics import Diagnostic, Span
from solver import CONSTANTS, FUNCTIONS, SolvePlan, plan_solve


@dataclass(frozen=True, slots=True)
class InputBinding:
    name: str
    slot: int
    span: Span


@dataclass(slots=True)
class Symbols:
    slots: dict[int, int]
    slot_names: list[str]
    inputs: list[InputBinding]
    solve_plans: dict[int, SolvePlan]


def analyze(program: Program) -> Symbols:
    symbols = Symbols({}, [], [], {})

    def declare(name: Name, visible: dict[str, int], initializer: Expression | None = None) -> int:
        value = name.value
        if value in visible or value in CONSTANTS or value in FUNCTIONS:
            raise Diagnostic("semantic", "S004", f"Name {value!r} is already bound or reserved", name.span)
        if initializer is not None:
            check(initializer, visible)
        slot = len(symbols.slot_names)
        symbols.slot_names.append(value)
        visible[value] = slot
        symbols.slots[name.span.start] = slot
        return slot

    def check(expression: Expression, visible: dict[str, int]):
        match expression:
            case Name(value, span):
                if value in visible:
                    symbols.slots[span.start] = visible[value]
                elif value not in CONSTANTS:
                    raise Diagnostic("semantic", "S001", f"Undefined variable {value!r}", span)
            case Unary(_, operand):
                check(operand, visible)
            case Binary(_, left, right):
                check(left, visible)
                check(right, visible)
            case Call(function, arguments):
                builtin = FUNCTIONS.get(function.value)
                if builtin is None:
                    raise Diagnostic("semantic", "S002", f"Unknown function {function.value!r}", function.span)
                if len(arguments) != builtin.arity:
                    raise Diagnostic("semantic", "S003",
                                     f"{function.value} expects {builtin.arity} argument(s), got {len(arguments)}",
                                     expression.span)
                for argument in arguments:
                    check(argument, visible)

    def block(statements: tuple[Statement, ...], visible: dict[str, int], *, top_level=False):
        for statement in statements:
            match statement:
                case Input(name):
                    if not top_level:
                        raise Diagnostic("semantic", "S010", "Declare runtime inputs at the top level", name.span)
                    slot = declare(name, visible)
                    symbols.inputs.append(InputBinding(name.value, slot, name.span))
                case Let(name, expression):
                    declare(name, visible, expression)
                case Print(expression):
                    check(expression, visible)
                case If(condition, then_body, else_body):
                    check(condition, visible)
                    block(then_body, visible.copy())
                    if else_body is not None:
                        block(else_body, visible.copy())
                case SolveNode(assignments=assignments, span=span):
                    symbols.solve_plans[span.start] = plan_solve(statement)
                    for assignment in assignments:
                        check(assignment.expression, visible)

    block(program.statements, {}, top_level=True)
    return symbols
