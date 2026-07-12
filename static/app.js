"use strict";

const state = {
  config: null,
  protocolFile: null,
  logFile: null,
  protocol: null,
  steps: [],
  measurementResult: null,
  logAnalysis: null,
  chart: null,
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const els = {
  serverStatus: $("#serverStatus"),
  aiModeText: $("#aiModeText"),
  useAi: $("#useAi"),
  protocolFile: $("#protocolFile"),
  protocolFileName: $("#protocolFileName"),
  protocolText: $("#protocolText"),
  protocolCharacterCount: $("#protocolCharacterCount"),
  parseProtocol: $("#parseProtocol"),
  protocolSummary: $("#protocolSummary"),
  checklist: $("#checklist"),
  measurementRows: $("#measurementRows"),
  measurementResults: $("#measurementResults"),
  logFile: $("#logFile"),
  logFileName: $("#logFileName"),
  logResults: $("#logResults"),
  reportPreview: $("#reportPreview"),
  progressRing: $("#progressRing"),
  progressValue: $("#progressValue"),
  progressLabel: $("#progressLabel"),
  toastStack: $("#toastStack"),
};

const SAMPLE_PROTOCOL = `Arduino Temperature Sensor Stability Lab

Objective: Measure room temperature with a digital sensor and determine whether the sampling interval affects the stability of the recorded data.

Safety: Disconnect USB power before changing any wire. Do not connect the sensor data pin directly to 5 V.

1. Inspect the Arduino, breadboard, jumper wires, and temperature sensor for visible damage.
2. Disconnect USB power before assembling the circuit.
3. Connect sensor VCC to 5 V, GND to ground, and the data output to digital pin 2.
4. Verify all three connections against the circuit diagram before reconnecting power.
5. Upload the provided sketch and open Serial Monitor at 9600 baud.
6. Wait 30 seconds for the sensor reading to stabilize.
7. Record the room-temperature reference value from the laboratory thermometer.
8. Record one sensor reading every 2 seconds for 60 seconds.
9. Save the Serial Monitor data as a CSV file with timestamp and temperature columns.
10. Calculate the mean and standard deviation of the temperature readings.
11. Plot temperature versus time and discuss any outliers or protocol deviations.

Submit: circuit photo, raw CSV, temperature-versus-time graph, mean, standard deviation, and a short error discussion.`;

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function finiteDisplay(value, digits = 4) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "—";
  return Math.abs(number) >= 10000 || (Math.abs(number) > 0 && Math.abs(number) < 0.001)
    ? number.toExponential(2)
    : Number(number.toFixed(digits)).toString();
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = typeof payload === "object" ? payload.detail : payload;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return payload;
}

function setLoading(button, isLoading) {
  button.classList.toggle("loading", isLoading);
  button.disabled = isLoading;
}

function setPanelState(id, text, tone = "") {
  const node = $(`#${id}`);
  if (!node) return;
  node.textContent = text;
  node.classList.remove("good", "warn", "bad");
  if (tone) node.classList.add(tone);
}

function toast(title, message, type = "success") {
  const node = document.createElement("div");
  node.className = `toast ${type}`;
  node.innerHTML = `
    <span class="toast-icon">${type === "error" ? "!" : "✓"}</span>
    <div><strong>${escapeHtml(title)}</strong><small>${escapeHtml(message)}</small></div>
    <button type="button" aria-label="Dismiss">×</button>
  `;
  node.querySelector("button").addEventListener("click", () => node.remove());
  els.toastStack.appendChild(node);
  window.setTimeout(() => node.remove(), 5500);
}

function updateFileLabel(kind, file) {
  if (kind === "protocol") {
    state.protocolFile = file;
    els.protocolFileName.textContent = file ? `${file.name} · ${formatBytes(file.size)}` : "Choose a file";
  } else {
    state.logFile = file;
    els.logFileName.textContent = file ? `${file.name} · ${formatBytes(file.size)}` : "Choose a sensor CSV";
    setPanelState("logState", file ? "File selected" : "No file", file ? "good" : "");
  }
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes)) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
}

