/* 4-1 LOGPLUS Route Intelligence — plain browser JavaScript. */
const API = "";
const state = {
  sessions: [],
  session: null,
  stops: [],
  originalStops: [],
  vehicles: [],
  enabledVehicleIds: [],
  locations: [],
  result: null,
  map: null,
  mapBaseLayer: null,
  routeLayers: new Map(),
  activeVehicle: null,
};

const $ = (id) => document.getElementById(id);
const formatIDR = (value) => new Intl.NumberFormat("id-ID", { style: "currency", currency: "IDR", maximumFractionDigits: 0 }).format(Number(value || 0));
const formatNumber = (value, digits = 3) => new Intl.NumberFormat("id-ID", { maximumFractionDigits: digits }).format(Number(value || 0));
const html = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
const dateTimeLocal = (value) => value ? String(value).slice(0, 16) : "";

async function requestJSON(url, options = {}) {
  const response = await fetch(`${API}${url}`, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body.detail || body;
    const error = new Error(detail.message || detail.error || `Request failed (${response.status})`);
    error.detail = detail;
    error.status = response.status;
    throw error;
  }
  return body;
}

function initMap() {
  if (!window.L || state.map) return;
  state.map = L.map("routeMap", { zoomControl: true, scrollWheelZoom: true, preferCanvas: true }).setView([-6.256, 106.9905], 12);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    subdomains: "abcd", maxZoom: 20,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(state.map);
  setTimeout(() => state.map.invalidateSize(), 100);
}

function clearMapLayers() {
  for (const layer of state.routeLayers.values()) state.map.removeLayer(layer);
  state.routeLayers.clear();
  if (state.mapBaseLayer) state.map.removeLayer(state.mapBaseLayer);
  state.mapBaseLayer = null;
}

function depotIcon() {
  return L.divIcon({ className: "", html: '<span class="depot-pin">D</span>', iconSize: [28, 28], iconAnchor: [14, 14] });
}
function stopIcon(sequence, color) {
  return L.divIcon({ className: "", html: `<span class="stop-pin" style="background:${color}">${sequence}</span>`, iconSize: [24, 24], iconAnchor: [12, 12] });
}

function renderMapContext() {
  if (!state.map || !state.session) return;
  clearMapLayers();
  const bounds = [];
  const layers = [];
  const locations = new Map(state.locations.map((item) => [item.location_id, item]));
  const depot = locations.get(state.session.depot_location_id);
  if (depot) {
    const marker = L.marker([depot.latitude, depot.longitude], { icon: depotIcon(), zIndexOffset: 1000 }).bindPopup(`<strong>Depot</strong><br>${html(depot.location_name)}`);
    layers.push(marker); bounds.push([depot.latitude, depot.longitude]);
  }
  for (const stop of state.stops) {
    const location = locations.get(stop.location_id);
    if (!location) continue;
    const marker = L.circleMarker([location.latitude, location.longitude], { radius: 5, color: "#64748b", weight: 1.5, fillColor: "#ffffff", fillOpacity: 1 })
      .bindPopup(`<strong>${html(stop.stop_id)}</strong><br>${html(location.location_name)}`);
    layers.push(marker); bounds.push([location.latitude, location.longitude]);
  }
  state.mapBaseLayer = L.featureGroup(layers).addTo(state.map);
  if (bounds.length) state.map.fitBounds(bounds, { padding: [28, 28], maxZoom: 13 });
  $("vehicleLegend").innerHTML = '<span class="muted">Stops in the selected session. Run optimization to display assigned routes.</span>';
}

