from concurrent.futures import ThreadPoolExecutor
import io
import json
import math
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from app import app
from lexer import MAX_TOKENS
from main import main
from pipeline import MAX_SOURCE_LENGTH, compile_source, run_compiled


class CompilerTests(unittest.TestCase):
    def values(self, source, **options):
        result = compile_source(source, **options)
        self.assertIsNone(result.diagnostic)
        return [output.value for output in result.outputs]

    def test_precedence_and_associativity(self):
        source = "print -2^2; print (-2)^2; print 2^3^2; print 8/4/2; print 2^-3"
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                self.assertEqual(self.values(source, optimize_code=optimized), [-4, 4, 512, 1, 0.125])

    def test_decimal_scientific_notation_comments_and_multiline_call(self):
        source = "# samples\r\nlet leg = .3e1\r\nprint hypot(\r\n  leg,\r\n  4.0 # other leg\r\n)"
        self.assertEqual(self.values(source), [5])

    def test_multistatement_program_and_optimization(self):
        source = (ROOT / "examples" / "workbench.mdsl").read_text(encoding="utf-8")
        plain = compile_source(source, optimize_code=False).report()
        optimized = compile_source(source).report()
        self.assertEqual(plain["outputs"], optimized["outputs"])
        self.assertAlmostEqual(optimized["outputs"][0]["value"], 25 * math.pi)
        self.assertEqual(optimized["outputs"][1]["value"], 13)
        self.assertLess(optimized["metrics"]["instructions"], plain["metrics"]["instructions"])
        self.assertLess(optimized["metrics"]["peak_stack"], plain["metrics"]["peak_stack"])
        self.assertGreater(optimized["metrics"]["rewrites"], 0)
        self.assertEqual(optimized["metrics"]["steps"], optimized["metrics"]["instructions"])
        self.assertIn("LOAD", plain["bytecode"])
        self.assertIn("optimized_ast", optimized["trees"])
        self.assertNotIn("optimized_ast", plain["trees"])

    def test_original_examples(self):
        cases = {"hi.mdsl": 5, "trigono1.mdsl": 10, "trigono2.mdsl": 10, "trigono3.mdsl": 5}
        for filename, expected in cases.items():
            with self.subTest(filename=filename):
                source = (ROOT / "src" / filename).read_text(encoding="utf-8")
                self.assertAlmostEqual(self.values(source)[0], expected)

    def test_exact_cardinal_angles_and_large_right_triangle(self):
        self.assertEqual(self.values("print sin(180); print cos(90); print cot(90)"), [0, 0, 0])
        self.assertAlmostEqual(self.values("solve pythagoras where b=3e200,c=5e200 find a")[0] / 1e200, 4)

    def test_structured_diagnostics(self):
        cases = [
            ("print @", "lex", "L001", 1, 7),
            ("print 1e999", "lex", "L002", 1, 7),
            ("print (3", "parse", "P001", 1, 9),
            ("print 1 print 2", "parse", "P003", 1, 9),
            ("# comment\r\nprint missing", "semantic", "S001", 2, 7),
            ("let x = x + 1", "semantic", "S001", 1, 9),
            ("print mystery(1)", "semantic", "S002", 1, 7),
            ("print hypot(1)", "semantic", "S003", 1, 7),
            ("let pi=3", "semantic", "S004", 1, 5),
            ("solve sin where angle=30,angle=0 find value", "semantic", "S005", 1, 26),
            ("solve sin where angle=30 find base", "semantic", "S006", 1, 31),
            ("solve foo where a=1 find b", "semantic", "S007", 1, 7),
            ("solve sin where angle=30,foo=1 find value", "semantic", "S008", 1, 26),
            ("solve tan where angle=30 find height", "semantic", "S009", 1, 31),
        ]
        for source, phase, code, line, column in cases:
            with self.subTest(source=source):
                result = compile_source(source)
                diagnostic = result.diagnostic
                self.assertIsNotNone(diagnostic)
                self.assertEqual((diagnostic.phase, diagnostic.code, diagnostic.span.line, diagnostic.span.column),
                                 (phase, code, line, column))
                self.assertFalse(result.outputs)

    def test_runtime_errors_preserve_program_order_and_partial_output(self):
        cases = [
            "print 1/0", "print (-2)^.5", "print 1e300*1e300", "print cot(180)",
            "solve pythagoras where b=5,c=3 find a", "solve cos where angle=-10,hypotenuse=8 find base",
        ]
        for expression in cases:
            with self.subTest(expression=expression):
                source = f"print 7\n{expression}\nprint 99"
                plain = compile_source(source, optimize_code=False).report()
                optimized = compile_source(source).report()
                self.assertEqual(optimized["diagnostics"], plain["diagnostics"])
                self.assertEqual(optimized["diagnostics"][0]["phase"], "runtime")
                self.assertEqual(optimized["diagnostics"][0]["span"]["line"], 2)
                self.assertEqual(optimized["outputs"], [{"kind": "print", "value": 7, "text": "7"}])

    def test_limits_return_diagnostics(self):
        cases = [
            (" " * (MAX_SOURCE_LENGTH + 1), "L004"),
            (";" * (MAX_TOKENS + 1), "L003"),
            ("print " + "(" * 49 + "1" + ")" * 49, "P004"),
            ("print " + "+".join(["1"] * 70), "P005"),
        ]
        for source, code in cases:
            with self.subTest(code=code):
                self.assertEqual(compile_source(source).diagnostic.code, code)

    def test_compile_only_skips_execution(self):
        report = compile_source("print 1 / 0", execute=False).report()
        self.assertFalse(report["diagnostics"])
        self.assertIn("BINARY", report["bytecode"])
        self.assertEqual(report["metrics"]["steps"], 0)
        self.assertNotIn("execute", report["metrics"]["stages_ms"])

    def test_one_compilation_runs_opposite_branches_with_isolated_state(self):
        source = (ROOT / "examples" / "branching.mdsl").read_text(encoding="utf-8")
        for optimized in (False, True):
            with self.subTest(optimized=optimized):
                compilation = compile_source(source, optimize_code=optimized, execute=False)
                self.assertIsNone(compilation.diagnostic)
                smaller = run_compiled(compilation, {"radius": 3}, debug=True)
                larger = run_compiled(compilation, {"radius": 5}, debug=True)
                self.assertIs(smaller.bytecode, larger.bytecode)
                self.assertAlmostEqual(smaller.outputs[0].value, 9 * math.pi)
                self.assertEqual(larger.outputs[0].value, 13)
                self.assertFalse(compilation.outputs)
                self.assertNotIn("execute", compilation.stages_ms)
                branch_a = next(step for step in smaller.execution_trace if "JUMP_IF_ZERO" in step.instruction)
                branch_b = next(step for step in larger.execution_trace if "JUMP_IF_ZERO" in step.instruction)
                self.assertEqual(branch_a.pc, branch_b.pc)
                self.assertEqual(branch_a.pc + 1, branch_a.next_pc)
                self.assertGreater(branch_b.next_pc, branch_b.pc + 1)
                self.assertEqual(smaller.execution_trace[0].write.value, 3)
                self.assertEqual(larger.execution_trace[0].write.value, 5)
                self.assertNotIn("area", [step.write.name for step in larger.execution_trace if step.write])

    def test_comparisons_and_branch_scope(self):
        source = """input x
if x >= 2 {
  let side = 3
  if side != 2 { print side + 1 == 4 }
} else {
  let side = 5
  print side <= 5
}
let side = 8
print side > 7
"""
        for optimized in (False, True):
            for x in (1, 2):
                with self.subTest(optimized=optimized, x=x):
                    self.assertEqual(self.values(source, inputs={"x": x}, optimize_code=optimized), [1, 1])
        self.assertEqual(compile_source("if 1 { let scoped=2 }; print scoped").diagnostic.code, "S001")
        self.assertEqual(compile_source("if 1 { input x }").diagnostic.code, "S010")
        self.assertEqual(compile_source("print 1 < 2 < 3").diagnostic.code, "P008")
        self.assertEqual(compile_source("if 1 { " * 25 + "}" * 25).diagnostic.code, "P007")

    def test_input_validation_happens_before_execution(self):
        source = "print 10\ninput radius\nprint radius"
        for inputs, expected in [
            ({}, "R002"), ({"radius": True}, "R003"), ({"radius": "3"}, "R003"),
            ({"radius": float("inf")}, "R003"), ({"radius": 10**400}, "R003"),
            ({"radius": 3, "extra": 0}, "R004"),
        ]:
            with self.subTest(expected=expected, inputs=inputs):
                result = compile_source(source, inputs=inputs, debug=True)
                self.assertEqual(result.diagnostic.code, expected)
                self.assertEqual(result.diagnostic.span.line, 2)
                self.assertFalse(result.outputs)
                self.assertFalse(result.execution_trace)

    def test_constant_branches_keep_runtime_order_and_diagnostics(self):
        source = "if 0 { print sqrt(-1) } else { print 40 + 2 }; print 1 / 0"
        plain = compile_source(source, optimize_code=False, debug=True).report()
        optimized = compile_source(source, debug=True).report()
        self.assertEqual(optimized["outputs"], plain["outputs"])
        self.assertEqual(optimized["diagnostics"], plain["diagnostics"])
        self.assertNotIn("JUMP", optimized["bytecode"])
        self.assertIn("JUMP", plain["bytecode"])
        self.assertIsNone(optimized["execution_trace"][-1]["next_pc"])
        self.assertEqual(optimized["execution_trace"][-1]["stack"], (1.0, 0.0))
        self.assertEqual(optimized["execution_trace"][-1]["output_count"], 1)
        self.assertEqual(compile_source("if 0 { print absent }").diagnostic.code, "S001")
        self.assertEqual(self.values("if -0 { print 42 }"), [])

    def test_generated_programs_agree_with_and_without_optimization(self):
        rng = random.Random(20261227)

        def expression(depth):
            if depth == 0:
                return rng.choice(("x", "pivot", "pi", "-0", "0", "1", "2", "3"))
            if rng.randrange(3) == 0:
                return f"{rng.choice(('sqrt', 'abs', 'sin'))}({expression(depth - 1)})"
            operator = rng.choice(("+", "-", "*", "/"))
            return f"({expression(depth - 1)} {operator} {expression(depth - 1)})"

        for index in range(64):
            pivot = rng.randint(-2, 2)
            source = (
                f"input x\nlet pivot = {pivot} + 0\nprint x\n"
                f"if x < pivot {{ let value = {expression(3)}; print value }} "
                f"else {{ if 1 == 1 {{ print {expression(3)} }} else {{ print 1/0 }} }}\n"
                f"print {expression(2)}"
            )
            optimized = compile_source(source, execute=False)
            plain = compile_source(source, execute=False, optimize_code=False)
            self.assertIsNone(optimized.diagnostic)
            self.assertIsNone(plain.diagnostic)
            for x in (-3, 0, 5):
                with self.subTest(program=index, x=x):
                    lhs = run_compiled(optimized, {"x": x})
                    rhs = run_compiled(plain, {"x": x})
                    self.assertEqual(lhs.outputs, rhs.outputs)
                    self.assertEqual([value.value.hex() for value in lhs.outputs],
                                     [value.value.hex() for value in rhs.outputs])
                    lhs_error = lhs.diagnostic.to_dict() if lhs.diagnostic else None
                    rhs_error = rhs.diagnostic.to_dict() if rhs.diagnostic else None
                    self.assertEqual(lhs_error, rhs_error)


