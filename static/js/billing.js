/* ==========================================================================
   billing.js - Billing page
   Medicine search, current bill, FEFO preview, invoice, history, cancellation.
   Uses the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var cart = [];        // lines of the bill being made
  var results = [];     // medicines shown in the search list

  function round2(n) { return Math.round(n * 100) / 100; }
  function isWhole(text) { return /^\d+$/.test(text); }

  /* ----------------------------- Summary cards -------------------------- */
  function loadSummary() {
    return App.api.get("/api/billing/summary").then(function (s) {
      App.qs("#summaryCards").innerHTML = [
        App.statCard({ label: "Today's sales", value: App.money(s.today_sales), icon: "billing", tone: "success",
          meta: App.num(s.today_bills) + " bill(s)" }),
        App.statCard({ label: "Monthly sales", value: App.money(s.month_sales), icon: "analytics", tone: "success",
          meta: App.num(s.month_bills) + " bill(s) this month" }),
        App.statCard({ label: "Cancelled today", value: App.num(s.cancelled_today), icon: "x", tone: "danger",
          meta: "Stock was restored" })
      ].join("");
    }).catch(function (e) { App.toast(e.message, "error"); });
  }

  /* ----------------------------- Medicine search ------------------------ */
  function loadMedicines() {
    var search = App.qs("#medSearch").value.trim();
    return App.api.get("/api/billing/medicines", { search: search }).then(function (rows) {
      results = rows;
      renderResults();
    }).catch(function (e) {
      App.toast(e.message, "error");
      App.qs("#medResults").innerHTML = '<div class="notice notice-danger">' + App.esc(e.message) + '</div>';
    });
  }

  function renderResults() {
    var box = App.qs("#medResults");
    if (!results.length) { App.empty(box, "No medicine with stock matches your search."); return; }
    box.innerHTML = results.map(function (m) {
      var low = m.status === "LOW_STOCK" ? " " + App.stockBadge("LOW_STOCK") : "";
      return '<button type="button" class="med-pick" data-id="' + m.medicine_id + '">' +
        '<div><div class="cell-main">' + App.esc(m.name) +
        (m.dosage ? ' <span class="text-muted" style="font-weight:400">' + App.esc(m.dosage) + '</span>' : "") + '</div>' +
        '<div class="cell-sub">' + App.esc(m.medicine_code) + ' &middot; ' + App.esc(m.category) +
        ' &middot; expires ' + App.date(m.nearest_expiry) + '</div></div>' +
        '<div class="text-right"><div class="cell-main">' + App.money(m.unit_price) + '</div>' +
        '<div class="cell-sub">' + App.num(m.sellable_stock) + ' ' + App.esc(m.unit) + '(s)' + low + '</div></div>' +
        '</button>';
    }).join("");
  }

  /* ----------------------------- Current bill --------------------------- */
  function findLine(id) {
    for (var i = 0; i < cart.length; i++) if (cart[i].medicine_id === Number(id)) return cart[i];
    return null;
  }

  function addToCart(med) {
    var line = findLine(med.medicine_id);
    if (line) {
      if (line.quantity >= line.stock) {
        App.toast("Only " + line.stock + " unit(s) of " + line.name + " are available.", "warning");
        return;
      }
      line.quantity += 1;
    } else {
      line = { medicine_id: med.medicine_id, name: med.name, dosage: med.dosage, unit: med.unit,
        unit_price: med.unit_price, stock: med.sellable_stock, quantity: 1,
        token: 0, timer: null, fefoText: "", fefoBad: false };
      cart.push(line);
    }
    renderCart();
    refreshPreview(line);
  }

  function lineTotal(line) { return round2(line.quantity * line.unit_price); }
  function subtotal() { return round2(cart.reduce(function (sum, l) { return sum + lineTotal(l); }, 0)); }

  /* Returns the discount as a number, or NaN when the box holds something invalid */
  function readDiscount() {
    var text = App.qs("#discountInput").value.trim();
    if (text === "") return 0;
    var n = Number(text);
    return isFinite(n) && n >= 0 ? n : NaN;
  }

  function renderTotals() {
    var sub = subtotal();
    var discount = readDiscount();
    var bad = isNaN(discount) || discount > sub;
    App.qs("#discountInput").classList.toggle("invalid", bad);
    var applied = bad ? 0 : discount;
    App.qs("#subtotalText").textContent = App.money(sub);
    App.qs("#totalText").textContent = App.money(Math.max(0, round2(sub - applied)));
    App.qs("#confirmBill").disabled = !cart.length;
    var count = cart.length;
    App.qs("#billTitle").textContent = "Current bill" + (count ? " (" + count + " item" + (count === 1 ? "" : "s") + ")" : "");
  }

  function renderCart() {
    var box = App.qs("#billLines");
    if (!cart.length) {
      App.empty(box, "The bill is empty. Click a medicine on the left to add it.", "billing");
    } else {
      box.innerHTML = cart.map(function (l) {
        return '<div class="bill-line">' +
          '<div><div class="cell-main">' + App.esc(l.name) + (l.dosage ? ' <span class="text-muted" style="font-weight:400">' + App.esc(l.dosage) + '</span>' : "") + '</div>' +
          '<div class="cell-sub">' + App.money(l.unit_price) + ' per ' + App.esc(l.unit).toLowerCase() + ' &middot; ' + App.num(l.stock) + ' available</div>' +
          '<div class="cell-sub' + (l.fefoBad ? " text-danger" : "") + '" data-fefo="' + l.medicine_id + '">' + App.esc(l.fefoText) + '</div></div>' +
          '<input class="input qty-input" type="number" min="1" max="' + l.stock + '" step="1" value="' + l.quantity + '" data-qty="' + l.medicine_id + '" aria-label="Quantity of ' + App.esc(l.name) + '">' +
          '<strong data-total="' + l.medicine_id + '">' + App.money(lineTotal(l)) + '</strong>' +
          '<button type="button" class="btn btn-ghost btn-icon btn-danger-soft" data-remove="' + l.medicine_id + '" title="Remove">' + App.icon("trash") + '</button>' +
          '</div>';
      }).join("");
    }
    renderTotals();
  }

  /* Ask the server which batches this quantity would come from (changes nothing) */
  function setFefo(line, text, bad) {
    line.fefoText = text;
    line.fefoBad = bad;
    var el = App.qs('[data-fefo="' + line.medicine_id + '"]');
    if (el) {
      el.textContent = text;
      el.classList.toggle("text-danger", bad);
    }
  }

  function refreshPreview(line) {
    var token = ++line.token;
    App.api.get("/api/billing/preview", { medicine_id: line.medicine_id, quantity: line.quantity }).then(function (p) {
      if (token !== line.token) return;
      setFefo(line, "FEFO batches: " + p.allocations.map(function (a) {
        return a.batch_number + " x " + a.take + " (exp " + App.date(a.expiry_date) + ")";
      }).join(", "), false);
    }).catch(function (e) {
      if (token !== line.token) return;
      setFefo(line, e.message, true);
    });
  }

  function refreshLineNumbers(line) {
    var total = App.qs('[data-total="' + line.medicine_id + '"]');
    if (total) total.textContent = App.money(lineTotal(line));
    renderTotals();
    clearTimeout(line.timer);
    line.timer = setTimeout(function () { refreshPreview(line); }, 350);
  }

  App.qs("#billLines").addEventListener("input", function (event) {
    var input = event.target.closest("[data-qty]");
    if (!input) return;
    var line = findLine(input.getAttribute("data-qty"));
    var text = input.value.trim();
    if (!line || !isWhole(text)) return;
    var n = Number(text);
    if (n < 1 || n > line.stock) return;
    line.quantity = n;
    refreshLineNumbers(line);
  });

  App.qs("#billLines").addEventListener("change", function (event) {
    var input = event.target.closest("[data-qty]");
    if (!input) return;
    var line = findLine(input.getAttribute("data-qty"));
    if (!line) return;
    var text = input.value.trim();
    var n = isWhole(text) ? Number(text) : 1;
    if (n < 1) n = 1;
    if (n > line.stock) {
      n = line.stock;
      App.toast("Only " + line.stock + " unit(s) of " + line.name + " are available.", "warning");
    }
    line.quantity = n;
    input.value = n;
    refreshLineNumbers(line);
  });

  App.qs("#billLines").addEventListener("click", function (event) {
    var btn = event.target.closest("[data-remove]");
    if (!btn) return;
    var id = Number(btn.getAttribute("data-remove"));
    cart = cart.filter(function (l) { return l.medicine_id !== id; });
    renderCart();
  });

  App.qs("#discountInput").addEventListener("input", renderTotals);

  function clearBill() {
    cart = [];
    App.qs("#custName").value = "";
    App.qs("#custPhone").value = "";
    App.qs("#discountInput").value = "";
    App.qs("#billError").textContent = "";
    App.clearInvalid(App.qs("#custPhone").closest(".card-body"));
    renderCart();
  }

  /* ----------------------------- Confirm bill --------------------------- */
  function confirmBill() {
    var button = App.qs("#confirmBill");
    var errorBox = App.qs("#billError");
    var phoneInput = App.qs("#custPhone");
    errorBox.textContent = "";
    App.clearInvalid(phoneInput.closest(".card-body"));

    if (!cart.length) { App.toast("Add at least one medicine to the bill.", "warning"); return; }

    var phone = phoneInput.value.trim();
    if (phone && phone.replace(/\D/g, "").length < 7) {
      App.markInvalid(phoneInput, "Enter at least 7 digits.");
      errorBox.textContent = "Please fix the highlighted fields.";
      return;
    }
    var discount = readDiscount();
    if (isNaN(discount)) { errorBox.textContent = "Discount must be 0 or more."; return; }
    if (discount > subtotal()) { errorBox.textContent = "Discount cannot be more than the subtotal."; return; }

    var payload = {
      customer_name: App.qs("#custName").value.trim(),
      customer_phone: phone,
      discount: discount,
      items: cart.map(function (l) { return { medicine_id: l.medicine_id, quantity: l.quantity }; })
    };

    App.setBusy(button, true, "Saving bill...");
    App.api.post("/api/bills", payload).then(function (bill) {
      App.toast("Bill " + bill.bill_number + " saved. Stock updated.", "success");
      clearBill();
      showInvoice(bill);
      return Promise.all([loadMedicines(), loadHistory(), loadSummary()]);
    }).catch(function (error) {
      errorBox.textContent = error.message;
      App.toast(error.message, "error", "Bill not saved");
      loadMedicines();            // show the current stock again
    }).then(function () {
      App.setBusy(button, false);
      renderTotals();
    });
  }

  /* ----------------------------- Invoice -------------------------------- */
  function invoiceHtml(b) {
    var rows = b.items.map(function (i) {
      return '<tr><td><div class="cell-main">' + App.esc(i.medicine_name) + '</div>' +
        '<div class="cell-sub">' + App.esc(i.dosage || "") + '</div></td>' +
        '<td>' + App.esc(i.batch_number) + '<div class="cell-sub">exp ' + App.date(i.expiry_date) + '</div></td>' +
        '<td class="num">' + App.num(i.quantity) + '</td>' +
        '<td class="num">' + App.money(i.unit_price) + '</td>' +
        '<td class="num">' + App.money(i.line_total) + '</td></tr>';
    }).join("");

    return '<div class="invoice">' +
      '<div class="invoice-head"><h3>' + App.esc(b.pharmacy.name) + '</h3>' +
      '<div>' + App.esc(b.pharmacy.address) + '</div><div>Phone: ' + App.esc(b.pharmacy.phone) + '</div></div>' +
      '<div class="invoice-meta">' +
        '<div><div><strong>Bill no:</strong> ' + App.esc(b.bill_number) + '</div>' +
        '<div><strong>Date:</strong> ' + App.dateTime(b.created_at) + '</div></div>' +
        '<div><div><strong>Customer:</strong> ' + App.esc(b.customer_name) + '</div>' +
        (b.customer_phone ? '<div><strong>Phone:</strong> ' + App.esc(b.customer_phone) + '</div>' : "") +
        '<div><strong>Status:</strong> ' + App.esc(b.status) + '</div></div></div>' +
      (b.status === "CANCELLED"
        ? '<div class="notice notice-danger" style="margin-bottom:12px">This bill was cancelled on ' + App.dateTime(b.cancelled_at) + '. Its stock was restored.</div>' : "") +
      '<div class="table-wrap"><table class="table"><thead><tr><th>Medicine</th><th>Batch</th><th class="num">Qty</th><th class="num">Price</th><th class="num">Amount</th></tr></thead>' +
      '<tbody>' + rows + '</tbody></table></div>' +
      '<div class="bill-totals" style="margin-top:12px">' +
        '<div class="total-row"><span>Subtotal</span><span>' + App.money(b.subtotal) + '</span></div>' +
        (b.discount > 0 ? '<div class="total-row"><span>Discount</span><span>- ' + App.money(b.discount) + '</span></div>' : "") +
        (b.tax > 0 ? '<div class="total-row"><span>Tax</span><span>' + App.money(b.tax) + '</span></div>' : "") +
        '<div class="total-row grand"><span>Total</span><span>' + App.money(b.total) + '</span></div>' +
      '</div>' +
      '<p class="text-center text-muted" style="margin:16px 0 0">Thank you. Get well soon.</p>' +
      '</div>';
  }

  function showInvoice(bill) {
    App.modal({
      title: "Invoice " + bill.bill_number,
      size: "lg",
      body: invoiceHtml(bill),
      buttons: [
        { label: "Close", className: "btn-secondary" },
        { label: "Print", className: "btn-primary", close: false,
          onClick: function () { window.print(); return false; } }
      ]
    });
  }

  /* ----------------------------- Bill history --------------------------- */
  function loadHistory() {
    var from = App.qs("#histFrom").value;
    var to = App.qs("#histTo").value;
    if (from && to && from > to) {
      App.toast("The From date must not be after the To date.", "warning");
      return Promise.resolve();
    }
    var params = {
      search: App.qs("#histSearch").value.trim(),
      status: App.qs("#histStatus").value,
      date_from: from,
      date_to: to,
      limit: 50
    };
    return App.api.get("/api/bills", params).then(renderHistory).catch(function (e) {
      App.toast(e.message, "error");
      App.qs("#histBody").innerHTML = '<tr><td colspan="7" class="table-empty">' + App.esc(e.message) + '</td></tr>';
    });
  }

  function renderHistory(rows) {
    var body = App.qs("#histBody");
    App.qs("#histNote").textContent = rows.length + " bill" + (rows.length === 1 ? "" : "s") + " shown (latest 50 at most).";
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="7" class="table-empty">No bills match your filters.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (b) {
      var cancel = b.status === "CONFIRMED"
        ? '<button class="btn btn-ghost btn-icon btn-danger-soft" data-cancel="' + b.bill_id + '" data-number="' + App.esc(b.bill_number) + '" title="Cancel bill">' + App.icon("x") + '</button>' : "";
      return '<tr' + (b.status === "CANCELLED" ? ' class="row-muted"' : "") + '>' +
        '<td class="cell-main">' + App.esc(b.bill_number) + '</td>' +
        '<td>' + App.esc(b.customer_name) + (b.customer_phone ? '<div class="cell-sub">' + App.esc(b.customer_phone) + '</div>' : "") + '</td>' +
        '<td class="num">' + App.num(b.units) + '</td>' +
        '<td class="num">' + App.money(b.total) + '</td>' +
        '<td>' + App.dateTime(b.created_at) + '</td>' +
        '<td>' + App.billBadge(b.status) + '</td>' +
        '<td><div class="row-actions">' +
          '<button class="btn btn-ghost btn-icon" data-view="' + b.bill_id + '" title="View invoice">' + App.icon("eye") + '</button>' +
          cancel + '</div></td></tr>';
    }).join("");
  }

  App.qs("#histBody").addEventListener("click", function (event) {
    var view = event.target.closest("[data-view]");
    var cancel = event.target.closest("[data-cancel]");

    if (view) {
      App.api.get("/api/bills/" + view.getAttribute("data-view")).then(showInvoice)
        .catch(function (e) { App.toast(e.message, "error"); });
    }
    if (cancel) {
      var id = cancel.getAttribute("data-cancel");
      var number = cancel.getAttribute("data-number");
      App.confirm({
        title: "Cancel bill?",
        message: "Cancel " + number + "? The medicines go back into stock, and the bill will no longer count in sales or forecasts. This cannot be undone.",
        confirmText: "Cancel bill", cancelText: "Keep bill", danger: true
      }).then(function (yes) {
        if (!yes) return;
        App.api.post("/api/bills/" + id + "/cancel").then(function () {
          App.toast("Bill " + number + " cancelled. Stock restored.", "success");
          return Promise.all([loadHistory(), loadMedicines(), loadSummary()]);
        }).catch(function (e) { App.toast(e.message, "error"); });
      });
    }
  });

  /* ----------------------------- Events --------------------------------- */
  App.qs("#medResults").addEventListener("click", function (event) {
    var pick = event.target.closest(".med-pick");
    if (!pick) return;
    var id = Number(pick.getAttribute("data-id"));
    var med = results.filter(function (m) { return m.medicine_id === id; })[0];
    if (med) addToCart(med);
  });

  App.qs("#medSearch").addEventListener("input", App.debounce(loadMedicines, 250));
  App.qs("#medSearch").addEventListener("keydown", function (event) {
    if (event.key === "Enter" && results.length) {
      event.preventDefault();
      addToCart(results[0]);
    }
  });

  App.qs("#confirmBill").addEventListener("click", confirmBill);
  App.qs("#clearBill").addEventListener("click", function () {
    if (!cart.length) { clearBill(); return; }
    App.confirm({ title: "Clear this bill?", message: "All medicines on the current bill will be removed.", confirmText: "Clear" })
      .then(function (yes) { if (yes) clearBill(); });
  });

  App.qs("#histSearch").addEventListener("input", App.debounce(loadHistory, 300));
  ["#histStatus", "#histFrom", "#histTo"].forEach(function (id) {
    App.qs(id).addEventListener("change", loadHistory);
  });
  App.qs("#histClear").addEventListener("click", function () {
    App.qs("#histSearch").value = "";
    App.qs("#histStatus").value = "";
    App.qs("#histFrom").value = "";
    App.qs("#histTo").value = "";
    loadHistory();
  });

  /* ----------------------------- Start ---------------------------------- */
  renderCart();
  App.qs("#medResults").innerHTML = '<div class="loading-box"><span class="spinner"></span></div>';
  App.qs("#histBody").innerHTML = '<tr><td colspan="7" class="table-empty"><span class="spinner"></span></td></tr>';
  loadSummary();
  loadMedicines();
  loadHistory();
})();