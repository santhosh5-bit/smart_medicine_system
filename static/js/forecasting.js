/* ==========================================================================
   forecasting.js - Demand Forecasting page
   Table, per-medicine charts and the threshold vs forecast comparison.
   Uses the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var METHOD_TEXT = {
    moving_average: "Moving average: daily demand = average of the last 7 days. Simple and stable, but it cannot see a rising or falling trend.",
    linear_regression: "Linear regression: a straight line is fitted to the daily sales and continued forward. It follows trends, but can be pulled around by noisy data.",
    combined: "Combined: the average of the moving average and linear regression forecasts. This reduces the weakness of each method."
  };
  var METHOD_NAME = { moving_average: "Moving average", linear_regression: "Linear regression", combined: "Combined" };

  var state = {
    method: "combined",
    history: 90,
    items: [],
    selected: null,       // medicine_id shown in the charts
    detail: null,
    detailToken: 0
  };

  function alpha(color, a) {
    var c = (color || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(c)) {
      return "rgba(" + parseInt(c.slice(1, 3), 16) + "," + parseInt(c.slice(3, 5), 16) + "," +
        parseInt(c.slice(5, 7), 16) + "," + a + ")";
    }
    return c;
  }

  function findItem(id) {
    for (var i = 0; i < state.items.length; i++) if (state.items[i].medicine_id === Number(id)) return state.items[i];
    return null;
  }

  /* ----------------------------- Summary -------------------------------- */
  function renderSummary(s) {
    App.qs("#summaryCards").innerHTML = [
      App.statCard({ label: "High risk", value: App.num(s.high), icon: "alert", tone: "danger", meta: "Score 70 or more" }),
      App.statCard({ label: "Medium risk", value: App.num(s.medium), icon: "alert", tone: "warning", meta: "Score 40 to 69" }),
      App.statCard({ label: "Low risk", value: App.num(s.low), icon: "check", tone: "success", meta: "Score below 40" }),
      App.statCard({ label: "Predicted shortages", value: App.num(s.predicted_shortages), icon: "forecasting", tone: "critical",
        meta: "Medium or high risk, of " + s.total })
    ].join("");
  }

  /* ----------------------------- Table ---------------------------------- */
  function coverCell(forecast, covered) {
    return '<td class="num ' + (covered ? "text-success" : "text-danger") + ' fw-600">' + App.num(forecast, 0) + '</td>';
  }

  function renderTable() {
    var body = App.qs("#forecastBody");
    var rows = state.items;
    App.qs("#countNote").textContent = rows.length + " medicine" + (rows.length === 1 ? "" : "s") + " shown. Click a row to see its charts.";

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="10" class="table-empty">No medicines match your filters.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (r) {
      var runsOut = r.stockout_date
        ? '<div class="cell-main">' + App.date(r.stockout_date) + '</div><div class="cell-sub">in ' + App.daysText(r.days_until_stockout) +
          ' &middot; supplier ' + r.lead_time_days + ' days</div>'
        : '<span class="text-muted">Not within 180 days</span>';
      return '<tr data-id="' + r.medicine_id + '" style="cursor:pointer"' +
        (r.medicine_id === state.selected ? ' class="row-warning"' : "") + '>' +
        '<td><div class="cell-main">' + App.esc(r.name) + '</div><div class="cell-sub">' + App.esc(r.category) + '</div></td>' +
        '<td class="num">' + App.num(r.sellable_stock) + '</td>' +
        '<td class="num">' + App.num(r.avg_daily, 1) + '</td>' +
        '<td>' + App.trendBadge(r.trend) + '<div class="cell-sub">' + (r.trend_pct_30 > 0 ? "+" : "") + App.num(r.trend_pct_30, 0) + '% per 30 days</div></td>' +
        coverCell(r.forecast_7, r.covers_7) + coverCell(r.forecast_15, r.covers_15) + coverCell(r.forecast_30, r.covers_30) +
        '<td>' + runsOut + '</td>' +
        '<td>' + App.riskBar(r.risk_score, r.risk_level) + '</td>' +
        '<td>' + App.compareBadge(r.comparison) + '</td></tr>';
    }).join("");
  }

  /* ----------------------------- Charts for one medicine ---------------- */
  function renderMedicineSelect() {
    var select = App.qs("#medicineSelect");
    select.innerHTML = state.items.map(function (r) {
      return '<option value="' + r.medicine_id + '">' + App.esc(r.name) + '</option>';
    }).join("");
    if (state.selected !== null) select.value = String(state.selected);
  }

  function loadDetail() {
    if (state.selected === null) { state.detail = null; renderCharts(); return Promise.resolve(); }
    var token = ++state.detailToken;
    return App.api.get("/api/forecast/" + state.selected, { method: state.method, history_days: state.history })
      .then(function (d) {
        if (token !== state.detailToken) return;
        state.detail = d;
        renderCharts();
      }).catch(function (e) {
        if (token !== state.detailToken) return;
        App.toast(e.message, "error");
      });
  }

  function renderCharts() {
    var d = state.detail;
    if (!d) return;
    var h = d.history, f = d.forecast;
    var nHist = h.dates.length, nFut = f.dates.length;
    var primary = App.cssVar("--primary");
    var c2 = App.cssVar("--chart-2"), c3 = App.cssVar("--chart-3"), c5 = App.cssVar("--chart-5");

    function pad(values, before, after) {
      var out = [], i;
      for (i = 0; i < before; i++) out.push(null);
      for (i = 0; i < values.length; i++) out.push(values[i]);
      for (i = 0; i < after; i++) out.push(null);
      return out;
    }
    function width(name) { return state.method === name ? 3 : 1.5; }

    App.qs("#chartTitle").textContent = "Sales history and forecast: " + d.name;

    App.chart("historyChart", {
      type: "line",
      data: {
        labels: h.dates.concat(f.dates).map(App.shortDate),
        datasets: [
          { label: "Actual sales", data: pad(h.quantities, 0, nFut), borderColor: alpha(primary, 0.55), backgroundColor: alpha(primary, 0.10),
            fill: true, tension: 0.2, pointRadius: 0, borderWidth: 1.5 },
          { label: "7-day moving average", data: pad(h.moving_average, 0, nFut), borderColor: c2, tension: 0.3, pointRadius: 0, borderWidth: 2 },
          { label: "Regression line", data: pad(h.trend_line, 0, nFut), borderColor: c5, borderDash: [2, 3], tension: 0, pointRadius: 0, borderWidth: 2 },
          { label: "Forecast: moving average", data: pad(f.moving_average, nHist, 0), borderColor: c2, borderDash: [6, 5], pointRadius: 0, borderWidth: width("moving_average"), tension: 0 },
          { label: "Forecast: regression", data: pad(f.linear_regression, nHist, 0), borderColor: c5, borderDash: [6, 5], pointRadius: 0, borderWidth: width("linear_regression"), tension: 0 },
          { label: "Forecast: combined", data: pad(f.combined, nHist, 0), borderColor: c3, borderDash: [6, 5], pointRadius: 0, borderWidth: width("combined"), tension: 0 }
        ]
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
          y: { beginAtZero: true, title: { display: true, text: "Units per day" } }
        }
      }
    });

    App.qs("#historyNote").textContent =
      "Selected method: " + METHOD_NAME[state.method] + ". Moving average " + App.num(d.ma_daily, 1) + " per day; regression slope " +
      (d.lr_slope >= 0 ? "+" : "") + App.num(d.lr_slope, 3) + " units per day each day (R\u00B2 = " + App.num(d.lr_r2, 2) +
      "). The thicker dashed line is the forecast being used.";

    /* Running total of forecast demand against current stock */
    var series = f[state.method], running = 0;
    var cumulative = series.map(function (v) { running += v; return Math.round(running * 10) / 10; });
    var stock = d.sellable_stock;
    App.chart("stockChart", {
      type: "line",
      data: {
        labels: f.dates.map(App.shortDate),
        datasets: [
          { label: "Forecast demand (running total)", data: cumulative, borderColor: c3, backgroundColor: alpha(c3, 0.15), fill: true, tension: 0.2, pointRadius: 0, borderWidth: 2 },
          { label: "Current stock", data: cumulative.map(function () { return stock; }), borderColor: App.cssVar("--danger"), borderDash: [6, 4], pointRadius: 0, borderWidth: 2 }
        ]
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 6 } }, y: { beginAtZero: true } },
        plugins: { legend: { position: "bottom" } }
      }
    });

    renderDetail(d);
  }

  function renderDetail(d) {
    var c = d.risk_components;
    var runs = d.stockout_date
      ? "Stock runs out on <strong>" + App.date(d.stockout_date) + "</strong> (in " + App.daysText(d.days_until_stockout) +
        "). Supplier needs " + d.lead_time_days + " days."
      : "Stock lasts beyond 180 days at the forecast demand.";
    function part(label, value, max) {
      return '<div class="list-row" style="padding:6px 0"><span class="text-muted">' + label + '</span>' +
        '<strong>' + App.num(value, 1) + ' <span class="text-muted" style="font-weight:400">/ ' + max + '</span></strong></div>';
    }
    App.qs("#detailBox").innerHTML =
      '<div class="flex-between" style="margin-bottom:6px"><strong>Risk score</strong>' + App.riskBadge(d.risk_level) + '</div>' +
      App.riskBar(d.risk_score, d.risk_level) +
      '<div style="margin-top:8px">' +
      part("Runs out before delivery", c.coverage, 60) + part("Next 30 days not covered", c.gap, 25) +
      part("Rising demand", c.trend, 10) + part("At or below reorder level", c.threshold, 5) + '</div>' +
      '<p class="form-hint" style="margin:8px 0 0">' + runs + '</p>';
  }

  function selectMedicine(id) {
    state.selected = Number(id);
    App.qs("#medicineSelect").value = String(state.selected);
    renderTable();
    return loadDetail();
  }

  /* ----------------------------- Comparison ----------------------------- */
  function loadComparison() {
    return App.api.get("/api/forecast/comparison", { method: state.method, history_days: state.history }).then(function (c) {
      var s = c.summary;
      function box(label, value, cls, note) {
        return '<div class="compare-box ' + cls + '"><div class="stat-label">' + App.esc(label) + '</div><div class="big">' +
          App.num(value) + '</div><div class="form-hint">' + App.esc(note) + '</div></div>';
      }
      App.qs("#compareBoxes").innerHTML =
        box("Threshold alerts", s.threshold_alerts, "", "Stock at or below reorder level") +
        box("Forecast alerts", s.forecast_alerts, "", "Shortage risk medium or high") +
        box("Both warn", s.both, "bad", "Confirmed shortage risk") +
        box("Missed by threshold", s.missed_by_threshold, "warn", "Only forecasting caught these") +
        box("Threshold false alarms", s.false_alarms, "good", "Stock will actually last") +
        box("Safe", s.safe, "", "Both methods agree");

      var order = ["FORECAST_ONLY", "THRESHOLD_ONLY", "BOTH"];
      var html = order.map(function (key) {
        var rows = c.groups[key];
        if (!rows.length) return "";
        return '<div style="margin-bottom:18px"><div class="flex gap-8" style="align-items:center;margin-bottom:6px">' +
          App.compareBadge(key) + '<span class="text-muted">' + App.esc(c.explanations[key]) + '</span></div>' +
          '<div class="table-wrap"><table class="table"><thead><tr><th>Medicine</th><th class="num">Stock</th><th class="num">Reorder level</th>' +
          '<th class="num">Per day</th><th>Runs out in</th><th>Risk</th></tr></thead><tbody>' +
          rows.map(function (r) {
            return '<tr><td class="cell-main">' + App.esc(r.name) + '</td><td class="num">' + App.num(r.sellable_stock) + '</td>' +
              '<td class="num">' + App.num(r.reorder_level) + '</td><td class="num">' + App.num(r.avg_daily, 1) + '</td>' +
              '<td>' + (r.days_until_stockout === null ? "Not soon" : App.daysText(r.days_until_stockout)) +
              '<div class="cell-sub">supplier ' + r.lead_time_days + ' days</div></td>' +
              '<td>' + App.riskBar(r.risk_score, r.risk_level) + '</td></tr>';
          }).join("") + '</tbody></table></div></div>';
      }).join("");
      App.qs("#compareGroups").innerHTML = html || '<div class="empty-state">Both methods agree on every medicine.</div>';
    }).catch(function (e) { App.toast(e.message, "error"); });
  }

  /* ----------------------------- Load everything ------------------------ */
  function loadTable() {
    return App.api.get("/api/forecast", {
      method: state.method,
      history_days: state.history,
      risk_level: App.qs("#riskFilter").value,
      search: App.qs("#searchInput").value.trim()
    }).then(function (result) {
      state.items = result.items;
      renderSummary(result.summary);
      /* Keep the chosen medicine if it is still listed, otherwise pick the first (highest risk) */
      if (!findItem(state.selected)) state.selected = state.items.length ? state.items[0].medicine_id : null;
      renderMedicineSelect();
      renderTable();
    }).catch(function (e) {
      App.toast(e.message, "error");
      App.qs("#forecastBody").innerHTML = '<tr><td colspan="10" class="table-empty">' + App.esc(e.message) + '</td></tr>';
    });
  }

  function loadAll() {
    App.qs("#methodNote").textContent = METHOD_TEXT[state.method];
    return loadTable().then(function () { return Promise.all([loadDetail(), loadComparison()]); });
  }

  /* ----------------------------- Events --------------------------------- */
  App.qsa("#methodSwitch button").forEach(function (b) {
    b.addEventListener("click", function () {
      state.method = b.getAttribute("data-method");
      App.qsa("#methodSwitch button").forEach(function (x) { x.classList.toggle("active", x === b); });
      loadAll();
    });
  });
  App.qs("#historySelect").addEventListener("change", function () {
    state.history = Number(this.value);
    loadAll();
  });
  App.qs("#searchInput").addEventListener("input", App.debounce(function () {
    loadTable().then(loadDetail);
  }, 300));
  App.qs("#riskFilter").addEventListener("change", function () { loadTable().then(loadDetail); });
  App.qs("#clearFilters").addEventListener("click", function () {
    App.qs("#searchInput").value = "";
    App.qs("#riskFilter").value = "";
    loadTable().then(loadDetail);
  });
  App.qs("#forecastBody").addEventListener("click", function (event) {
    var row = event.target.closest("tr[data-id]");
    if (row) {
      selectMedicine(row.getAttribute("data-id"));
      App.qs("#historyChart").scrollIntoView({ behavior: "smooth", block: "center" });
    }
  });
  App.qs("#medicineSelect").addEventListener("change", function () { selectMedicine(this.value); });

  App.onThemeChange(function () { if (state.detail) renderCharts(); });

  /* ----------------------------- Start ---------------------------------- */
  App.qs("#forecastBody").innerHTML = '<tr><td colspan="10" class="table-empty"><span class="spinner"></span></td></tr>';
  loadAll();
})();