function setupDropZone(zoneSelector, input, kind) {
  const zone = $(zoneSelector);
  ["dragenter", "dragover"].forEach((eventName) => {
    zone.addEventListener(eventName, (event) => {
      event.preventDefault();
      zone.classList.add("dragging");
    });
  });
  ["dragleave", "drop"].forEach((eventName) => {
    zone.addEventListener(eventName, (event) => {
      event.preventDefault();
      zone.classList.remove("dragging");
    });
  });
  zone.addEventListener("drop", (event) => {
    const file = event.dataTransfer.files?.[0];
    if (file) updateFileLabel(kind, file);
  });
  input.addEventListener("change", () => updateFileLabel(kind, input.files?.[0] || null));
}

async function initializeServerStatus() {
  try {
    const [health, config] = await Promise.all([api("/api/health"), api("/api/config")]);
    state.config = config;
    els.serverStatus.classList.add("online");
    $("span:last-child", els.serverStatus).textContent = health.ai_configured ? "API + Groq ready" : "Local mode ready";
    els.aiModeText.textContent = health.ai_configured
      ? `Groq model: ${config.model}`
      : "No server API key found; local extraction will be used.";
  } catch (error) {
    els.serverStatus.classList.add("offline");
    $("span:last-child", els.serverStatus).textContent = "API unavailable";
    els.aiModeText.textContent = "Start the FastAPI server to use this workspace.";
    toast("Server unavailable", error.message, "error");
  }
}

function loadDemoProtocol(scroll = false) {
  els.protocolText.value = SAMPLE_PROTOCOL;
  els.protocolText.dispatchEvent(new Event("input"));
  toast("Demo loaded", "The temperature-sensor protocol is ready to parse.");
  if (scroll) $("#protocolCard").scrollIntoView({ behavior: "smooth", block: "start" });
}

async function parseProtocol() {
  const text = els.protocolText.value.trim();
  if (!text && !state.protocolFile) {
    toast("Protocol required", "Paste instructions or choose a protocol file.", "error");
    return;
  }

  const formData = new FormData();
  if (text) formData.append("text", text);
  if (state.protocolFile) formData.append("file", state.protocolFile);
  formData.append("use_ai", String(els.useAi.checked));

  setLoading(els.parseProtocol, true);
  setPanelState("protocolState", "Parsing", "warn");
  try {
    const protocol = await api("/api/protocol/parse", { method: "POST", body: formData });
    state.protocol = protocol;
    state.steps = protocol.steps.map((step) => ({ ...step, completed: false }));
    state.measurementResult = null;
    renderProtocol();
    updateProgress();
    setPanelState("protocolState", "Parsed", "good");
    setPanelState("checklistState", `${state.steps.length} steps`, "good");
    toast("Checklist created", `${state.steps.length} ordered steps were extracted using ${protocol.engine}.`);
    $("#checklistCard").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    setPanelState("protocolState", "Parse failed", "bad");
    toast("Could not parse protocol", error.message, "error");
  } finally {
    setLoading(els.parseProtocol, false);
  }
}

