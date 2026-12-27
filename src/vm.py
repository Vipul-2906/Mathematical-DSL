from dataclasses import dataclass

from codegen import Bytecode, Op
from diagnostics import Diagnostic, Span
from solver import BINARY_OPERATIONS, FUNCTIONS, UNARY_OPERATIONS, evaluate_solve, finite, format_number


@dataclass(frozen=True, slots=True)
class Output:
    kind: str
    value: float
    text: str


@dataclass(frozen=True, slots=True)
class SlotWrite:
    slot: int
    name: str
    value: float


@dataclass(frozen=True, slots=True)
class TraceStep:
    pc: int
    next_pc: int | None
    instruction: str
    span: Span
    stack: tuple[float, ...]
    write: SlotWrite | None
    output_count: int


def bind_inputs(bytecode: Bytecode, supplied: dict[str, object]) -> dict[int, float]:
    values = {}
    for binding in bytecode.inputs:
        name, slot, span = binding.name, binding.slot, binding.span
        if name not in supplied:
            raise Diagnostic("runtime", "R002", f"Missing input {name!r}", span)
        value = supplied[name]
        if type(value) not in (float, int):
            raise Diagnostic("runtime", "R003", f"Input {name!r} must be a finite number", span)
        try:
            values[slot] = finite(float(value))
        except (ValueError, OverflowError) as error:
            raise Diagnostic("runtime", "R003", f"Input {name!r} must be a finite number", span) from error

    unknown = sorted(supplied.keys() - {binding.name for binding in bytecode.inputs})
    if unknown:
        span = bytecode.inputs[0].span if bytecode.inputs else Span(0, 0, 1, 1)
        raise Diagnostic("runtime", "R004", f"Unknown input(s): {', '.join(unknown)}", span)
    return values


class VirtualMachine:
    def __init__(self):
        self.outputs: list[Output] = []
        self.trace: list[TraceStep] = []
        self.steps = 0
        self.peak_stack = 0

    def run(self, bytecode: Bytecode, inputs: dict[str, object] | None = None, *, debug: bool = False):
        self.outputs.clear()
        self.trace.clear()
        self.steps, self.peak_stack = 0, 0
        provided = bind_inputs(bytecode, inputs if inputs is not None else {})
        stack = []
        locals_ = [None] * len(bytecode.slot_names)
        pc = 0

        while pc < len(bytecode.instructions):
            instruction = bytecode.instructions[pc]
            self.steps += 1
            op, operand = instruction.op, instruction.operand
            next_pc = pc + 1
            written_slot = None
            try:
                match op:
                    case Op.CONST:
                        stack.append(operand)
                    case Op.INPUT:
                        locals_[operand] = provided[operand]
                        written_slot = operand
                    case Op.LOAD:
                        stack.append(locals_[operand])
                    case Op.STORE:
                        locals_[operand] = stack.pop()
                        written_slot = operand
                    case Op.UNARY:
                        stack[-1] = finite(UNARY_OPERATIONS[operand](stack[-1]))
                    case Op.BINARY:
                        left, right = stack[-2:]
                        stack[-2:] = [finite(BINARY_OPERATIONS[operand](left, right))]
                    case Op.CALL:
                        function = FUNCTIONS[operand]
                        args = slice(-function.arity, None)
                        stack[args] = [finite(function.evaluate(*stack[args]))]
                    case Op.SOLVE:
                        args = slice(-len(operand.inputs), None)
                        value, text = evaluate_solve(operand, stack[args])
                        del stack[args]
                        self.outputs.append(Output("solve", value, text))
                    case Op.PRINT:
                        value = stack.pop()
                        self.outputs.append(Output("print", value, format_number(value)))
                    case Op.JUMP_IF_ZERO:
                        if stack.pop() == 0:
                            next_pc = operand
                    case Op.JUMP:
                        next_pc = operand
            except (ArithmeticError, ValueError) as error:
                if debug:
                    self.trace.append(TraceStep(pc, None, bytecode.describe(pc), instruction.span,
                                                tuple(stack), None, len(self.outputs)))
                raise Diagnostic("runtime", "R001", str(error), instruction.span) from error

            self.peak_stack = max(self.peak_stack, len(stack))
            if debug:
                write = None if written_slot is None else SlotWrite(
                    written_slot, bytecode.slot_names[written_slot], locals_[written_slot])
                self.trace.append(TraceStep(pc, next_pc, bytecode.describe(pc), instruction.span,
                                            tuple(stack), write, len(self.outputs)))
            pc = next_pc
