from dataclasses import replace

from ast_nodes import Binary, Call, Expression, If, Let, Name, Number, Print, Program, SolveNode, Statement, Unary
from solver import BINARY_OPERATIONS, CONSTANTS, FUNCTIONS, UNARY_OPERATIONS, finite


def optimize(program: Program) -> tuple[Program, int]:
    rewrites = 0

    def fold(expression: Expression, known: dict[str, float]) -> Expression:
        nonlocal rewrites
        operation = None
        arguments = ()
        match expression:
            case Name(value, span) if value in known:
                rewrites += 1
                return Number(known[value], span)
            case Unary(operator, operand):
                operand = fold(operand, known)
                expression = replace(expression, operand=operand)
                operation, arguments = UNARY_OPERATIONS[operator], (operand,)
            case Binary(operator, left, right):
                left, right = fold(left, known), fold(right, known)
                expression = replace(expression, left=left, right=right)
                operation, arguments = BINARY_OPERATIONS[operator], (left, right)
            case Call(function, arguments):
                arguments = tuple(fold(argument, known) for argument in arguments)
                expression = replace(expression, arguments=arguments)
                operation = FUNCTIONS[function.value].evaluate

        if operation is not None and all(isinstance(arg, Number) for arg in arguments):
            try:
                value = finite(operation(*(arg.value for arg in arguments)))
            except (ArithmeticError, ValueError):
                # The VM reports domain and range errors in program order.
                return expression
            rewrites += 1
            return Number(value, expression.span)
        return expression

    def block(statements: tuple[Statement, ...], known: dict[str, float]) -> tuple[Statement, ...]:
        nonlocal rewrites
        compiled = []
        for statement in statements:
            match statement:
                case Let(name, expression):
                    expression = fold(expression, known)
                    if isinstance(expression, Number):
                        known[name.value] = expression.value
                    statement = replace(statement, expression=expression)
                case Print(expression):
                    statement = replace(statement, expression=fold(expression, known))
                case SolveNode(assignments=assignments):
                    assignments = tuple(replace(item, expression=fold(item.expression, known)) for item in assignments)
                    statement = replace(statement, assignments=assignments)
                case If(condition, then_body, else_body):
                    condition = fold(condition, known)
                    if isinstance(condition, Number):
                        rewrites += 1
                        selected = then_body if condition.value else else_body
                        # Slots were resolved before optimization, so flattening this block cannot leak a binding.
                        compiled.extend(block(selected or (), known.copy()))
                        continue
                    statement = replace(
                        statement, condition=condition, then_body=block(then_body, known.copy()),
                        else_body=block(else_body, known.copy()) if else_body is not None else None,
                    )
            compiled.append(statement)
        return tuple(compiled)

    return Program(block(program.statements, dict(CONSTANTS))), rewrites