function renderProtocol() {
  const protocol = state.protocol;
  if (!protocol) return;

  const warnings = Array.isArray(protocol.warnings) ? protocol.warnings : [];
  els.protocolSummary.classList.remove("hidden");
  els.protocolSummary.innerHTML = `
    <div>
      <h4>${escapeHtml(protocol.title)}</h4>
      <p>${escapeHtml(protocol.objective)}</p>
      ${protocol.engine_note ? `<p><strong>Mode note:</strong> ${escapeHtml(protocol.engine_note)}</p>` : ""}
      ${warnings.length ? `<div class="check-expectations">${warnings.slice(0, 4).map((warning) => `<span>⚠ ${escapeHtml(warning)}</span>`).join("")}</div>` : ""}
    </div>
    <div class="protocol-meta">
      <span>${escapeHtml(protocol.engine)}</span>
      <span>${state.steps.length} steps</span>
      <span>${escapeHtml(protocol.source_name || "pasted text")}</span>
    </div>
  `;

  els.checklist.innerHTML = state.steps.map((step, index) => `
    <article class="check-item ${step.completed ? "completed" : ""}" data-step-index="${index}">
      <label class="check-control" aria-label="Mark step ${index + 1} complete">
        <input type="checkbox" ${step.completed ? "checked" : ""}>
        <span class="check-box"></span>
      </label>
      <div class="check-copy">
        <strong>${String(index + 1).padStart(2, "0")} · ${escapeHtml(step.title)}</strong>
        <p>${escapeHtml(step.instruction)}</p>
        ${step.expected_inputs?.length ? `<div class="check-expectations">${step.expected_inputs.map((item) => `<span>${escapeHtml(item)}</span>`).join("")}</div>` : ""}
      </div>
      ${step.critical ? `<span class="critical-chip">Critical</span>` : ""}
    </article>
  `).join("");

  $$(".check-item", els.checklist).forEach((item) => {
    const index = Number(item.dataset.stepIndex);
    const checkbox = $("input", item);
    checkbox.addEventListener("change", () => {
      state.steps[index].completed = checkbox.checked;
      item.classList.toggle("completed", checkbox.checked);
      updateProgress();
    });
  });
}

function updateProgress() {
  const total = state.steps.length;
  const completed = state.steps.filter((step) => step.completed).length;
  const percent = total ? Math.round((completed / total) * 100) : 0;
  els.progressRing.style.setProperty("--progress", `${percent * 3.6}deg`);
  els.progressValue.textContent = `${percent}%`;
  els.progressLabel.textContent = state.protocol ? `${completed} of ${total} complete` : "No protocol";

  if (total && completed === total) setPanelState("checklistState", "Complete", "good");
  else if (total && completed > 0) setPanelState("checklistState", `${completed}/${total} complete`, "warn");
  else if (total) setPanelState("checklistState", `${total} steps`, "good");
}

function addMeasurementRow(values = {}) {
  const row = document.createElement("div");
  row.className = "measurement-row";
  row.innerHTML = `
    <input type="text" data-field="name" aria-label="Measurement name" placeholder="e.g. Voltage" value="${escapeHtml(values.name || "")}">
    <input type="number" step="any" data-field="value" aria-label="Measurement value" placeholder="0.00" value="${escapeHtml(values.value ?? "")}">
    <input type="text" data-field="unit" aria-label="Measurement unit" placeholder="V" value="${escapeHtml(values.unit || "")}">
    <input type="number" step="any" data-field="expected_min" aria-label="Expected minimum" placeholder="optional" value="${escapeHtml(values.expected_min ?? "")}">
    <input type="number" step="any" data-field="expected_max" aria-label="Expected maximum" placeholder="optional" value="${escapeHtml(values.expected_max ?? "")}">
    <button class="remove-row" type="button" aria-label="Remove measurement">×</button>
  `;
  $(".remove-row", row).addEventListener("click", () => {
    row.remove();
    if (!els.measurementRows.children.length) addMeasurementRow();
  });
  els.measurementRows.appendChild(row);
}

function collectMeasurements() {
  return $$(".measurement-row", els.measurementRows)
    .map((row, index) => {
      const get = (field) => $(`[data-field="${field}"]`, row).value.trim();
      const name = get("name");
      const value = get("value");
      if (!name && !value) return null;
      return {
        name: name || `Measurement ${index + 1}`,
        value,
        unit: get("unit"),
        expected_min: get("expected_min") || null,
        expected_max: get("expected_max") || null,
      };
    })
    .filter(Boolean);
}

async function checkMeasurements() {
  const button = $("#checkMeasurements");
  const measurements = collectMeasurements();
  if (!measurements.length) {
    toast("Measurements required", "Add at least one reading before running the check.", "error");
    return;
  }

  setLoading(button, true);
  setPanelState("measurementState", "Checking", "warn");
  try {
    const result = await api("/api/measurements/check", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ measurements }),
    });
    state.measurementResult = result;
    renderMeasurementResults(result);
    const tone = result.status === "clear" ? "good" : result.status === "review" ? "warn" : "bad";
    setPanelState("measurementState", result.status, tone);
    toast("Measurement check complete", result.summary, result.status === "blocked" ? "error" : "success");
  } catch (error) {
    setPanelState("measurementState", "Check failed", "bad");
    toast("Could not check readings", error.message, "error");
  } finally {
    setLoading(button, false);
  }
}

