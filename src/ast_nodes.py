from dataclasses import dataclass

from diagnostics import Span
from parse_tree import ParseTreeNode as Tree


@dataclass(frozen=True, slots=True)
class Number:
    value: float
    span: Span


@dataclass(frozen=True, slots=True)
class Name:
    value: str
    span: Span


@dataclass(frozen=True, slots=True)
class Unary:
    operator: str
    operand: "Expression"
    span: Span


@dataclass(frozen=True, slots=True)
class Binary:
    operator: str
    left: "Expression"
    right: "Expression"
    span: Span


@dataclass(frozen=True, slots=True)
class Call:
    function: Name
    arguments: tuple["Expression", ...]
    span: Span


Expression = Number | Name | Unary | Binary | Call


@dataclass(frozen=True, slots=True)
class Input:
    name: Name
    span: Span


@dataclass(frozen=True, slots=True)
class Let:
    name: Name
    expression: Expression
    span: Span


@dataclass(frozen=True, slots=True)
class Print:
    expression: Expression
    span: Span


@dataclass(frozen=True, slots=True)
class If:
    condition: Expression
    then_body: tuple["Statement", ...]
    else_body: tuple["Statement", ...] | None
    span: Span


@dataclass(frozen=True, slots=True)
class AssignmentNode:
    name: Name
    expression: Expression


@dataclass(frozen=True, slots=True)
class SolveNode:
    formula: Name
    assignments: tuple[AssignmentNode, ...]
    target: Name
    span: Span


Statement = Input | Let | Print | If | SolveNode


@dataclass(frozen=True, slots=True)
class Program:
    statements: tuple[Statement, ...]


def ast_tree(node: Program | Statement | AssignmentNode | Expression) -> Tree:
    match node:
        case Program(statements):
            return Tree("Program", tuple(ast_tree(stmt) for stmt in statements))
        case Input(name):
            return Tree(f"Input {name.value}")
        case Let(name, expression):
            return Tree(f"Let {name.value}", (ast_tree(expression),))
        case Print(expression):
            return Tree("Print", (ast_tree(expression),))
        case If(condition, then_body, else_body):
            branches = [ast_tree(condition), Tree("Then", tuple(map(ast_tree, then_body)))]
            if else_body is not None:
                branches.append(Tree("Else", tuple(map(ast_tree, else_body))))
            return Tree("If", tuple(branches))
        case SolveNode(formula, assignments, target):
            return Tree(f"Solve {formula.value} → {target.value}", tuple(map(ast_tree, assignments)))
        case AssignmentNode(name, expression):
            return Tree(f"Input {name.value}", (ast_tree(expression),))
        case Number(value):
            return Tree(f"Number {value!r}")
        case Name(value):
            return Tree(f"Name {value}")
        case Unary(operator, operand):
            return Tree(f"Unary {operator}", (ast_tree(operand),))
        case Binary(operator, left, right):
            return Tree(f"Binary {operator}", (ast_tree(left), ast_tree(right)))
        case Call(function, arguments):
            return Tree(f"Call {function.value}", tuple(map(ast_tree, arguments)))
    raise TypeError(f"Unexpected AST node {type(node).__name__}")
