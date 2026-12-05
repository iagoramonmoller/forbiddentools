"use strict";
/* Casca de la nueva interfaz: barra lateral, rutas por módulo y puente con Python (pywebview js_api). */

const ICON = {
  project: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  cards: "M6 3h9l3 3v15H6zM9 9h6M9 13h6",
  fusions: "M5 5l7 7-7 7M19 5l-7 7 7 7",
  opponents: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  drops: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M18 6l-2.5 2.5M8.5 15.5L6 18",
  starter: "M4 6h16v12H4zM8 6v12M16 6v12",
  engine: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 3v3M12 18v3M3 12h3M18 12h3",
  title: "M4 5h16v11H4zM8 20h8M12 16v4",
  preview: "M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  preferences: "M4 7h10M18 7h2M4 17h2M10 17h10M14 5v4M6 15v4",
  log: "M5 4h14v16H5zM8 9h8M8 13h8M8 17h5",
  danger: "M12 3l10 18H2zM12 10v5M12 18v.5",
  lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z",
};

/* Claves literales: así el test AST ve que cada clave del catálogo se usa. */
const MODULES = [
  { id: "project", label: "ui.module.project", sub: "ui.subtitle.project", open: true },
  { id: "cards", label: "ui.module.cards", sub: "ui.subtitle.cards" },
  { id: "fusions", label: "ui.module.fusions", sub: "ui.subtitle.fusions" },
  { id: "opponents", label: "ui.module.opponents", sub: "ui.subtitle.opponents" },
  { id: "drops", label: "ui.module.drops", sub: "ui.subtitle.drops" },
  { id: "starter", label: "ui.module.starter", sub: "ui.subtitle.starter" },
  { id: "engine", label: "ui.module.engine", sub: "ui.subtitle.engine" },
  { id: "title", label: "ui.module.title", sub: "ui.subtitle.title" },
  { id: "preview", label: "ui.module.preview", sub: "ui.subtitle.preview" },
];
const SYSTEM = [
  { id: "preferences", label: "ui.module.preferences", sub: "ui.subtitle.preferences", open: true },
  { id: "log", label: "ui.module.log", sub: "ui.subtitle.log", open: true },
  { id: "danger", label: "ui.module.danger", sub: "ui.subtitle.danger" },
];
const ALL = MODULES.concat(SYSTEM);

const app = { state: null, texts: {}, route: "project", logLines: [], banner: null };

function t(key, params) {
  let s = app.texts[key];
  if (s === undefined) return key;
  if (params) s = s.replace(/\{(\w+)\}/g, (m, k) => (k in params ? params[k] : m));
  return s;
}
const api = () => window.pywebview.api;

function isOpen(m) {
  return !!(app.state.iso_loaded || (app.state.always_open || []).includes(m.id));
}

function renderNav() {
  const nav = document.getElementById("nav");
  nav.replaceChildren();
  const section = (labelKey, list) => {
    nav.append(el("div", { class: "nav-section" }, t(labelKey)));
    for (const m of list) {
      const open = isOpen(m);
      const b = el("button", {
        class: "nav-item" + (app.route === m.id ? " active" : "") + (open ? "" : " locked"),
        "data-route": m.id, "aria-disabled": open ? false : "true",
        title: open ? false : t("ui.nav.locked"),
        onclick: () => { if (open) go(m.id); },
      }, svg(ICON[m.id], "ico"), t(m.label));
      if (!open) b.append(svg(ICON.lock, "lock"));
      nav.append(b);
    }
  };
  section("ui.nav.modules", MODULES);
  section("ui.nav.system", SYSTEM);
}

function renderTopbar() {
  const loaded = app.state.iso_loaded;
  const s = document.getElementById("iso-status");
  s.className = "iso-status " + (loaded ? "loaded" : "pending");
  s.textContent = loaded ? t("ui.status.loaded") : t("ui.status.pending");
  document.getElementById("iso-path").textContent = loaded ? app.state.iso_path : "";
  const u = document.getElementById("unsaved");
  u.hidden = !app.state.dirty;
  u.textContent = t("ui.topbar.unsaved");
}

function seg(containerId, items, current, onPick, light) {
  const c = document.getElementById(containerId) || containerId;
  c.replaceChildren(...items.map(([val, label]) =>
    el("button", { "aria-pressed": String(val === current), "data-value": val, onclick: () => onPick(val) }, label)));
}

function renderFooter() {
  seg("lang-seg", app.state.languages.map(l => [l, l.toUpperCase()]), app.state.language, setLanguage);
  seg("theme-seg", app.state.themes.map(m => [m, m === "light" ? t("ui.theme.light") : t("ui.theme.dark")]), app.state.theme, setTheme);
}

