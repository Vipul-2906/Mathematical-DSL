"use strict";

const byId = (id) => document.getElementById(id);
const source = byId("source");
const editor = source.closest(".editor");
const gutter = byId("gutter");
const run = byId("run");
const optimize = byId("optimize");
const status = byId("status");
const inputA = byId("inputs-a");
const inputB = byId("inputs-b");
const casePicker = byId("result-case");
const treeMode = byId("tree-mode");
const stage = byId("stage");
const view = byId("view");
const treeView = byId("tree-view");
const diagnosticList = byId("diagnostic-list");
const tabs = [...document.querySelectorAll('[role="tab"]')];
const examples = {
  branching: [
    "# Try radius=3 and radius=5 against this program.",
    "input radius",
    "let cutoff = 2 + 2",
    "",
    "if radius < cutoff {",
    "  let area = pi * radius ^ 2",
    "  print area",
    "} else {",
    "  solve pythagoras where a = radius, b = 12 find c",
    "}",
  ].join("\n"),
  geometry: [
    "let radius = 3 + 2",
    "let area = pi * radius ^ 2",
    "print area",
    "",
    "solve pythagoras",
    "where a = radius, b = 12",
    "find c",
  ].join("\n"),
  arithmetic: ["print -2^2", "print (-2)^2", "print 2^3^2", "print hypot(3, 4) / (2 - .5)"].join("\n"),
  trigonometry: ["let elevation = 30", "print sin(elevation)", "solve tan",
    "where base = 10, angle = elevation", "find height"].join("\n"),
  diagnostic: ["let radius = 5", "print pi * raduis ^ 2"].join("\n"),
};
let selectedTab = "debugger";
let interactiveTrees = true;
let report = null;
let compiledCode = "";
let pending = null;
let dirty = false;
let stepIndex = -1;
let viewText = "";

function setStatus(message, state = "") {
  status.textContent = message;
  status.dataset.state = state;
}

function updateGutter() {
  gutter.textContent = source.value.split("\n").map((_, index) => index + 1).join("\n");
  gutter.scrollTop = source.scrollTop;
}

function activeRun() {
  return report?.cases ? report.cases[Number(casePicker.value)] : report;
}

function activeTrace() {
  return activeRun()?.execution_trace ?? [];
}

function syncHighlight() {
  const span = activeTrace()[stepIndex]?.span;
  const active = !dirty && selectedTab === "debugger" && Boolean(span);
  editor.dataset.highlight = String(active);
  if (active) editor.style.setProperty("--highlight-y", (14 + (span.line - 1) * 24 - source.scrollTop) + "px");
}

function sourceChanged() {
  if (pending) {
    pending.abort();
    pending = null;
    run.disabled = false;
  }
  dirty = Boolean(report);
  updateGutter();
  syncHighlight();
  setStatus(dirty ? "Edited · run to refresh" : "Ready to run");
}

function chooseTab(button, focus = false) {
  for (const tab of tabs) {
    const active = tab === button;
    tab.setAttribute("aria-selected", String(active));
    tab.tabIndex = active ? 0 : -1;
  }
  selectedTab = button.id.slice(4);
  stage.setAttribute("aria-labelledby", button.id);
  if (focus) button.focus();
  renderView();
}

function buildTree(node, depth = 0) {
  if (!node.children.length) {
    const leaf = document.createElement("div");
    leaf.className = "tree-leaf";
    leaf.textContent = node.name;
    return leaf;
  }
  const branch = document.createElement("details");
  branch.className = "tree-node";
  const label = document.createElement("summary");
  label.textContent = node.name;
  branch.append(label);
  const renderChildren = () => {
    const children = document.createElement("div");
    children.className = "tree-children";
    children.append(...node.children.map((child) => buildTree(child, depth + 1)));
    branch.append(children);
  };
  if (depth < 2) {
    renderChildren();
    branch.open = true;
  } else {
    branch.addEventListener("toggle", () => {
      if (branch.open && branch.childElementCount === 1) renderChildren();
    });
  }
  return branch;
}

function renderView() {
  const runReport = activeRun();
  const timings = {...report?.metrics.stages_ms};
  if (runReport?.execution_ms != null) timings.execute = runReport.execution_ms;
  const debugging = selectedTab === "debugger";
  if (debugging) {
    viewText = activeTrace().map((step) => step.instruction).join("\n");
    renderDebug();
  } else if (selectedTab === "timings") {
    viewText = Object.entries(timings).map(([pass, ms]) => pass.padEnd(12) + ms.toFixed(3) + " ms").join("\n");
  } else {
    viewText = report?.[selectedTab] ?? "";
  }
  byId("debugger").hidden = !debugging;
  const syntaxTree = report?.trees?.[selectedTab];
  treeMode.hidden = !syntaxTree;
  treeMode.textContent = interactiveTrees ? "Show text view" : "Show tree view";
  treeView.hidden = !syntaxTree || !interactiveTrees;
  treeView.replaceChildren();
  if (!treeView.hidden) treeView.append(buildTree(syntaxTree));

  view.hidden = debugging || !treeView.hidden;
  const unavailable = selectedTab === "optimized_ast" && report?.optimization_enabled === false
    ? "Optimization is disabled for this run."
    : "This stage did not produce an artifact.";
  view.textContent = viewText || (report ? unavailable : "Run a program to inspect this stage.");
  byId("copy").disabled = !viewText;
  stage.scrollTop = 0;
  syncHighlight();
}

