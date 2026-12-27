from dataclasses import dataclass
import math
import operator
from typing import Callable

from ast_nodes import SolveNode
from diagnostics import Diagnostic


CONSTANTS = {"pi": math.pi, "e": math.e}
BINARY_OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul,
                     "/": operator.truediv, "^": math.pow, "<": operator.lt,
                     "<=": operator.le, ">": operator.gt, ">=": operator.ge,
                     "==": operator.eq, "!=": operator.ne}
UNARY_OPERATIONS = {"+": operator.pos, "-": operator.neg}
TRIG_RATIOS = {
    "sin": ("height", "hypotenuse"), "cos": ("base", "hypotenuse"),
    "tan": ("height", "base"), "sec": ("hypotenuse", "base"),
    "cosec": ("hypotenuse", "height"), "cot": ("base", "height"),
}


def finite(value: float) -> float:
    if not math.isfinite(value):
        raise ValueError("Result is outside the finite numeric range")
    return float(value)


def trig(name: str, angle: float) -> float:
    degrees = math.fmod(angle, 360)
    cardinal = {0: (0.0, 1.0), 90: (1.0, 0.0), 180: (0.0, -1.0),
                270: (-1.0, 0.0), -90: (-1.0, 0.0), -180: (0.0, -1.0), -270: (1.0, 0.0)}
    if degrees in cardinal:
        sine, cosine = cardinal[degrees]
    else:
        radians = math.radians(degrees)
        sine, cosine = math.sin(radians), math.cos(radians)
    numerator, denominator = {
        "sin": (sine, 1.0), "cos": (cosine, 1.0), "tan": (sine, cosine),
        "sec": (1.0, cosine), "cosec": (1.0, sine), "cot": (cosine, sine),
    }[name]
    if denominator == 0:
        raise ValueError(f"{name} is undefined at {angle:g} degrees")
    return numerator / denominator


@dataclass(frozen=True, slots=True)
class Function:
    arity: int
    evaluate: Callable[..., float]


def trig_function(name: str) -> Function:
    return Function(1, lambda angle: trig(name, angle))


FUNCTIONS = {
    **{name: trig_function(name) for name in TRIG_RATIOS},
    "sqrt": Function(1, math.sqrt),
    "abs": Function(1, abs),
    "log": Function(1, math.log),
    "exp": Function(1, math.exp),
    "hypot": Function(2, math.hypot),
}


@dataclass(frozen=True, slots=True)
class SolvePlan:
    formula: str
    target: str
    inputs: tuple[str, ...]


def plan_solve(statement: SolveNode) -> SolvePlan:
    formula, target = statement.formula.value, statement.target.value
    inputs = {}
    for assignment in statement.assignments:
        name = assignment.name
        if name.value in inputs:
            raise Diagnostic("semantic", "S005", f"Duplicate input {name.value!r}", name.span)
        inputs[name.value] = name.span

    if formula == "pythagoras":
        if target not in {"a", "b", "c"}:
            raise Diagnostic("semantic", "S006", "Pythagoras can find a, b, or c", statement.target.span)
        required = {"a", "b", "c"} - {target}
    elif formula in TRIG_RATIOS:
        side, known = TRIG_RATIOS[formula]
        if target == "value":
            required = {"angle"}
        elif target == side:
            required = {"angle", known}
        else:
            raise Diagnostic("semantic", "S006", f"{formula} can find value or {side}", statement.target.span)
    else:
        raise Diagnostic("semantic", "S007", f"Unknown formula {formula!r}", statement.formula.span)

    for name, span in inputs.items():
        if name not in required:
            raise Diagnostic("semantic", "S008", f"Unexpected input {name!r} for {formula} → {target}", span)
    missing = sorted(required - inputs.keys())
    if missing:
        raise Diagnostic("semantic", "S009", f"Missing required input(s): {', '.join(missing)}",
                         statement.target.span)

    return SolvePlan(formula, target, tuple(inputs))


def format_number(value: float) -> str:
    return format(value, ".12g")


def evaluate_solve(plan: SolvePlan, arguments: list[float]) -> tuple[float, str]:
    formula, target = plan.formula, plan.target
    values = dict(zip(plan.inputs, arguments))
    lines = ["Given:", *(f"  {name} = {format_number(value)}" for name, value in values.items())]
    if any(value <= 0 for name, value in values.items() if name != "angle"):
        raise ValueError("Side lengths must be positive")

    if formula == "pythagoras":
        if target == "c":
            a, b = values["a"], values["b"]
            value = math.hypot(a, b)
            lines.append(f"c = √(a² + b²) = √({format_number(a)}² + {format_number(b)}²)")
        else:
            other = "b" if target == "a" else "a"
            hypotenuse, leg = values["c"], values[other]
            if hypotenuse <= leg:
                raise ValueError("The hypotenuse must be longer than the known leg")
            # Split the square root to avoid squaring very large or small sides.
            value = math.sqrt(hypotenuse - leg) * math.sqrt(hypotenuse) * math.sqrt(1 + leg / hypotenuse)
            lines.append(f"{target} = √(c² − {other}²) = √({format_number(hypotenuse)}² − {format_number(leg)}²)")
    else:
        angle = values["angle"]
        if target != "value" and not 0 < angle < 90:
            raise ValueError("A right-triangle side requires an angle between 0 and 90 degrees")
        ratio = trig(formula, angle)
        call = f"{formula}({format_number(angle)}°)"
        if target == "value":
            value = ratio
            lines.append(f"{call} = {format_number(value)}")
        else:
            side, known = TRIG_RATIOS[formula]
            value = values[known] * ratio
            lines.append(f"{formula}(θ) = {side} / {known}")
            lines.append(f"{target} = {format_number(values[known])} × {call}")

    lines.append(f"Hence, {target} = {format_number(finite(value))}")
    return value, "\n".join(lines)
