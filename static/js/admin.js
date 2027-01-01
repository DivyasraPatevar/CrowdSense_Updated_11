"use strict";
(function () {
  const page = $(".main").dataset.page;
  const place = $("#location"), dataset = $("#dataset");
  $("#menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
  const query = () => `location=${place.value}` + (dataset ? `&dataset=${dataset.value}` : "");

  function modeBanner(detection) {
    const box = $("#mode");
    if (dataset.value === "demo") {
      box.className = "banner";
      box.textContent = "DEMONSTRATION MODE: sample and simulated data, not camera observations.";
      return;
    }
    box.className = "banner ai";
    const running = detection && detection.state === "running" && String(detection.location_id) === place.value;
    box.textContent = running
      ? `ACTUAL AI DETECTION: analysing ${detection.source} (${detection.mode === "webcam" ? "live webcam" : "recorded video"}).`
      : "ACTUAL AI DATA: detection is not running here. Only previously recorded AI counts are shown.";
  }

  const alertItem = (a) => `<li class="${a.severity}">
    <div class="row"><span class="badge ${a.severity}">${a.severity}</span><span class="muted small">${a.updated_at}</span></div>
    <p><b>${esc(a.zone)}</b> &middot; ${a.crowd_count} people<br>${esc(a.description)}</p>
    ${a.acknowledged ? '<span class="muted small">Acknowledged</span>' : `<button class="btn sm" data-ack="${a.id}">Acknowledge</button>`}</li>`;

  function bindAcknowledge(container, refresh) {
    container.addEventListener("click", async (event) => {
      const id = event.target.dataset.ack;
      if (!id) return;
      try { await api(`/api/admin/alerts/${id}/acknowledge`, { method: "POST", json: {} }); refresh(); }
      catch (error) { toast(error.message, true); }
    });
  }

  /* ------------------------------------------------------------ overview */
  function overview() {
    async function load() {
      const d = await api(`/api/admin/overview?${query()}`);
      modeBanner(d.detection);
      const has = d.zones.length > 0;
      $("#totallabel").textContent = dataset.value === "demo" ? "People (simulated)" : "People detected";
      $("#total").textContent = has ? d.total : "-";
      const high = d.zones.filter((z) => z.status === "red").map((z) => z.zone);
      $("#highzones").innerHTML = high.length ? `<span class="red">High in: ${esc(high.join(", "))}</span>` : "";
      $("#capacity").textContent = has ? `of ${d.capacity} capacity` : "No AI data yet";
      $("#status").innerHTML = has ? `<span class="${d.status}">${d.label}</span>` : "-";
      $("#updated").textContent = d.updated ? `${d.live ? "Updated" : "Last recorded"} ${d.updated}` : "";
      const compared = d.zones.filter((z) => z.average !== null);
      const now = compared.reduce((s, z) => s + z.count, 0);
      const change = d.average ? Math.round((now / d.average - 1) * 100) : null;
      $("#versus").textContent = change === null ? "-" : `${change > 0 ? "+" : ""}${change}%`;
      $("#usual").textContent = d.average === null ? "Not enough history" : `${now} now, usually ${d.average}`;
      $("#alertcount").textContent = d.alerts.length;
      $("#peak").textContent = d.peaks.length ? `Peak hour: ${d.peaks[0].label}` : "";
      $("#zones").innerHTML = has ? d.zones.map(zoneCard).join("")
        : '<div class="card muted">No AI observations yet. Start detection under Cameras &amp; AI Detection.</div>';
      $("#alerts").innerHTML = d.alerts.map(alertItem).join("") || '<li class="muted">No active alerts.</li>';
      $("#recommendations").innerHTML = d.recommendations.length
        ? d.recommendations.map((r) => `<article class="recommendation priority-${r.priority.toLowerCase()}">
            <div class="row"><h3>${esc(r.title)}</h3><span class="priority-badge ${r.priority.toLowerCase()}">${r.priority} priority</span></div>
            <div class="recommendation-grid"><div><span class="muted small">Affected zone</span><b>${esc(r.affected_zone)}</b></div>
            <div><span class="muted small">Explanation</span><span>${esc(r.explanation)}</span></div>
            <div><span class="muted small">Suggested action</span><b>${esc(r.suggested_action)}</b></div></div>
            <div class="recommendation-footer"><span class="muted small">Generated ${esc(r.updated_at)}</span>
              <label class="status-control small">Status
                <select data-recommendation-status="${r.id}">
                  ${["Pending","In Progress","Completed"].map((s) => `<option${r.status === s ? " selected" : ""}>${s}</option>`).join("")}
                </select></label></div>
          </article>`).join("")
        : '<p class="muted">No active operational recommendations.</p>';
      chart("compare", "bar", d.zones.map((z) => z.zone), [
        bar("Current", d.zones.map((z) => z.count), "#22d3ee"),
        bar("Historical average", d.zones.map((z) => z.average), "#475f8a")]);
      chart("trend", "line", d.trend.labels, [line("People", d.trend.values, "#3b82f6", { fill: true })]);
      $("#surgebox").hidden = dataset.value !== "demo";
      const zoneSelect = $("#surgezone");
      if (zoneSelect.dataset.location !== place.value && dataset.value === "demo") {
        zoneSelect.innerHTML = d.zones.map((z) => `<option value="${z.zone_id}">${esc(z.zone)}</option>`).join("");
        zoneSelect.dataset.location = place.value;
      }
    }
    const refresh = poll(load, 4000);
    bindAcknowledge($("#alerts"), refresh);
    $("#recommendations").addEventListener("change", async (event) => {
      const id = event.target.dataset.recommendationStatus;
      if (!id) return;
      try {
        await api(`/api/admin/recommendations/${id}/status`, {
          method: "PUT", json: { status: event.target.value } });
        toast("Recommendation status updated.");
      } catch (error) { toast(error.message, true); refresh(); }
    });
    $("#surge").addEventListener("click", async () => {
      try { toast((await api("/api/admin/demo/surge", { method: "POST", json: { zone_id: Number($("#surgezone").value) } })).message); }
      catch (error) { toast(error.message, true); }
    });
    return refresh;
  }

  /* ------------------------------------------------------------ analytics */
  function analytics() {
    const zone = $("#zone");
    async function load() {
      const d = await api(`/api/admin/analytics?${query()}&zone=${zone.value}`);
      modeBanner(null);
      if (dataset.value === "ai") $("#mode").textContent = "ACTUAL AI DATA only. Charts stay empty until detection has recorded counts.";
      if (zone.dataset.location !== place.value) {
        zone.innerHTML = '<option value="">All zones</option>' + d.zones.map((z) => `<option value="${z.id}">${esc(z.name)}</option>`).join("");
        zone.dataset.location = place.value;
      }
      $("#export").href = `/api/admin/export.csv?${query()}`;
      chart("trend", "line", d.trend.labels, [line("People", d.trend.values, "#3b82f6", { fill: true })]);
      chart("expected", "line", d.profile.labels, [
        line("28-day average", d.profile.average, "#475f8a"),
        line(`Expected (${d.profile.weekday})`, d.profile.expected, "#f5b30b", { borderDash: [6, 4] }),
        line("Today", d.profile.today, "#22d3ee")]);
      chart("daily", "bar", d.daily.labels, [bar("Average", d.daily.average, "#3b82f6"), bar("Peak hour", d.daily.peak, "#22d3ee")]);
      chart("weekly", "bar", d.weekly.labels, [bar("Last week", d.weekly.last_week, "#475f8a"), bar("This week", d.weekly.this_week, "#22d3ee")]);
      $("#peaks").innerHTML = peakItems(d.peaks);
      $("#unusual").innerHTML = d.unusual.map((u) =>
        `<tr><td>${u.day}</td><td>${u.hour}</td><td>${esc(u.zone)}</td><td>${u.count}</td><td>${u.usual}</td><td class="red">+${u.increase}%</td></tr>`).join("")
        || '<tr><td colspan="6" class="muted">No unusual increases found.</td></tr>';
    }
    const refresh = poll(load, 30000);
    zone.addEventListener("change", refresh);
    return refresh;
  }

  /* ------------------------------------------------------------ alerts */
  function alertsPage() {
    async function load() {
      const rows = await api(`/api/admin/alerts?${query()}&state=${$("#state").value}`);
      modeBanner(null);
      if (dataset.value === "ai") $("#mode").textContent = "Alerts raised from actual AI detection.";
      $("#rows").innerHTML = rows.map((a) => `<tr>
        <td><span class="badge ${a.severity}">${a.severity}</span></td><td>${esc(a.zone)}</td><td>${a.crowd_count} / ${a.capacity}</td>
        <td class="small">${a.created_at}${a.resolved_at ? `<br><span class="muted">to ${a.resolved_at}</span>` : ""}</td>
        <td>${esc(a.description)}</td>
        <td>${a.resolved_at ? '<span class="muted">Resolved</span>' : "Active"}<br>${a.acknowledged ? '<span class="muted small">Acknowledged</span>' : `<button class="btn sm" data-ack="${a.id}">Acknowledge</button>`}</td></tr>`).join("")
        || '<tr><td colspan="6" class="muted">No alerts.</td></tr>';
    }
    const refresh = poll(load, 5000);
    $("#state").addEventListener("change", refresh);
    bindAcknowledge($("#rows"), refresh);
    return refresh;
  }

  /* ------------------------------------------------------------ zones */
  function zonesPage() {
    async function load() {
      const zones = await api(`/api/admin/zones?${query()}`);
      $("#rows").innerHTML = zones.map((z) => `<tr data-id="${z.id}">
        <td><input class="name" value="${esc(z.name)}" maxlength="40" aria-label="Zone name"></td>
        <td><input class="cap" type="number" min="1" max="100000" value="${z.capacity}" aria-label="Capacity"></td>
        <td><div class="actions"><button class="btn sm primary" data-do="save">Save</button><button class="btn sm danger" data-do="delete">Delete</button></div></td></tr>`).join("");
    }
    const refresh = () => load().catch((error) => toast(error.message, true));
    $("#rows").addEventListener("click", async (event) => {
      const action = event.target.dataset.do;
      if (!action) return;
      const row = event.target.closest("tr"), url = `/api/admin/zones/${row.dataset.id}`;
      try {
        if (action === "save") {
          await api(url, { method: "PUT", json: { name: row.querySelector(".name").value, capacity: Number(row.querySelector(".cap").value) } });
          toast("Zone saved.");
        } else {
          if (!confirm("Delete this zone and its history?")) return;
          await api(url, { method: "DELETE" });
          toast("Zone deleted.");
        }
        refresh();
      } catch (error) { toast(error.message, true); }
    });
    $("#addzone").addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.target;
      try {
        await api("/api/admin/zones", { method: "POST", json: { location_id: Number(place.value), name: form.elements.name.value, capacity: Number(form.elements.capacity.value) } });
        form.reset(); toast("Zone added."); refresh();
      } catch (error) { toast(error.message, true); }
    });
    refresh();
    return refresh;
  }

  /* ------------------------------------------------------------ settings */
  function settingsPage() {
    const form = $("#thresholds");
    api("/api/admin/settings").then((s) => Object.entries(s).forEach(([k, v]) => { if (form.elements[k]) form.elements[k].value = v; }))
      .catch((error) => toast(error.message, true));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, Number(v)]));
      try { await api("/api/admin/settings", { method: "POST", json: values }); toast("Settings saved."); }
      catch (error) { toast(error.message, true); }
    });
    $("#password").addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        await api("/api/admin/password", { method: "POST", json: Object.fromEntries(new FormData(event.target)) });
        event.target.reset(); toast("Password changed.");
      } catch (error) { toast(error.message, true); }
    });
  }

  /* ------------------------------------------------------------ cameras & AI */
  function cameras() {
    let sources = [], zones = [], regions = {}, editing = null, drag = null, listHtml = "";
    const canvas = $("#draw"), context = canvas.getContext("2d"), image = $("#snapshot"), feed = $("#feed");
    const running = (d) => ["starting", "running"].includes(d.state);

    async function load() {
      const d = await api("/api/admin/sources");
      sources = d.sources;
      const ai = $("#ai");
      ai.textContent = d.ai.message;
      ai.className = "banner " + (d.ai.available ? "ai" : "error");
      const det = d.detection;
      const here = sources.filter((s) => String(s.location_id) === place.value);
      const html = here.map((s) => {
        const active = running(det) && det.source_id === s.id;
        const marked = Object.keys(s.regions).length;
        return `<div class="card" style="margin-top:.8rem" data-id="${s.id}">
          <div class="row"><div><b>${esc(s.name)}</b> <span class="muted small">${s.type === "video" ? "Recorded video" : "Webcam " + s.device_index}</span>
          <div class="muted small">${!s.available ? "Footage deleted (privacy). Remove and upload again." : marked ? `${marked} zone region(s) set` : "Step 1: set up zone regions"}</div></div>
          <div class="actions">
            <label class="check small" style="margin:0"><input type="checkbox" class="loop" checked ${s.type === "webcam" ? "disabled" : ""}>Loop</label>
            <label class="check small" style="margin:0"><input type="checkbox" class="publish">Show on public dashboard</label>
            <button class="btn sm" data-do="edit" ${!s.available || active ? "disabled" : ""}>Zone regions</button>
            <button class="btn sm primary" data-do="start" ${!s.available || !marked || running(det) || !d.ai.available ? "disabled" : ""}>Start detection</button>
            <button class="btn sm danger" data-do="remove">Remove</button>
          </div></div></div>`;
      }).join("") || '<p class="muted">No sources yet. Upload a video or add a webcam above.</p>';
      if (html !== listHtml) {      // re-render only on change, keeping checkbox choices
        const ticked = [...document.querySelectorAll("#sources [data-id]")].map((c) =>
          [c.dataset.id, c.querySelector(".loop").checked, c.querySelector(".publish").checked]);
        $("#sources").innerHTML = html;
        listHtml = html;
        for (const [id, loop, publish] of ticked) {
          const card = $(`#sources [data-id="${id}"]`);
          if (card) { card.querySelector(".loop").checked = loop; card.querySelector(".publish").checked = publish; }
        }
      }

      $("#livebox").hidden = !running(det);
      if (running(det)) {
        $("#livename").textContent = `${det.source} (${det.location})`;
        $("#livestats").textContent = det.state === "starting" ? "Loading the model..."
          : `${det.detected} people in frame, ${det.outside} outside marked zones | ${det.fps} analysed frames/s | ${det.tracking ? "ByteTrack tracking" : "detection only"}`;
        if (det.state === "running" && !feed.getAttribute("src")) feed.src = `/api/admin/detection/stream?t=${Date.now()}`;
      } else {
        feed.removeAttribute("src");
        if (det.state === "error") { ai.textContent = `Detection failed: ${det.error}`; ai.className = "banner error"; }
        if (det.state === "finished") ai.textContent = "Video analysis finished. The footage has been deleted.";
      }
    }
    const refresh = poll(load, 2000);

    const redraw = () => {
      context.clearRect(0, 0, canvas.width, canvas.height);
      const boxes = Object.entries(regions);
      if (drag) boxes.push([$("#regionzone").value, drag.box]);
      context.lineWidth = 3; context.font = "600 18px sans-serif";
      for (const [id, [x1, y1, x2, y2]] of boxes) {
        const [x, y, w, h] = [x1 * canvas.width, y1 * canvas.height, (x2 - x1) * canvas.width, (y2 - y1) * canvas.height];
        context.fillStyle = "#22d3ee22"; context.fillRect(x, y, w, h);
        context.strokeStyle = "#22d3ee"; context.strokeRect(x, y, w, h);
        context.fillStyle = "#fff"; context.fillText(zones.find((z) => String(z.id) === id)?.name || "", x + 8, y + 24);
      }
    };
    const point = (event) => {
      const r = canvas.getBoundingClientRect();
      const clamp = (v) => Math.min(1, Math.max(0, v));
      return [clamp((event.clientX - r.left) / r.width), clamp((event.clientY - r.top) / r.height)];
    };
    canvas.addEventListener("pointerdown", (e) => { canvas.setPointerCapture(e.pointerId); const p = point(e); drag = { start: p, box: [...p, ...p] }; });
    canvas.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const [x, y] = point(e), [sx, sy] = drag.start;
      drag.box = [Math.min(x, sx), Math.min(y, sy), Math.max(x, sx), Math.max(y, sy)];
      redraw();
    });
    canvas.addEventListener("pointerup", () => {
      if (!drag) return;
      const b = drag.box;
      if (b[2] - b[0] > .02 && b[3] - b[1] > .02) regions[$("#regionzone").value] = b;
      drag = null; redraw();
    });

    async function openEditor(source) {
      zones = await api(`/api/admin/zones?location=${source.location_id}`);
      fillSelect($("#regionzone"), zones);
      editing = source;
      regions = structuredClone(source.regions);
      $("#editorname").textContent = source.name;
      $("#editor").hidden = false;
      image.onload = () => { canvas.width = image.naturalWidth; canvas.height = image.naturalHeight; redraw(); };
      image.onerror = () => { toast("Could not read a frame from this source.", true); $("#editor").hidden = true; };
      image.src = `/api/admin/sources/${source.id}/snapshot?t=${Date.now()}`;
      $("#editor").scrollIntoView({ behavior: "smooth" });
    }
    $("#closeeditor").addEventListener("click", () => ($("#editor").hidden = true));
    $("#clearregions").addEventListener("click", () => { regions = {}; redraw(); });
    $("#fullframe").addEventListener("click", () => { regions = { [$("#regionzone").value]: [0, 0, 1, 1] }; redraw(); });
    $("#gridlayout").addEventListener("click", () => {
      const columns = Math.ceil(Math.sqrt(zones.length)), rows = Math.ceil(zones.length / columns);
      regions = Object.fromEntries(zones.map((z, i) => [z.id,
        [(i % columns) / columns, Math.floor(i / columns) / rows, (i % columns + 1) / columns, (Math.floor(i / columns) + 1) / rows]]));
      redraw();
    });
    $("#saveregions").addEventListener("click", async () => {
      try {
        await api(`/api/admin/sources/${editing.id}/regions`, { method: "POST", json: { regions } });
        toast("Regions saved. You can start detection now.");
        $("#editor").hidden = true; refresh();
      } catch (error) { toast(error.message, true); }
    });

    $("#sources").addEventListener("click", async (event) => {
      const action = event.target.dataset.do;
      if (!action) return;
      const card = event.target.closest("[data-id]");
      const source = sources.find((s) => String(s.id) === card.dataset.id);
      try {
        if (action === "edit") return await openEditor(source);
        if (action === "start") {
          event.target.disabled = true;
          await api(`/api/admin/sources/${source.id}/start`, { method: "POST", json: {
            loop: card.querySelector(".loop").checked, publish: card.querySelector(".publish").checked } });
          toast("Detection starting. The first frame can take a few seconds.");
        } else {
          if (!confirm("Remove this source and delete its footage?")) return;
          await api(`/api/admin/sources/${source.id}`, { method: "DELETE" });
          $("#editor").hidden = true;
        }
      } catch (error) { toast(error.message, true); listHtml = ""; }
      refresh();
    });
    $("#stop").addEventListener("click", async () => {
      try { feed.removeAttribute("src"); await api("/api/admin/detection/stop", { method: "POST", json: {} }); toast("Detection stopped."); }
      catch (error) { toast(error.message, true); }
      refresh();
    });
    $("#upload").addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = event.target, button = form.querySelector("button"), data = new FormData(form);
      data.append("location_id", place.value);
      button.disabled = true; $("#progress").textContent = "Uploading...";
      try { await api("/api/admin/sources/upload", { method: "POST", form: data }); form.reset(); toast("Uploaded. Now set up its zone regions."); refresh(); }
      catch (error) { toast(error.message, true); }
      button.disabled = false; $("#progress").textContent = "";
    });
    $("#webcam").addEventListener("submit", async (event) => {
      event.preventDefault();
      const f = event.target.elements;
      try {
        await api("/api/admin/sources/webcam", { method: "POST", json: { name: f.name.value, device_index: Number(f.device_index.value), location_id: Number(place.value) } });
        toast("Webcam added."); refresh();
      } catch (error) { toast(error.message, true); }
    });
    return () => { $("#editor").hidden = true; refresh(); };
  }

  const pages = { overview, analytics, alerts: alertsPage, zones: zonesPage, settings: settingsPage, cameras };
  (async function () {
    if (place) {
      try { fillSelect(place, await api("/api/admin/locations"), remember.get("cs-location")); }
      catch (error) { toast(error.message, true); return; }
    }
    if (dataset && remember.get("cs-dataset")) dataset.value = remember.get("cs-dataset");
    const refresh = pages[page]();
    place?.addEventListener("change", () => { remember.set("cs-location", place.value); refresh(); });
    dataset?.addEventListener("change", () => { remember.set("cs-dataset", dataset.value); refresh(); });
  })();
})();
