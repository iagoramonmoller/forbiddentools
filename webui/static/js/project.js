"use strict";
/* Pantalla Proyecto: ISO original (solo Vanilla), datos del MOD, archivos de proyecto, herramientas y generación.
   Todos los textos salen de t("clave"); las claves van como literales para que el test de catálogos las vea. */

const Project = {};
let progressHandler = null;      // recibe los eventos "progress" de la operación en curso

/* ---------------------------------------------------------------- utilidades */
const fileName = (p) => String(p || "").split(/[\\/]/).pop();
const short = (h) => (h ? h.slice(0, 12) + "…" + h.slice(-6) : "—");
async function refreshState() {
  app.state = await api().get_state();
  renderTopbar(); renderNav();
}
function errorDialog(titleKey, text) {
  return UI.modal({ title: titleKey, body: text, closeLabel: t("ui.common.close"), buttons: [{ label: t("ui.common.close"), kind: "primary", value: "ok" }] });
}
function pathBox(text) { return el("div", { class: "pathbox" }, text); }

/* ---------------------------------------------------------------- cambios sin guardar */
/* true = se puede seguir (guardó o descartó); false = el usuario canceló. */
Project.guardUnsaved = async function () {
  await refreshState();
  if (!app.state.dirty) return true;
  const r = await Project.askSaveChanges();
  if (r === "discard") return true;
  if (r === "save") return await Project.save();
  return false;
};

/* Diálogo «Salvar as alterações…» común a: trocar de ISO y cerrar la ventana. Devuelve discard | save | cancel. */
Project.askSaveChanges = async function () {
  const r = await UI.modal({
    title: t("ui.dialog.savechanges.title"), body: t("ui.dialog.savechanges.body"), closeLabel: t("ui.common.close"),
    buttons: [
      { label: t("ui.dialog.savechanges.discard"), kind: "ghost", value: "discard", left: true },
      { label: t("ui.common.cancel"), kind: "secondary", value: "cancel" },
      { label: t("ui.dialog.savechanges.save"), kind: "primary", value: "save" }],
  });
  return r || "cancel";
};

Project.onCloseRequested = async function () {
  const r = await Project.askSaveChanges();
  if (r === "discard") await api().force_close();
  else if (r === "save" && await Project.save()) await api().force_close();
};

/* Al abrir: recarga la ISO recordada o avisa (banner) de que ya no existe. */
Project.restoreLastSession = async function () {
  const peek = await api().peek_last_session();
  if (peek.status === "missing") { app.banner = { kind: "last_iso_missing", path: peek.path }; renderScreen(); }
  else if (peek.status === "ready") await Project.loadIso(peek.path);
};

/* ---------------------------------------------------------------- cargar la ISO original */
Project.pickAndLoad = async function () {
  if (!(await Project.guardUnsaved())) return;
  const path = await api().choose_iso();
  if (path) await Project.loadIso(path);
};

Project.readingDialog = function () {
  const bar = UI.progress(0, { label: t("ui.dialog.reading.step_verify"), detail: t("ui.dialog.reading.step_n", { n: 1, total: 3 }) });
  const m = UI.modal({
    title: t("ui.dialog.reading.title"), body: bar, dismissible: false,
    buttons: [{ label: t("ui.common.cancel"), kind: "secondary", onclick: (close, btn) => { btn.disabled = true; api().cancel_load(); } }],
  });
  const steps = { verify: t("ui.dialog.reading.step_verify"), read: t("ui.dialog.reading.step_read"), done: t("ui.dialog.reading.step_done") };
  progressHandler = (p) => {
    if (p.op !== "load") return;
    bar.set(((p.n - 1) / p.total) * 100 + 10, steps[p.step], t("ui.dialog.reading.step_n", { n: p.n, total: p.total }));
    if (p.step === "done") bar.set(100, steps.done, t("ui.dialog.reading.step_n", { n: p.n, total: p.total }));
  };
  m.finish = () => { progressHandler = null; m.close(null); };
  return m;
};

Project.loadIso = async function (path) {
  const m = Project.readingDialog();
  let res;
  try { res = await api().load_original_iso(path); } finally { m.finish(); }
  await Project.afterLoad(res, path);
};

Project.afterLoad = async function (res, path) {
  await refreshState();
  if (res && res.ok) { app.banner = null; UI.toast("success", t("ui.toast.iso_loaded")); await go(app.route); renderScreen(); return; }
  if (!res || res.motivo === "cancelled") return;
  if (res.motivo === "not_vanilla") return Project.notVanillaDialog(res, path);
  return Project.readErrorDialog(res, path);
};

