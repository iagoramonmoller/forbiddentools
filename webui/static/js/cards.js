"use strict";
/* Pantalla Cartas (lista, inspector, representación gráfica) + utilidades compartidas con Fusiones:
   CardView (dibuja una carta), Restore (menú «Restaurar originales») y formato de números/plurales.
   Todos los textos salen de t(); las claves van como literales para que el test AST las vea. */

const TYPE_KEYS = ["ui.cardtype.0", "ui.cardtype.1", "ui.cardtype.2", "ui.cardtype.3", "ui.cardtype.4", "ui.cardtype.5",
  "ui.cardtype.6", "ui.cardtype.7", "ui.cardtype.8", "ui.cardtype.9", "ui.cardtype.10", "ui.cardtype.11", "ui.cardtype.12",
  "ui.cardtype.13", "ui.cardtype.14", "ui.cardtype.15", "ui.cardtype.16", "ui.cardtype.17", "ui.cardtype.18", "ui.cardtype.19",
  "ui.cardtype.20", "ui.cardtype.21", "ui.cardtype.22", "ui.cardtype.23"];
const STAR_KEYS = ["ui.star.0", "ui.star.1", "ui.star.2", "ui.star.3", "ui.star.4", "ui.star.5", "ui.star.6", "ui.star.7",
  "ui.star.8", "ui.star.9", "ui.star.10"];
const typeName = (id) => (TYPE_KEYS[id] ? t(TYPE_KEYS[id]) : "");
const starName = (id) => (STAR_KEYS[id] ? t(STAR_KEYS[id]) : "");
const LOCALES = { pt: "pt-BR", en: "en-US", es: "es-ES" };
const fmt = (n) => Number(n).toLocaleString(LOCALES[app.state.language] || "en-US");
const pad3 = (n) => String(n).padStart(3, "0");
/* Plural: se pasan las dos claves literales (singular, resto). */
const plural = (n, keyOne, keyOther, params) => t(n === 1 ? keyOne : keyOther, Object.assign({ n: fmt(n) }, params || {}));
const debounce = (fn, ms) => { let h; return (...a) => { clearTimeout(h); h = setTimeout(() => fn(...a), ms); }; };

/* Lista de las 722 cartas para los selectores de los diálogos (se pide una vez y se invalida al renombrar). */
async function cardOptions() {
  if (!app.cardNames) app.cardNames = await api().card_names();
  return app.cardNames.map(c => [String(c.id), "#" + pad3(c.id) + " " + c.name]);
}

/* ---------------------------------------------------------------- CardView */
const CardView = {
  cache: new Map(),
  async get(id) {
    if (!this.cache.has(id)) this.cache.set(id, await api().card_view(id));
    return this.cache.get(id);
  },
  render(v) {
    const dark = [20, 21, 22].includes(v.type_id);
    const magic = [20, 21, 23].includes(v.type_id);
    const root = el("div", { class: "fmcard", style: `--fc-frame:${v.theme.frame};--fc-border:${v.theme.border};--fc-inner:${v.theme.inner};--fc-box:${v.theme.box};--fc-text:${v.theme.text}` },
      el("div", { class: "fc-inner" }),
      el("div", { class: "fc-name" + (dark ? " dark" : "") }, el("span", {}, v.name),
        (v.gs1 || v.gs2) ? el("span", { class: "fc-gs" }, v.gs1_sym + " " + v.gs2_sym) : null),
      v.level > 0 ? el("div", { class: "fc-level" }, "★ ".repeat(v.level).trim()) : null,
      el("div", { class: "fc-art" }, v.art ? el("img", { src: v.art, alt: "" }) : null),
      el("div", { class: "fc-box" },
        el("div", { class: "fc-type" }, "【 " + typeName(v.type_id) + " 】"),
        el("div", { class: "fc-desc" }, v.description || ""),
        magic ? null : el("div", { class: "fc-stats" }, "ATK/" + v.atk + " DEF/" + v.def)),
      el("div", { class: "fc-foot" }, el("span", {}, "Pass: " + v.password), el("span", {}, fmt(v.cost) + " ★")));
    return root;
  },
};