function numberText(value) {
  return Object.is(value, -0) ? "-0" : String(value);
}

function renderDebug() {
  const trace = activeTrace();
  const step = trace[stepIndex];
  const last = stepIndex >= trace.length - 1;
  byId("debug-reset").disabled = stepIndex < 0;
  byId("debug-back").disabled = stepIndex < 0;
  byId("debug-step").disabled = last;
  byId("debug-end").disabled = last;
  byId("debug-count").textContent = trace.length ? "Step " + (stepIndex + 1) + " of " + trace.length : "No trace";
  byId("debug-state").hidden = !trace.length;
  const empty = byId("debug-empty");
  empty.hidden = Boolean(trace.length);
  empty.textContent = report ? "No instructions were executed for this run." : "Run a program to capture its VM trace.";
  if (!trace.length) return;

  const instruction = byId("debug-instruction");
  if (!step) {
    instruction.textContent = "Ready · next instruction " + String(trace[0].pc).padStart(4, "0");
  } else {
    const next = step.next_pc === null ? "Runtime error" : last ? "Halted"
      : "Next " + String(step.next_pc).padStart(4, "0");
    instruction.textContent = step.instruction + "  |  " + next;
  }

  const preview = byId("debug-source");
  preview.hidden = !step;
  preview.replaceChildren();
  if (step) {
    const span = step.span;
    const line = Array.from(compiledCode.split("\n")[span.line - 1]);
    const start = span.column - 1;
    const end = start + Math.max(1, span.end - span.start);
    const mark = document.createElement("mark");
    mark.textContent = line.slice(start, end).join("");
    preview.append(String(span.line) + "  " + line.slice(0, start).join(""), mark, line.slice(end).join(""));
  }

  const slots = new Map();
  for (let index = 0; index <= stepIndex; index++) {
    const write = trace[index].write;
    if (write) slots.set(write.slot, write);
  }
  byId("debug-stack").textContent = step?.stack.length ? "[" + step.stack.map(numberText).join(", ") + "]" : "[]";
  byId("debug-slots").textContent = [...slots.values()]
    .map((write) => write.slot + " · " + write.name + " = " + numberText(write.value)).join("\n") || "—";
  byId("debug-output").textContent = activeRun().outputs
    .slice(0, step?.output_count ?? 0).map((output) => output.text).join("\n\n") || "—";
}

function seek(index) {
  stepIndex = Math.max(-1, Math.min(index, activeTrace().length - 1));
  renderDebug();
  const span = activeTrace()[stepIndex]?.span;
  if (span && !dirty) {
    const y = 14 + (span.line - 1) * 24;
    if (y < source.scrollTop || y + 24 > source.scrollTop + source.clientHeight) {
      source.scrollTop = Math.max(0, y - 48);
    }
  }
  syncHighlight();
}

function jumpTo(span) {
  if (source.value !== compiledCode) {
    setStatus("Run the edited source first.", "error");
    return;
  }

  // Compiler offsets count code points. The textarea selection uses UTF-16 units.
  const points = Array.from(compiledCode);
  const start = points.slice(0, span.start).join("").length;
  const end = points.slice(0, span.end).join("").length;
  source.focus();
  source.setSelectionRange(start, end);
  source.scrollTop = Math.max(0, (span.line - 3) * 24);
}

function renderOutput(data = activeRun()) {
  const metrics = report?.metrics;
  byId("instructions").textContent = metrics?.instructions ?? "—";
  byId("peak-stack").textContent = data?.peak_stack ?? "—";
  byId("rewrites").textContent = metrics?.rewrites ?? "—";
  const caseTime = report?.cases ? data.execution_ms ?? 0 : 0;
  byId("time").textContent = report ? (report.time_ms + caseTime).toFixed(2) + " ms" : "—";

  diagnosticList.replaceChildren();
  for (const item of data?.diagnostics ?? []) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "diagnostic";
    const label = document.createElement("strong");
    label.textContent = item.phase + " " + item.code + " · " + item.span.line + ":" + item.span.column;
    const message = document.createElement("span");
    message.textContent = item.message;
    button.append(label, message);
    button.addEventListener("click", () => jumpTo(item.span));
    diagnosticList.append(button);
  }
  if (data?.error && !diagnosticList.childElementCount) diagnosticList.textContent = data.error;
  diagnosticList.hidden = !diagnosticList.textContent;

  const output = byId("result");
  output.textContent = data?.result || (report ? "The program produced no output." : "Run a program to see its output.");
  output.hidden = Boolean(data?.error && !data.result);
  renderView();
}

