/* ==========================================================================
   main.js - shared helpers for every page. Exposes one global object: App

   App.api.get / post / put / delete   talk to the Flask API (JSON)
   App.toast(message, type, title)     small pop-up messages
   App.modal({...})                    modal windows
   App.confirm({...})                  yes / no dialog (returns a Promise)
   App.money / num / date / dateTime   formatting
   App.esc                             safe text for innerHTML
   App.badge helpers                   coloured status labels
   App.statCard / loading / empty      small HTML builders
   App.chart(id, config)               create a Chart.js chart (theme aware)
   App.markInvalid / clearInvalid      form validation messages
   App.onThemeChange(fn)               run code when the theme changes
   ========================================================================== */

(function () {
  "use strict";

  /* ------------------------------------------------------------------ */
  /* Small utilities                                                     */
  /* ------------------------------------------------------------------ */
  function qs(selector, root) { return (root || document).querySelector(selector); }
  function qsa(selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); }

  function esc(value) {
    return String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function debounce(fn, wait) {
    var timer = null;
    return function () {
      var args = arguments, self = this;
      clearTimeout(timer);
      timer = setTimeout(function () { fn.apply(self, args); }, wait || 300);
    };
  }

  function icon(name, extraClass) {
    return '<svg class="icon ' + (extraClass || "") + '" viewBox="0 0 24 24"><use href="#i-' + name + '"/></svg>';
  }

  function ready(fn) {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", fn);
    else fn();
  }

  /* ------------------------------------------------------------------ */
  /* Formatting                                                          */
  /* ------------------------------------------------------------------ */
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function money(value) {
    var n = Number(value);
    if (!isFinite(n)) n = 0;
    return "\u20B9" + n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function moneyShort(value) {
    var n = Number(value);
    if (!isFinite(n)) n = 0;
    return "\u20B9" + n.toLocaleString("en-IN", { maximumFractionDigits: 0 });
  }

  function num(value, decimals) {
    var n = Number(value);
    if (!isFinite(n)) n = 0;
    return n.toLocaleString("en-IN", { minimumFractionDigits: decimals || 0, maximumFractionDigits: decimals || 0 });
  }

  /* "2026-11-25" -> "25 Nov 2026" (read as a local date, no time zone shift) */
  function date(text) {
    if (!text) return "\u2014";
    var parts = String(text).slice(0, 10).split("-");
    if (parts.length !== 3) return esc(text);
    return parseInt(parts[2], 10) + " " + MONTHS[parseInt(parts[1], 10) - 1] + " " + parts[0];
  }

  /* "2026-11-25 14:30:00" -> "25 Nov 2026, 2:30 PM" */
  function dateTime(text) {
    if (!text) return "\u2014";
    var s = String(text);
    var day = date(s);
    var time = s.slice(11, 16);
    if (time.length < 5) return day;
    var h = parseInt(time.slice(0, 2), 10);
    var suffix = h >= 12 ? "PM" : "AM";
    h = h % 12 || 12;
    return day + ", " + h + ":" + time.slice(3, 5) + " " + suffix;
  }

  function shortDate(text) {
    if (!text) return "";
    var parts = String(text).slice(0, 10).split("-");
    return parseInt(parts[2], 10) + " " + MONTHS[parseInt(parts[1], 10) - 1];
  }

  function daysText(days) {
    if (days === null || days === undefined) return "\u2014";
    if (days < 0) return Math.abs(days) + " day" + (Math.abs(days) === 1 ? "" : "s") + " ago";
    if (days === 0) return "Today";
    return days + " day" + (days === 1 ? "" : "s");
  }

  /* ------------------------------------------------------------------ */
  /* API                                                                 */
  /* ------------------------------------------------------------------ */
  function ApiError(message, status) {
    this.name = "ApiError";
    this.message = message;
    this.status = status;
  }
  ApiError.prototype = Object.create(Error.prototype);

  function buildUrl(url, params) {
    if (!params) return url;
    var pairs = [];
    Object.keys(params).forEach(function (key) {
      var v = params[key];
      if (v === null || v === undefined || v === "") return;
      pairs.push(encodeURIComponent(key) + "=" + encodeURIComponent(v));
    });
    return pairs.length ? url + (url.indexOf("?") === -1 ? "?" : "&") + pairs.join("&") : url;
  }

  function request(method, url, body) {
    var options = { method: method, headers: { "Accept": "application/json" } };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    return fetch(url, options).then(function (response) {
      return response.json().catch(function () { return null; }).then(function (json) {
        if (!json || json.success !== true) {
          throw new ApiError((json && json.error) || ("Request failed (" + response.status + ")"), response.status);
        }
        return json.data;
      });
    }, function () {
      throw new ApiError("Cannot reach the server. Is it running?", 0);
    });
  }

  var api = {
    get: function (url, params) { return request("GET", buildUrl(url, params)); },
    post: function (url, body) { return request("POST", url, body === undefined ? {} : body); },
    put: function (url, body) { return request("PUT", url, body === undefined ? {} : body); },
    delete: function (url) { return request("DELETE", url); }
  };

  /* ------------------------------------------------------------------ */
  /* Toasts                                                              */
  /* ------------------------------------------------------------------ */
  var TOAST_ICONS = { success: "check", error: "alert", warning: "alert", info: "info" };

  function toast(message, type, title) {
    type = TOAST_ICONS[type] ? type : "info";
    var stack = qs("#toastStack");
    if (!stack) return;
    var titles = { success: "Success", error: "Error", warning: "Warning", info: "Notice" };
    var el = document.createElement("div");
    el.className = "toast toast-" + type;
    el.innerHTML = icon(TOAST_ICONS[type]) +
      '<div><div class="toast-title">' + esc(title || titles[type]) + '</div>' +
      '<div class="toast-message">' + esc(message) + '</div></div>';
    stack.appendChild(el);

    var removed = false;
    function remove() {
      if (removed) return;
      removed = true;
      el.classList.add("leaving");
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 260);
    }
    el.addEventListener("click", remove);
    setTimeout(remove, type === "error" ? 6500 : 4000);
  }

  /* ------------------------------------------------------------------ */
  /* Modals                                                              */
  /* ------------------------------------------------------------------ */
  var modalStack = [];

  /*
    App.modal({
      title: "Add medicine",
      body: "<p>html</p>" or a DOM element,
      size: "sm" | "lg" | undefined,
      buttons: [{ label, className, close (default true), onClick(modal) }],
      onOpen(modal), onClose()
    })
    onClick may return false (or a Promise resolving to false) to keep the modal open.
    The returned object has: el, body, close(), setBusy(true/false)
  */
  function modal(opts) {
    opts = opts || {};
    var root = qs("#modalRoot");
    var backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    backdrop.innerHTML =
      '<div class="modal' + (opts.size ? " modal-" + opts.size : "") + '" role="dialog" aria-modal="true">' +
        '<div class="modal-header"><h3 class="modal-title">' + esc(opts.title || "") + '</h3>' +
        '<button type="button" class="modal-close" aria-label="Close">' + icon("x") + '</button></div>' +
        '<div class="modal-body"></div>' +
        (opts.buttons && opts.buttons.length ? '<div class="modal-footer"></div>' : "") +
      '</div>';

    var body = qs(".modal-body", backdrop);
    if (typeof opts.body === "string") body.innerHTML = opts.body;
    else if (opts.body) body.appendChild(opts.body);

    var closed = false;
    var buttonEls = [];
    var instance = {
      el: backdrop,
      body: body,
      close: function () {
        if (closed) return;
        closed = true;
        modalStack = modalStack.filter(function (m) { return m !== instance; });
        if (!modalStack.length) document.body.style.overflow = "";
        if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
        if (typeof opts.onClose === "function") opts.onClose();
      },
      setBusy: function (busy) {
        buttonEls.forEach(function (b) { b.disabled = !!busy; });
      }
    };

    var footer = qs(".modal-footer", backdrop);
    (opts.buttons || []).forEach(function (def) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "btn " + (def.className || "btn-secondary");
      b.textContent = def.label;
      b.addEventListener("click", function () {
        var result = typeof def.onClick === "function" ? def.onClick(instance) : undefined;
        Promise.resolve(result).then(function (value) {
          if (value !== false && def.close !== false) instance.close();
        });
      });
      buttonEls.push(b);
      footer.appendChild(b);
    });

    qs(".modal-close", backdrop).addEventListener("click", instance.close);
    backdrop.addEventListener("mousedown", function (event) {
      if (event.target === backdrop) instance.close();
    });

    root.appendChild(backdrop);
    modalStack.push(instance);
    document.body.style.overflow = "hidden";

    var firstField = qs("input:not([type=hidden]):not([disabled]), select, textarea", body);
    if (firstField) setTimeout(function () { firstField.focus(); }, 60);
    if (typeof opts.onOpen === "function") opts.onOpen(instance);
    return instance;
  }

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && modalStack.length) {
      modalStack[modalStack.length - 1].close();
    }
  });

  /* Yes / no dialog. Resolves true when confirmed, false otherwise. */
  function confirmDialog(opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      var answered = false;
      function answer(value) { if (!answered) { answered = true; resolve(value); } }
      modal({
        title: opts.title || "Are you sure?",
        size: "sm",
        body: '<p style="margin:0">' + esc(opts.message || "") + '</p>',
        buttons: [
          { label: opts.cancelText || "Cancel", className: "btn-secondary", onClick: function () { answer(false); } },
          { label: opts.confirmText || "Confirm", className: opts.danger ? "btn-danger" : "btn-primary", onClick: function () { answer(true); } }
        ],
        onClose: function () { answer(false); }
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Badges and small HTML builders                                      */
  /* ------------------------------------------------------------------ */
  function badge(label, tone, dot) {
    return '<span class="badge badge-' + (tone || "neutral") + (dot ? " badge-dot" : "") + '">' + esc(label) + '</span>';
  }

  var STOCK = {
    IN_STOCK: ["In stock", "success"], LOW_STOCK: ["Low stock", "warning"], OUT_OF_STOCK: ["Out of stock", "danger"]
  };
  var EXPIRY = {
    EXPIRED: ["Expired", "danger"], EXPIRING_30: ["Within 30 days", "danger"],
    EXPIRING_60: ["Within 60 days", "warning"], EXPIRING_90: ["Within 90 days", "info"], OK: ["OK", "success"]
  };
  var RISK = {
    CRITICAL: ["Critical", "critical"], EXPIRED: ["Expired", "danger"], HIGH: ["High", "danger"],
    MEDIUM: ["Medium", "warning"], LOW: ["Low", "info"], SAFE: ["Safe", "success"], NONE: ["None", "neutral"]
  };
  var TREND = {
    RISING: ["Rising", "warning"], FALLING: ["Falling", "info"], STABLE: ["Stable", "neutral"], NO_DEMAND: ["No demand", "neutral"]
  };
  var COMPARE = {
    BOTH: ["Both warn", "danger"], FORECAST_ONLY: ["Missed by threshold", "warning"],
    THRESHOLD_ONLY: ["False alarm", "info"], NONE: ["Safe", "success"]
  };
  var BILL = { CONFIRMED: ["Confirmed", "success"], CANCELLED: ["Cancelled", "danger"] };

  function fromMap(map, key) {
    var item = map[key] || [key || "\u2014", "neutral"];
    return badge(item[0], item[1], true);
  }
  function stockBadge(s) { return fromMap(STOCK, s); }
  function expiryBadge(s) { return fromMap(EXPIRY, s); }
  function riskBadge(s) { return fromMap(RISK, s); }
  function trendBadge(s) { return fromMap(TREND, s); }
  function compareBadge(s) { return fromMap(COMPARE, s); }
  function billBadge(s) { return fromMap(BILL, s); }

  /* Risk score bar: score is 0-100 */
  function riskBar(score, level) {
    var tone = level === "HIGH" ? "danger" : level === "MEDIUM" ? "warning" : "success";
    var width = Math.max(0, Math.min(100, Number(score) || 0));
    return '<div class="risk-score"><div class="progress"><div class="progress-bar ' + tone +
      '" style="width:' + width + '%"></div></div><strong>' + num(score, 0) + '</strong></div>';
  }

  function statCard(o) {
    return '<div class="stat-card tone-' + (o.tone || "primary") + '">' +
      '<div class="stat-icon">' + icon(o.icon || "info", "icon-lg") + '</div>' +
      '<div class="stat-body"><div class="stat-label">' + esc(o.label) + '</div>' +
      '<div class="stat-value">' + esc(o.value) + '</div>' +
      (o.meta ? '<div class="stat-meta">' + esc(o.meta) + '</div>' : "") + '</div></div>';
  }

  function loading(el, text) {
    if (typeof el === "string") el = qs(el);
    if (el) el.innerHTML = '<div class="loading-box"><span class="spinner"></span><span>' + esc(text || "Loading...") + '</span></div>';
  }

  function empty(el, text, iconName) {
    if (typeof el === "string") el = qs(el);
    if (el) el.innerHTML = '<div class="empty-state">' + icon(iconName || "search") + '<div>' + esc(text || "Nothing to show.") + '</div></div>';
  }

  /* Disable a button and show a label while something is saving */
  function setBusy(button, busy, label) {
    if (!button) return;
    if (busy) {
      button.dataset.label = button.innerHTML;
      button.disabled = true;
      button.innerHTML = '<span class="spinner" style="width:16px;height:16px;border-width:2px"></span> ' + esc(label || "Please wait...");
    } else {
      button.disabled = false;
      if (button.dataset.label) button.innerHTML = button.dataset.label;
    }
  }

  /* ------------------------------------------------------------------ */
  /* Form validation messages                                            */
  /* ------------------------------------------------------------------ */
  function markInvalid(input, message) {
    if (typeof input === "string") input = qs(input);
    if (!input) return;
    input.classList.add("invalid");
    var group = input.closest(".form-group");
    if (group) {
      var note = qs(".field-error", group);
      if (!note) {
        note = document.createElement("div");
        note.className = "field-error";
        group.appendChild(note);
      }
      note.textContent = message;
    }
  }

  function clearInvalid(container) {
    container = container || document;
    qsa(".invalid", container).forEach(function (el) { el.classList.remove("invalid"); });
    qsa(".field-error", container).forEach(function (el) { el.textContent = ""; });
  }

  /* ------------------------------------------------------------------ */
  /* Charts (theme aware)                                                */
  /* ------------------------------------------------------------------ */
  function cssVar(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function applyChartDefaults() {
    if (typeof Chart === "undefined") return;
    Chart.defaults.color = cssVar("--chart-text") || "#64748b";
    Chart.defaults.borderColor = cssVar("--chart-grid") || "rgba(100,116,139,.18)";
    Chart.defaults.font.family = cssVar("--font") || "Inter, sans-serif";
    Chart.defaults.maintainAspectRatio = false;
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 8;
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
  }

  function palette() {
    return [cssVar("--primary"), cssVar("--chart-2"), cssVar("--chart-3"), cssVar("--chart-4"), cssVar("--chart-5")];
  }

  /* Create a chart on <canvas id="...">; any older chart on it is destroyed first */
  function chart(canvasId, config) {
    var canvas = typeof canvasId === "string" ? document.getElementById(canvasId) : canvasId;
    if (!canvas) return null;
    if (typeof Chart === "undefined") {
      var box = canvas.parentNode;
      if (box) box.innerHTML = '<div class="empty-state">Charts need an internet connection (Chart.js could not be loaded).</div>';
      return null;
    }
    var old = Chart.getChart(canvas);
    if (old) old.destroy();
    applyChartDefaults();
    return new Chart(canvas, config);
  }

  var themeListeners = [];
  function onThemeChange(fn) { themeListeners.push(fn); }

  /* theme.js calls this after every theme change */
  function themeChanged() {
    applyChartDefaults();
    if (typeof Chart !== "undefined" && Chart.instances) {
      Object.keys(Chart.instances).forEach(function (id) { Chart.instances[id].update(); });
    }
    themeListeners.forEach(function (fn) { try { fn(); } catch (e) { console.error(e); } });
  }

  /* ------------------------------------------------------------------ */
  /* Top bar clock and mobile sidebar                                    */
  /* ------------------------------------------------------------------ */
  function startClock() {
    var dateEl = qs("#topbarDate");
    var clockEl = qs("#topbarClock");
    function tick() {
      var now = new Date();
      if (dateEl) dateEl.textContent = now.toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
      if (clockEl) clockEl.textContent = now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    }
    tick();
    setInterval(tick, 1000);
  }

  function setupSidebar() {
    var toggle = qs("#menuToggle");
    var overlay = qs("#sidebarOverlay");
    function close() { document.body.classList.remove("sidebar-open"); }
    if (toggle) toggle.addEventListener("click", function () { document.body.classList.toggle("sidebar-open"); });
    if (overlay) overlay.addEventListener("click", close);
    qsa(".sidebar .nav-link").forEach(function (link) { link.addEventListener("click", close); });
    window.addEventListener("resize", function () { if (window.innerWidth > 992) close(); });
  }

  ready(function () {
    startClock();
    setupSidebar();
    applyChartDefaults();
  });

  /* ------------------------------------------------------------------ */
  /* Public object                                                       */
  /* ------------------------------------------------------------------ */
  window.App = {
    qs: qs, qsa: qsa, esc: esc, debounce: debounce, icon: icon, ready: ready,
    money: money, moneyShort: moneyShort, num: num, date: date, dateTime: dateTime,
    shortDate: shortDate, daysText: daysText,
    api: api, ApiError: ApiError,
    toast: toast, modal: modal, confirm: confirmDialog,
    badge: badge, stockBadge: stockBadge, expiryBadge: expiryBadge, riskBadge: riskBadge,
    trendBadge: trendBadge, compareBadge: compareBadge, billBadge: billBadge, riskBar: riskBar,
    statCard: statCard, loading: loading, empty: empty, setBusy: setBusy,
    markInvalid: markInvalid, clearInvalid: clearInvalid,
    cssVar: cssVar, palette: palette, chart: chart, applyChartDefaults: applyChartDefaults,
    onThemeChange: onThemeChange, themeChanged: themeChanged
  };
})();