function renderRoutes(result) {
  if (!state.map) return;
  clearMapLayers();
  const layers = [];
  const bounds = [];
  const routeVehicles = [...new Set((result.routes || []).map((route) => route.vehicle_id))];
  for (const route of result.routes || []) {
    const layerItems = [];
    const latlngs = route.points.map((point) => [point.lat, point.lon]);
    if (latlngs.length >= 2) {
      const line = L.polyline(latlngs, { color: route.color, weight: 4, opacity: .86, lineCap: "round", lineJoin: "round" });
      line.bindPopup(`<strong>${html(route.vehicle_id)}</strong><br>${html(route.shift_label)}<br>${formatNumber(route.distance_km)} km`);
      layerItems.push(line);
      bounds.push(...latlngs);
    }
    for (const point of route.stops || []) {
      const marker = L.marker([point.lat, point.lon], { icon: stopIcon(point.sequence, route.color) })
        .bindPopup(`<strong>${html(point.stop_id)}</strong><br>${html(point.name)}<br>${html(route.vehicle_id)} · Stop ${point.sequence}`);
      layerItems.push(marker);
    }
    const layer = L.featureGroup(layerItems).addTo(state.map);
    const current = state.routeLayers.get(route.vehicle_id) || [];
    current.push(layer);
    state.routeLayers.set(route.vehicle_id, current);
  }
  if (result.depot) {
    const depot = result.depot;
    const marker = L.marker([depot.lat, depot.lon], { icon: depotIcon(), zIndexOffset: 1200 })
      .bindPopup(`<strong>Depot</strong><br>${html(depot.name)}`);
    layers.push(marker);
    bounds.push([depot.lat, depot.lon]);
  }
  if (layers.length) state.mapBaseLayer = L.featureGroup(layers).addTo(state.map);
  if (bounds.length) state.map.fitBounds(bounds, { padding: [34, 34], maxZoom: 14 });
  renderLegend(routeVehicles, result.routes || []);
  if (state.activeVehicle) highlightVehicle(state.activeVehicle);
}

function renderLegend(vehicleIds, routes) {
  if (!vehicleIds.length) {
    $("vehicleLegend").innerHTML = '<span class="muted">No route was assigned by the solver.</span>';
    return;
  }
  const details = new Map();
  for (const route of routes) {
    const current = details.get(route.vehicle_id) || { color: route.color, distance: 0, shifts: 0 };
    current.distance += Number(route.distance_km || 0);
    current.shifts += 1;
    details.set(route.vehicle_id, current);
  }
  $("vehicleLegend").innerHTML = vehicleIds.map((id) => {
    const route = details.get(id);
    return `<button class="legend-button" data-vehicle="${html(id)}"><span class="legend-swatch" style="background:${route.color}"></span>${html(id)} <span class="muted">${formatNumber(route.distance)} km · ${route.shifts} shift</span></button>`;
  }).join("");
  $("vehicleLegend").querySelectorAll("[data-vehicle]").forEach((button) => {
    button.addEventListener("click", () => {
      state.activeVehicle = state.activeVehicle === button.dataset.vehicle ? null : button.dataset.vehicle;
      highlightVehicle(state.activeVehicle);
      $("vehicleLegend").querySelectorAll("[data-vehicle]").forEach((el) => el.classList.toggle("active", el.dataset.vehicle === state.activeVehicle));
      document.querySelectorAll(".capacity-item").forEach((el) => el.classList.toggle("selected", el.dataset.vehicle === state.activeVehicle));
    });
  });
}

function highlightVehicle(vehicleId) {
  for (const [id, layers] of state.routeLayers.entries()) {
    for (const group of layers) {
      group.eachLayer((layer) => {
        if (layer.setStyle) layer.setStyle({ opacity: !vehicleId || id === vehicleId ? .92 : .14, fillOpacity: !vehicleId || id === vehicleId ? 1 : .2, weight: id === vehicleId ? 6 : 4 });
      });
    }
  }
}

function showAlert(detail, warning = false) {
  const title = detail.type === "validation_warning" ? "Validator warning (non-blocking)" :
    detail.code === "INFEASIBLE_TIME_WINDOW" ? "Time window is infeasible" :
    detail.type === "optimizer_busy" ? "Optimizer sedang digunakan" :
    detail.type === "csv_validation" ? "CSV tidak valid" :
    detail.type === "service_unavailable" ? "Optimizer belum tersedia" : "Optimization could not be completed";
  $("alertArea").className = `alert-area${warning ? " warning" : ""}`;
  $("alertArea").innerHTML = `<div class="alert-title">${html(title)}${detail.stop_id ? ` · ${html(detail.stop_id)}` : ""}</div><div class="alert-message">${html(detail.message || "Periksa input dan coba kembali.")}</div>${detail.hint ? `<div class="alert-hint">${html(detail.hint)}</div>` : ""}${detail.request_id ? `<div class="alert-hint">Reference: ${html(detail.request_id)}</div>` : ""}`;
  $("alertArea").hidden = false;
}
function clearAlert() { $("alertArea").hidden = true; $("alertArea").innerHTML = ""; }