/* ---------------------------------------------------------------- Restaurar originales */
/* Claves literales por alcance (el test AST las ve): menú, título, texto, casilla «solo lo seleccionado» y aviso. */
const RESTORE_KEYS = {
  cards: { menu: "ui.restore.menu_cards", title: "ui.restore.title_cards", body: "ui.restore.body_cards", only: "ui.restore.only_cards", toast: "ui.restore.toast_cards" },
  fusions: { menu: "ui.restore.menu_fusions", title: "ui.restore.title_fusions", body: "ui.restore.body_fusions", only: "ui.restore.only_fusions", toast: "ui.restore.toast_fusions" },
  opponents: { menu: "ui.restore.menu_opponents", title: "ui.restore.title_opponents", body: "ui.restore.body_opponents", only: "ui.restore.only_opponents", toast: "ui.restore.toast_opponents" },
  drops: { menu: "ui.restore.menu_drops", title: "ui.restore.title_drops", body: "ui.restore.body_drops", only: "ui.restore.only_drops", toast: "ui.restore.toast_drops" },
  starter: { menu: "ui.restore.menu_starter", title: "ui.restore.title_starter", body: "ui.restore.body_starter", only: "ui.restore.only_starter", toast: "ui.restore.toast_starter" },
};
const Restore = {
  /* getSelection() -> ids/pares elegidos; getPools() -> pools de drop (solo alcance «drops»). */
  button(scope, getSelection, refresh, getPools) {
    const btn = UI.button(t("ui.restore.button"), { kind: "secondary" });
    btn.append(svg(UI.icons.caret, "ico caret"));
    return UI.menu(btn, async () => {
      const info = await api().restore_info(scope);
      return [
        { label: t(RESTORE_KEYS[scope].menu), disabled: !info.available, onclick: () => Restore.dialog(scope, getSelection(), refresh, getPools ? getPools() : null) },
        { label: t("ui.restore.menu_undo"), disabled: !info.can_undo, onclick: async () => {
          const r = await api().restore_undo();
          if (r.ok) { UI.toast("success", t("ui.restore.toast_undone")); CardView.cache.clear(); await refresh(); }
        } },
      ];
    });
  },
  async dialog(scope, selection, refresh, pools) {
    const K = RESTORE_KEYS[scope];
    const info = await api().restore_info(scope);
    const only = UI.checkbox(t(K.only), { disabled: !selection.length });
    const ok = await UI.modal({
      title: t(K.title), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, el("div", {}, t(K.body, { n: fmt(info.size) })), only),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: t("ui.restore.run"), kind: "primary", value: true }],
    });
    if (ok !== true) return;
    const res = await api().restore_run(scope, only.input.checked ? selection : null, only.input.checked && pools ? pools : null);
    if (!res.ok && res.motivo) return;
    CardView.cache.clear();
    UI.toast(res.changed ? "success" : "info", res.changed ? t(K.toast, { changed: fmt(res.changed) }) : t("ui.restore.toast_nothing"));
    await refresh();
  },
};

