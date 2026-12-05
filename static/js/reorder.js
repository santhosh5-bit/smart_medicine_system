/* ==========================================================================
   reorder.js - Smart Reorder page
   Recommendations, purchase orders by supplier and the calculation popup.
   Uses the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var state = { items: [], orders: [], summary: null };

  function alpha(color, a) {
    var c = (color || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(c)) {
      return "rgba(" + parseInt(c.slice(1, 3), 16) + "," + parseInt(c.slice(3, 5), 16) + "," +
        parseInt(c.slice(5, 7), 16) + "," + a + ")";
    }
    return c;
  }

  function settings() {
    return { review_days: App.qs("#reviewSelect").value, service_z: App.qs("#zSelect").value };
  }

  /* ----------------------------- Summary -------------------------------- */
  function renderSummary() {
    var s = state.summary, p = s.by_priority;
    App.qs("#summaryCards").innerHTML = [
      App.statCard({ label: "Medicines to order", value: App.num(s.needs_reorder), icon: "reorder", tone: "critical",
        meta: "of " + s.total + " medicines" }),
      App.statCard({ label: "Critical", value: App.num(p.critical), icon: "alert", tone: "danger",
        meta: "Run out before delivery" }),
      App.statCard({ label: "High / medium", value: p.high + " / " + p.medium, icon: "alert", tone: "warning",
        meta: p.low + " low priority" }),
      App.statCard({ label: "Units to order", value: App.num(s.total_units), icon: "inventory", tone: "info",
        meta: s.suppliers + " supplier(s)" }),
      App.statCard({ label: "Estimated cost", value: App.moneyShort(s.total_cost), icon: "analytics", tone: "success",
        meta: "At latest purchase prices" })
    ].join("");

    function box(label, value, cls, note) {
      return '<div class="compare-box ' + cls + '"><div class="stat-label">' + App.esc(label) + '</div><div class="big">' +
        App.num(value) + '</div><div class="form-hint">' + App.esc(note) + '</div></div>';
    }
    App.qs("#compareBoxes").innerHTML =
      box("Threshold alerts", s.threshold_alerts, "", "Stock at or below the fixed reorder level") +
      box("Shortages missed by threshold", s.missed_by_threshold, "warn", "Stock looked fine, but demand will use it up") +
      box("False alarms avoided", s.false_alarms_avoided, "good", "Threshold warned, but stock will last");
    App.qs("#compareNote").textContent =
      "The smart method orders " + s.missed_by_threshold + " medicine(s) the fixed threshold would have ignored and skips " +
      s.false_alarms_avoided + " unnecessary order(s).";
  }

  /* ----------------------------- Chart ---------------------------------- */
  function renderChart() {
    var rows = state.items.filter(function (r) { return r.needs_reorder; }).slice(0, 10);
    var box = App.qs("#stockChart").parentNode;
    if (!rows.length) {
      var existing = Chart.getChart(App.qs("#stockChart"));
      if (existing) existing.destroy();
      return;
    }
    App.chart("stockChart", {
      type: "bar",
      data: {
        labels: rows.map(function (r) { return r.name; }),
        datasets: [
          { label: "Current stock", data: rows.map(function (r) { return r.sellable_stock; }),
            backgroundColor: alpha(App.cssVar("--danger"), 0.8), borderRadius: 4 },
          { label: "Reorder point", data: rows.map(function (r) { return r.reorder_point; }),
            backgroundColor: alpha(App.cssVar("--chart-3"), 0.85), borderRadius: 4 },
          { label: "Order up to", data: rows.map(function (r) { return r.order_up_to; }),
            backgroundColor: alpha(App.cssVar("--primary"), 0.75), borderRadius: 4 }
        ]
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: { x: { grid: { display: false } }, y: { beginAtZero: true, title: { display: true, text: "Units" } } }
      }
    });
  }

  /* ----------------------------- Purchase orders ------------------------ */
  function renderOrders() {
    var box = App.qs("#orderCards");
    if (!state.orders.length) {
      App.empty(box, "No orders are needed right now. Stock is sufficient.", "check");
      return;
    }
    box.innerHTML = state.orders.map(function (g, index) {
      var rows = g.items.map(function (i) {
        return '<tr><td><div class="cell-main">' + App.esc(i.name) + '</div><div class="cell-sub">order by ' + App.date(i.order_by_date) + '</div></td>' +
          '<td class="num">' + App.num(i.recommended_qty) + '</td><td class="num">' + App.money(i.estimated_cost) + '</td>' +
          '<td>' + App.riskBadge(i.priority) + '</td></tr>';
      }).join("");
      return '<div class="card card-hover" style="box-shadow:none"><div class="card-header">' +
        '<div><h3 class="card-title">' + App.esc(g.supplier_name) + '</h3>' +
        '<div class="card-sub">Lead time ' + g.lead_time_days + ' days &middot; ' + g.total_items + ' item(s) &middot; ' + App.num(g.total_units) + ' units</div></div>' +
        App.riskBadge(g.most_urgent) + '</div>' +
        '<div class="card-body flush"><div class="table-wrap"><table class="table"><thead><tr><th>Medicine</th><th class="num">Qty</th><th class="num">Cost</th><th>Priority</th></tr></thead><tbody>' +
        rows + '</tbody></table></div></div>' +
        '<div class="card-body flex-between"><div><span class="text-muted">Total</span> <strong style="font-size:17px">' + App.money(g.total_cost) + '</strong></div>' +
        '<button class="btn btn-secondary btn-sm" data-order="' + index + '">' + App.icon("printer") + ' View / print order</button></div></div>';
    }).join("");
  }

  function showOrder(index) {
    var g = state.orders[index];
    if (!g) return;
    var today = new Date().toISOString().slice(0, 10);
    var rows = g.items.map(function (i) {
      return '<tr><td class="cell-main">' + App.esc(i.name) + '</td><td>' + App.esc(i.unit) + '</td>' +
        '<td class="num">' + App.num(i.sellable_stock) + '</td><td class="num">' + App.num(i.recommended_qty) + '</td>' +
        '<td class="num">' + App.money(i.unit_cost) + '</td><td class="num">' + App.money(i.estimated_cost) + '</td></tr>';
    }).join("");
    App.modal({
      title: "Purchase order", size: "lg",
      body: '<div class="invoice"><div class="invoice-head"><h3>Purchase order</h3><div>Date: ' + App.date(today) + '</div></div>' +
        '<div class="invoice-meta"><div><strong>Supplier:</strong> ' + App.esc(g.supplier_name) + '</div>' +
        '<div><strong>Expected delivery:</strong> within ' + g.lead_time_days + ' days</div></div>' +
        '<div class="table-wrap"><table class="table"><thead><tr><th>Medicine</th><th>Unit</th><th class="num">In stock</th>' +
        '<th class="num">Order qty</th><th class="num">Unit cost</th><th class="num">Amount</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
        '<div class="bill-totals" style="margin-top:12px"><div class="total-row"><span>Total units</span><span>' + App.num(g.total_units) + '</span></div>' +
        '<div class="total-row grand"><span>Estimated total</span><span>' + App.money(g.total_cost) + '</span></div></div></div>',
      buttons: [
        { label: "Close", className: "btn-secondary" },
        { label: "Print", className: "btn-primary", close: false, onClick: function () { window.print(); return false; } }
      ]
    });
  }

  /* ----------------------------- Table ---------------------------------- */
  function renderTable() {
    var body = App.qs("#reorderBody");
    var rows = state.items;
    App.qs("#countNote").textContent = rows.length + " medicine" + (rows.length === 1 ? "" : "s") + " shown.";
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="12" class="table-empty">No medicines match your filters.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (r) {
      var orderBy = r.needs_reorder
        ? '<div class="cell-main">' + App.date(r.order_by_date) + '</div><div class="cell-sub">arrives ' + App.date(r.expected_delivery) + '</div>'
        : '<span class="text-muted">&mdash;</span>';
      var qty = r.needs_reorder
        ? '<strong class="text-primary">' + App.num(r.recommended_qty) + '</strong>'
        : '<span class="text-muted">0</span>';
      var rowClass = r.priority === "CRITICAL" ? ' class="row-danger"' : (r.priority === "HIGH" ? ' class="row-warning"' : "");
      return '<tr' + rowClass + '><td><div class="cell-main">' + App.esc(r.name) + '</div><div class="cell-sub">' + App.esc(r.reason) + '</div></td>' +
        '<td>' + App.esc(r.supplier_name || "\u2014") + '<div class="cell-sub">' + r.lead_time_days + ' days</div></td>' +
        '<td class="num">' + App.num(r.sellable_stock) + '</td><td class="num">' + App.num(r.safety_stock) + '</td>' +
        '<td class="num">' + App.num(r.reorder_point) + '</td><td class="num">' + App.num(r.order_up_to) + '</td>' +
        '<td class="num">' + qty + '</td><td class="num">' + (r.needs_reorder ? App.money(r.estimated_cost) : "\u2014") + '</td>' +
        '<td>' + orderBy + '</td><td>' + App.riskBadge(r.priority) + '</td><td>' + App.stockBadge(r.threshold_status) + '</td>' +
        '<td><div class="row-actions"><button class="btn btn-ghost btn-icon" data-detail="' + r.medicine_id + '" title="Show calculation">' + App.icon("eye") + '</button></div></td></tr>';
    }).join("");
  }

  /* ----------------------------- Calculation popup ---------------------- */
  function showDetail(id) {
    var s = settings();
    var inst = App.modal({ title: "Calculation", body: "", buttons: [{ label: "Close", className: "btn-secondary" }] });
    App.loading(inst.body);
    App.api.get("/api/reorder/" + id, s).then(function (d) {
      App.qs(".modal-title", inst.el).textContent = "Calculation: " + d.name;
      inst.body.innerHTML =
        '<div class="flex gap-12" style="flex-wrap:wrap;margin-bottom:14px">' + App.riskBadge(d.priority) + App.stockBadge(d.threshold_status) +
        '<span class="text-muted">Supplier: ' + App.esc(d.supplier_name || "none") + ' (' + d.lead_time_days + ' days)</span></div>' +
        '<ol class="calc-steps">' + d.calculation.map(function (line) { return '<li>' + App.esc(line) + '</li>'; }).join("") + '</ol>' +
        '<div class="notice" style="margin-top:14px"><strong>Decision:</strong> ' + App.esc(d.reason) +
        (d.needs_reorder ? '. Order <strong>' + App.num(d.recommended_qty) + '</strong> ' + App.esc(d.unit) + '(s) by ' + App.date(d.order_by_date) +
          ' (about ' + App.money(d.estimated_cost) + ').' : '.') + '</div>' +
        '<p class="form-hint" style="margin:12px 0 0">Service level Z = ' + d.service_z + ', cover period = ' + d.review_days +
        ' days, demand variability (standard deviation) = ' + App.num(d.demand_std, 2) + ' units per day.</p>';
    }).catch(function (e) {
      inst.body.innerHTML = '<div class="notice notice-danger">' + App.esc(e.message) + '</div>';
    });
  }

  /* ----------------------------- Loading -------------------------------- */
  function loadTable() {
    var s = settings();
    return App.api.get("/api/reorder", {
      review_days: s.review_days, service_z: s.service_z,
      priority: App.qs("#priorityFilter").value,
      only_needed: App.qs("#onlyNeeded").checked ? "true" : "",
      search: App.qs("#searchInput").value.trim()
    }).then(function (result) {
      state.items = result.items;
      state.summary = result.summary;
      renderSummary();
      renderChart();
      renderTable();
    }).catch(function (e) {
      App.toast(e.message, "error");
      App.qs("#reorderBody").innerHTML = '<tr><td colspan="12" class="table-empty">' + App.esc(e.message) + '</td></tr>';
    });
  }

  function loadOrders() {
    return App.api.get("/api/reorder/orders", settings()).then(function (rows) {
      state.orders = rows;
      renderOrders();
    }).catch(function (e) { App.toast(e.message, "error"); });
  }

  function loadAll() { return Promise.all([loadTable(), loadOrders()]); }

  /* ----------------------------- Events --------------------------------- */
  App.qs("#reviewSelect").addEventListener("change", loadAll);
  App.qs("#zSelect").addEventListener("change", loadAll);
  App.qs("#searchInput").addEventListener("input", App.debounce(loadTable, 300));
  App.qs("#priorityFilter").addEventListener("change", loadTable);
  App.qs("#onlyNeeded").addEventListener("change", loadTable);
  App.qs("#clearFilters").addEventListener("click", function () {
    App.qs("#searchInput").value = "";
    App.qs("#priorityFilter").value = "";
    App.qs("#onlyNeeded").checked = false;
    loadTable();
  });
  App.qs("#reorderBody").addEventListener("click", function (event) {
    var btn = event.target.closest("[data-detail]");
    if (btn) showDetail(btn.getAttribute("data-detail"));
  });
  App.qs("#orderCards").addEventListener("click", function (event) {
    var btn = event.target.closest("[data-order]");
    if (btn) showOrder(Number(btn.getAttribute("data-order")));
  });
  App.onThemeChange(function () { if (state.summary) renderChart(); });

  /* ----------------------------- Start ---------------------------------- */
  App.qs("#reorderBody").innerHTML = '<tr><td colspan="12" class="table-empty"><span class="spinner"></span></td></tr>';
  App.qs("#orderCards").innerHTML = '<div class="loading-box"><span class="spinner"></span></div>';
  loadAll();
})();