Project.readErrorDialog = function (res, path) {
  const text = {
    not_an_image: t("ui.dialog.readerror.not_an_image"),
    not_found: t("ui.dialog.readerror.not_found", { path: path || "" }),
    missing_files: t("ui.dialog.readerror.missing_files"),
    read_error: t("ui.dialog.readerror.read_error", { error: res.error || "" }),
  }[res.motivo] || t("ui.dialog.readerror.read_error", { error: res.error || "" });
  return errorDialog(t("ui.dialog.readerror.title"), el("div", {}, text, path ? pathBox(path) : null));
};

Project.notVanillaDialog = async function (res, path) {
  const sig = (label, v) => el("div", { class: "sigrow" }, el("span", { class: "siglabel" }, label), el("code", { title: v }, short(v)));
  const body = el("div", { class: "stack" }, t("ui.dialog.notvanilla.body"), pathBox(path),
    sig(t("ui.dialog.notvanilla.expected"), (res.esperado || [])[0]), sig(t("ui.dialog.notvanilla.found"), res.encontrado && res.encontrado.firma));
  const r = await UI.modal({
    title: t("ui.dialog.notvanilla.title"), body, wide: true, closeLabel: t("ui.common.close"),
    buttons: [
      { label: t("ui.common.cancel"), kind: "ghost", value: "cancel", left: true },
      { label: t("ui.dialog.notvanilla.extract"), kind: "secondary", value: "extract" },
      { label: t("ui.dialog.notvanilla.other"), kind: "primary", value: "other" }],
  });
  if (r === "extract") return Project.extractDialog(path);
  if (r === "other") return Project.pickAndLoad();
};

/* ---------------------------------------------------------------- abrir proyecto */
Project.open = async function () {
  if (!app.state.iso_loaded) return;
  const path = await api().choose_project_to_open();
  if (path) await Project.openPath(path);
};

Project.openPath = async function (path) {
  const prev = await api().open_project_preview(path);
  if (!prev.ok) {
    if (prev.motivo === "invalid_project") return errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.invalid", { error: prev.error || "" }));
    return errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.generic", { error: prev.error || prev.motivo || "" }));
  }
  const abort = async () => { await api().open_project_cancel(); };
  if (prev.base_mismatch) {
    const bm = prev.base_mismatch;
    const row = (label, o) => el("div", { class: "sigrow" }, el("span", { class: "siglabel" }, label), el("code", { title: o.slus + " / " + o.wa }, "SLUS " + short(o.slus) + " · WA_MRG " + short(o.wa)));
    const r = await UI.modal({
      title: t("ui.dialog.otherbase.title"), wide: true, closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, t("ui.dialog.otherbase.body"), row(t("ui.dialog.otherbase.project_base"), bm.proyecto), row(t("ui.dialog.otherbase.loaded_base"), bm.cargada)),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: "cancel" }, { label: t("ui.dialog.otherbase.open_anyway"), kind: "primary", value: "go" }],
    });
    if (r !== "go") return abort();
  }
  if (prev.old_version) {
    const r = await UI.modal({
      title: t("ui.dialog.oldproject.title"), body: t("ui.dialog.oldproject.body"), closeLabel: t("ui.common.close"),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: "cancel" }, { label: t("ui.dialog.oldproject.open"), kind: "primary", value: "go" }],
    });
    if (r !== "go") return abort();
  }
  const picked = await Project.importDialog(prev.categories || []);
  if (!picked) return abort();
  const sel = await api().open_project_select(picked);
  if (!sel.ok) { await abort(); return errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.generic", { error: sel.motivo || "" })); }
  const conflicts = sel.conflicts;
  let policy = "keep";
  if (conflicts.length) {
    const shown = conflicts.slice(0, 50);
    const rows = shown.map(c => ({ item: c.section + " · " + c.key, exp: String(c.expected), act: String(c.actual) }));
    const body = el("div", { class: "stack" }, t("ui.dialog.conflicts.body"),
      UI.table([{ key: "item", label: t("ui.dialog.conflicts.col_item") }, { key: "exp", label: t("ui.dialog.conflicts.col_expected") }, { key: "act", label: t("ui.dialog.conflicts.col_actual") }], rows, { maxHeight: 240 }),
      conflicts.length > shown.length ? el("div", { class: "muted" }, t("ui.dialog.conflicts.more", { n: conflicts.length - shown.length })) : null);
    const r = await UI.modal({
      title: t("ui.dialog.conflicts.title"), body, wide: true, closeLabel: t("ui.common.close"),
      buttons: [{ label: t("ui.common.cancel"), kind: "ghost", value: "cancel", left: true },
        { label: t("ui.dialog.conflicts.keep"), kind: "secondary", value: "keep" }, { label: t("ui.dialog.conflicts.use"), kind: "primary", value: "overwrite" }],
    });
    if (r !== "keep" && r !== "overwrite") return abort();
    policy = r;
  }
  const res = await api().open_project_apply(policy);
  await refreshState();
  if (res.ok) {
    UI.toast("success", res.partial ? t("ui.toast.project_imported", { name: fileName(path), n: picked.length }) : t("ui.toast.project_opened", { name: fileName(path) }));
    renderScreen();
  } else errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.generic", { error: res.motivo || "" }));
};

