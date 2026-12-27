from ast_nodes import AssignmentNode, Binary, Call, If, Input, Let, Name, Number, Print, Program, SolveNode, Unary
from diagnostics import Diagnostic
from lexer import Token
from parse_tree import ParseTreeNode as Tree


# Equal left and right binding powers make exponentiation right-associative.
COMPARISONS = {"<", "<=", ">", ">=", "==", "!="}
BINDING_POWER = {**dict.fromkeys(COMPARISONS, (5, 6)),
                 "+": (10, 11), "-": (10, 11), "*": (20, 21), "/": (20, 21), "^": (40, 40)}
STATEMENT_KEYWORDS = {"input", "let", "print", "if", "solve"}
EXPECTED_STATEMENT = "Expected an input, let, print, if, or solve statement"
PREFIX_POWER = 30
MAX_NESTING = 48
MAX_BLOCK_DEPTH = 24
MAX_EXPRESSION_TOKENS = 128


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.position = 0
        self.expression_start: int | None = None
        self.trace: list[str] = []

    @property
    def current(self) -> Token:
        return self.tokens[self.position]

    @property
    def previous(self) -> Token:
        return self.tokens[self.position - 1]

    def take(self, kind=None, text=None) -> Token:
        token = self.current
        if self.expression_start is not None and self.position - self.expression_start >= MAX_EXPRESSION_TOKENS:
            raise Diagnostic("parse", "P005", f"Expressions may contain at most {MAX_EXPRESSION_TOKENS} tokens",
                             token.span)
        if (kind is not None and kind != token.kind) or (text is not None and text != token.text):
            expected = repr(text) if text is not None else kind.lower()
            found = repr(token.text) if token.kind != "EOF" else "end of input"
            raise Diagnostic("parse", "P001", f"Expected {expected}, got {found}", token.span)

        self.position += 1
        self.trace.append(f"{token.span.line}:{token.span.column} consume {token.kind} {token.text!r}")
        return token

    def parse(self) -> tuple[Tree, Program]:
        if self.current.kind == "EOF":
            raise Diagnostic("parse", "P002", EXPECTED_STATEMENT, self.current.span)
        nodes, statements = self.sequence(0)
        self.trace.append(f"Parsed {len(statements)} top-level statement(s)")
        return Tree("Program", nodes), Program(statements)

    def sequence(self, depth: int):
        statements, nodes = [], []
        terminator = "}" if depth else ""
        while self.current.kind != "EOF" and self.current.text != terminator:
            node, statement = self.statement(depth)
            nodes.append(node)
            statements.append(statement)
            if self.current.text == ";":
                nodes.append(Tree(self.take().text))
            elif (self.current.kind != "EOF" and self.current.text != terminator
                  and self.current.span.line == self.previous.span.line):
                raise Diagnostic("parse", "P003", "Separate statements with a newline or ';'", self.current.span)
        return tuple(nodes), tuple(statements)

    def name(self) -> Name:
        token = self.take(kind="NAME")
        return Name(token.text, token.span)

    def statement(self, depth: int):
        keyword = self.current
        if keyword.text not in STATEMENT_KEYWORDS:
            raise Diagnostic("parse", "P002", EXPECTED_STATEMENT, keyword.span)
        self.take()
        self.trace.append(f"enter {keyword.text} statement")
        if keyword.text == "solve":
            return self.solve_statement(keyword)
        if keyword.text == "if":
            return self.if_statement(keyword, depth)
        if keyword.text == "input":
            name = self.name()
            return (Tree("Input", (Tree(keyword.text), Tree(name.value))),
                    Input(name, keyword.span.through(name.span)))

        children = [Tree(keyword.text)]
        if keyword.text == "let":
            name = self.name()
            children.extend((Tree(name.value), Tree(self.take(text="=").text)))
        expr_tree, expression = self.expression()
        children.append(expr_tree)
        span = keyword.span.through(self.previous.span)
        statement = Let(name, expression, span) if keyword.text == "let" else Print(expression, span)
        return Tree(type(statement).__name__, tuple(children)), statement

    def if_statement(self, keyword: Token, depth: int):
        condition_node, condition = self.expression()
        then_node, then_body = self.block(depth + 1)
        children = [Tree(keyword.text), condition_node, then_node]
        else_body = None
        if self.current.text == "else":
            children.append(Tree(self.take().text))
            else_node, else_body = self.block(depth + 1)
            children.append(else_node)
        return Tree("If", tuple(children)), If(condition, then_body, else_body, keyword.span.through(self.previous.span))

    def block(self, depth: int):
        if depth > MAX_BLOCK_DEPTH:
            raise Diagnostic("parse", "P007", "Statement blocks are nested too deeply", self.current.span)
        start = self.take(text="{")
        nodes, statements = self.sequence(depth)
        end = self.take(text="}")
        return Tree("Block", (Tree(start.text), *nodes, Tree(end.text))), statements

    def solve_statement(self, keyword: Token):
        formula = self.name()
        where = self.take(text="where")
        assignments, nodes = [], []
        while True:
            name = self.name()
            equals = self.take(text="=")
            tree, expression = self.expression()
            assignments.append(AssignmentNode(name, expression))
            nodes.append(Tree("Assignment", (Tree(name.value), Tree(equals.text), tree)))
            if self.current.text != ",":
                break
            nodes.append(Tree(self.take().text))

        find = self.take(text="find")
        target = self.name()
        tree = Tree("SolveStmt", (Tree(keyword.text), Tree(formula.value), Tree(where.text),
                                   Tree("Assignments", tuple(nodes)), Tree(find.text), Tree(target.value)))
        return tree, SolveNode(formula, tuple(assignments), target, keyword.span.through(target.span))

    def expression(self):
        self.expression_start = self.position
        try:
            return self.pratt(0, 0)
        finally:
            self.expression_start = None

    def pratt(self, minimum: int, depth: int):
        token = self.current
        if depth >= MAX_NESTING:
            raise Diagnostic("parse", "P004", "Expression nesting is too deep", token.span)

        left_tree, left = self.prefix(depth)
        compared = False
        while self.current.text in BINDING_POWER:
            left_power, right_power = BINDING_POWER[self.current.text]
            if left_power < minimum:
                break
            if self.current.text in COMPARISONS:
                if compared:
                    raise Diagnostic("parse", "P008", "Parenthesize chained comparisons", self.current.span)
                compared = True
            operator = self.take()
            self.trace.append(f"bind {operator.text!r} ({left_power}, {right_power})")
            right_tree, right = self.pratt(right_power, depth + 1)
            left = Binary(operator.text, left, right, token.span.through(self.previous.span))
            left_tree = Tree("Binary", (left_tree, Tree(operator.text), right_tree))
        return left_tree, left

    def prefix(self, depth: int):
        token = self.current
        if token.text in {"+", "-"}:
            self.take()
            tree, operand = self.pratt(PREFIX_POWER, depth + 1)
            return (Tree("Unary", (Tree(token.text), tree)),
                    Unary(token.text, operand, token.span.through(self.previous.span)))
        if token.text == "(":
            self.take()
            tree, expression = self.pratt(0, depth + 1)
            close = self.take(text=")")
            return Tree("Group", (Tree(token.text), tree, Tree(close.text))), expression
        if token.kind == "NUMBER":
            self.take()
            return Tree(token.text), Number(float(token.text), token.span)
        if token.kind == "NAME":
            name = self.name()
            if self.current.text == "(":
                return self.call(name, depth)
            return Tree(token.text), name
        raise Diagnostic("parse", "P006", "Expected a number, variable, function call, or '('", token.span)

    def call(self, name: Name, depth: int):
        nodes = [Tree(name.value), Tree(self.take(text="(").text)]
        arguments = []
        if self.current.text != ")":
            while True:
                tree, argument = self.pratt(0, depth + 1)
                arguments.append(argument)
                nodes.append(tree)
                if self.current.text != ",":
                    break
                nodes.append(Tree(self.take().text))
        close = self.take(text=")")
        nodes.append(Tree(close.text))
        return Tree("Call", tuple(nodes)), Call(name, tuple(arguments), name.span.through(close.span))