function renderReport(data) {
  report = data?.metrics ? data : null;
  dirty = false;
  stepIndex = -1;
  casePicker.value = "0";
  byId("case-picker").hidden = !report?.cases;
  byId("download").disabled = !report;
  renderOutput(activeRun() ?? data);
}

function parseInputs(field) {
  const bindings = new Map();
  const text = field.value.trim();
  if (!text) return {};
  for (const entry of text.split(",")) {
    const match = /^\s*([^\s=]+)\s*=\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*$/i.exec(entry);
    if (!match || !Number.isFinite(Number(match[2]))) {
      throw new Error("Use name=value with a finite number for each input.");
    }
    const [, name, value] = match;
    if (bindings.has(name)) throw new Error("Duplicate input " + name + ".");
    bindings.set(name, Number(value));
  }
  return Object.fromEntries(bindings);
}

function setRunStatus() {
  if (activeRun()?.error) {
    setStatus("Program failed", "error");
  } else {
    setStatus(report?.cases ? "Compiled once · 2 cases" : "Executed", "success");
  }
}

async function compile() {
  if (pending) return;
  const code = source.value;
  const requestBody = {code, optimize: optimize.checked, debug: true};
  try {
    const first = parseInputs(inputA);
    if (inputB.value.trim()) requestBody.cases = [first, parseInputs(inputB)];
    else requestBody.inputs = first;
  } catch (error) {
    renderReport({error: error.message});
    setStatus("Invalid inputs", "error");
    return;
  }

  const controller = new AbortController();
  pending = controller;
  run.disabled = true;
  setStatus("Compiling…");
  try {
    const response = await fetch("/compile", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(requestBody),
      signal: controller.signal,
    });
    const data = await response.json();
    if (pending !== controller) return;

    compiledCode = code;
    renderReport(data);
    if (response.ok) setRunStatus();
    else setStatus(response.status === 422 ? "Program failed" : "Request failed", "error");
  } catch {
    if (pending !== controller) return;
    renderReport({error: "Could not load the compilation report."});
    setStatus("Request failed", "error");
  } finally {
    if (pending === controller) {
      pending = null;
      run.disabled = false;
    }
  }
}

function loadExample(name) {
  source.value = examples[name];
  inputA.value = name === "branching" ? "radius=3" : "";
  inputB.value = name === "branching" ? "radius=5" : "";
  sourceChanged();
}

run.addEventListener("click", compile);
source.addEventListener("input", sourceChanged);
source.addEventListener("scroll", () => {
  gutter.scrollTop = source.scrollTop;
  syncHighlight();
});
optimize.addEventListener("change", sourceChanged);
inputA.addEventListener("input", sourceChanged);
inputB.addEventListener("input", sourceChanged);
casePicker.addEventListener("change", () => {
  stepIndex = -1;
  renderOutput();
  if (!dirty && !pending) setRunStatus();
});
byId("debug-reset").addEventListener("click", () => seek(-1));
byId("debug-back").addEventListener("click", () => seek(stepIndex - 1));
byId("debug-step").addEventListener("click", () => seek(stepIndex + 1));
byId("debug-end").addEventListener("click", () => seek(activeTrace().length - 1));
byId("examples").addEventListener("change", (event) => {
  loadExample(event.target.value);
  event.target.value = "";
  source.focus();
});
byId("clear").addEventListener("click", () => {
  source.value = "";
  inputA.value = "";
  inputB.value = "";
  sourceChanged();
  renderReport(null);
  setStatus("Ready to run");
  source.focus();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    compile();
  }
});
treeMode.addEventListener("click", () => {
  interactiveTrees = !interactiveTrees;
  renderView();
});
for (const [index, tab] of tabs.entries()) {
  tab.addEventListener("click", () => chooseTab(tab));
  tab.addEventListener("keydown", (event) => {
    const destinations = {
      ArrowLeft: (index + tabs.length - 1) % tabs.length,
      ArrowRight: (index + 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    };
    if (!Object.hasOwn(destinations, event.key)) return;
    event.preventDefault();
    chooseTab(tabs[destinations[event.key]], true);
  });
}
byId("copy").addEventListener("click", async () => {
  const button = byId("copy");
  try {
    await navigator.clipboard.writeText(viewText);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Copy unavailable";
  }
  setTimeout(() => { button.textContent = "Copy view"; }, 1500);
});
byId("download").addEventListener("click", () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = "mathdsl-report.json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

loadExample("branching");
compile();
