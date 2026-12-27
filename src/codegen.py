from dataclasses import dataclass, replace
from enum import Enum

from ast_nodes import Binary, Call, Expression, If, Input, Let, Name, Number, Print, Program, SolveNode, Statement, Unary
from diagnostics import Span
from semantic import InputBinding, Symbols
from solver import CONSTANTS, SolvePlan


class Op(str, Enum):
    CONST = "CONST"
    INPUT = "INPUT"
    LOAD = "LOAD"
    STORE = "STORE"
    UNARY = "UNARY"
    BINARY = "BINARY"
    CALL = "CALL"
    SOLVE = "SOLVE"
    PRINT = "PRINT"
    JUMP_IF_ZERO = "JUMP_IF_ZERO"
    JUMP = "JUMP"


@dataclass(frozen=True, slots=True)
class Instruction:
    op: Op
    operand: float | int | str | SolvePlan | None
    span: Span


@dataclass(frozen=True, slots=True)
class Bytecode:
    instructions: tuple[Instruction, ...]
    slot_names: tuple[str, ...]
    inputs: tuple[InputBinding, ...]

    def describe(self, offset: int) -> str:
        instruction = self.instructions[offset]
        op, operand, span = instruction.op, instruction.operand, instruction.span
        if op in {Op.INPUT, Op.LOAD, Op.STORE}:
            label = f"{operand} ({self.slot_names[operand]})"
        elif op in {Op.JUMP, Op.JUMP_IF_ZERO}:
            label = f"→ {operand:04d}"
        elif isinstance(operand, SolvePlan):
            label = f"{operand.formula}({', '.join(operand.inputs)}) → {operand.target}"
        else:
            label = "" if operand is None else str(operand)
        return f"{offset:04d}  {op.value:<12} {label:<28}  {span.line}:{span.column}"

    def disassemble(self) -> str:
        return "\n".join(map(self.describe, range(len(self.instructions))))


def lower(program: Program, symbols: Symbols) -> Bytecode:
    instructions = []
    slots = symbols.slots

    def emit(op, operand, span) -> int:
        offset = len(instructions)
        instructions.append(Instruction(op, operand, span))
        return offset

    def patch_jump(offset: int):
        instructions[offset] = replace(instructions[offset], operand=len(instructions))

    def expression(node: Expression):
        match node:
            case Number(value, span):
                emit(Op.CONST, value, span)
            case Name(value, span):
                if value in CONSTANTS:
                    emit(Op.CONST, CONSTANTS[value], span)
                else:
                    emit(Op.LOAD, slots[span.start], span)
            case Unary(operator, operand, span):
                expression(operand)
                emit(Op.UNARY, operator, span)
            case Binary(operator, left, right, span):
                expression(left)
                expression(right)
                emit(Op.BINARY, operator, span)
            case Call(function, arguments, span):
                for argument in arguments:
                    expression(argument)
                emit(Op.CALL, function.value, span)

    def block(statements: tuple[Statement, ...]):
        for statement in statements:
            match statement:
                case Input(name, span):
                    emit(Op.INPUT, slots[name.span.start], span)
                case Let(name, value, span):
                    expression(value)
                    emit(Op.STORE, slots[name.span.start], span)
                case Print(value, span):
                    expression(value)
                    emit(Op.PRINT, None, span)
                case If(condition, then_body, else_body, span):
                    expression(condition)
                    otherwise = emit(Op.JUMP_IF_ZERO, None, condition.span)
                    block(then_body)
                    if else_body:
                        after = emit(Op.JUMP, None, span)
                        patch_jump(otherwise)
                        block(else_body)
                        patch_jump(after)
                    else:
                        patch_jump(otherwise)
                case SolveNode(assignments=assignments, span=span):
                    for assignment in assignments:
                        expression(assignment.expression)
                    emit(Op.SOLVE, symbols.solve_plans[span.start], span)

    block(program.statements)
    return Bytecode(tuple(instructions), tuple(symbols.slot_names), tuple(symbols.inputs))
