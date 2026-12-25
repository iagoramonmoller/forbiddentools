"use strict";
/* Casca de la nueva interfaz: barra lateral, rutas por módulo y puente con Python (pywebview js_api). */

/* Los íconos de la barra lateral son los SVG del Figma (img/nav/*.svg), pintados con la máscara CSS .nav-ico (siguen el color del texto). */
const ICON = {
  lock: "M7 11V8a5 5 0 0 1 10 0v3M6 11h12v9H6z",
};
const NAV_ICON = { project: "projeto", cards: "cartas", fusions: "fusoes", opponents: "oponentes", drops: "drops", starter: "baralho",
  engine: "motor", title: "tela", preview: "previa", preferences: "preferencias", log: "registro", danger: "peligro" };
const navIcon = (id) => el("span", { class: "nav-ico", "data-ico": NAV_ICON[id], "aria-hidden": "true" });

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

const app = { state: null, texts: {}, route: "project", banner: null };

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
      }, navIcon(m.id), t(m.label));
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

const langName = (l) => ({ pt: t("ui.prefs.lang_pt"), en: t("ui.prefs.lang_en"), es: t("ui.prefs.lang_es") })[l];

function renderFooter() {
  const c = document.getElementById("lang-seg");
  c.replaceChildren(...app.state.languages.map(l => el("button", { type: "button", "aria-pressed": String(l === app.state.language), "data-value": l,
    title: langName(l), onclick: () => setLanguage(l) }, el("img", { class: "flag", src: "img/flags/" + l + ".svg", alt: "" }), l.toUpperCase())));
}

const WIDE = ["project", "engine", "title", "danger", "preferences"];
const PANEL_SCREENS = ["cards", "fusions", "opponents", "drops", "starter", "preview", "log"];

function renderScreen() {
  const m = ALL.find(x => x.id === app.route) || ALL[0];
  const screen = document.getElementById("screen");
  const screens = { cards: Cards, fusions: Fusions, opponents: Opponents, drops: Drops, starter: Starter, engine: Engine, title: TitleScreen,
    preview: PreviewScreen, preferences: Prefs, log: LogScreen, danger: Danger };
  screen.classList.toggle("has-panels", PANEL_SCREENS.includes(m.id));
  screen.classList.toggle("wide", WIDE.includes(m.id));
  screen.classList.toggle("proj", m.id === "project");
  const mod = screens[m.id];
  const actions = mod && mod.headerActions ? mod.headerActions() : [];
  const kids = [el("div", { class: "screen-head" }, el("div", {}, el("h1", {}, t(m.label)), el("p", { class: "subtitle" }, t(m.sub))),
    actions.length ? el("div", { class: "head-actions" }, actions) : null)];
  if (m.id === "project") kids.push(...Project.render());
  else if (mod) kids.push(...mod.render());
  else kids.push(el("div", { class: "placeholder" }, t("ui.placeholder.soon")));
  screen.replaceChildren(...kids);
}

function applyStaticTexts() {
  document.documentElement.lang = app.state.language;
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = t(n.dataset.i18n);
  document.documentElement.dataset.theme = app.state.theme;
  document.getElementById("brand-logo").alt = t("ui.app.title");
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
  if (event === "log") LogScreen.onEntry(payload);
  if (event === "generate") Generate.onEvent(payload);
  if (event === "progress" && progressHandler) progressHandler(payload);
  if (event === "close_requested") Project.onCloseRequested();
  if (event === "update_available") Updates.onAvailable(payload);
  if (event === "update_progress") Updates.onProgress(payload);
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
  Updates.startup();
}

if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);
