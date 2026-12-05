/* ==========================================================================
   analytics.js - Analytics page
   Uses the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var days = 30;
  var data = null;

  function alpha(color, a) {
    var c = (color || "").trim();
    if (/^#[0-9a-f]{6}$/i.test(c)) {
      return "rgba(" + parseInt(c.slice(1, 3), 16) + "," + parseInt(c.slice(3, 5), 16) + "," +
        parseInt(c.slice(5, 7), 16) + "," + a + ")";
    }
    return c;
  }

  function renderStats() {
    var s = data.stats;
    App.qs("#statCards").innerHTML = [
      App.statCard({ label: "Revenue", value: App.moneyShort(s.revenue), icon: "analytics", tone: "success",
        meta: "Last " + data.days + " days" }),
      App.statCard({ label: "Bills", value: App.num(s.bills), icon: "billing", meta: App.num(s.cancelled_bills) + " cancelled" }),
      App.statCard({ label: "Units sold", value: App.num(s.units), icon: "inventory", tone: "info", meta: "All medicines" }),
      App.statCard({ label: "Average bill", value: App.money(s.avg_bill_value), icon: "reorder", tone: "warning",
        meta: App.moneyShort(s.avg_daily_revenue) + " per day" }),
      App.statCard({ label: "Best day", value: s.best_day ? App.moneyShort(s.best_day.revenue) : "\u2014", icon: "forecasting", tone: "critical",
        meta: s.best_day ? App.date(s.best_day.date) : "No sales" })
    ].join("");
    App.qs("#rangeText").textContent = "Sales from " + App.date(data.from) + " to " + App.date(data.to) +
      ". Cancelled bills are not counted.";
  }

  function renderDaily() {
    var d = data.daily;
    var primary = App.cssVar("--primary");
    App.chart("dailyChart", {
      data: {
        labels: d.dates.map(App.shortDate),
        datasets: [
          { type: "bar", label: "Revenue", data: d.revenue, backgroundColor: alpha(primary, 0.7), borderRadius: 4, yAxisID: "y", order: 2 },
          { type: "line", label: "Units sold", data: d.units, borderColor: App.cssVar("--chart-3"), tension: 0.3,
            pointRadius: 0, borderWidth: 2, yAxisID: "y1", order: 1 }
        ]
      },
      options: {
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } },
          y: { beginAtZero: true, position: "left", ticks: { callback: function (v) { return App.moneyShort(v); } } },
          y1: { beginAtZero: true, position: "right", grid: { drawOnChartArea: false }, title: { display: true, text: "Units" } }
        },
        plugins: {
          tooltip: { callbacks: { label: function (c) {
            return c.dataset.label === "Revenue" ? " Revenue " + App.money(c.parsed.y) : " Units " + App.num(c.parsed.y);
          } } }
        }
      }
    });
  }

  function renderPatterns() {
    var primary = App.cssVar("--primary");
    var w = data.weekday;
    var minVal = Math.min.apply(null, w.avg_units);
    var maxVal = Math.max.apply(null, w.avg_units);
    App.chart("weekdayChart", {
      type: "bar",
      data: {
        labels: w.labels,
        datasets: [{ label: "Average units", data: w.avg_units, borderRadius: 5,
          backgroundColor: w.avg_units.map(function (v) {
            return v === maxVal ? primary : (v === minVal ? alpha(App.cssVar("--chart-4"), 0.75) : alpha(primary, 0.5));
          }) }]
      },
      options: { plugins: { legend: { display: false } }, scales: { x: { grid: { display: false } }, y: { beginAtZero: true } } }
    });

    var h = data.hourly;
    App.chart("hourChart", {
      type: "bar",
      data: {
        labels: h.hours.map(function (x) { return x + ":00"; }),
        datasets: [{ label: "Bills", data: h.bills, backgroundColor: alpha(App.cssVar("--chart-2"), 0.75), borderRadius: 3 }]
      },
      options: { plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 12 } }, y: { beginAtZero: true } } }
    });
  }

  function renderCategoryAndMonths() {
    var cats = data.categories;
    var colors = App.palette();
    App.chart("categoryChart", {
      type: "doughnut",
      data: {
        labels: cats.map(function (c) { return c.category; }),
        datasets: [{
          data: cats.map(function (c) { return c.revenue; }),
          backgroundColor: cats.map(function (c, i) { return alpha(colors[i % colors.length], 1 - Math.floor(i / colors.length) * 0.25); }),
          borderColor: App.cssVar("--card-bg"), borderWidth: 2
        }]
      },
      options: {
        cutout: "55%",
        plugins: {
          legend: { position: "right", labels: { boxWidth: 8, font: { size: 11 } } },
          tooltip: { callbacks: { label: function (c) { return " " + c.label + ": " + App.money(c.parsed); } } }
        }
      }
    });

    var m = data.monthly;
    App.chart("monthChart", {
      type: "bar",
      data: {
        labels: m.map(function (x) {
          var p = x.month.split("-");
          return ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(p[1]) - 1] + " " + p[0];
        }),
        datasets: [{ label: "Revenue", data: m.map(function (x) { return x.revenue; }),
          backgroundColor: alpha(App.cssVar("--primary"), 0.75), borderRadius: 6 }]
      },
      options: {
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (c) {
            return [" " + App.money(c.parsed.y), " " + m[c.dataIndex].bills + " bills"];
          } } }
        },
        scales: { x: { grid: { display: false } }, y: { beginAtZero: true, ticks: { callback: function (v) { return App.moneyShort(v); } } } }
      }
    });
  }

  function renderTop() {
    var body = App.qs("#topBody");
    var rows = data.top_medicines;
    if (!rows.length) { body.innerHTML = '<tr><td colspan="5" class="table-empty">No sales in this period.</td></tr>'; return; }
    var total = rows.reduce(function (s, r) { return s + r.revenue; }, 0) || 1;
    body.innerHTML = rows.map(function (r, i) {
      var share = Math.round(r.revenue / total * 100);
      return '<tr><td class="num">' + (i + 1) + '</td><td class="cell-main">' + App.esc(r.name) + '</td>' +
        '<td class="num">' + App.num(r.units) + '</td><td class="num">' + App.money(r.revenue) + '</td>' +
        '<td style="min-width:160px"><div class="risk-score"><div class="progress"><div class="progress-bar" style="width:' + share +
        '%"></div></div><strong>' + share + '%</strong></div></td></tr>';
    }).join("");
  }

  function renderAll() {
    renderStats();
    renderDaily();
    renderPatterns();
    renderCategoryAndMonths();
    renderTop();
  }

  function load() {
    return App.api.get("/api/analytics", { days: days }).then(function (result) {
      data = result;
      renderAll();
    }).catch(function (e) {
      App.toast(e.message, "error", "Could not load analytics");
      App.qs("#statCards").innerHTML = '<div class="notice notice-danger" style="grid-column:1/-1">' + App.esc(e.message) + '</div>';
    });
  }

  App.qsa("#daysSwitch button").forEach(function (b) {
    b.addEventListener("click", function () {
      days = Number(b.getAttribute("data-days"));
      App.qsa("#daysSwitch button").forEach(function (x) { x.classList.toggle("active", x === b); });
      load();
    });
  });

  App.onThemeChange(function () { if (data) { renderDaily(); renderPatterns(); renderCategoryAndMonths(); } });

  App.qs("#statCards").innerHTML = '<div class="loading-box" style="grid-column:1/-1"><span class="spinner"></span><span>Loading analytics...</span></div>';
  load();
})();