/* Diálogo de importação seletiva: uma caixa por categoria que difere da Vanilla, com a contagem na unidade natural.
   Devolve a lista de ids marcados, ou null se cancelar. Sem categorias, avisa e devolve null. */
Project.importDialog = async function (cats) {
  if (!cats.length) {
    await UI.modal({ title: t("ui.dialog.import.none_title"), body: t("ui.dialog.import.none_body"), closeLabel: t("ui.common.close"), buttons: [{ label: t("ui.common.close"), kind: "primary", value: "ok" }] });
    return null;
  }
  const NAMES = {
    cards: t("ui.dialog.import.cat_cards"), fusions: t("ui.dialog.import.cat_fusions"), opponents: t("ui.dialog.import.cat_opponents"),
    drops: t("ui.dialog.import.cat_drops"), starter: t("ui.dialog.import.cat_starter"), art: t("ui.dialog.import.cat_art"),
    title: t("ui.dialog.import.cat_title"), title_background: t("ui.dialog.import.cat_title_background"), engine: t("ui.dialog.import.cat_engine"),
  };
  const UNITS = {
    cards: t("ui.dialog.import.unit_cards"), fusions: t("ui.dialog.import.unit_fusions"), duelists: t("ui.dialog.import.unit_duelists"),
    pools: t("ui.dialog.import.unit_pools"), settings: t("ui.dialog.import.unit_settings"), images: t("ui.dialog.import.unit_images"),
  };
  const boxes = cats.map(c => {
    const cb = UI.checkbox(NAMES[c.id] || c.id, { checked: true, onchange: () => sync() });
    cb.dataset.cat = c.id;
    return { c, cb, row: el("div", { class: "importrow" }, cb, el("span", { class: "importcount" }, fmt(c.count) + " ", el("span", { class: "muted" }, UNITS[c.unit] || c.unit))) };
  });
  const info = el("span", { class: "muted", id: "import-selected" });
  const allBtn = UI.button("", { kind: "ghost", id: "import-toggle-all", onclick: () => { const on = boxes.some(b => !b.cb.input.checked); boxes.forEach(b => { b.cb.input.checked = on; }); sync(); } });
  const body = el("div", { class: "stack" }, t("ui.dialog.import.body"), el("div", { class: "importlist" }, boxes.map(b => b.row)), el("div", { class: "row" }, allBtn, info));
  const modal = UI.modal({
    title: t("ui.dialog.import.title"), body, wide: false, closeLabel: t("ui.common.close"),
    buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: "cancel" }, { label: t("ui.dialog.import.run"), kind: "primary", value: "go", id: "import-run" }],
  });
  function sync() {
    const n = boxes.filter(b => b.cb.input.checked).length;
    info.textContent = t("ui.dialog.import.selected", { n, total: boxes.length });
    allBtn.textContent = n === boxes.length ? t("ui.dialog.import.unmark_all") : t("ui.dialog.import.mark_all");
    const run = document.getElementById("import-run");
    if (run) run.disabled = n === 0;
  }
  sync();
  const r = await modal;
  if (r !== "go") return null;
  return boxes.filter(b => b.cb.input.checked).map(b => b.c.id);
};

/* ---------------------------------------------------------------- guardar proyecto */
Project.save = async function () {
  if (!app.state.iso_loaded) return false;
  const path = await api().choose_project_save_path();
  if (!path) return false;
  const res = await api().save_project(path);
  await refreshState();
  if (res.ok) { UI.toast("success", t("ui.toast.project_saved")); renderScreen(); return true; }
  errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.write", { error: res.error || "" }));
  return false;
};

