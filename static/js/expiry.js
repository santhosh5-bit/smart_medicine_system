/* ==========================================================================
   expiry.js - Expiry Monitoring page
   Windows, expiry risk per batch, FEFO queue and write-off of expired stock.
   Uses the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var state = { windowKey: "", items: [], summary: null };

  function alpha(color, a) {
    var c = (color || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(c)) {
      return "rgba(" + parseInt(c.slice(1, 3), 16) + "," + parseInt(c.slice(3, 5), 16) + "," +
        parseInt(c.slice(5, 7), 16) + "," + a + ")";
    }
    return c;
  }

  /* ----------------------------- Summary and charts --------------------- */
  function renderSummary() {
    var s = state.summary, w = s.windows;
    App.qs("#summaryCards").innerHTML = [
      App.statCard({ label: "Expired", value: App.num(w.expired.units) + " units", icon: "expiry", tone: "danger",
        meta: w.expired.batches + " batch(es), " + App.moneyShort(w.expired.value) + " to write off" }),
      App.statCard({ label: "Within 30 days", value: App.num(w.within_30.medicines) + " medicines", icon: "alert", tone: "danger",
        meta: App.num(w.within_30.units) + " units, " + App.moneyShort(w.within_30.value) }),
      App.statCard({ label: "Within 60 days", value: App.num(w.within_60.medicines) + " medicines", icon: "alert", tone: "warning",
        meta: App.num(w.within_60.units) + " units, " + App.moneyShort(w.within_60.value) }),
      App.statCard({ label: "Within 90 days", value: App.num(w.within_90.medicines) + " medicines", icon: "info", tone: "info",
        meta: App.num(w.within_90.units) + " units, " + App.moneyShort(w.within_90.value) }),
      App.statCard({ label: "Value at risk", value: App.moneyShort(s.value_at_risk), icon: "analytics", tone: "critical",
        meta: App.num(s.units_at_risk) + " units expected to stay unsold" })
    ].join("");
  }

  function renderCharts() {
    var s = state.summary, w = s.windows;
    var primary = App.cssVar("--primary");

    App.chart("windowChart", {
      type: "bar",
      data: {
        labels: ["Within 30 days", "Within 60 days", "Within 90 days"],
        datasets: [{ label: "Units in stock", data: [w.within_30.units, w.within_60.units, w.within_90.units],
          backgroundColor: alpha(primary, 0.75), borderRadius: 6 }]
      },
      options: {
        plugins: { legend: { display: false } },
        scales: { x: { grid: { display: false } }, y: { beginAtZero: true } }
      }
    });

    var rc = s.risk_counts;
    App.chart("levelChart", {
      type: "doughnut",
      data: {
        labels: ["Expired", "High", "Medium", "Low", "Safe"],
        datasets: [{
          data: [rc.expired, rc.high, rc.medium, rc.low, rc.safe],
          backgroundColor: [App.cssVar("--critical"), App.cssVar("--danger"), App.cssVar("--warning"), App.cssVar("--info"), App.cssVar("--success")],
          borderColor: App.cssVar("--card-bg"), borderWidth: 3
        }]
      },
      options: { cutout: "62%", plugins: { legend: { position: "right" } } }
    });
  }

  /* ----------------------------- Table ---------------------------------- */
  function renderTable() {
    var body = App.qs("#batchBody");
    var rows = state.items;
    App.qs("#countNote").textContent = rows.length + " batch" + (rows.length === 1 ? "" : "es") + " shown.";

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="11" class="table-empty">No batches match your filters.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (r) {
      var expired = r.risk_level === "EXPIRED";
      var rowClass = expired ? ' class="row-danger"' : (r.risk_level === "HIGH" ? ' class="row-warning"' : "");
      var fefo = r.fefo_rank ? '<div class="cell-sub">FEFO #' + r.fefo_rank + '</div>' : "";
      var writeOff = expired
        ? '<button class="btn btn-danger btn-sm" data-writeoff="' + r.batch_id + '" data-name="' + App.esc(r.medicine_name) +
          '" data-batch="' + App.esc(r.batch_number) + '" data-qty="' + r.quantity + '">Write off</button>' : "";
      return '<tr' + rowClass + '>' +
        '<td><div class="cell-main">' + App.esc(r.medicine_name) + '</div><div class="cell-sub">' + App.esc(r.medicine_code) + '</div></td>' +
        '<td>' + App.esc(r.batch_number) + fefo + '</td>' +
        '<td>' + App.date(r.expiry_date) + '<div class="cell-sub">' +
          (expired ? "expired " + App.daysText(r.days_to_expiry) : "in " + App.daysText(r.days_to_expiry)) + '</div></td>' +
        '<td class="num">' + App.num(r.quantity) + '</td>' +
        '<td class="num">' + App.num(r.daily_demand, 1) + '</td>' +
        '<td class="num">' + App.num(r.expected_sales, 0) + '</td>' +
        '<td class="num"><strong>' + App.num(r.at_risk_units) + '</strong><div class="cell-sub">' + App.num(r.at_risk_pct, 0) + '%</div></td>' +
        '<td class="num">' + App.money(r.value_at_risk) + '</td>' +
        '<td>' + App.riskBadge(r.risk_level) + '</td>' +
        '<td class="cell-sub" style="min-width:170px">' + App.esc(r.action) + '</td>' +
        '<td><div class="row-actions">' +
          '<button class="btn btn-ghost btn-icon" data-fefo="' + r.medicine_id + '" title="FEFO queue">' + App.icon("eye") + '</button>' +
          writeOff + '</div></td></tr>';
    }).join("");
  }

  /* ----------------------------- Loading -------------------------------- */
  function load() {
    var params = {
      window: state.windowKey,
      level: App.qs("#levelFilter").value,
      search: App.qs("#searchInput").value.trim()
    };
    return App.api.get("/api/expiry", params).then(function (result) {
      state.items = result.items;
      state.summary = result.summary;
      renderSummary();
      renderCharts();
      renderTable();
      App.qs("#writeOffAllBtn").disabled = result.summary.windows.expired.batches === 0;
    }).catch(function (e) {
      App.toast(e.message, "error");
      App.qs("#batchBody").innerHTML = '<tr><td colspan="11" class="table-empty">' + App.esc(e.message) + '</td></tr>';
    });
  }

  /* ----------------------------- FEFO queue ----------------------------- */
  function showFefo(medicineId) {
    var inst = App.modal({ title: "FEFO queue", size: "lg", body: "", buttons: [{ label: "Close", className: "btn-secondary" }] });
    App.loading(inst.body);
    App.api.get("/api/expiry/fefo/" + medicineId).then(function (q) {
      App.qs(".modal-title", inst.el).textContent = "FEFO queue: " + q.medicine_name;
      var queue = q.queue.map(function (r) {
        return '<tr><td class="num"><strong>#' + r.fefo_rank + '</strong></td><td class="cell-main">' + App.esc(r.batch_number) + '</td>' +
          '<td>' + App.date(r.expiry_date) + '<div class="cell-sub">in ' + App.daysText(r.days_to_expiry) + '</div></td>' +
          '<td class="num">' + App.num(r.quantity) + '</td><td class="num">' + App.num(r.consumed_before, 0) + '</td>' +
          '<td class="num">' + App.num(r.expected_sales, 0) + '</td><td class="num">' + App.num(r.at_risk_units) + '</td>' +
          '<td>' + App.riskBadge(r.risk_level) + '</td></tr>';
      }).join("");
      var expired = q.expired.map(function (r) {
        return '<tr class="row-danger"><td class="num">&mdash;</td><td class="cell-main">' + App.esc(r.batch_number) + '</td>' +
          '<td>' + App.date(r.expiry_date) + '<div class="cell-sub">expired ' + App.daysText(r.days_to_expiry) + '</div></td>' +
          '<td class="num">' + App.num(r.quantity) + '</td><td class="num">&mdash;</td><td class="num">0</td>' +
          '<td class="num">' + App.num(r.at_risk_units) + '</td><td>' + App.riskBadge("EXPIRED") + '</td></tr>';
      }).join("");
      inst.body.innerHTML =
        '<p class="text-muted" style="margin-top:0">Expected demand: <strong>' + App.num(q.daily_demand, 1) +
        '</strong> units per day. Batches are sold in this order. Each batch only gets the demand left by the batches before it. Expired batches are never sold.</p>' +
        '<div class="table-wrap"><table class="table"><thead><tr><th class="num">Order</th><th>Batch</th><th>Expiry</th>' +
        '<th class="num">Quantity</th><th class="num">Sold by earlier batches</th><th class="num">Expected to sell</th>' +
        '<th class="num">At risk</th><th>Risk</th></tr></thead><tbody>' +
        (queue + expired || '<tr><td colspan="8" class="table-empty">No batches with stock.</td></tr>') + '</tbody></table></div>';
    }).catch(function (e) {
      inst.body.innerHTML = '<div class="notice notice-danger">' + App.esc(e.message) + '</div>';
    });
  }

  /* ----------------------------- Write-off ------------------------------ */
  function writeOffOne(btn) {
    var id = btn.getAttribute("data-writeoff");
    App.confirm({
      title: "Write off batch?",
      message: "Remove all " + btn.getAttribute("data-qty") + " units of " + btn.getAttribute("data-name") +
        " (batch " + btn.getAttribute("data-batch") + ") from stock? This is recorded as an expired stock movement.",
      confirmText: "Write off", danger: true
    }).then(function (yes) {
      if (!yes) return;
      App.api.post("/api/expiry/write-off/" + id).then(function (r) {
        App.toast(App.num(r.written_off) + " expired units written off.", "success");
        return load();
      }).catch(function (e) { App.toast(e.message, "error"); });
    });
  }

  function writeOffAll() {
    var w = state.summary.windows.expired;
    if (!w.batches) { App.toast("There is no expired stock to write off.", "info"); return; }
    App.confirm({
      title: "Write off all expired stock?",
      message: "Remove " + App.num(w.units) + " expired units in " + w.batches + " batch(es), worth " + App.money(w.value) +
        ", from stock? This is recorded as expired stock movements.",
      confirmText: "Write off all", danger: true
    }).then(function (yes) {
      if (!yes) return;
      App.api.post("/api/expiry/write-off-all").then(function (r) {
        App.toast(r.batches + " batch(es), " + App.num(r.units) + " units written off.", "success");
        return load();
      }).catch(function (e) { App.toast(e.message, "error"); });
    });
  }

  /* ----------------------------- Events --------------------------------- */
  App.qsa("#windowSwitch button").forEach(function (b) {
    b.addEventListener("click", function () {
      state.windowKey = b.getAttribute("data-window");
      App.qsa("#windowSwitch button").forEach(function (x) { x.classList.toggle("active", x === b); });
      load();
    });
  });
  App.qs("#searchInput").addEventListener("input", App.debounce(load, 300));
  App.qs("#levelFilter").addEventListener("change", load);
  App.qs("#clearFilters").addEventListener("click", function () {
    App.qs("#searchInput").value = "";
    App.qs("#levelFilter").value = "";
    state.windowKey = "";
    App.qsa("#windowSwitch button").forEach(function (x) { x.classList.toggle("active", x.getAttribute("data-window") === ""); });
    load();
  });
  App.qs("#batchBody").addEventListener("click", function (event) {
    var fefo = event.target.closest("[data-fefo]");
    var off = event.target.closest("[data-writeoff]");
    if (fefo) showFefo(fefo.getAttribute("data-fefo"));
    if (off) writeOffOne(off);
  });
  App.qs("#writeOffAllBtn").addEventListener("click", writeOffAll);
  App.onThemeChange(function () { if (state.summary) renderCharts(); });

  /* ----------------------------- Start ---------------------------------- */
  App.qs("#batchBody").innerHTML = '<tr><td colspan="11" class="table-empty"><span class="spinner"></span></td></tr>';
  load();
})();