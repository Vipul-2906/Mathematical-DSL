# MathDSL Compiler Workbench

MathDSL compiles numerical programs to stack bytecode and executes them on a Python virtual machine. The Flask workbench lets you compare syntax trees, disassemble bytecode, and replay the VM trace with source highlighting, stack values, and local slots.

## Run locally

From the repository root with Python 3.11 or newer:

```sh
python -m pip install -r requirements.txt
python src/app.py
```

Open [the workbench](http://127.0.0.1:5000/). The CLI and compiler also run with the Python standard library alone.

## Two-branch demo

The workbench opens with [the branching example](examples/branching.mdsl) and two sets of runtime inputs. Click **Run program** to compile it once and run it with both values.

| Input case | Branch | Output |
| --- | --- | --- |
| A · `radius=3` | Circle area | `28.2743338823` |
| B · `radius=5` | Pythagorean hypotenuse | `13` |

1. In **Debugger**, click **Step** until `JUMP_IF_ZERO`. Watch the comparison put `1` on the stack in case A and `0` in case B. The jump falls through for A and skips to the `else` block for B.
2. Switch cases from the **Output** header, then use **Step**, **Back**, or **End** to inspect the source, stack, local slots, and output for that case.
3. Clear **Optimize** and run both cases again. The compiler generates **21 instructions with optimization off** and **19 with it on**. Both cases produce the same output.

The CLI also compiles once per batch. Use `--case` for each set of inputs or `--input` for one run.

```sh
python src/main.py examples/branching.mdsl --case radius=3 --case radius=5 --disassemble
python src/main.py examples/branching.mdsl --input radius=5 --trace
python src/main.py examples/branching.mdsl --input radius=5 --json --trace --emit-dir artifacts
```

Use `--no-opt` to compare code generation and `--check` to compile without running. `--emit-dir` writes text, JSON, and Graphviz DOT files. With Graphviz installed, render a tree with `dot -Tpng artifacts/ast.dot -o artifacts/ast.png`.

## Language

```text
input radius
let cutoff = 2 + 2

if radius < cutoff {
  let area = pi * radius ^ 2
  print area
} else {
  solve pythagoras where a = radius, b = 12 find c
}
```

- Separate statements with newlines or semicolons. Use `#` for line comments. Expressions can span multiple lines.
- Declare named runtime values with top-level `input` statements. Supply a finite number for each input before execution. `let` declares immutable variables, and each name must be declared before use. Variables declared in a branch are scoped to its block.
- `if expression { ... }` runs its block when the expression is nonzero. An optional `else { ... }` handles zero. Comparisons (`<`, `<=`, `>`, `>=`, `==`, `!=`) yield `1` or `0` and bind less tightly than arithmetic.
- Expressions support decimal and scientific notation, parentheses, unary signs, `+`, `-`, `*`, `/`, and `^`. Exponentiation is right-associative and binds more tightly than unary signs, so `-2^2` evaluates to `-4`.
- Built-ins include `pi`, `e`, `sqrt(x)`, `abs(x)`, `log(x)` (natural log), `exp(x)`, `hypot(x, y)`, and six trigonometric functions that take degrees.
- `solve pythagoras` finds any of `a`, `b`, or `c` given the other two. Trigonometric solves find `value` given `angle`. A side calculation also takes the known side in the table and requires an acute angle.

| Formula | Known side | Target side |
| --- | --- | --- |
| `sin` | `hypotenuse` | `height` |
| `cos` | `hypotenuse` | `base` |
| `tan` | `base` | `height` |
| `sec` | `base` | `hypotenuse` |
| `cosec` | `height` | `hypotenuse` |
| `cot` | `height` | `base` |

MathDSL uses double-precision floating point. Reports include numeric results and readable output. Undefined operations, invalid triangles, and numeric overflow produce diagnostics with source spans.

## Compiler pipeline

| Pass | Responsibility |
| --- | --- |
| Lexing | Tokenizes source and records line, column, and character offsets. |
| Parsing | Uses a Pratt parser for expressions and recursive descent for statements. Produces a concrete parse tree and an AST. |
| Semantic analysis | Resolves lexical scopes and variable slots. Checks both branches, function arity, and solver inputs. |
| Optimization | Propagates known constants, folds expressions, and removes branches with known conditions. Runtime inputs stay dynamic. Arithmetic errors are reported by the VM in execution order. |
| Code generation | Emits stack instructions and resolves forward jump targets. |
| Execution | Runs each input case with fresh state. Optional traces record the executed instruction, next program counter, stack, local slot writes, and output count. |

`POST /compile` accepts JSON with a string `code` field and optional boolean `optimize` and `debug` fields. Supply `inputs` as one object or `cases` as an array of one to eight input objects. A batch response includes one shared compilation report and a `cases` array with the output and diagnostics for each run. Compilation errors return HTTP 422. A successfully compiled batch returns HTTP 200, and individual runtime errors appear in their respective case reports.

## Tests

```sh
python -m unittest discover -s tests -v
```

The suite compares optimized and unoptimized execution across 64 generated programs and three input sets per program. The GitHub Actions workflow runs the suite on Python 3.11–3.14 on Linux and Python 3.12 on Windows.

## Résumé bullet

Built MathDSL, a Python compiler and stack VM that reuse bytecode across runtime inputs. Implemented constant propagation and branch elimination, built a source-linked debugger, and verified optimizer behavior across 192 generated program and input combinations.

## Author

[Vipul-2906](https://github.com/Vipul-2906)