function markInputsChanged(message = "Inputs changed. Run optimization again to refresh the route results.") {
  if (state.result) {
    clearResults();
    editorMessage(message);
  }
}

function clearResults() {
  state.result = null;
  $("exportButton").disabled = true;
  $("kpiStatus").innerHTML = '<span class="status-pill status-idle">Not run</span>';
  ["kpiCost", "kpiDistance", "kpiVehicles", "kpiStops", "kpiWaiting"].forEach((id) => $(id).textContent = "—");
  $("capacityList").innerHTML = '<div class="empty-state small">Utilization appears after optimization.</div>';
  $("runDetails").innerHTML = '<div class="empty-state small">No run selected.</div>';
  $("scheduleBody").innerHTML = '<tr><td colspan="8" class="empty-table">Run an optimization to see the stop schedule.</td></tr>';
  $("scheduleCount").textContent = "No route";
  state.activeVehicle = null;
  renderMapContext();
}

function renderKpis(result) {
  const summary = result.summary || {};
  const feasible = result.status === "FEASIBLE";
  const waitingForSolution = result.status === "INFEASIBLE_OR_TIMEOUT";
  $("kpiStatus").innerHTML = `<span class="status-pill ${feasible ? "status-feasible" : waitingForSolution ? "status-warning" : "status-infeasible"}">${feasible ? "Feasible" : waitingForSolution ? "No solution" : "Infeasible"}</span>`;
  $("kpiCost").textContent = summary.estimated_total_cost_idr ? formatIDR(summary.estimated_total_cost_idr) : "—";
  $("kpiDistance").textContent = `${formatNumber(summary.total_distance_km)} km`;
  $("kpiVehicles").textContent = String(summary.vehicles_used ?? 0);
  $("kpiStops").textContent = `${summary.stops_served ?? 0} / ${summary.stops_total ?? state.stops.length}`;
  $("kpiWaiting").textContent = `${summary.total_wait_min ?? 0} min`;
  $("runDetails").innerHTML = [
    ["Run ID", result.run_id],
    ["Solver", result.solver_status || "—"],
    ["Vehicle shifts", summary.vehicle_shifts_used ?? 0],
    ["Distance cost", formatIDR(summary.distance_cost_idr || 0)],
    ["Fixed cost", formatIDR(summary.fixed_cost_idr || 0)],
    ["Waiting cost", formatIDR(summary.waiting_cost_idr || 0)],
  ].map(([label, value]) => `<div class="detail-row"><span>${html(label)}</span><strong>${html(value)}</strong></div>`).join("");
  $("exportButton").disabled = !(result.route_plan || []).length;
}

function renderCapacity(result) {
  const items = result.capacity_utilization || [];
  if (!items.length) {
    $("capacityList").innerHTML = '<div class="empty-state small">No vehicle was assigned.</div>';
    return;
  }
  $("capacityList").innerHTML = items.map((item) => {
    const w = Math.min(100, Math.max(0, item.weight_percent));
    const v = Math.min(100, Math.max(0, item.volume_percent));
    return `<div class="capacity-item" data-vehicle="${html(item.vehicle_id)}">
      <div class="capacity-title"><span>${html(item.vehicle_id)} · ${html(item.shift_label)}</span><span>${item.stops_served} stops</span></div>
      <div class="capacity-subtitle">${html(item.vehicle_type)}</div>
      <div class="capacity-metric"><label>Weight</label><div class="progress-track"><div class="progress-fill" style="width:${w}%"></div></div><span class="progress-value">${formatNumber(item.weight_percent, 1)}%</span></div>
      <div class="capacity-metric"><label>Volume</label><div class="progress-track"><div class="progress-fill volume" style="width:${v}%"></div></div><span class="progress-value">${formatNumber(item.volume_percent, 1)}%</span></div>
      <div class="capacity-subtitle">${formatNumber(item.used_kg, 1)} / ${formatNumber(item.capacity_kg, 1)} kg · ${formatNumber(item.used_m3, 2)} / ${formatNumber(item.capacity_m3, 2)} m³</div>
    </div>`;
  }).join("");
  $("capacityList").querySelectorAll("[data-vehicle]").forEach((item) => item.addEventListener("click", () => {
    state.activeVehicle = state.activeVehicle === item.dataset.vehicle ? null : item.dataset.vehicle;
    highlightVehicle(state.activeVehicle);
    document.querySelectorAll(".capacity-item").forEach((el) => el.classList.toggle("selected", el.dataset.vehicle === state.activeVehicle));
    $("vehicleLegend").querySelectorAll("[data-vehicle]").forEach((el) => el.classList.toggle("active", el.dataset.vehicle === state.activeVehicle));
  }));
}