function renderScreen() {
  const m = ALL.find(x => x.id === app.route) || ALL[0];
  const screen = document.getElementById("screen");
  const panels = ["cards", "fusions", "opponents", "drops", "starter"].includes(m.id);
  const screens = { cards: Cards, fusions: Fusions, opponents: Opponents, drops: Drops, starter: Starter };
  screen.classList.toggle("has-panels", panels);
  const actions = screens[m.id] ? screens[m.id].headerActions() : [];
  const kids = [el("div", { class: "screen-head" }, el("div", {}, el("h1", {}, t(m.label)), el("p", { class: "subtitle" }, t(m.sub))),
    actions.length ? el("div", { class: "head-actions" }, actions) : null)];
  if (m.id === "project") kids.push(...Project.render());
  else if (m.id === "cards") kids.push(...Cards.render());
  else if (m.id === "fusions") kids.push(...Fusions.render());
  else if (m.id === "opponents") kids.push(...Opponents.render());
  else if (m.id === "drops") kids.push(...Drops.render());
  else if (m.id === "starter") kids.push(...Starter.render());
  else if (m.id === "preferences") kids.push(prefsCard());
  else if (m.id === "log") kids.push(el("pre", { class: "card", id: "log-box" }, app.logLines.join("\n")));
  else kids.push(el("div", { class: "placeholder" }, t("ui.placeholder.soon")));
  screen.replaceChildren(...kids);
}

function prefsCard() {
  const row = (label, id) => el("div", { class: "pref-row" }, el("span", {}, label), el("div", { class: "seg light", id }));
  const rem = UI.switch(t("ui.prefs.remember"), { checked: app.state.remember_session, onchange: async (v) => { app.state = await api().set_remember_session(v); } });
  const card = el("div", { class: "card" },
    row(t("ui.lang.label"), "pref-lang"), row(t("ui.theme.label"), "pref-theme"),
    el("div", { class: "pref-row stackrow" }, rem, el("div", { class: "muted" }, t("ui.prefs.remember_desc"))));
  queueMicrotask(() => {
    seg(document.getElementById("pref-lang"), app.state.languages.map(l => [l, l.toUpperCase()]), app.state.language, setLanguage);
    seg(document.getElementById("pref-theme"), app.state.themes.map(m => [m, m === "light" ? t("ui.theme.light") : t("ui.theme.dark")]), app.state.theme, setTheme);
  });
  return card;
}

function applyStaticTexts() {
  document.documentElement.lang = app.state.language;
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = t(n.dataset.i18n);
  document.documentElement.dataset.theme = app.state.theme;
}

function renderAll() {
  applyStaticTexts(); renderNav(); renderTopbar(); renderFooter(); renderScreen();
}

function go(id) {
  const m = ALL.find(x => x.id === id);
  if (!m || !isOpen(m)) id = "project";
  app.route = id;
  if (location.hash !== "#/" + id) history.replaceState(null, "", "#/" + id);
  renderNav(); renderScreen();
}

async function setLanguage(lang) {
  app.state = await api().set_language(lang);
  app.texts = await api().get_texts(lang);
  renderAll();
}
async function setTheme(theme) {
  app.state = await api().set_theme(theme);
  renderAll();
}
window.onBackendEvent = async function (event, payload) {
  if (event === "state") { app.state = payload; app.cardNames = null; CardView.cache.clear(); renderAll(); go(app.route); }
  if (event === "dirty") { app.state = Object.assign({}, app.state, { dirty: payload.dirty, project_path: payload.project_path, project_name: payload.project_name }); renderTopbar(); }
  if (event === "log") { app.logLines.push(payload); const b = document.getElementById("log-box"); if (b) b.textContent = app.logLines.join("\n"); }
  if (event === "progress" && progressHandler) progressHandler(payload);
  if (event === "close_requested") Project.onCloseRequested();
};

async function pollStatus() {
  try {
    const st = await api().get_project_status();
    if (app.state && (st.dirty !== app.state.dirty || st.project_name !== app.state.project_name)) {
      app.state = Object.assign({}, app.state, { dirty: st.dirty, project_path: st.project_path, project_name: st.project_name });
      renderTopbar();
    }
  } catch (e) { /* la ventana se está cerrando */ }
}

async function boot() {
  app.state = await api().get_state();
  app.texts = await api().get_texts(app.state.language);
  const hash = location.hash.replace(/^#\//, "");
  app.route = ALL.some(m => m.id === hash) ? hash : "project";
  renderAll(); go(app.route);
  setInterval(pollStatus, 2500);
  window.addEventListener("focus", pollStatus);
  const r = await Project.restoreLastSession();
}

if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);
