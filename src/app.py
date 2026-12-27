from pathlib import Path

from flask import Flask, jsonify, request, send_file

from pipeline import MAX_CASES, compile_source, report_cases


app = Flask(__name__, static_folder="static")
# JSON can encode a single source character as a 12-byte surrogate pair.
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024


@app.get("/")
def index():
    return send_file(Path(__file__).with_name("index.html"))


@app.errorhandler(413)
def too_large(_):
    return jsonify(error="Request exceeds 512 KiB"), 413


@app.post("/compile")
def compile_dsl():
    if not request.is_json:
        return jsonify(error="Expected an application/json request"), 415

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("code"), str):
        return jsonify(error="Expected a JSON object with a string 'code' field"), 400
    optimize_code = data.get("optimize", True)
    if not isinstance(optimize_code, bool):
        return jsonify(error="The 'optimize' field must be a boolean"), 400
    debug = data.get("debug", False)
    if not isinstance(debug, bool):
        return jsonify(error="The 'debug' field must be a boolean"), 400

    if "cases" in data:
        cases = data["cases"]
        if ("inputs" in data or not isinstance(cases, list) or not 1 <= len(cases) <= MAX_CASES
                or any(not isinstance(bindings, dict) for bindings in cases)):
            return jsonify(error=f"Supply 1–{MAX_CASES} input objects in 'cases', or a single 'inputs' object"), 400
        report = compile_source(data["code"], optimize_code=optimize_code, execute=False)
        return jsonify(report_cases(report, cases, debug=debug)), 422 if report.diagnostic else 200

    inputs = data.get("inputs", {})
    if not isinstance(inputs, dict):
        return jsonify(error="The 'inputs' field must be an object"), 400

    report = compile_source(data["code"], optimize_code=optimize_code, inputs=inputs, debug=debug)
    return jsonify(report.report()), 422 if report.diagnostic else 200


if __name__ == "__main__":
    app.run(port=5000)
