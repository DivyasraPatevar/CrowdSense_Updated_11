"use strict";
(async function () {
  const select = $("#location");
  try {
    fillSelect(select, await api("/api/public/locations"), remember.get("cs-location"));
  } catch (error) { toast(error.message, true); return; }

  async function live() {
    const d = await api(`/api/public/overview?location=${select.value}`);
    if (String(d.location.id) !== select.value) return;
    const banner = $("#source");
    banner.textContent = d.source.message;
    banner.className = "banner" + (d.source.mode === "simulated" ? "" : " ai");
    $("#updated").textContent = d.updated;
    $("#total").textContent = d.total;
    $("#capacity").textContent = `of ${d.capacity} capacity` + (d.uncovered.length ? " (covered zones only)" : "");
    $("#status").innerHTML = `<span class="${d.status}">${d.label}</span>`;
    $("#high").textContent = d.high_zones.length ? `Crowded: ${d.high_zones.join(", ")}` : "No zone is at High";
    $("#suggestions").innerHTML = d.suggestions.length
      ? d.suggestions.map((z) => `<div class="row" style="margin-top:.6rem"><span>${esc(z.zone)} <span class="muted">(${z.percent}% full)</span></span><span class="badge ${z.status}">${z.label}</span></div>`).join("")
      : '<p class="muted" style="margin-top:.6rem">Every zone is busy. Consider waiting before entering.</p>';
    const t = d.thresholds;
    $("#legend").innerHTML = `<span class="badge green">Low: below ${t.green_max}%</span><span class="badge yellow">Moderate: ${t.green_max}-${t.yellow_max}%</span><span class="badge red">High: above ${t.yellow_max}%</span>`;
    $("#zones").innerHTML = d.zones.map(zoneCard).join("");
    $("#uncovered").textContent = d.uncovered.length ? `No camera coverage: ${d.uncovered.join(", ")}` : "";
    $("#recommendations").innerHTML = d.recommendations.length
      ? d.recommendations.map((r) => `<article class="recommendation priority-${r.priority.toLowerCase()}">
          <div class="row"><h3>${esc(r.title)}</h3><span class="priority-badge ${r.priority.toLowerCase()}">${r.priority} priority</span></div>
          <div class="recommendation-grid"><div><span class="muted small">Affected zone</span><b>${esc(r.affected_zone)}</b></div>
          <div><span class="muted small">Reason</span><span>${esc(r.explanation)}</span></div>
          <div><span class="muted small">Recommended action</span><b>${esc(r.suggested_action)}</b></div>
          ${r.alternative ? `<div><span class="muted small">Alternative</span><b>${esc(r.alternative)}</b><div class="small">${esc(r.alternative_status || "")}</div></div>` : ""}</div>
          <div class="muted small recommendation-time">Generated ${esc(r.updated_at)}</div>
        </article>`).join("")
      : '<p class="muted">No current visitor recommendations. Normal crowd conditions apply.</p>';
  }

  async function past() {
    const d = await api(`/api/public/history?location=${select.value}`);
    $("#weekday").textContent = d.profile.weekday;
    $("#peaks").innerHTML = peakItems(d.peaks);
    $("#outlook").innerHTML = d.outlook.map((o) =>
      `<div><div class="muted small">${o.time}</div><div style="font-size:1.5rem;font-weight:700">~${o.count}</div><span class="badge ${o.status}">${o.label}</span></div>`).join("")
      || '<p class="muted">Not enough history yet.</p>';
    chart("expected", "line", d.profile.labels, [
      line("Expected", d.profile.expected, "#8ea6c9", { borderDash: [6, 4] }),
      line("Today", d.profile.today, "#22d3ee", { fill: true })]);
    chart("trend", "line", d.trend.labels, [line("People", d.trend.values, "#3b82f6", { fill: true })]);
    chart("daily", "bar", d.daily.labels, [bar("Average", d.daily.average, "#3b82f6"), bar("Peak", d.daily.peak, "#22d3ee")]);
  }

  const refreshLive = poll(live, 5000);
  const refreshPast = poll(past, 60000);
  select.addEventListener("change", () => { remember.set("cs-location", select.value); refreshLive(); refreshPast(); });
})();
