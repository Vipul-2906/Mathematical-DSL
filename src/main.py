import argparse
import json
from pathlib import Path
import sys

from ast_visualizer import to_dot
from pipeline import MAX_CASES, Compilation, compile_source, run_compiled
from solver import format_number


ARTIFACTS = ("tokens", "trace", "parse_tree", "ast", "optimized_ast", "bytecode", "result")


def emit_artifacts(directory: Path, report: Compilation, payload: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name in ARTIFACTS:
        filename = "parse_trace" if name == "trace" else name
        (directory / f"{filename}.txt").write_text(payload[name], encoding="utf-8")
    (directory / "report.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    trees = {"parse_tree": report.parse_tree, "ast": report.ast, "optimized_ast": report.optimized_ast}
    for name, tree in trees.items():
        (directory / f"{name}.dot").write_text(to_dot(tree) if tree else "", encoding="utf-8")


def input_argument(text: str) -> tuple[str, float]:
    name, separator, value = text.partition("=")
    name = name.strip()
    if not separator or not name:
        raise argparse.ArgumentTypeError("expected NAME=NUMBER")
    try:
        return name, float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid number for {name!r}") from error


def case_argument(text: str) -> dict:
    bindings = {}
    for field in text.split(",") if text else ():
        name, value = input_argument(field)
        if name in bindings:
            raise argparse.ArgumentTypeError(f"duplicate input {name!r} in case")
        bindings[name] = value
    return bindings


def print_run(run: Compilation, source: str):
    for step in run.execution_trace:
        stack = ", ".join(map(format_number, step.stack))
        write = f" | {step.write.name} = {format_number(step.write.value)}" if step.write else ""
        print(f"{step.instruction}  [{stack}]{write}")
    if run.outputs:
        print("\n\n".join(output.text for output in run.outputs))
    if run.diagnostic:
        print(run.diagnostic.render(source), file=sys.stderr)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Compile and run a MathDSL program")
    parser.add_argument("source", type=Path, help="UTF-8 .mdsl file")
    parser.add_argument("--no-opt", action="store_true", help="Disable constant folding and propagation")
    parser.add_argument("--check", action="store_true", help="Compile without running the bytecode")
    parser.add_argument("--disassemble", action="store_true", help="Show bytecode and source locations")
    bindings = parser.add_mutually_exclusive_group()
    bindings.add_argument("--input", action="append", default=[], type=input_argument, metavar="NAME=NUMBER",
                          help="Supply a named runtime input (repeatable)")
    bindings.add_argument("--case", action="append", default=[], type=case_argument, metavar="NAME=NUMBER,...",
                          help="Run each set of comma-separated inputs against the same bytecode (repeatable)")
    parser.add_argument("--trace", action="store_true", help="Record VM steps, stack values, and slot writes")
    parser.add_argument("--json", action="store_true", help="Print the full compilation report as JSON")
    parser.add_argument("--emit-dir", type=Path, help="Write text, JSON, and DOT reports to this directory")
    args = parser.parse_args(argv)

    if args.source.suffix.lower() != ".mdsl":
        parser.error("expected a .mdsl source file")
    if args.check and (args.input or args.case or args.trace):
        parser.error("--check does not take runtime inputs or record execution")
    if len(args.case) > MAX_CASES:
        parser.error(f"run at most {MAX_CASES} input cases at a time")
    values = dict(args.input)
    if len(values) != len(args.input):
        parser.error("each --input name must appear once")

    try:
        source = args.source.read_bytes().decode("utf-8-sig")
        report = compile_source(source, optimize_code=not args.no_opt, execute=False)
        runs = []
        if report.bytecode is not None and not args.check:
            if args.case:
                runs = [run_compiled(report, case, debug=args.trace) for case in args.case]
            else:
                report = run_compiled(report, values, debug=args.trace)
        payload = report.report()
        if runs:
            payload["cases"] = [run.execution_report() for run in runs]
        if args.emit_dir is not None:
            emit_artifacts(args.emit_dir, report, payload)
    except (OSError, UnicodeError) as error:
        print(f"mathdsl: {error}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(payload))
    else:
        if args.disassemble and payload["bytecode"]:
            print(payload["bytecode"], end="\n\n" if runs or report.outputs else "\n")
        if runs:
            for index, run in enumerate(runs, 1):
                print(f"Case {index}")
                print_run(run, source)
        else:
            print_run(report, source)
        if not report.diagnostic and args.check and not args.disassemble:
            print("Compilation succeeded.")
    return 1 if report.diagnostic or any(run.diagnostic for run in runs) else 0


if __name__ == "__main__":
    # Redirected Windows output can use a legacy code page by default.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
