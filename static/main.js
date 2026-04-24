console.log("Waste-to-Power dashboard loaded");

let tempChart, voltChart, humChart, lightChart;

const history = {
  labels: [],
  temp_c: [],
  voltage_v: [],
  humidity_pct: [],
  light_intensity: []
};

function createLineChart(canvasId, label, color) {
  const el = document.getElementById(canvasId);
  if (!el) return null;

  return new Chart(el.getContext("2d"), {
    type: "line",
    data: {
      labels: [],
      datasets: [{
        label,
        data: [],
        borderColor: color,
        backgroundColor: color.replace("1)", "0.12)"),
        borderWidth: 2,
        tension: 0.35,
        pointRadius: 0,
        fill: true
      }]
    },
    options: {
      responsive: true,
      animation: false,
      plugins: {
        legend: {
          display: false
        }
      },
      scales: {
        x: {
          ticks: { color: "#9ca3af", maxRotation: 0, autoSkip: true },
          grid: { color: "rgba(31,41,55,0.7)" }
        },
        y: {
          ticks: { color: "#9ca3af" },
          grid: { color: "rgba(31,41,55,0.7)" },
          beginAtZero: true
        }
      }
    }
  });
}

function initCharts() {
  tempChart = createLineChart("tempChart", "Temperature (°C)", "rgba(249,115,22,1)");
  voltChart = createLineChart("voltChart", "Voltage (V)", "rgba(56,189,248,1)");
  humChart  = createLineChart("humChart",  "Humidity (%)", "rgba(34,197,94,1)");
  lightChart= createLineChart("lightChart","Light Intensity", "rgba(168,85,247,1)");
}

function updateCards(sensors) {
  document.getElementById("waste-value").textContent = sensors.waste_kg.toFixed(2);
  document.getElementById("temp-value").textContent = sensors.temp_c.toFixed(1);
  document.getElementById("humidity-value").textContent = sensors.humidity_pct.toFixed(1);
  document.getElementById("light-value").textContent = sensors.light_intensity.toFixed(0);
  document.getElementById("voltage-value").textContent = sensors.voltage_v.toFixed(2);
}

function updateAlertCard(level, message) {
  const card = document.getElementById("alert-card");
  const statusText = document.getElementById("alert-status-text");
  const msgText = document.getElementById("alert-message-text");

  statusText.textContent = level === "ALERT" ? "UNSAFE CONDITION" : "SAFE OPERATION";
  msgText.textContent = message || "";

  card.classList.remove("alert-safe", "alert-danger");

  if (level === "ALERT") {
    card.classList.add("alert-danger");
  } else {
    card.classList.add("alert-safe");
  }
}

function updatePowerCard(energy_kwh) {
  document.getElementById("energy-value").textContent = energy_kwh.toFixed(3);
}

function pushHistory(sensors, apiTimestamp) {
  let label;
  if (apiTimestamp) {
    const clean = apiTimestamp.split(".")[0]; // "2026-03-13T18:36:07"
    label = new Date(clean).toLocaleTimeString();
  } else {
    label = new Date().toLocaleTimeString();
  }

  history.labels.push(label);
  history.temp_c.push(sensors.temp_c);
  history.voltage_v.push(sensors.voltage_v);
  history.humidity_pct.push(sensors.humidity_pct);
  history.light_intensity.push(sensors.light_intensity);

  const maxPoints = 60;
  Object.keys(history).forEach(key => {
    if (history[key].length > maxPoints) history[key].shift();
  });
}



function redrawCharts() {
  if (tempChart) {
    tempChart.data.labels = history.labels;
    tempChart.data.datasets[0].data = history.temp_c;
    tempChart.update();
  }
  if (voltChart) {
    voltChart.data.labels = history.labels;
    voltChart.data.datasets[0].data = history.voltage_v;
    voltChart.update();
  }
  if (humChart) {
    humChart.data.labels = history.labels;
    humChart.data.datasets[0].data = history.humidity_pct;
    humChart.update();
  }
  if (lightChart) {
    lightChart.data.labels = history.labels;
    lightChart.data.datasets[0].data = history.light_intensity;
    lightChart.update();
  }
}

async function fetchOnce(url = "/api/data") {
  try {
    const res = await fetch(url);
    const data = await res.json();
    if (data.error) return;

    const sensors = data.sensors;
    updateCards(sensors);
    updateAlertCard(data.alert_level, data.alert_message);
    updatePowerCard(data.energy_kwh);

    // pass API timestamp to history
    pushHistory(sensors, data.timestamp);
    redrawCharts();
  } catch (err) {
    console.error("Error fetching data:", err);
  }
}

async function fetchData() {
  await fetchOnce("/api/data");
}
async function fetchHistoryWithFilters() {
  const start = document.getElementById("hf-start").value;
  const end = document.getElementById("hf-end").value;
  const sensor = document.getElementById("hf-sensor").value;
  const noteEl = document.getElementById("hf-note");
  const headerRow = document.getElementById("hf-header-row");
  const bodyEl = document.getElementById("hf-body");

  const params = new URLSearchParams();
  if (start) params.append("start", start);
  if (end) params.append("end", end);
  if (sensor) params.append("sensor", sensor);

  try {
    const res = await fetch("/api/history?" + params.toString());
    const data = await res.json();
    if (!data.rows || data.rows.length === 0) {
      headerRow.innerHTML = "";
      bodyEl.innerHTML = "";
      noteEl.textContent = "No data for selected filters.";
      return;
    }

    const rows = data.rows;
    const keys = Object.keys(rows[0]); // timestamp + selected sensor(s)

    // build header
    headerRow.innerHTML = "";
    keys.forEach(k => {
      const th = document.createElement("th");
      th.textContent = k === "timestamp" ? "Timestamp" : k;
      headerRow.appendChild(th);
    });

    // build body
    bodyEl.innerHTML = "";
    rows.forEach(r => {
      const tr = document.createElement("tr");
      keys.forEach(k => {
        const td = document.createElement("td");
        if (k === "timestamp") {
          td.textContent = new Date(r[k]).toLocaleString();
        } else {
          td.textContent = typeof r[k] === "number" ? r[k].toFixed(3) : r[k];
        }
        tr.appendChild(td);
      });
      bodyEl.appendChild(tr);
    });

    noteEl.textContent = `Showing ${rows.length} rows for selected filters.`;
  } catch (err) {
    console.error("Error fetching history:", err);
    headerRow.innerHTML = "";
    bodyEl.innerHTML = "";
    noteEl.textContent = "Error loading history data.";
  }
}

function setupHistoryFilters() {
  const btn = document.getElementById("hf-apply-btn");
  if (!btn) return;
  btn.addEventListener("click", fetchHistoryWithFilters);
}


window.onload = () => {
  initCharts();
  fetchData();
  setInterval(fetchData, 2000);

  // set up filters immediately
  setupHistoryFilters();

  const btn = document.getElementById("manual-push-btn");
  if (btn) {
    btn.addEventListener("click", () => {
      // special endpoint that forces high temperature alert
      fetchOnce("/api/manual-test");
    });
  }
};