function renderSchedule(result) {
  const rows = [...(result.route_plan || [])].sort((a, b) => String(a.planned_service_start_datetime).localeCompare(String(b.planned_service_start_datetime)));
  if (!rows.length) {
    $("scheduleBody").innerHTML = '<tr><td colspan="8" class="empty-table">No feasible route was returned.</td></tr>';
    $("scheduleCount").textContent = "0 stops";
    return;
  }
  $("scheduleBody").innerHTML = rows.map((row) => {
    const slack = row.deadline_slack_min;
    const slackClass = slack === null ? "" : slack < 0 ? "slack-negative" : slack <= 10 ? "slack-low" : "slack-positive";
    return `<tr>
      <td class="numeric">${html(row.stop_sequence)}</td>
      <td><strong>${html(row.stop_id)}</strong><div class="muted">${html(row.location_id)}</div></td>
      <td>${html(row.vehicle_id)}<div class="muted">${html(row.shift_label)}</div></td>
      <td class="numeric">${html(String(row.predicted_arrival_datetime || "").replace("T", " ").slice(11, 16))}</td>
      <td class="numeric">${html(String(row.planned_service_start_datetime || "").replace("T", " ").slice(11, 16))}</td>
      <td class="numeric">${html(String(row.planned_service_end_datetime || "").replace("T", " ").slice(11, 16))}</td>
      <td class="numeric">${html(String(row.latest_service_finish_datetime || "").replace("T", " ").slice(11, 16))}</td>
      <td class="numeric ${slackClass}">${slack === null ? "—" : `${slack} min`}</td>
    </tr>`;
  }).join("");
  $("scheduleCount").textContent = `${rows.length} stops · ${new Set(rows.map((r) => r.vehicle_id)).size} vehicles`;
}

function renderVehicleToggles() {
  $("vehicleToggles").innerHTML = state.vehicles.map((vehicle) => `
    <label class="vehicle-toggle">
      <input type="checkbox" data-vehicle-toggle="${html(vehicle.vehicle_id)}" ${state.enabledVehicleIds.includes(vehicle.vehicle_id) ? "checked" : ""}>
      <span class="vehicle-code">${html(vehicle.vehicle_id)}</span>
      <span class="vehicle-name" title="${html(vehicle.vehicle_type)}">${html(vehicle.vehicle_type)}</span>
    </label>`).join("");
  $("vehicleToggles").querySelectorAll("[data-vehicle-toggle]").forEach((input) => input.addEventListener("change", () => {
    const id = input.dataset.vehicleToggle;
    if (input.checked && !state.enabledVehicleIds.includes(id)) state.enabledVehicleIds.push(id);
    if (!input.checked) state.enabledVehicleIds = state.enabledVehicleIds.filter((v) => v !== id);
    markInputsChanged("Fleet availability changed. Run optimization again to refresh the route results.");
  }));
}

function windowEditor(stop, index) {
  if (stop.deadline_type === "date_only") {
    return `<div class="window-editor"><input class="editor-input" type="date" data-index="${index}" data-field="service_date" value="${html(stop.service_date || "")}"><span class="window-caption">Full calendar day · 00:00–23:59:59</span></div>`;
  }
  return `<div class="window-editor">
    <input class="editor-input" type="datetime-local" data-index="${index}" data-field="earliest_service_start_datetime" value="${html(dateTimeLocal(stop.earliest_service_start_datetime))}" aria-label="Earliest service start">
    <input class="editor-input" type="datetime-local" data-index="${index}" data-field="latest_service_finish_datetime" value="${html(dateTimeLocal(stop.latest_service_finish_datetime))}" aria-label="Latest service finish">
    <span class="window-caption">Start · latest service finish</span>
  </div>`;
}