/* ---------------------------------------------------------------- extraer .fmproj de una ISO de mod */
Project.extractDialog = function (modPath) {
  const needVanilla = !app.state.iso_loaded;
  const state = { mod: modPath || "", vanilla: "", name: modPath ? fileName(modPath).replace(/\.[^.]+$/, "") : "" };
  const box = el("div", { class: "stack" });
  const ro = (id, label, key) => {
    const f = UI.field(label, { id, value: state[key], type: "text" });
    f.input.readOnly = true;
    const row = el("div", { class: "pickrow" }, f, UI.button(t("ui.dialog.extract.choose"), { kind: "secondary", onclick: async () => { const p = await api().choose_iso(); if (p) { state[key] = p; f.input.value = p; if (key === "mod" && !state.name) { state.name = fileName(p).replace(/\.[^.]+$/, ""); nameField.input.value = state.name; } } } }));
    return row;
  };
  const nameField = UI.field(t("ui.dialog.extract.project_name"), { id: "extract-name", value: state.name, oninput: (e) => { state.name = e.target.value; } });
  const li = (items) => el("ul", { class: "plain" }, items.map(x => el("li", {}, x)));
  const lists = el("div", { class: "twocol" },
    el("div", {}, el("h3", {}, t("ui.dialog.extract.col_extracted")), li([t("ui.dialog.extract.yes_cards"), t("ui.dialog.extract.yes_fusions"), t("ui.dialog.extract.yes_pools"), t("ui.dialog.extract.yes_engine"), t("ui.dialog.extract.yes_title"), t("ui.dialog.extract.yes_art")])),
    el("div", {}, el("h3", {}, t("ui.dialog.extract.col_not")), li([t("ui.dialog.extract.no_code")])));
  box.append(UI.banner("warn", t("ui.dialog.extract.rights")));
  box.append(ro("extract-mod", t("ui.dialog.extract.mod_iso"), "mod"));
  if (needVanilla) box.append(ro("extract-van", t("ui.dialog.extract.vanilla_iso"), "vanilla"));
  box.append(nameField, lists);
  const errorLine = el("div", { class: "field-error", role: "alert" });
  box.append(errorLine);
  const run = async (close, btn) => {
    errorLine.textContent = "";
    if (!state.mod) { errorLine.textContent = t("ui.dialog.extract.need_mod"); return; }
    if (needVanilla && !state.vanilla) { errorLine.textContent = t("ui.dialog.extract.need_vanilla"); return; }
    if (!state.name.trim()) { errorLine.textContent = t("ui.dialog.extract.need_name"); return; }
    const out = await api().choose_extract_output(state.name.trim());
    if (!out) return;
    box.replaceChildren(UI.progress(null, { label: t("ui.dialog.extract.running") }));
    modal.modal.querySelectorAll(".modal-foot .btn").forEach(b => { b.disabled = true; });
    const res = await api().extract_project(state.mod, state.name.trim(), out, state.vanilla);
    close(null);
    await Project.extractResult(res, out);
  };
  const modal = UI.modal({
    title: t("ui.dialog.extract.title"), body: box, wide: true, closeLabel: t("ui.common.close"),
    buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: "cancel" }, { label: t("ui.dialog.extract.run"), kind: "primary", onclick: run }],
  });
  return modal;
};

Project.extractResult = async function (res, out) {
  if (!res.ok) {
    if (res.motivo === "write_error") return errorDialog(t("ui.dialog.projecterror.title"), t("ui.dialog.projecterror.write", { error: res.error || "" }));
    return Project.readErrorDialog(res, "");
  }
  const s = res.summary;
  const body = el("div", { class: "stack" },
    pathBox(res.path),
    t("ui.dialog.extracted.summary", { cards: s.cards, fusions: s.fusions_added + s.fusions_removed + s.fusions_changed, pools: s.drop_pools, mult: res.mult }),
    UI.banner(res.complete ? "success" : "warn", res.complete ? t("ui.dialog.extracted.complete") : t("ui.dialog.extracted.incomplete")));
  if (res.unmapped) body.append(el("div", { class: "muted" }, t("ui.dialog.extracted.unmapped", { n: res.unmapped, bytes: res.unmapped_bytes })));
  if (res.warnings && res.warnings.length) {
    body.append(el("h3", {}, t("ui.dialog.extracted.warnings")), el("ul", { class: "plain small" }, res.warnings.map(w => el("li", {}, w))));
  }
  const r = await UI.modal({
    title: t("ui.dialog.extracted.title"), body, wide: true, closeLabel: t("ui.common.close"),
    buttons: [{ label: t("ui.common.close"), kind: "secondary", value: "close" },
      { label: t("ui.dialog.extracted.open"), kind: "primary", value: "open", disabled: !app.state.iso_loaded }],
  });
  if (r === "open") await Project.openPath(res.path);
};