function renderMeasurementResults(result) {
  const issueSymbol = { error: "!", warning: "△", info: "i" };
  els.measurementResults.classList.remove("hidden");
  els.measurementResults.innerHTML = `
    <div class="result-overview">
      <div class="score-orb">${escapeHtml(result.score)}</div>
      <div><strong>${escapeHtml(result.status.toUpperCase())}</strong><p>${escapeHtml(result.summary)}</p></div>
    </div>
    <div class="issue-list">
      ${(result.issues || []).map((issue) => `
        <article class="issue-card ${escapeHtml(issue.severity)}">
          <span class="issue-marker">${issueSymbol[issue.severity] || "i"}</span>
          <div>
            <strong>${escapeHtml(issue.title)}</strong>
            <p>${escapeHtml(issue.detail)}</p>
            <small><b>Next:</b> ${escapeHtml(issue.recommendation)}</small>
          </div>
        </article>
      `).join("")}
    </div>
    ${result.normalized?.length ? `<div class="normalized-readings">${result.normalized.map((item) => `<span>${escapeHtml(item.name)} → ${finiteDisplay(item.value)} ${escapeHtml(item.unit)}</span>`).join("")}</div>` : ""}
  `;
}

async function loadDemoLog() {
  try {
    const response = await fetch("/samples/sample_sensor_log.csv");
    if (!response.ok) throw new Error("Sample log was not found.");
    const blob = await response.blob();
    updateFileLabel("log", new File([blob], "sample_sensor_log.csv", { type: "text/csv" }));
    toast("Sample log loaded", "The file includes an outlier and an irregular sampling gap.");
  } catch (error) {
    toast("Could not load sample", error.message, "error");
  }
}