function renderStops() {
  const locations = state.locations.filter((item) => !item.is_depot);
  if (!state.stops.length) {
    $("stopsTableBody").innerHTML = '<tr><td colspan="8" class="empty-table">No stops. Add a stop or upload a CSV.</td></tr>';
    $("stopCountLabel").textContent = "0 stops";
    return;
  }
  $("stopsTableBody").innerHTML = state.stops.map((stop, index) => `
    <tr data-row="${index}">
      <td><input class="editor-input id-input" data-index="${index}" data-field="stop_id" value="${html(stop.stop_id)}"></td>
      <td><select class="editor-select location-input" data-index="${index}" data-field="location_id">${locations.map((loc) => `<option value="${html(loc.location_id)}" ${loc.location_id === stop.location_id ? "selected" : ""}>${html(loc.location_id)} · ${html(loc.location_name)}</option>`).join("")}</select></td>
      <td><input class="editor-input" type="number" min="0" step="0.1" data-index="${index}" data-field="weight_kg" value="${stop.weight_kg ?? ""}"></td>
      <td><input class="editor-input" type="number" min="0" step="0.01" data-index="${index}" data-field="volume_m3" value="${stop.volume_m3 ?? ""}"></td>
      <td><input class="editor-input" type="number" min="1" step="1" data-index="${index}" data-field="service_duration_min" value="${stop.service_duration_min ?? ""}"></td>
      <td><select class="editor-select" data-index="${index}" data-field="deadline_type"><option value="time_window" ${stop.deadline_type === "time_window" ? "selected" : ""}>Time window</option><option value="date_only" ${stop.deadline_type === "date_only" ? "selected" : ""}>Date only</option></select></td>
      <td>${windowEditor(stop, index)}</td>
      <td><button class="remove-stop" data-remove="${index}" type="button">Remove</button></td>
    </tr>`).join("");
  $("stopCountLabel").textContent = `${state.stops.length} stops`;
  $("stopsTableBody").querySelectorAll("[data-field]").forEach((input) => input.addEventListener("change", handleStopEdit));
  $("stopsTableBody").querySelectorAll("[data-field]").forEach((input) => {
    if (input.type === "number" || input.type === "text") input.addEventListener("blur", handleStopEdit);
  });
  $("stopsTableBody").querySelectorAll("[data-remove]").forEach((button) => button.addEventListener("click", () => {
    state.stops.splice(Number(button.dataset.remove), 1);
    markInputsChanged();
    renderStops();
    renderMapContext();
    editorMessage("Stop removed from the working copy. Source files are unchanged.");
  }));
}

function handleStopEdit(event) {
  const index = Number(event.target.dataset.index);
  const field = event.target.dataset.field;
  if (!Number.isInteger(index) || !field || !state.stops[index]) return;
  let value = event.target.value;
  if (["weight_kg", "volume_m3"].includes(field)) value = value === "" ? "" : Number(value);
  if (field === "service_duration_min") value = value === "" ? "" : Number(value);
  state.stops[index][field] = value;
  markInputsChanged();
  if (field === "location_id") renderMapContext();
  if (field === "deadline_type") {
    if (value === "date_only") {
      state.stops[index].service_date = state.session.delivery_date;
    } else {
      const date = state.stops[index].service_date || state.session.delivery_date;
      state.stops[index].earliest_service_start_datetime = "";
      state.stops[index].latest_service_finish_datetime = "";
    }
    renderStops();
  }
}

function editorMessage(message, isError = false) {
  $("editorMessage").textContent = message;
  $("editorMessage").style.borderColor = isError ? "#fecaca" : "#bfdbfe";
  $("editorMessage").style.background = isError ? "#fef2f2" : "#eff6ff";
  $("editorMessage").style.color = isError ? "#991b1b" : "#1e40af";
  $("editorMessage").hidden = false;
}