/* ---------------------------------------------------------------- Pantalla Cartas */
const Cards = (() => {
  const S = { raw: [], sort: UI.Sort.state(), rows: [], total: 0, query: "", type: -1, sel: new Set(), primary: null, anchor: null, form: null, view: null, capacity: null };
  const refs = {};
  const api_ = () => window.pywebview.api;

  function headerActions() {
    refs.count = UI.tag("", "accent");
    updateCount();
    return [refs.count, Restore.button("cards", () => [...S.sel], () => reload(true))];
  }
  function updateCount() { if (refs.count) refs.count.textContent = t("ui.cards.count", { shown: fmt(S.rows.length), total: fmt(S.total) }); }

  function typeOptions() {
    const out = [["-1", t("ui.cards.type_all")]];
    for (let i = 0; i < TYPE_KEYS.length; i++) out.push([String(i), typeName(i)]);
    return out;
  }

  function render() {
    refs.list = el("div", { class: "panel-scroll list-wrap" });
    const search = UI.field("", { type: "search", id: "cards-q", placeholder: t("ui.cards.search"), value: S.query,
      oninput: debounce((e) => { S.query = e.target.value; reload(); }, 160) });
    const typeSel = UI.field("", { type: "select", id: "cards-type", options: typeOptions(), value: String(S.type),
      oninput: (e) => { S.type = parseInt(e.target.value, 10); reload(); } });
    refs.search = search.input;
    const listPanel = el("div", { class: "card panel" },
      el("div", { class: "toolbar" }, search, el("span", { class: "lbl" }, t("ui.cards.type")), el("div", { style: "width:130px" }, typeSel)),
      refs.list);
    refs.inspector = el("div", { class: "card panel" });
    refs.preview = el("div", { class: "card panel" });
    queueMicrotask(() => reload());
    return [el("div", { class: "panels cards-grid" }, listPanel, refs.inspector, refs.preview)];
  }

  /* Colunas ordenáveis da lista (só visualização: a seleção, o Shift e as setas seguem a ordem exibida). */
  const SORTS = () => ({ id: r => r.id, name: r => r.name, atk: r => Number(r.atk), def: r => Number(r.def), type: r => typeName(r.type_id),
    gs1: r => starName(r.gs1), gs2: r => starName(r.gs2), cost: r => Number(r.cost), password: r => r.password || "" });
  const resort = () => { S.rows = UI.Sort.apply(S.raw, S.sort, SORTS()); };

  async function reload(forceDetail) {
    const r = await api_().cards_list(S.query, S.type);
    S.raw = r.rows; S.total = r.total; resort();
    S.sel = new Set([...S.sel].filter(id => S.rows.some(x => x.id === id)));
    let changed = !!forceDetail;
    if (!S.rows.some(x => x.id === S.primary)) {
      S.primary = S.rows.length ? S.rows[0].id : null;
      S.sel = S.primary != null ? new Set([S.primary]) : new Set(); S.anchor = S.primary; changed = true;
    }
    drawList(); updateCount();
    if (S.pendingScroll != null) { const tr = refs.tbody && refs.tbody.querySelector(`tr[data-id="${S.pendingScroll}"]`); if (tr) tr.scrollIntoView({ block: "center" }); S.pendingScroll = null; }
    if (changed || !refs.inspector.firstChild) await loadDetail();
  }

  function rowEl(r) {
    const tr = el("tr", { "data-id": r.id, class: S.sel.has(r.id) ? "selected" : "" },
      el("td", { class: "muted-cell" }, "#" + pad3(r.id)), el("td", { class: "name" }, r.name), el("td", {}, r.atk), el("td", {}, r.def),
      el("td", {}, typeName(r.type_id)), el("td", {}, starName(r.gs1)), el("td", {}, starName(r.gs2)), el("td", {}, fmt(r.cost)),
      el("td", { class: r.password ? "" : "muted-cell" }, r.password || t("ui.cards.no_password")));
    return tr;
  }

  function drawList() {
    if (!S.rows.length) {
      refs.list.replaceChildren(UI.empty(t("ui.cards.empty_title"), t("ui.cards.empty_desc"), t("ui.cards.empty_clear"), () => {
        S.query = ""; S.type = -1; if (refs.search) refs.search.value = ""; const ts = document.getElementById("cards-type"); if (ts) ts.value = "-1"; reload();
      }));
      return;
    }
    const heads = [["id", "ui.cards.col_id"], ["name", "ui.cards.col_name"], ["atk", "ui.cards.col_atk"], ["def", "ui.cards.col_def"], ["type", "ui.cards.col_type"],
      ["gs1", "ui.cards.col_gs1"], ["gs2", "ui.cards.col_gs2"], ["cost", "ui.cards.col_cost"], ["password", "ui.cards.col_password"]];
    refs.tbody = el("tbody", {}, S.rows.map(rowEl));
    const table = el("table", { class: "table compact", tabindex: "0" }, el("thead", {}, el("tr", {}, heads.map(([k, h]) =>
      UI.Sort.th(t(h), k, S.sort, (n) => { S.sort = n; resort(); drawList(); })))), refs.tbody);
    table.addEventListener("click", onRowClick);
    table.addEventListener("keydown", onKey);
    refs.list.replaceChildren(table);
    const sel = refs.tbody.querySelector("tr.selected");
    if (sel) sel.scrollIntoView({ block: "nearest" });
  }

  function paintSel() {
    for (const tr of refs.tbody.children) tr.classList.toggle("selected", S.sel.has(Number(tr.dataset.id)));
  }

  async function onRowClick(e) {
    const tr = e.target.closest("tr[data-id]");
    if (!tr) return;
    await pick(Number(tr.dataset.id), e.shiftKey, e.ctrlKey || e.metaKey);
  }

  async function pick(id, shift, ctrl) {
    if (shift && S.anchor != null) {
      const ids = S.rows.map(r => r.id), a = ids.indexOf(S.anchor), b = ids.indexOf(id);
      S.sel = new Set(ids.slice(Math.min(a, b), Math.max(a, b) + 1));
    } else if (ctrl) {
      if (S.sel.has(id) && S.sel.size > 1) S.sel.delete(id); else S.sel.add(id);
      S.anchor = id;
    } else { S.sel = new Set([id]); S.anchor = id; }
    paintSel();
    if (S.primary !== id || !refs.inspector.firstChild) { S.primary = id; await loadDetail(); }
  }

  function onKey(e) {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const ids = S.rows.map(r => r.id), i = ids.indexOf(S.primary);
    const j = Math.max(0, Math.min(ids.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
    pick(ids[j], e.shiftKey, false).then(() => { const tr = refs.tbody.querySelector(`tr[data-id="${ids[j]}"]`); if (tr) tr.scrollIntoView({ block: "nearest" }); });
  }

  /* ----- inspector + vista de la carta */
  async function loadDetail() {
    if (S.primary == null) { refs.inspector.replaceChildren(el("div", { class: "muted" }, t("ui.cards.pick"))); refs.preview.replaceChildren(); return; }
    const d = await api_().card_get(S.primary);
    if (!d) return;
    S.form = d.form; S.view = d.view; S.capacity = d.capacity;
    buildInspector(d); buildPreview();
  }

  const FIELD_IDS = { name: "ci-name", atk: "ci-atk", def: "ci-def", password: "ci-password", cost: "ci-cost", description: "ci-desc" };

  function buildInspector(d) {
    const f = d.form;
    const fName = UI.field(t("ui.cards.f_name"), { id: "ci-name", value: f.name });
    const fAtk = UI.field(t("ui.cards.f_atk"), { id: "ci-atk", value: String(f.atk) });
    const fDef = UI.field(t("ui.cards.f_def"), { id: "ci-def", value: String(f.def) });
    const fType = UI.field(t("ui.cards.f_type"), { type: "select", id: "ci-type", options: [[String(f.type_id), typeName(f.type_id)]], value: String(f.type_id), disabled: true });
    const starOpts = STAR_KEYS.map((k, i) => [String(i), t(k)]);
    const fGs1 = UI.field(t("ui.cards.f_gs1"), { type: "select", id: "ci-gs1", options: starOpts, value: String(f.gs1) });
    const fGs2 = UI.field(t("ui.cards.f_gs2"), { type: "select", id: "ci-gs2", options: starOpts, value: String(f.gs2) });
    const fPass = UI.field(t("ui.cards.f_password"), { id: "ci-password", value: f.password });
    const fCost = UI.field(t("ui.cards.f_cost"), { id: "ci-cost", value: String(f.cost) });
    const ta = el("textarea", { class: "textarea", id: "ci-desc", rows: 3 });
    ta.value = f.description;
    const fDesc = el("div", { class: "field" }, el("div", { class: "label-row" }, el("label", { for: "ci-desc" }, t("ui.cards.f_desc")), el("span", { class: "counter", id: "cnt-desc" })), ta);
    for (const [fld, key] of [[fName, "name"]]) { const lab = fld.querySelector("label"); const row = el("div", { class: "label-row" }, lab, el("span", { class: "counter", id: "cnt-" + key })); fld.insertBefore(row, fld.firstChild); }
    refs.fields = { name: fName, atk: fAtk, def: fDef, password: fPass, cost: fCost, description: fDesc };
    refs.cap = el("div", { class: "cap-line" });
    refs.save = UI.button(t("ui.cards.save"), { onclick: () => save(false) });
    const addStarter = UI.button(t("ui.cards.add_starter"), { kind: "secondary", onclick: addToStarter });
    const head = el("div", { class: "panel-head" }, el("h2", {}, t("ui.cards.inspector")), UI.tag("#" + pad3(f.id), "accent"));
    refs.inspector.replaceChildren(head, el("div", { class: "panel-scroll" }, el("div", { class: "inspector" },
      fName, el("div", { class: "grid2" }, fAtk, fDef), fType, el("div", { class: "grid2" }, fGs1, fGs2),
      el("div", { class: "grid2" }, fPass, fCost), fDesc, refs.cap, refs.save, addStarter)));
    for (const id of ["ci-name", "ci-atk", "ci-def", "ci-password", "ci-cost", "ci-desc", "ci-gs1", "ci-gs2"]) {
      const n = document.getElementById(id);
      n.addEventListener(id.startsWith("ci-gs") ? "change" : "input", liveCheck);
    }
    applyCheck({ issues: [], counters: d.counters });
    setCapacity(d.capacity);
  }

  function readForm() {
    const v = id => document.getElementById(id).value;
    return { name: v("ci-name"), atk: v("ci-atk"), def: v("ci-def"), password: v("ci-password"), cost: v("ci-cost"), description: v("ci-desc"),
      gs1: parseInt(v("ci-gs1"), 10), gs2: parseInt(v("ci-gs2"), 10) };
  }

  const liveCheck = debounce(async () => {
    if (S.primary == null || !document.getElementById("ci-name")) return;
    const r = await api_().card_check(S.primary, readForm());
    applyCheck(r);
    if (r.view) { r.view.art = S.view.art; paintCard(r.view); }
  }, 120);

  function applyCheck(r) {
    for (const [key, node] of Object.entries(refs.fields)) {
      const errs = r.issues.filter(i => i.field === key);
      node.classList.toggle("error", errs.length > 0);
      for (const old of node.querySelectorAll(".field-error")) old.remove();
      for (const e of errs) node.append(el("div", { class: "field-error", role: "alert" }, e.text));
    }
    for (const [key, id] of [["name", "cnt-name"], ["description", "cnt-desc"]]) {
      const c = r.counters[key], n = document.getElementById(id);
      if (n) { n.textContent = t("ui.cards.counter", { letters: c.letters, max: c.max }); n.className = "counter " + c.level; }
    }
    refs.save.disabled = r.issues.length > 0;
  }

  function setCapacity(cap) {
    S.capacity = cap;
    refs.cap.textContent = cap.message;
    refs.cap.classList.toggle("bad", cap.status !== "ok");
  }

  function buildPreview() {
    const v = S.view;
    refs.stage = el("div", { class: "card-stage" });
    const clear = UI.button("×", { kind: "secondary", title: t("ui.cards.art_clear"), onclick: clearArt, disabled: !v.custom_art });
    clear.classList.add("icon-only"); clear.setAttribute("aria-label", t("ui.cards.art_clear")); clear.id = "art-clear";
    refs.sub = el("div", { class: "muted", id: "preview-sub", style: "margin-bottom:8px" });
    refs.preview.replaceChildren(
      el("div", { class: "panel-head", style: "margin-bottom:2px" }, el("h2", {}, t("ui.cards.preview_title"))), refs.sub, refs.stage,
      el("div", { class: "preview-actions" },
        el("div", { class: "row-2" }, UI.button(t("ui.cards.art_load"), { kind: "secondary", onclick: loadArt }), clear),
        UI.button(t("ui.cards.export_png"), { kind: "secondary", id: "card-export-png", title: t("ui.cards.export_png_help"), onclick: exportPng })));
    paintCard(v);
  }

  function paintCard(v) {
    refs.stage.replaceChildren(CardView.render(v));
    refs.sub.textContent = t(S.view.custom_art ? "ui.cards.preview_custom" : "ui.cards.preview_game");
    const c = document.getElementById("art-clear"); if (c) c.disabled = !S.view.custom_art;
  }

  /* ----- acciones */
  async function save(force) {
    const id = S.primary, form = readForm();
    const r = await api_().card_save(id, form, form.gs1, form.gs2, force);
    if (r.status === "invalid") { applyCheck({ issues: r.issues, counters: (await api_().card_check(id, form)).counters }); return; }
    if (r.status === "capacity") {
      const go = await UI.modal({ title: t("ui.cards.capacity_title"), closeLabel: t("ui.common.close"),
        body: el("div", { class: "stack" }, UI.banner("warn", t("ui.cards.capacity_usage", { needed: fmt(r.needed), capacity: fmt(r.capacity) })), el("div", {}, t("ui.cards.capacity_body"))),
        buttons: [{ label: t("ui.cards.capacity_back"), kind: "secondary", value: false }, { label: t("ui.cards.capacity_save"), kind: "primary", value: true }] });
      if (go === true) await save(true);
      return;
    }
    if (r.status !== "ok") return;
    app.cardNames = null; CardView.cache.clear();
    S.form = r.form; S.view = r.view;
    const row = S.rows.find(x => x.id === id);
    if (row) Object.assign(row, { name: r.form.name, atk: r.form.atk, def: r.form.def, gs1: r.form.gs1, gs2: r.form.gs2, cost: r.form.cost, password: r.form.password.match(/^(00000000|fffffffe|ffffffff)$/i) ? "" : r.form.password });
    const tr = refs.tbody && refs.tbody.querySelector(`tr[data-id="${id}"]`);
    if (tr) tr.replaceWith(rowEl(S.rows.find(x => x.id === id)));
    setCapacity(r.capacity); paintCard(r.view);
    UI.toast("success", t("ui.cards.toast_saved", { id: pad3(id) }));
  }

  async function loadArt() {
    const path = await api_().card_choose_art();
    if (path) await setArt(path);
  }
  async function setArt(path) {
    const r = await api_().card_set_art(S.primary, path);
    if (r.status === "ok") { CardView.cache.clear(); S.view = r.view; paintCard(r.view); UI.toast("success", t("ui.cards.toast_art", { id: pad3(S.primary), file: r.file })); return; }
    await UI.modal({ title: t("ui.cards.art_error_title"), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, UI.banner("error", t(r.status === "unsupported_format" ? "ui.cards.art_unsupported" : "ui.cards.art_unreadable", { file: r.file })), el("div", {}, t("ui.cards.art_hint"))),
      buttons: [{ label: t("ui.common.close"), kind: "primary", value: true }] });
  }
  async function clearArt() {
    const r = await api_().card_clear_art(S.primary);
    CardView.cache.clear(); S.view = r.view; paintCard(r.view);
    UI.toast("info", t("ui.cards.toast_art_cleared", { id: pad3(S.primary) }));
  }
  async function exportPng() {
    const r = await api_().card_export_png(S.primary, "");
    if (!r) return;
    if (r.status === "ok") UI.toast("success", t("ui.cards.toast_exported", { path: r.path }));
    else UI.toast("error", t("ui.cards.toast_export_failed"));
  }

  async function addToStarter() {
    const id = S.primary, d = await api_().starter_add_defaults(id);
    const f = S.form;
    const cardSel = UI.field(t("ui.cards.starter_card"), { type: "select", options: [[String(id), "#" + pad3(id) + " " + f.name]], value: String(id), disabled: true });
    const pools = []; for (let i = 0; i < d.pools; i++) pools.push([String(i), t("ui.cards.starter_pool_n", { n: i })]);
    const poolSel = UI.field(t("ui.cards.starter_pool"), { type: "select", options: pools, value: String(d.pool) });
    const weight = UI.field(t("ui.cards.starter_weight"), { value: String(d.weight) });
    const body = el("div", { class: "stack" }, cardSel, poolSel, weight);
    const refresh = async () => {
      const w = parseInt(weight.input.value, 10);
      const pv = await api_().starter_add_preview(id, parseInt(poolSel.input.value, 10), Number.isFinite(w) ? w : 0);
      weight.classList.toggle("error", pv.over);
      for (const o of weight.querySelectorAll(".field-error")) o.remove();
      if (pv.over) weight.append(el("div", { class: "field-error", role: "alert" }, t("ui.cards.starter_over")));
    };
    poolSel.input.addEventListener("change", refresh); weight.input.addEventListener("input", debounce(refresh, 120));
    const done = UI.modal({ title: t("ui.cards.starter_title"), closeLabel: t("ui.common.close"), body,
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.cards.starter_run"), kind: "primary", onclick: async (close) => {
          const r = await api_().starter_add_card(id, parseInt(poolSel.input.value, 10), weight.input.value);
          if (!r.ok) { weight.classList.add("error"); for (const o of weight.querySelectorAll(".field-error")) o.remove(); weight.append(el("div", { class: "field-error", role: "alert" }, r.error)); return; }
          close(true); UI.toast("success", r.message);
        } }] });
    refresh();
    await done;
  }

  /* «Ir ao primeiro erro»: deja la carta indicada seleccionada (sin filtros) antes de abrir la pantalla. */
  function focus(id) {
    if (!id) return;
    S.query = ""; S.type = -1; S.primary = id; S.sel = new Set([id]); S.anchor = id; S.pendingScroll = id;
  }
  return { render, headerActions, reload, setArt, focus };
})();