/* La generación de la ROM vive en generate.js (Project.generate se asigna allí). */

/* ---------------------------------------------------------------- pantalla */
Project.render = function () {
  const st = app.state, loaded = st.iso_loaded;
  const out = [];
  if (app.banner && app.banner.kind === "last_iso_missing") {
    const b = UI.banner("warn", t("ui.banner.last_iso_missing", { path: app.banner.path }));
    b.append(UI.button("", { kind: "ghost", icon: "close", onclick: () => { app.banner = null; renderScreen(); } }));
    b.querySelector(".btn:last-child").setAttribute("aria-label", t("ui.common.close"));
    out.push(b);
  }
  // ISO original
  const isoCard = UI.card({ id: "card-iso" },
    el("div", { class: "card-head" },
      el("div", { class: "card-icon" }, svg(UI.icons.disc, "ico")),
      el("div", { class: "card-text" }, el("div", { class: "card-title" }, t("ui.project.iso.title")),
        el("div", { class: "card-desc", title: loaded ? st.iso_path : false }, loaded ? st.iso_path : t("ui.project.iso.desc_empty"))),
      UI.tag(loaded ? t("ui.project.iso.tag_loaded") : t("ui.project.iso.tag_pending"), loaded ? "ok" : "warn"),
      UI.button(loaded ? t("ui.project.iso.change") : t("ui.project.iso.load"), { id: "btn-load-iso", kind: loaded ? "secondary" : "primary", icon: "folder", onclick: Project.pickAndLoad })));
  if (loaded && st.counts) isoCard.append(el("div", { class: "card-meta" }, t("ui.project.iso.counts", { cards: st.counts.cards, fusions: st.counts.fusions, duelists: st.counts.duelists })));
  // Datos del MOD
  let timer = null;
  const push = (name, version) => { clearTimeout(timer); timer = setTimeout(async () => { app.state = await api().set_mod_info(name, version); renderTopbar(); }, 350); };
  const nameF = UI.field(t("ui.project.mod.name"), { id: "mod-name", value: st.mod_name });
  const verF = UI.field(t("ui.project.mod.version"), { id: "mod-version", value: st.mod_version });
  nameF.input.addEventListener("input", () => push(nameF.input.value, verF.input.value));
  verF.input.addEventListener("input", () => push(nameF.input.value, verF.input.value));
  const modCard = UI.card({ id: "card-mod", title: t("ui.project.mod.title") }, el("div", { class: "grid2" }, nameF, verF));
  // Archivos del proyecto
  const openB = UI.button(t("ui.project.files.open"), { id: "btn-open", kind: "secondary", icon: "folder", disabled: !loaded, onclick: Project.open });
  const saveB = UI.button(t("ui.project.files.save"), { id: "btn-save", kind: "secondary", icon: "save", disabled: !loaded, onclick: () => Project.save() });
  const filesCard = UI.card({ id: "card-files", title: t("ui.project.files.title") },
    el("div", { class: "row" }, loaded ? openB : UI.tooltip(openB, t("ui.project.files.needs_iso")), loaded ? saveB : UI.tooltip(saveB, t("ui.project.files.needs_iso"))),
    el("div", { class: "card-meta" }, st.project_name ? t("ui.project.files.current", { name: st.project_name }) : t("ui.project.files.none")));
  // Herramientas
  const toolsCard = UI.card({ id: "card-tools", title: t("ui.project.tools.title") },
    el("div", { class: "row" }, UI.button(t("ui.project.tools.extract"), { id: "btn-extract", kind: "secondary", icon: "tool", onclick: () => Project.extractDialog("") }),
      el("span", { class: "muted" }, t("ui.project.tools.extract_desc"))));
  // Faja Generar nueva ROM
  const genB = UI.button(t("ui.project.generate.title"), { id: "btn-generate", kind: "primary", icon: "play", disabled: !loaded, onclick: Project.generate });
  const strip = el("div", { class: "card strip", id: "card-generate" },
    el("div", { class: "card-text" }, el("div", { class: "card-title" }, t("ui.project.generate.title")),
      el("div", { class: "card-desc" }, loaded ? t("ui.project.generate.hint_ready") : t("ui.project.generate.hint_disabled"))),
    loaded ? genB : UI.tooltip(genB, t("ui.project.generate.hint_disabled")));
  out.push(isoCard, modCard, el("div", { class: "proj-split" }, filesCard, toolsCard), strip);
  return out;
};