function validateEditor() {
  if (!state.stops.length) return "At least one stop is required.";
  const ids = state.stops.map((stop) => String(stop.stop_id || "").trim());
  if (ids.some((id) => !id)) return "Every stop needs a stop ID.";
  if (new Set(ids).size !== ids.length) return "Stop IDs must be unique.";
  for (const stop of state.stops) {
    if (!stop.location_id) return `${stop.stop_id}: choose a location.`;
    if (stop.weight_kg === "" || !Number.isFinite(Number(stop.weight_kg)) || Number(stop.weight_kg) < 0) return `${stop.stop_id}: enter a valid weight in kg.`;
    if (stop.volume_m3 === "" || !Number.isFinite(Number(stop.volume_m3)) || Number(stop.volume_m3) < 0) return `${stop.stop_id}: enter a valid volume in m³.`;
    if (stop.service_duration_min === "" || !Number.isInteger(Number(stop.service_duration_min)) || Number(stop.service_duration_min) <= 0) return `${stop.stop_id}: service duration must be a positive whole number.`;
    if (stop.deadline_type === "time_window" && (!stop.earliest_service_start_datetime || !stop.latest_service_finish_datetime)) return `${stop.stop_id}: enter both time-window boundaries.`;
    if (stop.deadline_type === "date_only" && !stop.service_date) return `${stop.stop_id}: choose a delivery date.`;
  }
  if (!state.enabledVehicleIds.length) return "At least one vehicle must be enabled.";
  return null;
}

async function loadSessions() {
  const data = await requestJSON("/api/sessions");
  state.sessions = data.items || [];
  $("sessionSelect").innerHTML = state.sessions.map((item) => `<option value="${html(item.session_id)}">${html(item.session_id)} · ${html(item.delivery_date)}</option>`).join("");
  if (!state.sessions.length) throw new Error("No Bekasi Pilot sessions were returned.");
  await loadSession(state.sessions[0].session_id);
}

async function loadSession(sessionId) {
  clearAlert();
  const data = await requestJSON(`/api/sessions/${encodeURIComponent(sessionId)}`);
  state.session = data.session;
  state.stops = data.stops.map((item) => ({ ...item }));
  state.originalStops = data.stops.map((item) => ({ ...item }));
  state.vehicles = data.vehicles || [];
  state.enabledVehicleIds = state.vehicles.map((vehicle) => vehicle.vehicle_id);
  state.locations = data.locations || [];
  state.result = null;
  $("sessionMeta").textContent = `${data.session.day_of_week || "Bekasi Pilot"} · ${data.session.delivery_date} · ${state.stops.length} stops`;
  $("mapSessionBadge").textContent = data.session.session_id;
  $("templateLink").href = `/api/sessions/${encodeURIComponent(sessionId)}/stops/template.csv`;
  renderVehicleToggles();
  renderStops();
  clearResults();
}

function setRunning(running) {
  $("runButton").disabled = running;
  $("runButton").querySelector(".button-label").textContent = running ? "Optimizing..." : "Run Optimization";
  $("runButton").querySelector(".button-spinner").hidden = !running;
}

async function runOptimization() {
  clearAlert();
  const editorError = validateEditor();
  if (editorError) { editorMessage(editorError, true); return; }
  setRunning(true);
  try {
    const payload = {
      session_id: state.session.session_id,
      stops: state.stops.map((stop) => ({
        stop_id: String(stop.stop_id).trim(), location_id: stop.location_id,
        weight_kg: Number(stop.weight_kg), volume_m3: Number(stop.volume_m3),
        service_duration_min: Number(stop.service_duration_min), deadline_type: stop.deadline_type,
        service_date: stop.service_date || state.session.delivery_date,
        earliest_service_start_datetime: stop.earliest_service_start_datetime || null,
        latest_service_finish_datetime: stop.latest_service_finish_datetime || null,
      })),
      enabled_vehicle_ids: state.enabledVehicleIds,
      stress_test: {
        travel_time_multiplier: Number($("travelMultiplier").value),
        capacity_percent: Number($("capacityPercent").value),
        deadline_reduction_min: Number($("deadlineReduction").value),
      },
      time_limit_seconds: Number($("timeLimit").value),
      cost_scenario: $("costScenario").value,
      waiting_cost_per_min: 150,
    };
    const result = await requestJSON("/api/optimize", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
    });
    state.result = result;
    renderKpis(result);
    renderCapacity(result);
    renderSchedule(result);
    renderRoutes(result);
    if (result.status !== "FEASIBLE") {
      showAlert({ type: "infeasible", message: result.solver_status || "No feasible solution returned within the configured search limit.", hint: "Try enabling another vehicle, increasing capacity, relaxing the deadline or allowing more solver time." }, true);
    } else if (result.warnings?.length) {
      showAlert({ type: "validation_warning", message: result.warnings.join(" ") }, true);
    }
    editorMessage(`Run ${result.run_id} completed. Output is based on an isolated copy; the Phase 14G source dataset was not modified.`);
  } catch (error) {
    clearResults();
    showAlert(error.detail || { type: "request_error", message: error.message }, error.status === 429 || error.status === 503);
  } finally {
    setRunning(false);
  }
}