async function analyzeLog() {
  const button = $("#analyzeLog");
  if (!state.logFile) {
    toast("Sensor log required", "Choose a CSV or load the sample file.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("file", state.logFile);
  setLoading(button, true);
  setPanelState("logState", "Analyzing", "warn");
  try {
    const result = await api("/api/logs/analyze", { method: "POST", body: formData });
    state.logAnalysis = result;
    state.chart = result.chart;
    renderLogResults(result);
    setPanelState("logState", result.status, result.status === "clear" ? "good" : "warn");
    toast("Sensor log analyzed", `${result.rows} rows and ${result.numeric_columns.length} numeric column(s) inspected.`);
  } catch (error) {
    setPanelState("logState", "Analysis failed", "bad");
    toast("Could not analyze log", error.message, "error");
  } finally {
    setLoading(button, false);
  }
}

function renderLogResults(result) {
  const timingText = result.timing
    ? `${finiteDisplay(result.timing.median_interval)} ${escapeHtml(result.timing.unit)}`
    : "Not detected";
  els.logResults.classList.remove("hidden");
  els.logResults.innerHTML = `
    <div class="metric-grid">
      <div class="metric-card"><span>Rows</span><strong>${escapeHtml(result.rows)}</strong></div>
      <div class="metric-card"><span>Numeric channels</span><strong>${escapeHtml(result.numeric_columns.length)}</strong></div>
      <div class="metric-card"><span>Missing cells</span><strong>${escapeHtml(result.missing_cells)}</strong></div>
      <div class="metric-card"><span>Potential outliers</span><strong>${escapeHtml(result.potential_outliers)}</strong></div>
    </div>
    ${result.chart ? `
      <div class="chart-shell">
        <div class="chart-header"><strong>${escapeHtml(result.chart.y_label)} over ${escapeHtml(result.chart.x_label)}</strong><span>Median interval: ${timingText}</span></div>
        <div class="chart-canvas-wrap"><canvas id="sensorChart" aria-label="Sensor readings line chart"></canvas></div>
      </div>
    ` : ""}
    ${result.column_stats?.length ? `
      <div class="stats-table-wrap">
        <table class="stats-table">
          <thead><tr><th>Channel</th><th>Count</th><th>Missing</th><th>Mean</th><th>Std</th><th>Min</th><th>Max</th><th>Outliers</th></tr></thead>
          <tbody>${result.column_stats.map((column) => `
            <tr><td>${escapeHtml(column.name)}</td><td>${column.count}</td><td>${column.missing}</td><td>${finiteDisplay(column.mean)}</td><td>${finiteDisplay(column.std)}</td><td>${finiteDisplay(column.min)}</td><td>${finiteDisplay(column.max)}</td><td>${column.outliers}</td></tr>
          `).join("")}</tbody>
        </table>
      </div>
    ` : ""}
    <div class="issue-list">
      ${(result.anomalies || []).slice(0, 16).map((anomaly) => `
        <article class="issue-card ${anomaly.severity === "error" ? "error" : anomaly.severity === "warning" ? "warning" : "info"}">
          <span class="issue-marker">${anomaly.severity === "error" ? "!" : anomaly.severity === "warning" ? "△" : "i"}</span>
          <div><strong>${escapeHtml(anomaly.column || "Log-level check")}${anomaly.row ? ` · row ${anomaly.row}` : ""}</strong><p>${escapeHtml(anomaly.message)}</p></div>
        </article>
      `).join("") || `<article class="issue-card info"><span class="issue-marker">i</span><div><strong>No immediate anomaly</strong><p>The configured deterministic checks did not flag the uploaded log.</p></div></article>`}
    </div>
  `;
  if (result.chart) requestAnimationFrame(() => drawChart($("#sensorChart"), result.chart));
}

function drawChart(canvas, chart) {
  if (!canvas || !chart?.y?.length) return;
  const pairs = chart.y
    .map((value, index) => ({ value: Number(value), label: chart.x[index] }))
    .filter((point) => Number.isFinite(point.value));
  if (pairs.length < 2) return;

  const wrap = canvas.parentElement;
  const width = Math.max(320, wrap.clientWidth);
  const height = Math.max(180, wrap.clientHeight);
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  const context = canvas.getContext("2d");
  context.scale(dpr, dpr);
  context.clearRect(0, 0, width, height);

  const styles = getComputedStyle(document.documentElement);
  const accent = styles.getPropertyValue("--accent").trim() || "#90f3b7";
  const muted = styles.getPropertyValue("--muted").trim() || "#93a79d";
  const padding = { top: 13, right: 16, bottom: 30, left: 49 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;

  let min = Math.min(...pairs.map((point) => point.value));
  let max = Math.max(...pairs.map((point) => point.value));
  if (min === max) {
    min -= 1;
    max += 1;
  }
  const rangePadding = (max - min) * 0.08;
  min -= rangePadding;
  max += rangePadding;

  context.font = "9px SFMono-Regular, Consolas, monospace";
  context.textBaseline = "middle";
  for (let line = 0; line <= 4; line += 1) {
    const y = padding.top + (plotHeight * line) / 4;
    const value = max - ((max - min) * line) / 4;
    context.strokeStyle = "rgba(183, 255, 218, 0.09)";
    context.lineWidth = 1;
    context.beginPath();
    context.moveTo(padding.left, y);
    context.lineTo(width - padding.right, y);
    context.stroke();
    context.fillStyle = muted;
    context.textAlign = "right";
    context.fillText(finiteDisplay(value, 2), padding.left - 8, y);
  }

  const xFor = (index) => padding.left + (index / (pairs.length - 1)) * plotWidth;
  const yFor = (value) => padding.top + ((max - value) / (max - min)) * plotHeight;

  context.strokeStyle = accent;
  context.lineWidth = 2;
  context.lineJoin = "round";
  context.lineCap = "round";
  context.beginPath();
  pairs.forEach((point, index) => {
    const x = xFor(index);
    const y = yFor(point.value);
    if (index === 0) context.moveTo(x, y);
    else context.lineTo(x, y);
  });
  context.stroke();

  context.fillStyle = accent;
  const pointStride = Math.max(1, Math.ceil(pairs.length / 32));
  pairs.forEach((point, index) => {
    if (index % pointStride && index !== pairs.length - 1) return;
    context.beginPath();
    context.arc(xFor(index), yFor(point.value), 2.2, 0, Math.PI * 2);
    context.fill();
  });

  context.fillStyle = muted;
  context.textBaseline = "top";
  context.textAlign = "left";
  context.fillText(String(pairs[0].label).slice(0, 18), padding.left, height - padding.bottom + 10);
  context.textAlign = "right";
  context.fillText(String(pairs.at(-1).label).slice(0, 18), width - padding.right, height - padding.bottom + 10);
}

async function generateReport() {
  const button = $("#generateReport");
  setLoading(button, true);
  setPanelState("reportState", "Generating", "warn");
  try {
    const payload = {
      experiment_title: state.protocol?.title || "ProtocolGhost Lab Record",
      protocol: state.protocol || {},
      steps: state.steps,
      measurement_result: state.measurementResult || {},
      log_analysis: state.logAnalysis || {},
    };
    const result = await api("/api/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    els.reportPreview.textContent = result.markdown;
    els.reportPreview.classList.remove("hidden");
    const slug = (state.protocol?.title || "protocolghost-lab-record")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 60);
    downloadText(result.markdown, `${slug || "protocolghost-report"}.md`);
    setPanelState("reportState", "Generated", "good");
    toast("Lab record generated", "The Markdown report includes the current checklist and analysis state.");
  } catch (error) {
    setPanelState("reportState", "Generation failed", "bad");
    toast("Could not generate report", error.message, "error");
  } finally {
    setLoading(button, false);
  }
}

function downloadText(text, filename) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function setupSectionObserver() {
  const links = $$(".step-nav a");
  const sections = links.map((link) => $(link.getAttribute("href"))).filter(Boolean);
  const observer = new IntersectionObserver((entries) => {
    const visible = entries
      .filter((entry) => entry.isIntersecting)
      .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
    if (!visible) return;
    links.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${visible.target.id}`));
  }, { rootMargin: "-25% 0px -60%", threshold: [0.05, 0.2, 0.6] });
  sections.forEach((section) => observer.observe(section));
}

function bindEvents() {
  setupDropZone("#protocolDropZone", els.protocolFile, "protocol");
  setupDropZone("#logDropZone", els.logFile, "log");
  els.protocolText.addEventListener("input", () => {
    els.protocolCharacterCount.textContent = `${els.protocolText.value.length.toLocaleString()} characters`;
  });
  $("#loadDemo").addEventListener("click", () => loadDemoProtocol(false));
  $("#loadDemoTop").addEventListener("click", () => loadDemoProtocol(true));
  els.parseProtocol.addEventListener("click", parseProtocol);
  $("#addMeasurement").addEventListener("click", () => addMeasurementRow());
  $("#checkMeasurements").addEventListener("click", checkMeasurements);
  $("#loadDemoLog").addEventListener("click", loadDemoLog);
  $("#analyzeLog").addEventListener("click", analyzeLog);
  $("#generateReport").addEventListener("click", generateReport);
  $("#resetWorkspace").addEventListener("click", () => window.location.reload());

  let resizeTimer;
  window.addEventListener("resize", () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(() => {
      const canvas = $("#sensorChart");
      if (canvas && state.chart) drawChart(canvas, state.chart);
    }, 120);
  });
}

function seedMeasurementRows() {
  addMeasurementRow({ name: "Voltage", value: 4.8, unit: "V", expected_min: 4.5, expected_max: 5.2 });
  addMeasurementRow({ name: "Current", value: 250, unit: "mA" });
  addMeasurementRow({ name: "Resistance", value: 20, unit: "ohm" });
}

bindEvents();
seedMeasurementRows();
setupSectionObserver();
initializeServerStatus();
