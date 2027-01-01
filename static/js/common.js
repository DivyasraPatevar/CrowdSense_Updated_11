"use strict";
const $ = (selector) => document.querySelector(selector);

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(url, { method = "GET", json, form } = {}) {
  const headers = {};
  if (method !== "GET") headers["X-CSRF-Token"] = $('meta[name="csrf-token"]').content;
  if (json !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(url, { method, headers, body: form || (json !== undefined ? JSON.stringify(json) : undefined) });
  } catch {
    throw new Error("Cannot reach the server. Is CrowdSense still running?");
  }
  if (response.status === 401) { location.href = "/login"; throw new Error("Please sign in."); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

let toastTimer;
function toast(message, isError = false) {
  const box = $("#toast");
  box.textContent = message;
  box.className = isError ? "error" : "";
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (box.hidden = true), 5000);
}

/* Run a refresh now and then every `ms`, never overlapping. */
function poll(fn, ms) {
  let timer, busy = false, again = false;
  const run = async () => {
    if (busy) { again = true; return; }
    busy = true;
    clearTimeout(timer);
    try { do { again = false; await fn(); } while (again); }
    catch (error) { toast(error.message, true); }
    busy = false;
    timer = setTimeout(run, ms);
  };
  run();
  return run;
}

const charts = {};
function chart(id, type, labels, datasets, extra = {}) {
  const canvas = document.getElementById(id);
  if (!canvas || typeof Chart === "undefined") return;
  if (charts[id]) {
    charts[id].data.labels = labels;
    datasets.forEach((d, i) => Object.assign(charts[id].data.datasets[i], d));
    charts[id].update("none");
    return;
  }
  Chart.defaults.color = "#8ea6c9";
  Chart.defaults.borderColor = "#1e3a6888";
  charts[id] = new Chart(canvas, {
    type,
    data: { labels, datasets },
    options: {
      responsive: true, maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: { y: { beginAtZero: true, title: { display: true, text: "People" } }, x: { ticks: { maxTicksLimit: 12 } } },
      plugins: { legend: { labels: { boxWidth: 12 } } },
      ...extra,
    },
  });
}
const line = (label, data, color, more = {}) =>
  ({ label, data, borderColor: color, backgroundColor: color + "22", tension: .35, pointRadius: 1.5, borderWidth: 2, spanGaps: false, ...more });
const bar = (label, data, color) => ({ label, data, backgroundColor: color, borderRadius: 6 });

function zoneCard(z) {
  const usual = z.average === undefined ? "" :
    `<div class="detail">Usual this hour: ${z.average === null ? "not enough history" : z.average}</div>`;
  return `<div class="card zone-card ${z.status}">
    <div class="row"><h3>${esc(z.zone)}</h3><span class="badge ${z.status}">${z.label}</span></div>
    <div class="count">${z.count}</div>
    <div class="meter"><i style="width:${Math.min(z.percent, 100)}%"></i></div>
    <div class="detail">${z.percent}% of capacity ${z.capacity}</div>${usual}</div>`;
}

const peakItems = (peaks) => peaks.length
  ? peaks.map((p, i) => `<li><div class="row"><b>#${i + 1} ${p.label}</b><span class="muted">about ${p.average} people</span></div></li>`).join("")
  : '<li class="muted">Not enough history yet.</li>';

function fillSelect(select, items, selected) {
  select.innerHTML = items.map((i) => `<option value="${i.id}">${esc(i.name)}</option>`).join("");
  if (items.some((i) => String(i.id) === String(selected))) select.value = selected;
}

const remember = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, value); } catch { /* storage unavailable */ } },
};