class InterfaceTests(unittest.TestCase):
    def test_api_success_failure_and_bad_requests(self):
        with app.test_client() as client:
            with client.get("/") as response:
                self.assertIn(b"Compiler Workbench", response.data)
            for path in ("/static/workbench.js", "/static/workbench.css"):
                with client.get(path) as response:
                    self.assertEqual(response.status_code, 200)

            response = client.post("/compile", json={"code": "print 2^3^2", "optimize": False})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json["outputs"][0]["value"], 512)
            self.assertEqual(response.json["metrics"]["rewrites"], 0)
            response = client.post("/compile", json={"code": "\nprint unknown"})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json["diagnostics"][0]["span"]["line"], 2)
            self.assertIn("unknown", response.json["tokens"])
            self.assertIn("Print", response.json["ast"])
            self.assertEqual(response.json["bytecode"], "")

            self.assertEqual(client.post("/compile", data="print 1").status_code, 415)
            self.assertEqual(client.post("/compile", data="{", content_type="application/json").status_code, 400)
            self.assertEqual(client.post("/compile", json=[]).status_code, 400)
            self.assertEqual(client.post("/compile", json={"code": 42}).status_code, 400)
            self.assertEqual(client.post("/compile", json={"code": "print 1", "optimize": 1}).status_code, 400)
            self.assertEqual(client.post("/compile", json={"code": "." * (512 * 1024)}).status_code, 413)

    def test_parallel_requests_keep_their_own_artifacts(self):
        def compile_value(value):
            with app.test_client() as client:
                return client.post("/compile", json={"code": f"let only_{value} = {value}\nprint only_{value}"}).json

        with ThreadPoolExecutor(max_workers=4) as executor:
            reports = list(executor.map(compile_value, range(12)))
        for value, report in enumerate(reports):
            self.assertEqual(report["outputs"][0]["value"], value)
            self.assertIn(f"only_{value})", report["bytecode"])
            self.assertEqual(len(report["trees"]["ast"]["children"]), 2)

    def test_api_batch_compiles_once_and_preserves_each_case(self):
        source = "input x\nif x > 0 { print x } else { print 1/0 }"
        with app.test_client() as client, patch("app.compile_source", wraps=compile_source) as compile_call:
            response = client.post("/compile", json={"code": source, "cases": [{"x": 3}, {"x": 0}], "debug": True})
            self.assertEqual(response.status_code, 200)
            compile_call.assert_called_once()
            report = response.json
            self.assertEqual(report["inputs"][0]["name"], "x")
            success, failure = report["cases"]
            self.assertEqual(success["outputs"][0]["value"], 3)
            self.assertEqual(failure["diagnostics"][0]["code"], "R001")
            self.assertIsNone(failure["execution_trace"][-1]["next_pc"])
            self.assertFalse(report["diagnostics"])

        with app.test_client() as client:
            for extra in ({"cases": []}, {"cases": [{}] * 9}, {"cases": [1]},
                          {"inputs": []}, {"cases": [{}], "inputs": {}}, {"debug": "yes"}):
                self.assertEqual(client.post("/compile", json={"code": source, **extra}).status_code, 400)
            self.assertEqual(client.post("/compile", json={"code": "print absent", "cases": [{}]}).status_code, 422)
            response = client.post("/compile", json={"code": source, "inputs": {"x": 0}})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json["execution_trace"], [])

    def test_cli_reports_and_exit_codes(self):
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()) as stderr:
            root = Path(directory)
            program = root / "sample.mdsl"
            artifacts = root / "reports"
            program.write_text("print hypot(3, 4)", encoding="utf-8")
            self.assertEqual(main([str(program), "--json", "--emit-dir", str(artifacts)]), 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["outputs"][0]["value"], 5)
            self.assertIn("PRINT", (artifacts / "bytecode.txt").read_text(encoding="utf-8"))
            self.assertIn("digraph", (artifacts / "ast.dot").read_text(encoding="utf-8"))

            program.write_bytes(b"# comment\r\nprint absent")
            self.assertEqual(main([str(program), "--emit-dir", str(artifacts)]), 1)
            self.assertIn("semantic S001 at 2:7", stderr.getvalue())
            result = json.loads((artifacts / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(result["diagnostics"][0]["span"]["start"], 17)
            self.assertEqual((artifacts / "bytecode.txt").read_text(encoding="utf-8"), "")

    def test_cli_repeats_cases_without_recompiling(self):
        program = str(ROOT / "examples" / "branching.mdsl")
        with redirect_stdout(io.StringIO()) as stdout, patch("main.compile_source", wraps=compile_source) as compile_call:
            self.assertEqual(main([program, "--case", "radius=3", "--case", "radius=5", "--json", "--trace"]), 0)
            compile_call.assert_called_once()
            report = json.loads(stdout.getvalue())
        self.assertEqual(report["cases"][1]["outputs"][0]["value"], 13)
        self.assertTrue(report["cases"][1]["execution_trace"])
        with redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main([program, "--case", "", "--case", "radius=5", "--json"]), 1)
            self.assertEqual(json.loads(stdout.getvalue())["cases"][0]["diagnostics"][0]["code"], "R002")


if __name__ == "__main__":
    unittest.main()
