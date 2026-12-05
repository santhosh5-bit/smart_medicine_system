/* ==========================================================================
   theme.js - live theme customiser. Exposes one global object: Theme

   Theme.presets                 list of the 5 preset themes
   Theme.state()                 { mode, preset, custom }
   Theme.colors()                the 4 colours currently in use
   Theme.applyPreset(id)         switch to a preset (keeps light/dark mode)
   Theme.setMode("light"|"dark") switch mode (a preset keeps its own colours)
   Theme.toggleMode()            flip light / dark
   Theme.setCustom(key, hex)     key: "bg" | "sidebar" | "card" | "primary"
   Theme.reset()                 back to the default theme
   Theme.onChange(fn)            run code after every change

   Everything is applied by writing CSS variables on <html>, so the page
   changes instantly without a reload. The theme is saved in localStorage
   under "smartmed-theme" in the format base.html reads before drawing the page.
   ========================================================================== */

(function () {
  "use strict";

  var STORAGE_KEY = "smartmed-theme";

  /* ------------------------------------------------------------------ */
  /* Preset themes (each has a light and a dark version)                 */
  /* ------------------------------------------------------------------ */
  var PRESETS = [
    {
      id: "ocean", name: "Ocean Teal", note: "Clean and clinical (default)",
      light: { bg: "#f1f5f9", sidebar: "#0f2a43", card: "#ffffff", primary: "#0d9488" },
      dark:  { bg: "#0b1220", sidebar: "#0a101c", card: "#131c2e", primary: "#14b8a6" }
    },
    {
      id: "indigo", name: "Royal Indigo", note: "Modern and professional",
      light: { bg: "#f4f5ff", sidebar: "#1e1b4b", card: "#ffffff", primary: "#4f46e5" },
      dark:  { bg: "#0e0e22", sidebar: "#0a0a1d", card: "#18183a", primary: "#818cf8" }
    },
    {
      id: "rose", name: "Rose Blossom", note: "Warm and friendly",
      light: { bg: "#fdf2f4", sidebar: "#4a1d2c", card: "#ffffff", primary: "#e11d48" },
      dark:  { bg: "#190e13", sidebar: "#12070c", card: "#26151b", primary: "#fb7185" }
    },
    {
      id: "forest", name: "Forest Green", note: "Fresh and natural",
      light: { bg: "#f1f7f2", sidebar: "#14352a", card: "#ffffff", primary: "#16a34a" },
      dark:  { bg: "#0b140f", sidebar: "#07100b", card: "#13211a", primary: "#4ade80" }
    },
    {
      id: "amber", name: "Sunset Amber", note: "Bright and energetic",
      light: { bg: "#fff8ee", sidebar: "#3b2a14", card: "#ffffff", primary: "#d97706" },
      dark:  { bg: "#16110a", sidebar: "#100c06", card: "#221a0e", primary: "#fbbf24" }
    }
  ];

  var KEYS = ["bg", "sidebar", "card", "primary"];
  var DEFAULT_STATE = { mode: "light", preset: "ocean", custom: null };

  /* Every CSS variable this file may write (so old ones can be removed) */
  var VAR_NAMES = [
    "--bg", "--sidebar-bg", "--card-bg", "--primary", "--primary-contrast",
    "--sidebar-text", "--sidebar-text-active", "--sidebar-hover", "--sidebar-border",
    "--border", "--border-strong", "--input-bg", "--table-head-bg", "--table-row-hover", "--skeleton"
  ];

  var root = document.documentElement;
  var listeners = [];
  var state = load();

  /* ------------------------------------------------------------------ */
  /* Colour helpers                                                      */
  /* ------------------------------------------------------------------ */
  function isHex(value) {
    return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value);
  }

  /* Relative luminance, 0 (black) to 1 (white) */
  function luminance(hex) {
    var channels = [1, 3, 5].map(function (i) {
      var c = parseInt(hex.slice(i, i + 2), 16) / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2];
  }

  function findPreset(id) {
    for (var i = 0; i < PRESETS.length; i++) if (PRESETS[i].id === id) return PRESETS[i];
    return PRESETS[0];
  }

  function currentColors() {
    if (state.custom) return state.custom;
    return findPreset(state.preset)[state.mode];
  }

  /* ------------------------------------------------------------------ */
  /* Saving and loading                                                  */
  /* ------------------------------------------------------------------ */
  function load() {
    try {
      var saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (saved && (saved.mode === "light" || saved.mode === "dark")) {
        var custom = null;
        if (saved.custom && KEYS.every(function (k) { return isHex(saved.custom[k]); })) {
          custom = {};
          KEYS.forEach(function (k) { custom[k] = saved.custom[k].toLowerCase(); });
        }
        return {
          mode: saved.mode,
          preset: findPreset(saved.preset).id,
          custom: custom
        };
      }
    } catch (e) { /* damaged data: use the default theme */ }
    return { mode: DEFAULT_STATE.mode, preset: DEFAULT_STATE.preset, custom: null };
  }

  function save(vars) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({
        mode: state.mode, preset: state.preset, custom: state.custom, vars: vars
      }));
    } catch (e) { /* storage may be blocked: the theme just won't be remembered */ }
  }

  /* ------------------------------------------------------------------ */
  /* Turning the four colours into every CSS variable                    */
  /* ------------------------------------------------------------------ */
  function buildVars(colors, mode) {
    var vars = {
      "--bg": colors.bg,
      "--sidebar-bg": colors.sidebar,
      "--card-bg": colors.card,
      "--primary": colors.primary,
      "--primary-contrast": luminance(colors.primary) > 0.5 ? "#0f172a" : "#ffffff"
    };

    /* Sidebar text must be readable on any sidebar colour */
    if (luminance(colors.sidebar) > 0.5) {
      vars["--sidebar-text"] = "#475569";
      vars["--sidebar-text-active"] = "#0f172a";
      vars["--sidebar-hover"] = "rgba(15, 23, 42, 0.06)";
      vars["--sidebar-border"] = "rgba(15, 23, 42, 0.12)";
    } else {
      vars["--sidebar-text"] = mode === "dark" ? "#94a3b8" : "#b6c5d6";
      vars["--sidebar-text-active"] = "#ffffff";
      vars["--sidebar-hover"] = "rgba(255, 255, 255, 0.07)";
      vars["--sidebar-border"] = "rgba(255, 255, 255, 0.09)";
    }

    /* Borders, inputs and table shading follow the card colour */
    vars["--border"] = "color-mix(in srgb, var(--card-bg) 88%, var(--text))";
    vars["--border-strong"] = "color-mix(in srgb, var(--card-bg) 78%, var(--text))";
    vars["--input-bg"] = "color-mix(in srgb, var(--card-bg) 97%, var(--text))";
    vars["--table-head-bg"] = "color-mix(in srgb, var(--card-bg) 95%, var(--text))";
    vars["--table-row-hover"] = "color-mix(in srgb, var(--card-bg) 96%, var(--text))";
    vars["--skeleton"] = "color-mix(in srgb, var(--card-bg) 88%, var(--text))";
    return vars;
  }

  function apply(persist) {
    var colors = currentColors();

    /* Custom colours choose light or dark by how bright the card colour is,
       so text, status colours and charts always stay readable. */
    if (state.custom) state.mode = luminance(colors.card) < 0.4 ? "dark" : "light";

    var vars = buildVars(colors, state.mode);
    root.setAttribute("data-mode", state.mode);
    VAR_NAMES.forEach(function (name) { root.style.removeProperty(name); });
    Object.keys(vars).forEach(function (name) { root.style.setProperty(name, vars[name]); });

    if (persist !== false) save(vars);
    notify();
  }

  function notify() {
    if (window.App && typeof window.App.themeChanged === "function") window.App.themeChanged();
    listeners.forEach(function (fn) { try { fn(state); } catch (e) { console.error(e); } });
    document.dispatchEvent(new CustomEvent("themechange", { detail: state }));
  }

  /* ------------------------------------------------------------------ */
  /* Public actions                                                      */
  /* ------------------------------------------------------------------ */
  function applyPreset(id) {
    state.preset = findPreset(id).id;
    state.custom = null;
    apply();
  }

  function setMode(mode) {
    if (mode !== "light" && mode !== "dark") return;
    /* Switching mode returns to the preset's own colours for that mode */
    state.mode = mode;
    state.custom = null;
    apply();
  }

  function toggleMode() {
    setMode(state.mode === "dark" ? "light" : "dark");
  }

  function setCustom(key, hex) {
    if (KEYS.indexOf(key) === -1 || !isHex(hex)) return false;
    if (!state.custom) {
      var base = findPreset(state.preset)[state.mode];
      state.custom = { bg: base.bg, sidebar: base.sidebar, card: base.card, primary: base.primary };
    }
    state.custom[key] = hex.toLowerCase();
    apply();
    return true;
  }

  function reset() {
    state = { mode: DEFAULT_STATE.mode, preset: DEFAULT_STATE.preset, custom: null };
    try { localStorage.removeItem(STORAGE_KEY); } catch (e) { /* ignore */ }
    VAR_NAMES.forEach(function (name) { root.style.removeProperty(name); });
    root.setAttribute("data-mode", "light");
    notify();
  }

  window.Theme = {
    presets: PRESETS,
    state: function () { return { mode: state.mode, preset: state.preset, custom: state.custom }; },
    colors: function () {
      var c = currentColors();
      return { bg: c.bg, sidebar: c.sidebar, card: c.card, primary: c.primary };
    },
    applyPreset: applyPreset,
    setMode: setMode,
    toggleMode: toggleMode,
    setCustom: setCustom,
    reset: reset,
    onChange: function (fn) { listeners.push(fn); }
  };

  /* ------------------------------------------------------------------ */
  /* Start-up                                                            */
  /* ------------------------------------------------------------------ */
  var hasSaved = false;
  try { hasSaved = !!localStorage.getItem(STORAGE_KEY); } catch (e) { /* ignore */ }
  if (hasSaved) apply(false);          /* sync with what base.html already applied */

  var toggle = document.getElementById("themeToggle");
  if (toggle) toggle.addEventListener("click", toggleMode);
})();