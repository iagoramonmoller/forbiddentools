"use strict";
/* Generación de la ROM: validación previa, diálogo de salida, progreso, advertencias (continuar/volver), resultado, error y
   bloqueo. La compilación corre en un hilo del backend y avisa por el evento «generate» ({phase: progress|warnings|done}).
   El diálogo de progreso tiene «cancelar» (pide confirmación; el backend borra lo temporal y no publica nada).
   Textos solo con t() y claves literales; nada se calcula aquí. Depende de components.js, project.js y app.js. */

UI.icons.copy = "M9 9h10v10H9zM5 15V5h10";

const Generate = (() => {
  const S = { name: "", folder: "", stage: "", value: 0, bar: null, rows: {}, progress: null, doneResolve: null, stages: [],
    options: { write_image: true, export_patch: false, include_patcher: false, verify_after: true }, patcherAvailable: false };

  const stageLabel = (id) => ({
    prepare: t("ui.gen.stage_prepare"), write: t("ui.gen.stage_write"), edc: t("ui.gen.stage_edc"),
    verify: t("ui.gen.stage_verify"), patch: t("ui.gen.stage_patch"),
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
    S.name = pre.name; S.folder = pre.folder; S.options = pre.options; S.patcherAvailable = pre.patcher_available;
    if (pre.blocked.length) return blocked(pre.blocked.map(i => ({ label: i.area, detail: i.text, route: i.route, card_id: i.card_id })));
    return form(pre.items);
  }

  async function blocked(items) {
    const n = items.length;
    const body = el("div", { class: "stack", id: "gen-blocked" },
      UI.banner("error", n === 1 ? t("ui.gen.blocked_one") : t("ui.gen.blocked_many", { n })),
      el("div", { class: "gen-rows boxed" }, items.map(i => el("div", { class: "gen-row stack-row" },
        el("span", { class: "gen-label" }, i.label), el("span", { class: "gen-detail wrap" }, i.detail)))));
    const first = items.find(i => i.route) || {}, route = first.route;
    const buttons = [{ label: t("ui.common.close"), kind: "secondary", value: "close" }];
    if (route) buttons.push({ label: t("ui.gen.goto_first"), kind: "primary", value: "goto", id: "gen-goto" });
    const r = await UI.modal({ title: t("ui.gen.blocked_title"), body, buttons, wide: true, closeLabel: t("ui.common.close") });
    if (r === "goto") {
      if (route === "cards" && first.card_id) Cards.focus(first.card_id);
      go(route);
    }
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
    const O = S.options;
    /* Cada salida se marca o desmarca por separado; sin imagen (.bin/.iso) ni patch no se puede generar (aviso + botón desactivado). */
    const box = (id, key, label) => {
      const c = UI.checkbox(label, { checked: !!O[key], onchange: (v) => { O[key] = v; sync(); } });
      c.input.id = id;
      return c;
    };
    const optImage = box("gen-opt-image", "write_image", t("ui.gen.opt_image"));
    const optIso = box("gen-opt-iso", "write_iso", t("ui.gen.opt_iso"));
    const optChangelog = box("gen-opt-changelog", "write_changelog", t("ui.gen.opt_changelog"));
    const optPatch = box("gen-opt-patch", "export_patch", t("ui.gen.opt_patch"));
    const optPatcher = box("gen-opt-patcher", "include_patcher", t("ui.gen.opt_patcher"));
    optPatcher.input.checked = !!(O.include_patcher && S.patcherAvailable);
    const optProject = box("gen-opt-project", "save_project", t("ui.gen.opt_project"));
    const optVerify = box("gen-opt-verify", "verify_after", t("ui.gen.opt_verify"));
    const none = el("div", { class: "field-error", id: "gen-opt-none" }, t("gen.err_no_output"));
    const note = el("div", { class: "opt-note", id: "gen-opt-note" }, t("ui.gen.opt_patcher_missing"));
    const sync = () => {
      optPatcher.input.disabled = !S.patcherAvailable || !O.export_patch;
      note.hidden = !(O.export_patch && !S.patcherAvailable);
      const has = !!(O.write_image || O.write_iso || O.export_patch);
      none.hidden = has;
      const go = document.getElementById("gen-run");
      if (go) go.disabled = !has;
    };
    const body = el("div", { class: "stack", id: "gen-form" },
      lines(items.map(i => ({ mark: i.status, label: i.label, detail: i.detail }))),
      name, el("div", { class: "gen-folder-row" }, folder, pick),
      el("div", { class: "stack tight", id: "gen-options" }, el("div", { class: "opts-title" }, t("ui.gen.opts_title")), optImage, optIso, optChangelog, optPatch, optPatcher, optProject, optVerify, note, none), err);
    queueMicrotask(sync);
    const run = async (close) => {
      S.name = name.input.value; S.folder = folder.input.value;
      const chk = await api().generate_check_output(S.folder, S.name, S.options);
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

  /* ---------------------------------------------------------------- progreso con «cancelar» */
  async function askCancel() {
    const r = await UI.modal({ title: t("ui.gen.cancel_title"), body: el("div", { id: "gen-cancel-ask" }, t("ui.gen.cancel_body")), closeLabel: t("ui.common.close"), buttons: [
      { label: t("ui.gen.cancel_keep"), kind: "secondary", value: false, id: "gen-cancel-keep" },
      { label: t("ui.gen.cancel_yes"), kind: "primary", value: true, id: "gen-cancel-yes" }] });
    if (r) { await api().generate_cancel(); }
    return r;
  }

  function progressDialog() {
    S.bar = UI.progress(S.value, { label: "", detail: "" });
    S.rows = {};
    const list = el("div", { class: "gen-rows", id: "gen-stages" }, S.stages.map(id => {
      const mark = el("span", { class: "gen-mark pending", "aria-hidden": "true" }, "○");
      const pct = el("span", { class: "gen-detail" });
      const label = el("span", { class: "gen-label" }, stageLabel(id));
      const row = el("div", { class: "gen-row", "data-stage": id }, mark, label, pct);
      S.rows[id] = { row, mark, pct };
      return row;
    }));
    paint();
    S.progress = UI.modal({ title: t("ui.gen.running"), body: el("div", { class: "stack", id: "gen-progress" }, S.bar, list), dismissible: false,
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", id: "gen-cancel", onclick: async (close, btn) => {
        if (await askCancel()) { btn.disabled = true; btn.textContent = t("ui.gen.cancelling"); }
      } }] });
  }

  function paint() {
    if (!S.bar) return;
    S.bar.set(S.value);
    const cur = S.stages.indexOf(S.stage);
    S.stages.forEach((id, i) => {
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
    const res = await api().generate_start(S.folder, S.name, S.options);
    if (!res.ok) {
      return failed({ error: res.error || res.motivo || "", stage: "", nothing_written: true });
    }
    S.stages = res.stages;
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
    if (r.motivo === "cancelled") return cancelled();
    if (r.motivo === "declined") return form((await api().generate_prepare()).items || []);
    if (r.motivo === "blocked") return blocked((r.issues || []).map(text => ({ label: "", detail: text })));
    return failed(r);
  }

  async function cancelled() {
    const body = el("div", { class: "stack", id: "gen-cancelled" }, UI.banner("info", t("ui.gen.cancelled_body")));
    await UI.modal({ title: t("ui.gen.cancelled_title"), body, closeLabel: t("ui.common.close"), buttons: [{ label: t("ui.gen.finish"), kind: "primary", value: "ok", id: "gen-finish" }] });
  }

  async function done(r) {
    const checks = (r.checks || []).length ? el("div", { class: "gen-rows boxed", id: "gen-checks" }, r.checks.map(c => el("div", { class: "gen-row" },
      el("span", { class: "gen-mark " + (c.ok ? "ok" : "error"), "aria-hidden": "true" }, c.ok ? "✓" : "×"), el("span", { class: "gen-label plain wrap" }, c.label)))) : null;
    const body = el("div", { class: "stack", id: "gen-done" },
      el("div", { class: "gen-files" }, r.files.map(f => el("div", { class: "gen-file" }, el("strong", {}, f.name), el("span", {}, f.size_text)))),
      checks,
      el("div", { class: "row tight" }, UI.tag(t("ui.gen.sha"), "warn"),
        el("code", { class: "gen-sha", id: "gen-sha", title: r.sha256 }, r.sha256_short),
        UI.button("", { kind: "ghost", icon: "copy", id: "gen-copy", onclick: () => copyText(r.sha256) })));
    const buttons = [{ label: t("ui.gen.open_folder"), kind: "secondary", value: "folder", id: "gen-open-folder" }];
    if (r.patch) buttons.push({ label: t("ui.gen.open_patch_folder"), kind: "secondary", value: "patch", id: "gen-open-patch" });
    if (r.changelog) buttons.push({ label: t("ui.gen.open_changelog"), kind: "secondary", value: "changelog", id: "gen-open-changelog" });
    buttons.push({ label: t("ui.gen.finish"), kind: "primary", value: "ok", id: "gen-finish" });
    const title = r.verified ? t("ui.gen.done_title_verified") : (r.options && !(r.options.write_image || r.options.write_iso) ? t("ui.gen.done_title_patch") : t("ui.gen.done_title"));
    const pick = await UI.modal({ title, body, buttons, closeLabel: t("ui.common.close"), wide: !!checks });
    if (pick === "folder") await api().open_path(r.folder);
    else if (pick === "patch") await api().open_path(r.patch.folder);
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
