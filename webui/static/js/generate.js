"use strict";
/* Generación de la ROM: validación previa, diálogo de salida, progreso, advertencias (continuar/volver), resultado, error y
   bloqueo. La compilación corre en un hilo del backend y avisa por el evento «generate» ({phase: progress|warnings|done}).
   El núcleo no permite cancelar una compilación en marcha, por eso el diálogo de progreso no tiene «cancelar».
   Textos solo con t() y claves literales; nada se calcula aquí. Depende de components.js, project.js y app.js. */

UI.icons.copy = "M9 9h10v10H9zM5 15V5h10";

const Generate = (() => {
  const STAGES = ["prepare", "write", "edc", "files"];
  const S = { name: "", folder: "", stage: "", value: 0, bar: null, rows: {}, progress: null, doneResolve: null };

  const stageLabel = (id) => ({
    prepare: t("ui.gen.stage_prepare"), write: t("ui.gen.stage_write"), edc: t("ui.gen.stage_edc"), files: t("ui.gen.stage_files"),
  })[id] || "";
  const markIcon = { ok: "✓", warn: "!", error: "×" };
  const lines = (rows) => el("div", { class: "gen-rows" }, rows.map(r => el("div", { class: "gen-row" + (r.cls ? " " + r.cls : "") },
    r.mark ? el("span", { class: "gen-mark " + r.mark, "aria-hidden": "true" }, markIcon[r.mark]) : null,
    el("span", { class: "gen-label" }, r.label), r.detail ? el("span", { class: "gen-detail" }, r.detail) : null)));

  /* ---------------------------------------------------------------- inicio: validación previa
     Con errores abre «Geração bloqueada»; sin ellos, el formulario de salida. */
  async function start() {
    if (!app.state.iso_loaded) return;
    const pre = await api().generate_prepare();
    if (!pre.ok) return;
    S.name = pre.name; S.folder = pre.folder;
    if (pre.blocked.length) return blocked(pre.blocked.map(i => ({ label: i.area, detail: i.text, route: i.route })));
    return form(pre.items);
  }

  async function blocked(items) {
    const n = items.length;
    const body = el("div", { class: "stack", id: "gen-blocked" },
      UI.banner("error", n === 1 ? t("ui.gen.blocked_one") : t("ui.gen.blocked_many", { n })),
      el("div", { class: "gen-rows boxed" }, items.map(i => el("div", { class: "gen-row stack-row" },
        el("span", { class: "gen-label" }, i.label), el("span", { class: "gen-detail wrap" }, i.detail)))));
    const route = (items.find(i => i.route) || {}).route;
    const buttons = [{ label: t("ui.common.close"), kind: "secondary", value: "close" }];
    if (route) buttons.push({ label: t("ui.gen.goto_first"), kind: "primary", value: "goto", id: "gen-goto" });
    const r = await UI.modal({ title: t("ui.gen.blocked_title"), body, buttons, wide: true, closeLabel: t("ui.common.close") });
    if (r === "goto") go(route);
  }

  /* ---------------------------------------------------------------- formulario: nombre y carpeta
     La lista de comprobaciones llega de services/generation.precheck. */
  async function form(items) {
    const name = UI.field(t("ui.gen.name"), { id: "gen-name", value: S.name });
    const folder = UI.field(t("ui.gen.folder"), { id: "gen-folder", value: S.folder });
    folder.input.readOnly = true;
    const err = el("div", { class: "field-error", id: "gen-error" });
    err.hidden = true;
    const pick = UI.button(t("ui.gen.choose_folder"), { kind: "secondary", id: "gen-pick", onclick: async () => {
      const p = await api().choose_output_folder(folder.input.value);
      if (p) { folder.input.value = p; S.folder = p; }
    } });
    const body = el("div", { class: "stack", id: "gen-form" },
      lines(items.map(i => ({ mark: i.status, label: i.label, detail: i.detail }))),
      name, el("div", { class: "gen-folder-row" }, folder, pick), err,
      el("div", { class: "muted" }, t("ui.gen.files_note")));
    const run = async (close) => {
      S.name = name.input.value; S.folder = folder.input.value;
      const chk = await api().generate_check_output(S.folder, S.name);
      if (!chk.ok) { err.textContent = chk.error; err.hidden = false; return; }
      err.hidden = true;
      if (chk.exists.length) {
        const choice = await exists(chk.exists);
        if (choice === "rename") { name.input.focus(); name.input.select(); return; }
        if (choice !== "replace") return;
      }
      close("run");
      S.name = chk.stem;
      await begin();
    };
    return UI.modal({ title: t("ui.gen.run"), body, closeLabel: t("ui.common.close"),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: "cancel" }, { label: t("ui.gen.run"), kind: "primary", id: "gen-run", onclick: run }] });
  }

  async function exists(files) {
    const list = files.join(", ");
    const body = el("div", { class: "stack", id: "gen-exists" },
      files.length === 1 ? t("ui.gen.exists_one", { files: list }) : t("ui.gen.exists_many", { files: list }));
    return UI.modal({ title: t("ui.gen.exists_title"), body, closeLabel: t("ui.common.close"), buttons: [
      { label: t("ui.common.cancel"), kind: "secondary", value: "cancel" },
      { label: t("ui.gen.rename"), kind: "secondary", value: "rename", id: "gen-rename" },
      { label: t("ui.gen.replace"), kind: "primary", value: "replace", id: "gen-replace" }] });
  }

  /* ---------------------------------------------------------------- progreso (sin «cancelar»: el núcleo no lo admite) */
  function progressDialog() {
    S.bar = UI.progress(S.value, { label: "", detail: "" });
    S.rows = {};
    const list = el("div", { class: "gen-rows", id: "gen-stages" }, STAGES.map(id => {
      const mark = el("span", { class: "gen-mark pending", "aria-hidden": "true" }, "○");
      const pct = el("span", { class: "gen-detail" });
      const label = el("span", { class: "gen-label" }, stageLabel(id));
      const row = el("div", { class: "gen-row", "data-stage": id }, mark, label, pct);
      S.rows[id] = { row, mark, pct };
      return row;
    }));
    paint();
    S.progress = UI.modal({ title: t("ui.gen.running"), body: el("div", { class: "stack", id: "gen-progress" }, S.bar, list), dismissible: false });
  }

  function paint() {
    if (!S.bar) return;
    S.bar.set(S.value);
    const cur = STAGES.indexOf(S.stage);
    STAGES.forEach((id, i) => {
      const r = S.rows[id];
      if (!r) return;
      const state = i < cur ? "done" : i === cur ? "active" : "pending";
      r.row.className = "gen-row " + state;
      r.mark.className = "gen-mark " + state;
      r.mark.textContent = state === "done" ? "✓" : state === "active" ? "●" : "○";
      r.pct.textContent = state === "active" ? Math.round(S.value) + " %" : "";
    });
  }

  async function begin() {
    S.stage = ""; S.value = 0;
    const res = await api().generate_start(S.folder, S.name);
    if (!res.ok) {
      return failed({ error: res.error || res.motivo || "", stage: "", nothing_written: true });
    }
    progressDialog();
  }

  function closeProgress() {
    if (S.progress) { S.progress.close(null); S.progress = null; S.bar = null; }
  }

  /* ---------------------------------------------------------------- eventos del hilo */
  async function onEvent(ev) {
    if (ev.phase === "progress") { S.stage = ev.stage; S.value = ev.value; paint(); return; }
    if (ev.phase === "warnings") { closeProgress(); return warn(ev); }
    if (ev.phase === "done") { closeProgress(); return result(ev.result); }
  }

  async function warn(ev) {
    const body = el("div", { class: "stack", id: "gen-warnings" },
      UI.banner("warn", ev.count === 1 ? t("ui.gen.warn_one") : t("ui.gen.warn_many", { n: ev.count })),
      el("div", { class: "gen-rows boxed" }, ev.items.map(text => el("div", { class: "gen-row" }, el("span", { class: "gen-label plain wrap" }, text)))));
    const r = await UI.modal({ title: t("ui.gen.warn_title"), body, dismissible: false, wide: true, buttons: [
      { label: t("ui.gen.warn_back"), kind: "secondary", value: false, id: "gen-warn-back" },
      { label: t("ui.gen.warn_go"), kind: "primary", value: true, id: "gen-warn-go" }] });
    if (r) progressDialog();
    await api().generate_decide(!!r);
  }

  async function result(r) {
    if (r.ok) return done(r);
    if (r.motivo === "declined") return form((await api().generate_prepare()).items || []);
    if (r.motivo === "blocked") return blocked((r.issues || []).map(text => ({ label: "", detail: text })));
    return failed(r);
  }

  async function done(r) {
    const body = el("div", { class: "stack", id: "gen-done" },
      el("div", { class: "gen-files" }, r.files.map(f => el("div", { class: "gen-file" }, el("strong", {}, f.name), el("span", {}, f.size_text)))),
      el("div", { class: "row tight" }, UI.tag(t("ui.gen.sha"), "warn"),
        el("code", { class: "gen-sha", id: "gen-sha", title: r.sha256 }, r.sha256_short),
        UI.button("", { kind: "ghost", icon: "copy", id: "gen-copy", onclick: () => copyText(r.sha256) })));
    const buttons = [{ label: t("ui.gen.open_folder"), kind: "secondary", value: "folder", id: "gen-open-folder" }];
    if (r.changelog) buttons.push({ label: t("ui.gen.open_changelog"), kind: "secondary", value: "changelog", id: "gen-open-changelog" });
    buttons.push({ label: t("ui.gen.finish"), kind: "primary", value: "ok", id: "gen-finish" });
    const pick = await UI.modal({ title: t("ui.gen.done_title"), body, buttons, closeLabel: t("ui.common.close") });
    if (pick === "folder") await api().open_path(r.folder);
    else if (pick === "changelog") await api().open_path(r.changelog);
  }

  async function failed(r) {
    const text = r.stage ? t("ui.gen.failed_at", { stage: stageLabel(r.stage), error: r.error }) : r.error;
    const body = el("div", { class: "stack", id: "gen-failed" }, UI.banner("error", text),
      el("div", {}, r.nothing_written ? t("ui.gen.nothing_written") : t("ui.gen.maybe_partial")));
    const pick = await UI.modal({ title: t("ui.gen.failed_title"), body, closeLabel: t("ui.common.close"), buttons: [
      { label: t("ui.gen.view_log"), kind: "secondary", value: "log", id: "gen-view-log" },
      { label: t("ui.gen.retry"), kind: "primary", value: "retry", id: "gen-retry" }] });
    if (pick === "log") go("log");
    else if (pick === "retry") await start();
  }

  return { start, onEvent };
})();

Project.generate = Generate.start;