async function uploadCSV(file) {
  if (!file) return;
  clearAlert();
  const formData = new FormData();
  formData.append("file", file);
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(state.session.session_id)}/stops/upload`, { method: "POST", body: formData });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(body.detail?.message || "CSV upload failed."), { detail: body.detail });
    state.stops = body.stops.map((stop) => ({ ...stop }));
    markInputsChanged();
    renderStops();
    renderMapContext();
    editorMessage(`${body.rows} stops loaded from CSV. The current editor list was replaced; source files remain unchanged.`);
  } catch (error) {
    showAlert(error.detail || { message: error.message, type: "csv_validation" });
  } finally {
    $("csvUpload").value = "";
  }
}

async function checkHealth() {
  try {
    const health = await requestJSON("/api/health");
    $("apiStatus").classList.toggle("online", health.status === "ok" && health.dataset_available);
    $("apiStatusText").textContent = health.ortools_available ? "Backend ready" : "Backend online · OR-Tools missing";
  } catch {
    $("apiStatus").classList.remove("online");
    $("apiStatusText").textContent = "Backend unavailable";
  }
}

function bindEvents() {
  $("sessionSelect").addEventListener("change", async (event) => {
    try { await loadSession(event.target.value); } catch (error) { showAlert({ message: error.message }); }
  });
  $("travelMultiplier").addEventListener("input", (event) => { $("travelValue").textContent = `${Number(event.target.value).toFixed(2)}×`; markInputsChanged("Stress-test settings changed. Run optimization again to refresh results."); });
  $("capacityPercent").addEventListener("input", (event) => { $("capacityValue").textContent = `${event.target.value}%`; markInputsChanged("Stress-test settings changed. Run optimization again to refresh results."); });
  $("deadlineReduction").addEventListener("input", (event) => { $("deadlineValue").textContent = `${event.target.value} min`; markInputsChanged("Stress-test settings changed. Run optimization again to refresh results."); });
  $("timeLimit").addEventListener("change", () => markInputsChanged("Solver settings changed. Run optimization again to refresh results."));
  $("costScenario").addEventListener("change", () => markInputsChanged("Cost scenario changed. Run optimization again to refresh results."));
  $("runButton").addEventListener("click", runOptimization);
  $("addStopButton").addEventListener("click", () => {
    const used = new Set(state.stops.map((stop) => stop.stop_id));
    let number = state.stops.length + 1;
    let stopId = `STOP-NEW-${String(number).padStart(3, "0")}`;
    while (used.has(stopId)) { number += 1; stopId = `STOP-NEW-${String(number).padStart(3, "0")}`; }
    const location = state.locations.find((item) => !item.is_depot);
    state.stops.push({
      stop_id: stopId, location_id: location?.location_id || "", location_name: location?.location_name || "",
      weight_kg: "", volume_m3: "", service_duration_min: "", deadline_type: "time_window",
      service_date: state.session.delivery_date, earliest_service_start_datetime: "", latest_service_finish_datetime: "",
    });
    markInputsChanged();
    renderStops();
    renderMapContext();
    editorMessage("New stop added. Complete its load, service duration, location and receiving window before running the solver.");
  });
  $("resetStopsButton").addEventListener("click", () => {
    state.stops = state.originalStops.map((item) => ({ ...item }));
    markInputsChanged();
    renderStops(); renderMapContext();
    editorMessage("Editor reset to the original Phase 14G session input.");
  });
  $("csvUpload").addEventListener("change", (event) => uploadCSV(event.target.files?.[0]));
  $("exportButton").addEventListener("click", () => {
    if (state.result?.output_csv_url) window.location.href = state.result.output_csv_url;
  });
}

async function boot() {
  initMap();
  bindEvents();
  await checkHealth();
  try {
    await loadSessions();
  } catch (error) {
    showAlert({ type: "startup_error", message: error.message });
  }
  setTimeout(() => state.map?.invalidateSize(), 250);
}

document.addEventListener("DOMContentLoaded", boot);
