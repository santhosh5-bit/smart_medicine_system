/* ==========================================================================
   inventory.js - Medicine Inventory page
   Medicines, batches and suppliers, using the shared helpers in main.js (App).
   ========================================================================== */

(function () {
  "use strict";

  var state = { medicines: [], suppliers: [], categories: [] };
  var UNITS = ["Tablet", "Strip", "Capsule", "Bottle", "Tube", "Vial", "Inhaler", "Sachet", "Box"];

  /* ----------------------------- Form helpers --------------------------- */
  function value(v) { return v === undefined || v === null ? "" : App.esc(v); }

  function field(name, label, o) {
    o = o || {};
    return '<div class="form-group' + (o.full ? " full" : "") + '">' +
      '<label for="f_' + name + '">' + label + (o.req ? ' <span class="req">*</span>' : "") + '</label>' +
      '<input class="input" id="f_' + name + '" name="' + name + '" type="' + (o.type || "text") + '" value="' + value(o.value) + '"' +
      (o.placeholder ? ' placeholder="' + App.esc(o.placeholder) + '"' : "") +
      (o.list ? ' list="' + o.list + '"' : "") +
      (o.disabled ? " disabled" : "") + (o.attrs ? " " + o.attrs : "") + '>' +
      (o.hint ? '<div class="form-hint">' + o.hint + '</div>' : "") + '</div>';
  }

  function selectField(name, label, options, selected, o) {
    o = o || {};
    return '<div class="form-group' + (o.full ? " full" : "") + '">' +
      '<label for="f_' + name + '">' + label + (o.req ? ' <span class="req">*</span>' : "") + '</label>' +
      '<select class="select" id="f_' + name + '" name="' + name + '">' +
      options.map(function (opt) {
        return '<option value="' + App.esc(opt[0]) + '"' + (String(opt[0]) === String(selected) ? " selected" : "") + '>' +
          App.esc(opt[1]) + '</option>';
      }).join("") + '</select></div>';
  }

  function read(modal) {
    var out = {};
    App.qsa("[name]", modal.body).forEach(function (el) { out[el.name] = el.value.trim(); });
    return out;
  }

  function showError(modal, message) {
    var box = App.qs(".form-error", modal.body);
    if (box) box.textContent = message || "";
  }

  function flag(modal, name, message) {
    App.markInvalid(App.qs('[name="' + name + '"]', modal.body), message);
    return false;
  }

  function isWhole(text) { return /^\d+$/.test(text); }
  function isPositive(text) { return text !== "" && isFinite(Number(text)) && Number(text) > 0; }

  /* Run a save request inside a modal: shows errors, keeps the modal open on failure */
  function submit(modal, request, successMessage, afterSave) {
    showError(modal, "");
    modal.setBusy(true);
    return request().then(function (result) {
      App.toast(successMessage, "success");
      return Promise.resolve(afterSave ? afterSave(result) : null).then(function () { return true; });
    }).catch(function (error) {
      showError(modal, error.message);
      return false;
    }).then(function (done) {
      modal.setBusy(false);
      return done;
    });
  }

  function supplierOptions(blankLabel) {
    return [["", blankLabel]].concat(state.suppliers.map(function (s) {
      return [s.supplier_id, s.name + " (" + s.lead_time_days + " days)"];
    }));
  }

  /* ----------------------------- Loading -------------------------------- */
  function loadSuppliers() {
    return App.api.get("/api/suppliers").then(function (rows) {
      state.suppliers = rows;
      var select = App.qs("#supplierFilter");
      var current = select.value;
      select.innerHTML = '<option value="">All suppliers</option>' + rows.map(function (s) {
        return '<option value="' + s.supplier_id + '">' + App.esc(s.name) + '</option>';
      }).join("");
      select.value = current;
    });
  }

  function loadCategories() {
    return App.api.get("/api/categories").then(function (rows) {
      state.categories = rows;
      var select = App.qs("#categoryFilter");
      var current = select.value;
      select.innerHTML = '<option value="">All categories</option>' + rows.map(function (c) {
        return '<option value="' + App.esc(c) + '">' + App.esc(c) + '</option>';
      }).join("");
      select.value = current;
      App.qs("#categoryList").innerHTML = rows.map(function (c) {
        return '<option value="' + App.esc(c) + '"></option>';
      }).join("");
    });
  }

  function loadSummary() {
    return App.api.get("/api/inventory/summary").then(function (s) {
      App.qs("#summaryCards").innerHTML = [
        App.statCard({ label: "Medicines", value: App.num(s.total_medicines), icon: "inventory", meta: "Active records" }),
        App.statCard({ label: "Units in stock", value: App.num(s.total_quantity), icon: "dashboard", tone: "info", meta: "Not expired" }),
        App.statCard({ label: "Stock value", value: App.moneyShort(s.stock_value), icon: "analytics", tone: "success", meta: "At selling price" }),
        App.statCard({ label: "Low / out of stock", value: s.low_stock + " / " + s.out_of_stock, icon: "alert", tone: "warning", meta: "Threshold method" }),
        App.statCard({ label: "Expired units", value: App.num(s.expired_quantity), icon: "expiry", tone: "danger", meta: "Still on the shelf" })
      ].join("");
    });
  }

  function loadMedicines() {
    var params = {
      search: App.qs("#searchInput").value.trim(),
      category: App.qs("#categoryFilter").value,
      status: App.qs("#statusFilter").value,
      supplier_id: App.qs("#supplierFilter").value
    };
    return App.api.get("/api/medicines", params).then(function (rows) {
      state.medicines = rows;
      renderTable();
    }).catch(function (error) {
      App.toast(error.message, "error");
      App.qs("#medicineBody").innerHTML = '<tr><td colspan="9" class="table-empty">' + App.esc(error.message) + '</td></tr>';
    });
  }

  function reloadAll() {
    return Promise.all([loadSummary(), loadCategories(), loadMedicines()]).catch(function (e) {
      App.toast(e.message, "error");
    });
  }

  /* ----------------------------- Table ---------------------------------- */
  function renderTable() {
    var body = App.qs("#medicineBody");
    var rows = state.medicines;
    App.qs("#countNote").textContent = rows.length + " medicine" + (rows.length === 1 ? "" : "s") + " shown.";

    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="9" class="table-empty">No medicines match your search.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (m) {
      var expired = m.expired_stock > 0
        ? '<div class="cell-sub text-danger">' + App.num(m.expired_stock) + ' expired</div>' : "";
      return '<tr' + (m.status === "OUT_OF_STOCK" ? ' class="row-danger"' : "") + '>' +
        '<td><div class="cell-main">' + App.esc(m.name) + '</div>' +
        '<div class="cell-sub">' + App.esc(m.medicine_code) + (m.dosage ? " &middot; " + App.esc(m.dosage) : "") + '</div></td>' +
        '<td>' + App.esc(m.category) + '</td>' +
        '<td><div>' + App.esc(m.supplier_name || "\u2014") + '</div>' +
        '<div class="cell-sub">' + (m.supplier_name ? "Lead time " + m.lead_time_days + " days" : "") + '</div></td>' +
        '<td class="num"><div class="cell-main">' + App.num(m.sellable_stock) + '</div>' +
        '<div class="cell-sub">' + App.esc(m.unit) + '(s) &middot; ' + m.batch_count + ' batch' + (m.batch_count === 1 ? "" : "es") + '</div>' + expired + '</td>' +
        '<td class="num">' + App.num(m.reorder_level) + '</td>' +
        '<td class="num">' + App.money(m.unit_price) + '</td>' +
        '<td>' + App.date(m.nearest_expiry) + '</td>' +
        '<td>' + App.stockBadge(m.status) + '</td>' +
        '<td><div class="row-actions">' +
          '<button class="btn btn-ghost btn-icon" data-action="batches" data-id="' + m.medicine_id + '" title="View batches">' + App.icon("eye") + '</button>' +
          '<button class="btn btn-ghost btn-icon" data-action="edit" data-id="' + m.medicine_id + '" title="Edit">' + App.icon("edit") + '</button>' +
          '<button class="btn btn-ghost btn-icon btn-danger-soft" data-action="delete" data-id="' + m.medicine_id + '" title="Delete">' + App.icon("trash") + '</button>' +
        '</div></td></tr>';
    }).join("");
  }

  function findMedicine(id) {
    for (var i = 0; i < state.medicines.length; i++) {
      if (state.medicines[i].medicine_id === Number(id)) return state.medicines[i];
    }
    return null;
  }

  /* ----------------------------- Medicine form -------------------------- */
  function openMedicineForm(med) {
    var editing = !!med;
    med = med || {};
    var today = new Date().toISOString().slice(0, 10);

    var html = '<div class="form-error"></div><div class="form-grid" style="margin-top:12px">' +
      field("medicine_code", "Medicine code", { value: med.medicine_code, disabled: editing, placeholder: "Automatic", hint: editing ? "The code cannot be changed." : "Leave as it is for the next free code." }) +
      field("name", "Medicine name", { value: med.name, req: true, placeholder: "e.g. Paracetamol" }) +
      field("category", "Category", { value: med.category, req: true, list: "categoryList", placeholder: "e.g. Analgesic" }) +
      field("dosage", "Dosage", { value: med.dosage, placeholder: "e.g. 500 mg" }) +
      selectField("unit", "Unit", UNITS.map(function (u) { return [u, u]; }), med.unit || "Tablet") +
      field("unit_price", "Unit price (Rs.)", { value: med.unit_price, req: true, type: "number", attrs: 'min="0" step="0.01"' }) +
      field("reorder_level", "Reorder level (threshold)", { value: editing ? med.reorder_level : 20, type: "number", attrs: 'min="0" step="1"', hint: "Low-stock alert level." }) +
      selectField("supplier_id", "Supplier", supplierOptions("No supplier"), med.supplier_id || "");

    if (!editing) {
      html += '<div class="full"><h4 style="margin:6px 0 2px">Opening batch <span class="text-muted" style="font-weight:400;font-size:13px">(optional)</span></h4>' +
        '<div class="form-hint">Fill this in to add the first stock together with the medicine.</div></div>' +
        field("batch_number", "Batch number", { placeholder: "e.g. B001-01" }) +
        field("quantity", "Quantity", { type: "number", attrs: 'min="1" step="1"' }) +
        field("manufacture_date", "Manufacture date", { type: "date" }) +
        field("expiry_date", "Expiry date", { type: "date" }) +
        field("purchase_price", "Purchase price per unit (Rs.)", { type: "number", attrs: 'min="0" step="0.01"' }) +
        field("received_date", "Received date", { type: "date", value: today });
    }
    html += "</div>";

    var modal = App.modal({
      title: editing ? "Edit medicine" : "Add medicine",
      size: "lg",
      body: html,
      buttons: [
        { label: "Cancel", className: "btn-secondary" },
        { label: editing ? "Save changes" : "Add medicine", className: "btn-primary", close: false,
          onClick: function (m) { return saveMedicine(m, med, editing); } }
      ],
      onOpen: function (m) {
        if (!editing) {
          App.api.get("/api/medicines/next-code").then(function (r) {
            var input = App.qs('[name="medicine_code"]', m.body);
            if (input && !input.value) input.value = r.medicine_code;
          }).catch(function () { /* the server picks a code anyway */ });
        }
      }
    });
    return modal;
  }

  function saveMedicine(modal, med, editing) {
    App.clearInvalid(modal.body);
    var d = read(modal);
    var ok = true;

    if (!d.name) ok = flag(modal, "name", "Medicine name is required.");
    if (!d.category) ok = flag(modal, "category", "Category is required.");
    if (!isPositive(d.unit_price)) ok = flag(modal, "unit_price", "Enter a price greater than 0.");
    if (d.reorder_level !== "" && !isWhole(d.reorder_level)) ok = flag(modal, "reorder_level", "Use a whole number, 0 or more.");

    if (!editing) {
      var hasBatch = d.batch_number || d.expiry_date || d.quantity;
      if (hasBatch) {
        if (!d.batch_number) ok = flag(modal, "batch_number", "Batch number is required.");
        if (!d.expiry_date) ok = flag(modal, "expiry_date", "Expiry date is required.");
        if (!isWhole(d.quantity) || Number(d.quantity) < 1) ok = flag(modal, "quantity", "Enter a whole number of at least 1.");
        if (d.expiry_date && d.expiry_date < new Date().toISOString().slice(0, 10)) ok = flag(modal, "expiry_date", "This batch has already expired.");
        if (d.manufacture_date && d.expiry_date && d.manufacture_date >= d.expiry_date) ok = flag(modal, "expiry_date", "Expiry must be after the manufacture date.");
        if (d.purchase_price !== "" && !(Number(d.purchase_price) >= 0)) ok = flag(modal, "purchase_price", "Enter 0 or more.");
      }
    }
    if (!ok) { showError(modal, "Please fix the highlighted fields."); return false; }

    return submit(modal, function () {
      return editing
        ? App.api.put("/api/medicines/" + med.medicine_id, d)
        : App.api.post("/api/medicines", d);
    }, editing ? "Medicine updated." : "Medicine added.", reloadAll);
  }

  function deleteMedicine(med) {
    App.confirm({
      title: "Delete medicine?",
      message: "Delete " + med.name + "? It will disappear from every screen. Old bills and sales history are kept.",
      confirmText: "Delete", danger: true
    }).then(function (yes) {
      if (!yes) return;
      App.api.delete("/api/medicines/" + med.medicine_id).then(function () {
        App.toast(med.name + " was deleted.", "success");
        return reloadAll();
      }).catch(function (e) { App.toast(e.message, "error"); });
    });
  }

  /* ----------------------------- Batches -------------------------------- */
  function openBatches(medicineId) {
    var inst = App.modal({
      title: "Batches", size: "lg", body: "",
      buttons: [{ label: "Close", className: "btn-secondary" }]
    });
    App.loading(inst.body);

    function render() {
      return App.api.get("/api/medicines/" + medicineId).then(function (med) {
        App.qs(".modal-title", inst.el).textContent = "Batches of " + med.name;
        var rows = med.batches;
        inst.body.innerHTML =
          '<div class="flex-between mb" style="flex-wrap:wrap">' +
            '<div><strong>' + App.num(med.sellable_stock) + '</strong> ' + App.esc(med.unit) + '(s) sellable &middot; ' +
            stockLine(med) + '</div>' +
            '<button class="btn btn-primary btn-sm" data-action="add-batch">' + App.icon("plus") + ' Add batch</button></div>' +
          '<div class="table-wrap"><table class="table"><thead><tr>' +
          '<th>Batch</th><th>Manufactured</th><th>Expiry</th><th>Time left</th><th class="num">Quantity</th>' +
          '<th class="num">Cost</th><th class="num">Actions</th></tr></thead><tbody>' +
          (rows.length ? rows.map(function (b) {
            return '<tr' + (b.expiry_status === "EXPIRED" ? ' class="row-danger"' : "") + '>' +
              '<td class="cell-main">' + App.esc(b.batch_number) + '</td>' +
              '<td>' + App.date(b.manufacture_date) + '</td>' +
              '<td>' + App.date(b.expiry_date) + '</td>' +
              '<td>' + App.expiryBadge(b.expiry_status) + '<div class="cell-sub">' + App.daysText(b.days_to_expiry) + '</div></td>' +
              '<td class="num">' + App.num(b.quantity) + '</td>' +
              '<td class="num">' + App.money(b.purchase_price) + '</td>' +
              '<td><div class="row-actions">' +
                '<button class="btn btn-ghost btn-icon" data-action="edit-batch" data-id="' + b.batch_id + '" title="Edit">' + App.icon("edit") + '</button>' +
                '<button class="btn btn-ghost btn-icon btn-danger-soft" data-action="delete-batch" data-id="' + b.batch_id + '" title="Delete">' + App.icon("trash") + '</button>' +
              '</div></td></tr>';
          }).join("") : '<tr><td colspan="7" class="table-empty">No batches yet. Add the first one.</td></tr>') +
          '</tbody></table></div>' +
          '<p class="form-hint" style="margin-top:12px">Sales use the batch that expires first (FEFO). A batch that appears on a bill cannot be deleted: set its quantity to 0 instead.</p>';
        inst.batches = rows;
      }).catch(function (e) {
        inst.body.innerHTML = '<div class="notice notice-danger">' + App.esc(e.message) + '</div>';
      });
    }

    function stockLine(med) {
      return med.expired_stock > 0
        ? '<span class="text-danger">' + App.num(med.expired_stock) + ' expired</span>'
        : '<span class="text-muted">no expired stock</span>';
    }

    function changed() { return Promise.all([render(), reloadAll()]); }

    inst.body.addEventListener("click", function (event) {
      var btn = event.target.closest("[data-action]");
      if (!btn) return;
      var action = btn.getAttribute("data-action");
      var id = Number(btn.getAttribute("data-id"));
      var batch = (inst.batches || []).filter(function (b) { return b.batch_id === id; })[0];

      if (action === "add-batch") openBatchForm(medicineId, null, changed);
      if (action === "edit-batch" && batch) openBatchForm(medicineId, batch, changed);
      if (action === "delete-batch" && batch) {
        App.confirm({
          title: "Delete batch?",
          message: "Delete batch " + batch.batch_number + " (" + batch.quantity + " units)? Use this only for a batch added by mistake.",
          confirmText: "Delete", danger: true
        }).then(function (yes) {
          if (!yes) return;
          App.api.delete("/api/batches/" + id).then(function () {
            App.toast("Batch deleted.", "success");
            return changed();
          }).catch(function (e) { App.toast(e.message, "error"); });
        });
      }
    });

    render();
  }

  function openBatchForm(medicineId, batch, onSaved) {
    var editing = !!batch;
    batch = batch || {};
    var today = new Date().toISOString().slice(0, 10);

    var html = '<div class="form-error"></div><div class="form-grid" style="margin-top:12px">' +
      field("batch_number", "Batch number", { value: batch.batch_number, req: true }) +
      field("quantity", "Quantity", { value: batch.quantity, req: true, type: "number", attrs: 'min="' + (editing ? 0 : 1) + '" step="1"',
        hint: editing ? "Changing the quantity is recorded as a stock adjustment." : "" }) +
      field("manufacture_date", "Manufacture date", { value: batch.manufacture_date, type: "date" }) +
      field("expiry_date", "Expiry date", { value: batch.expiry_date, req: true, type: "date" }) +
      field("purchase_price", "Purchase price per unit (Rs.)", { value: batch.purchase_price || "", type: "number", attrs: 'min="0" step="0.01"' }) +
      field("received_date", "Received date", { value: batch.received_date || today, type: "date" }) +
      '</div>';

    App.modal({
      title: editing ? "Edit batch" : "Add batch", body: html,
      buttons: [
        { label: "Cancel", className: "btn-secondary" },
        { label: editing ? "Save changes" : "Add batch", className: "btn-primary", close: false,
          onClick: function (m) {
            App.clearInvalid(m.body);
            var d = read(m);
            var ok = true;
            if (!d.batch_number) ok = flag(m, "batch_number", "Batch number is required.");
            if (!isWhole(d.quantity)) ok = flag(m, "quantity", "Enter a whole number.");
            else if (!editing && Number(d.quantity) < 1) ok = flag(m, "quantity", "Enter at least 1.");
            if (!d.expiry_date) ok = flag(m, "expiry_date", "Expiry date is required.");
            else if (!editing && d.expiry_date < today) ok = flag(m, "expiry_date", "This batch has already expired.");
            if (d.manufacture_date && d.expiry_date && d.manufacture_date >= d.expiry_date) ok = flag(m, "expiry_date", "Expiry must be after the manufacture date.");
            if (d.purchase_price !== "" && !(Number(d.purchase_price) >= 0)) ok = flag(m, "purchase_price", "Enter 0 or more.");
            if (!ok) { showError(m, "Please fix the highlighted fields."); return false; }

            return submit(m, function () {
              return editing
                ? App.api.put("/api/batches/" + batch.batch_id, d)
                : App.api.post("/api/medicines/" + medicineId + "/batches", d);
            }, editing ? "Batch updated." : "Batch added.", onSaved);
          } }
      ]
    });
  }

  /* ----------------------------- Suppliers ------------------------------ */
  function openSuppliers() {
    var inst = App.modal({
      title: "Suppliers", size: "lg", body: "",
      buttons: [{ label: "Close", className: "btn-secondary" }]
    });

    function render() {
      inst.body.innerHTML =
        '<div class="flex-between mb" style="flex-wrap:wrap"><span class="text-muted">The lead time is used to calculate reorder points.</span>' +
        '<button class="btn btn-primary btn-sm" data-action="add-supplier">' + App.icon("plus") + ' Add supplier</button></div>' +
        '<div class="table-wrap"><table class="table"><thead><tr><th>Supplier</th><th>Contact</th><th class="num">Lead time</th><th class="num">Medicines</th><th class="num">Actions</th></tr></thead><tbody>' +
        state.suppliers.map(function (s) {
          return '<tr><td><div class="cell-main">' + App.esc(s.name) + '</div><div class="cell-sub">' + App.esc(s.address || "") + '</div></td>' +
            '<td>' + App.esc(s.contact_person || "\u2014") + '<div class="cell-sub">' + App.esc(s.phone || "") + (s.email ? " &middot; " + App.esc(s.email) : "") + '</div></td>' +
            '<td class="num">' + s.lead_time_days + ' days</td><td class="num">' + s.medicine_count + '</td>' +
            '<td><div class="row-actions"><button class="btn btn-ghost btn-icon" data-action="edit-supplier" data-id="' + s.supplier_id + '" title="Edit">' + App.icon("edit") + '</button></div></td></tr>';
        }).join("") + '</tbody></table></div>';
    }

    function changed() {
      return loadSuppliers().then(function () { render(); return loadMedicines(); });
    }

    inst.body.addEventListener("click", function (event) {
      var btn = event.target.closest("[data-action]");
      if (!btn) return;
      if (btn.getAttribute("data-action") === "add-supplier") openSupplierForm(null, changed);
      if (btn.getAttribute("data-action") === "edit-supplier") {
        var id = Number(btn.getAttribute("data-id"));
        openSupplierForm(state.suppliers.filter(function (s) { return s.supplier_id === id; })[0], changed);
      }
    });

    loadSuppliers().then(render).catch(function (e) {
      inst.body.innerHTML = '<div class="notice notice-danger">' + App.esc(e.message) + '</div>';
    });
  }

  function openSupplierForm(sup, onSaved) {
    var editing = !!sup;
    sup = sup || {};
    var html = '<div class="form-error"></div><div class="form-grid" style="margin-top:12px">' +
      field("name", "Supplier name", { value: sup.name, req: true, full: true }) +
      field("contact_person", "Contact person", { value: sup.contact_person }) +
      field("phone", "Phone", { value: sup.phone, placeholder: "+91 98765 43210" }) +
      field("email", "Email", { value: sup.email, type: "email" }) +
      field("lead_time_days", "Lead time (days)", { value: editing ? sup.lead_time_days : 5, req: true, type: "number", attrs: 'min="0" step="1"', hint: "Days from order to delivery." }) +
      field("address", "Address", { value: sup.address, full: true }) +
      '</div>';

    App.modal({
      title: editing ? "Edit supplier" : "Add supplier", body: html,
      buttons: [
        { label: "Cancel", className: "btn-secondary" },
        { label: editing ? "Save changes" : "Add supplier", className: "btn-primary", close: false,
          onClick: function (m) {
            App.clearInvalid(m.body);
            var d = read(m);
            var ok = true;
            if (!d.name) ok = flag(m, "name", "Supplier name is required.");
            if (!isWhole(d.lead_time_days)) ok = flag(m, "lead_time_days", "Use a whole number, 0 or more.");
            if (d.phone && d.phone.replace(/\D/g, "").length < 7) ok = flag(m, "phone", "Enter at least 7 digits.");
            if (d.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(d.email)) ok = flag(m, "email", "Enter a valid email address.");
            if (!ok) { showError(m, "Please fix the highlighted fields."); return false; }

            return submit(m, function () {
              return editing ? App.api.put("/api/suppliers/" + sup.supplier_id, d) : App.api.post("/api/suppliers", d);
            }, editing ? "Supplier updated." : "Supplier added.", onSaved);
          } }
      ]
    });
  }

  /* ----------------------------- Events --------------------------------- */
  App.qs("#medicineBody").addEventListener("click", function (event) {
    var btn = event.target.closest("[data-action]");
    if (!btn) return;
    var med = findMedicine(btn.getAttribute("data-id"));
    if (!med) return;
    var action = btn.getAttribute("data-action");
    if (action === "batches") openBatches(med.medicine_id);
    if (action === "edit") openMedicineForm(med);
    if (action === "delete") deleteMedicine(med);
  });

  App.qs("#addMedicineBtn").addEventListener("click", function () { openMedicineForm(null); });
  App.qs("#suppliersBtn").addEventListener("click", openSuppliers);
  App.qs("#searchInput").addEventListener("input", App.debounce(loadMedicines, 300));
  ["#categoryFilter", "#statusFilter", "#supplierFilter"].forEach(function (id) {
    App.qs(id).addEventListener("change", loadMedicines);
  });
  App.qs("#clearFilters").addEventListener("click", function () {
    App.qs("#searchInput").value = "";
    ["#categoryFilter", "#statusFilter", "#supplierFilter"].forEach(function (id) { App.qs(id).value = ""; });
    loadMedicines();
  });

  /* ----------------------------- Start ---------------------------------- */
  App.qs("#medicineBody").innerHTML =
    '<tr><td colspan="9" class="table-empty"><span class="spinner"></span></td></tr>';
  loadSuppliers().then(reloadAll);
})();