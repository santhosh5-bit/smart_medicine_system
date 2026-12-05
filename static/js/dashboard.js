/* ==========================================================================
   dashboard.js - fills the dashboard page from /api/dashboard
   Uses the shared helpers in main.js (App) and the theme (colours come from
   CSS variables, so charts are redrawn when the theme changes).
   ========================================================================== */

(function () {
  "use strict";

  var data = null;          // last /api/dashboard result
  var trend = null;         // data for the sales trend chart
  var trendDays = 30;

  /* "#0d9488" + 0.15 -> "rgba(13,148,136,0.15)" (canvas needs a plain colour) */
  function alpha(color, a) {
    var c = (color || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(c)) {
      return "rgba(" + parseInt(c.slice(1, 3), 16) + "," + parseInt(c.slice(3, 5), 16) + "," +
        parseInt(c.slice(5, 7), 16) + "," + a + ")";
    }
    return c;
  }

  /* ----------------------------- Stat cards ----------------------------- */
  function renderCards(c) {
    App.qs("#statCards").innerHTML = [
      App.statCard({ label: "Total medicines", value: App.num(c.total_medicines), icon: "inventory",
        meta: "Stock value " + App.moneyShort(c.stock_value) }),
      App.statCard({ label: "Total quantity", value: App.num(c.total_quantity), icon: "dashboard", tone: "info",
        meta: "Units ready to sell" }),
      App.statCard({ label: "Low stock", value: App.num(c.low_stock), icon: "alert", tone: "warning",
        meta: App.num(c.out_of_stock) + " out of stock" }),
      App.statCard({ label: "Predicted shortages", value: App.num(c.predicted_shortages), icon: "forecasting", tone: "danger",
        meta: "Found by demand forecasting" }),
      App.statCard({ label: "Expiring in 30 days", value: App.num(c.expiring_30), icon: "expiry", tone: "danger",
        meta: "60 days: " + c.expiring_60 + " | 90 days: " + c.expiring_90 + " | expired batches: " + c.expired_batches }),
      App.statCard({ label: "Today's sales", value: App.money(c.today_sales), icon: "billing", tone: "success",
        meta: App.num(c.today_bills) + " bill(s) today" }),
      App.statCard({ label: "Monthly sales", value: App.money(c.month_sales), icon: "analytics", tone: "success",
        meta: App.num(c.month_bills) + " bill(s) this month" }),
      App.statCard({ label: "Medicines to reorder", value: App.num(c.reorder_needed), icon: "reorder", tone: "critical",
        meta: "Estimated cost " + App.moneyShort(c.reorder_cost) })
    ].join("");
  }

  /* ----------------------------- Demand chart --------------------------- */
  function renderDemand() {
    var d = data.demand_chart;
    var primary = App.cssVar("--primary");
    var forecastColor = App.cssVar("--chart-3");

    App.chart("demandChart", {
      type: "line",
      data: {
        labels: d.dates.map(App.shortDate),
        datasets: [
          { label: "Actual sales", data: d.history, borderColor: primary, backgroundColor: alpha(primary, 0.12),
            fill: true, tension: 0.3, pointRadius: 0, borderWidth: 2, spanGaps: false },
          { label: "Forecast", data: d.forecast, borderColor: forecastColor, borderDash: [6, 5],
            fill: false, tension: 0.3, pointRadius: 0, borderWidth: 2, spanGaps: false }
        ]
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
          y: { beginAtZero: true, title: { display: true, text: "Units per day" } }
        }
      }
    });

    App.qs("#demandNote").textContent =
      "Average of the last " + d.history_days + " days: " + App.num(d.history_avg_daily, 1) +
      " units per day. Forecast for the next " + d.forecast_days + " days: " + App.num(d.forecast_avg_daily, 1) +
      " units per day (" + App.num(d.forecast_total, 0) + " units in total).";
  }

  /* ----------------------------- Alerts -------------------------------- */
  function renderAlerts(a) {
    var list = App.qs("#alertList");
    App.qs("#alertBadge").innerHTML = a.total
      ? App.badge(a.danger + " urgent, " + a.warning + " warning", a.danger ? "danger" : "warning", true)
      : App.badge("All clear", "success", true);

    if (!a.items.length) {
      App.empty(list, "No alerts. Everything looks fine.", "check");
      return;
    }
    list.innerHTML = a.items.map(function (item) {
      var iconName = item.severity === "info" ? "info" : "alert";
      return '<a class="alert-item ' + App.esc(item.severity) + '" href="' + App.esc(item.link) + '">' +
        App.icon(iconName) +
        '<div><div class="alert-title">' + App.esc(item.title) + '</div>' +
        '<div class="alert-text">' + App.esc(item.message) + '</div></div></a>';
    }).join("");
    if (a.total > a.items.length) {
      list.insertAdjacentHTML("beforeend",
        '<div class="form-hint text-center">Showing the ' + a.items.length + ' most urgent of ' + a.total + ' alerts.</div>');
    }
  }

  /* ----------------------------- Risk doughnut -------------------------- */
  function renderRisk() {
    var r = data.risk_summary;
    App.chart("riskChart", {
      type: "doughnut",
      data: {
        labels: ["High risk", "Medium risk", "Low risk"],
        datasets: [{
          data: [r.high, r.medium, r.low],
          backgroundColor: [App.cssVar("--danger"), App.cssVar("--warning"), App.cssVar("--success")],
          borderColor: App.cssVar("--card-bg"), borderWidth: 3
        }]
      },
      options: { cutout: "66%", plugins: { legend: { position: "bottom" } } }
    });
    App.qs("#riskNote").textContent =
      r.predicted_shortages + " of " + r.total + " medicines are predicted to face a shortage.";
  }

  /* ----------------------------- Comparison ----------------------------- */
  function renderComparison(c) {
    function box(label, value, cls, note) {
      return '<div class="compare-box ' + cls + '"><div class="stat-label">' + App.esc(label) + '</div>' +
        '<div class="big">' + App.num(value) + '</div><div class="form-hint">' + App.esc(note) + '</div></div>';
    }
    App.qs("#compareBoxes").innerHTML =
      box("Threshold alerts", c.threshold_alerts, "", "Stock at or below reorder level") +
      box("Forecast alerts", c.forecast_alerts, "", "Shortage risk medium or high") +
      box("Missed by threshold", c.missed_by_threshold, "warn", "Only the forecast caught these") +
      box("False alarms", c.false_alarms, "good", "Threshold warned, stock will last");
    App.qs("#compareNote").textContent =
      "The fixed threshold ignores how fast a medicine sells. Forecasting found " + c.missed_by_threshold +
      " shortage(s) it missed and avoided " + c.false_alarms + " false alarm(s).";
  }

  /* ----------------------------- Category chart ------------------------- */
  function renderCategory() {
    var rows = data.stock_by_category.slice(0, 8);
    var primary = App.cssVar("--primary");
    App.chart("categoryChart", {
      type: "bar",
      data: {
        labels: rows.map(function (r) { return r.category; }),
        datasets: [{ label: "Stock value", data: rows.map(function (r) { return r.value; }),
          backgroundColor: alpha(primary, 0.75), borderRadius: 5 }]
      },
      options: {
        indexAxis: "y",
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (ctx) { return " " + App.money(ctx.parsed.x); } } }
        },
        scales: {
          x: { ticks: { callback: function (v) { return App.moneyShort(v); } } },
          y: { grid: { display: false } }
        }
      }
    });
  }

  /* ----------------------------- Sales trend ---------------------------- */
  function renderTrend() {
    if (!trend) return;
    var primary = App.cssVar("--primary");
    App.chart("trendChart", {
      type: "bar",
      data: {
        labels: trend.dates.map(App.shortDate),
        datasets: [{ label: "Revenue", data: trend.revenue, backgroundColor: alpha(primary, 0.75),
          hoverBackgroundColor: primary, borderRadius: 4 }]
      },
      options: {
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                var i = ctx.dataIndex;
                return [" " + App.money(ctx.parsed.y), " " + trend.bills[i] + " bills, " + trend.units[i] + " units"];
              }
            }
          }
        },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
          y: { beginAtZero: true, ticks: { callback: function (v) { return App.moneyShort(v); } } }
        }
      }
    });
  }

  function loadTrend(days) {
    trendDays = days;
    App.qsa("#trendSwitch button").forEach(function (b) {
      b.classList.toggle("active", Number(b.getAttribute("data-days")) === days);
    });
    return App.api.get("/api/dashboard/sales-trend", { days: days }).then(function (t) {
      trend = t;
      renderTrend();
    }).catch(function (e) { App.toast(e.message, "error"); });
  }

  /* ----------------------------- Tables and lists ----------------------- */
  function renderTopRisk(rows) {
    var body = App.qs("#topRiskBody");
    if (!rows.length) { body.innerHTML = '<tr><td colspan="4" class="table-empty">No data.</td></tr>'; return; }
    body.innerHTML = rows.map(function (r) {
      var runsOut = r.stockout_date
        ? '<div class="cell-main">' + App.date(r.stockout_date) + '</div><div class="cell-sub">in ' +
          App.daysText(r.days_until_stockout) + '</div>'
        : '<span class="text-muted">Not soon</span>';
      return '<tr><td><div class="cell-main">' + App.esc(r.name) + '</div>' +
        '<div class="cell-sub">' + App.num(r.avg_daily, 1) + ' per day</div></td>' +
        '<td class="num">' + App.num(r.sellable_stock) + '</td><td>' + runsOut + '</td>' +
        '<td>' + App.riskBar(r.risk_score, r.risk_level) + '</td></tr>';
    }).join("");
  }

  function renderMovers(listId, rows, showStock) {
    var list = App.qs(listId);
    if (!rows.length) { App.empty(list, "No sales data yet."); return; }
    var max = Math.max.apply(null, rows.map(function (r) { return r.units; })) || 1;
    list.innerHTML = rows.map(function (r) {
      var width = Math.round(r.units / max * 100);
      return '<li class="list-row" style="flex-direction:column;align-items:stretch;gap:6px">' +
        '<div class="flex-between"><span class="cell-main">' + App.esc(r.name) + '</span>' +
        '<span><strong>' + App.num(r.units) + '</strong> <span class="text-muted">units</span></span></div>' +
        '<div class="progress"><div class="progress-bar" style="width:' + width + '%"></div></div>' +
        '<div class="cell-sub">' + App.num(r.avg_daily, 1) + ' per day' +
        (showStock ? ' &middot; ' + App.num(r.sellable_stock) + ' in stock' : '') + '</div></li>';
    }).join("");
  }

  function renderRecent(rows) {
    var body = App.qs("#recentBody");
    if (!rows.length) { body.innerHTML = '<tr><td colspan="6" class="table-empty">No bills yet.</td></tr>'; return; }
    body.innerHTML = rows.map(function (b) {
      return '<tr' + (b.status === "CANCELLED" ? ' class="row-muted"' : '') + '>' +
        '<td class="cell-main">' + App.esc(b.bill_number) + '</td>' +
        '<td>' + App.esc(b.customer_name) + '</td>' +
        '<td class="num">' + App.num(b.units) + '</td>' +
        '<td class="num">' + App.money(b.total) + '</td>' +
        '<td>' + App.dateTime(b.created_at) + '</td>' +
        '<td>' + App.billBadge(b.status) + '</td></tr>';
    }).join("");
  }

  /* ----------------------------- Load and draw -------------------------- */
  function renderAll() {
    renderCards(data.cards);
    renderDemand();
    renderAlerts(data.alerts);
    renderRisk();
    renderComparison(data.comparison);
    renderCategory();
    renderTopRisk(data.top_risk);
    renderMovers("#fastList", data.fast_moving, true);
    renderMovers("#slowList", data.slow_moving, true);
    renderRecent(data.recent_bills);
    App.qs("#updatedAt").textContent = "Updated " + data.generated_at.slice(11, 19) + ".";
  }

  function load(manual) {
    var button = App.qs("#refreshBtn");
    if (manual) App.setBusy(button, true, "Refreshing...");
    return App.api.get("/api/dashboard").then(function (result) {
      data = result;
      if (trendDays === 30) trend = data.sales_trend;
      renderAll();
      if (trendDays !== 30) return loadTrend(trendDays);
      renderTrend();
    }).then(function () {
      if (manual) App.toast("Dashboard refreshed.", "success");
    }).catch(function (error) {
      App.toast(error.message, "error", "Could not load the dashboard");
      if (!data) App.qs("#statCards").innerHTML =
        '<div class="notice notice-danger" style="grid-column:1/-1">' + App.esc(error.message) + '</div>';
    }).then(function () {
      if (manual) App.setBusy(button, false);
    });
  }

  App.qsa("#trendSwitch button").forEach(function (b) {
    b.addEventListener("click", function () { loadTrend(Number(b.getAttribute("data-days"))); });
  });
  App.qs("#refreshBtn").addEventListener("click", function () { load(true); });

  /* Charts take their colours from the theme, so redraw them when it changes */
  App.onThemeChange(function () {
    if (!data) return;
    renderDemand();
    renderRisk();
    renderCategory();
    renderTrend();
  });

  /* Refresh by itself every 2 minutes while the page is visible */
  setInterval(function () { if (!document.hidden) load(false); }, 120000);

  load(false);
})();