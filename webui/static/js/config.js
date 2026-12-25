"use strict";
/* Pantallas de configuración: Motor e recompensas, Tela inicial, Prévia de alterações, Registro e console, Zona de perigo y
   Preferências. Depende de components.js, cards.js (fmt, plural, debounce) y project.js (Project, errorDialog).
   Textos solo con t() y claves literales. Todo el cálculo vive en services/ (vía window.pywebview.api). */

const setRow = (label, control, sub) => el("div", { class: "set-row" },
  el("div", { class: "set-label" }, el("span", {}, label), sub ? el("span", { class: "muted" }, sub) : null),
  el("div", { class: "set-ctl" }, control));

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* sin permiso: se usa el método clásico */ }
  const ta = el("textarea", { style: "position:fixed;opacity:0" });
  ta.value = text; document.body.append(ta); ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  ta.remove();
  return ok;
}

/* ================================================================ Motor e recompensas */
const Engine = (() => {
  const S = { info: null, error: "", draft: null };

  function render() {
    const root = el("div", { class: "stack", id: "engine-root" });
    queueMicrotask(async () => { S.info = await api().engine_get(); S.error = ""; S.draft = null; draw(root); });
    return [root];
  }

  async function commit(root, text) {
    const r = await api().engine_set(text);
    S.info = r; S.error = r.ok ? "" : r.error; S.draft = r.ok ? null : text;
    draw(root);
  }

  function draw(root) {
    const shown = S.draft != null ? S.draft : (S.info.valid ? "x" + S.info.value : S.info.raw);
    const f = UI.field("", { id: "engine-input", value: shown, error: S.error });
    f.input.setAttribute("aria-label", t("ui.engine.title"));
    f.input.addEventListener("change", () => commit(root, f.input.value));
    f.input.addEventListener("keydown", (e) => { if (e.key === "Enter") commit(root, f.input.value); });
    const presets = S.info.presets.map(p => UI.button("x" + p, { kind: S.info.valid && S.info.value === p ? "primary" : "secondary",
      id: "engine-preset-" + p, onclick: () => commit(root, "x" + p) }));
    const hints = S.info.installs_engine
      ? [el("p", { class: "muted" }, t("ui.engine.hint_multi")), el("p", { class: "muted" }, t("ui.engine.hint_untested"))]
      : [el("p", { class: "muted" }, t("ui.engine.hint_x1"))];
    root.replaceChildren(UI.card({ title: t("ui.engine.title") }, el("div", { class: "engine-row" }, f, ...presets), ...hints));
  }
  return { render };
})();

/* ================================================================ Zona de perigo */
const Danger = (() => {
  const S = { info: null, enabled: false, value: "0", error: "" };

  function render() {
    const root = el("div", { class: "stack", id: "danger-root" });
    queueMicrotask(async () => {
      S.info = await api().danger_get();
      S.enabled = S.info.starchip_enabled; S.value = S.info.starchip_value; S.error = "";
      draw(root);
    });
    return [root];
  }

  async function applyStarchip(root) {
    const r = await api().danger_set_starchip(S.enabled, S.value);
    S.info = r; S.error = r.ok ? "" : r.error;
    draw(root);
  }

  function draw(root) {
    const head = (title, tag) => el("div", { class: "set-head" }, el("h2", {}, title), tag);
    const value = UI.field("", { id: "danger-starchip", value: S.value, error: S.error });
    value.input.setAttribute("aria-label", t("ui.danger.value"));
    value.input.addEventListener("input", () => { S.value = value.input.value; });
    value.input.addEventListener("change", () => { S.value = value.input.value; if (S.enabled) applyStarchip(root); });
    const enable = UI.checkbox(t("ui.danger.enable_check"), { checked: S.enabled, onchange: (v) => { S.enabled = v; applyStarchip(root); } });
    enable.input.id = "danger-starchip-on";
    const allow = UI.checkbox(t("ui.danger.allow_check"), { checked: S.info.allow_8bit, onchange: async (v) => { S.info = await api().danger_set_8bit(v); draw(root); } });
    allow.input.id = "danger-8bit";
    root.replaceChildren(
      el("div", { class: "card" }, head(t("ui.danger.starchip_title"), UI.tag(t("ui.danger.tag_untested"), "accent")),
        setRow(t("ui.danger.enable"), enable), setRow(t("ui.danger.value"), value)),
      el("div", { class: "card" }, head(t("ui.danger.bits_title"), UI.tag(S.info.allow_8bit ? t("ui.danger.tag_unlocked") : t("ui.danger.tag_locked"), "accent")),
        setRow(t("ui.danger.allow"), allow)));
  }
  return { render };
})();

/* ================================================================ Registro e console */
const LogScreen = (() => {
  const S = { level: "", query: "", total: 0 };
  const refs = {};
  const LEVELS = () => [["", t("ui.log.all")], ["info", t("ui.log.info")], ["warn", t("ui.log.warn")], ["error", t("ui.log.error")]];

  function headerActions() {
    return [
      UI.button(t("ui.log.clear"), { kind: "secondary", id: "log-clear", onclick: async () => { const r = await api().log_clear(); S.total = r.total; fill(r.entries); } }),
      UI.button(t("ui.log.copy"), { kind: "secondary", id: "log-copy", onclick: async () => {
        const ok = await copyText(await api().log_text(S.level, S.query));
        if (ok) UI.toast("success", t("ui.log.copied"));
      } }),
      UI.button(t("ui.log.save"), { kind: "secondary", id: "log-save", onclick: async () => {
        const path = await api().choose_log_output();
        if (!path) return;
        const r = await api().log_save(path, S.level, S.query);
        if (r.ok) UI.toast("success", t("ui.log.saved", { path: r.path })); else UI.toast("error", t("ui.log.save_error", { error: r.error }));
      } }),
    ];
  }

  function entryRow(e) {
    return el("div", { class: "log-row " + e.level }, el("span", { class: "lt" }, e.time), el("span", { class: "lv" }, e.label), el("span", { class: "lx" }, e.text));
  }
  function fill(entries) {
    refs.console.replaceChildren(...(entries.length ? entries.map(entryRow)
      : [el("div", { class: "log-empty", id: "log-empty" }, S.total ? t("ui.log.no_match") : t("ui.log.empty"))]));
    refs.console.scrollTop = refs.console.scrollHeight;
  }
  async function load() {
    const r = await api().log_entries(S.level, S.query);
    S.total = r.total; fill(r.entries);
  }
  const matches = (e) => (!S.level || e.level === S.level) && (!S.query || e.text.toLowerCase().includes(S.query.toLowerCase()));

  /* Evento «log» del backend: añade la línea en vivo si la pantalla está abierta y pasa el filtro. */
  function onEntry(e) {
    S.total += 1;
    if (!refs.console || !refs.console.isConnected || !matches(e)) return;
    const empty = refs.console.querySelector(".log-empty");
    if (empty) empty.remove();
    refs.console.append(entryRow(e));
    refs.console.scrollTop = refs.console.scrollHeight;
  }

  function render() {
    S.level = ""; S.query = "";
    const filters = el("div", { class: "log-filters", role: "group" });
    const drawFilters = () => filters.replaceChildren(...LEVELS().map(([v, label]) => UI.button(label, {
      kind: S.level === v ? "primary" : "secondary", id: "log-level-" + (v || "all"), onclick: () => { S.level = v; drawFilters(); load(); } })));
    drawFilters();
    const q = UI.field("", { type: "search", id: "log-filter", placeholder: t("ui.log.filter"), oninput: debounce((e) => { S.query = e.target.value; load(); }, 150) });
    refs.console = el("div", { class: "console", id: "log-console", role: "log", "aria-live": "off" });
    queueMicrotask(load);
    return [el("div", { class: "toolbar" }, filters, q), refs.console];
  }
  return { render, headerActions, onEntry };
})();

/* ================================================================ Prévia de alterações */
const PreviewScreen = (() => {
  const S = { cats: null, cat: "cards", rows: null, sim: null, busy: false };
  const refs = {};
  const MAX_ROWS = 1000;

  const catLabel = () => ({ cards: t("ui.preview.cat_cards"), fusions: t("ui.preview.cat_fusions"), opponents: t("ui.preview.cat_opponents"),
    drops: t("ui.preview.cat_drops"), starter: t("ui.preview.cat_starter"), art: t("ui.preview.cat_art"), engine: t("ui.preview.cat_engine"), title: t("ui.preview.cat_title") });
  const headLabel = () => ({ cards: t("ui.preview.head_cards"), fusions: t("ui.preview.head_fusions"), opponents: t("ui.preview.head_opponents"),
    drops: t("ui.preview.head_drops"), starter: t("ui.preview.head_starter"), art: t("ui.preview.head_art"), engine: t("ui.preview.head_engine"), title: t("ui.preview.head_title") });
  const fieldLabel = () => ({ name: t("ui.preview.field_name"), atk: t("ui.preview.field_atk"), def: t("ui.preview.field_def"), type_id: t("ui.preview.field_type_id"),
    gs1: t("ui.preview.field_gs1"), gs2: t("ui.preview.field_gs2"), password: t("ui.preview.field_password"), star_cost: t("ui.preview.field_star_cost"),
    description: t("ui.preview.field_description"), new: t("ui.preview.field_new") });
  const changeLabel = () => ({ added: t("ui.preview.change_added"), removed: t("ui.preview.change_removed"), changed: t("ui.preview.change_changed"),
    reweighted: t("ui.preview.change_reweighted"), draws: t("ui.preview.change_draws"),
    art_new: t("ui.preview.change_art_new"), art_removed: t("ui.preview.change_art_removed") });
  const whatLabel = () => ({ multiplier: t("ui.preview.what_multiplier"), logo: t("ui.preview.what_logo"), background: t("ui.preview.what_background") });

  const COLS = {
    cards: () => [{ key: "card", label: t("ui.preview.col_card") }, { key: "field", label: t("ui.preview.col_field") },
      { key: "vanilla", label: t("ui.preview.col_vanilla"), num: true }, { key: "project", label: t("ui.preview.col_project"), num: true }],
    fusions: () => [{ key: "change", label: t("ui.preview.col_change") }, { key: "a", label: t("ui.preview.col_a") }, { key: "b", label: t("ui.preview.col_b") },
      { key: "result", label: t("ui.preview.col_result") }, { key: "previous", label: t("ui.preview.col_prev") }],
    opponents: () => [{ key: "duelist", label: t("ui.preview.col_duelist") }, { key: "card", label: t("ui.preview.col_card") }, { key: "change", label: t("ui.preview.col_change") },
      { key: "from", label: t("ui.preview.col_from"), num: true }, { key: "to", label: t("ui.preview.col_to"), num: true }],
    drops: () => [{ key: "duelist", label: t("ui.preview.col_duelist") }, { key: "pool", label: t("ui.preview.col_pool") }, { key: "card", label: t("ui.preview.col_card") },
      { key: "change", label: t("ui.preview.col_change") }, { key: "from", label: t("ui.preview.col_from"), num: true }, { key: "to", label: t("ui.preview.col_to"), num: true }],
    starter: () => [{ key: "pool", label: t("ui.preview.col_pool") }, { key: "card", label: t("ui.preview.col_card") }, { key: "change", label: t("ui.preview.col_change") },
      { key: "from", label: t("ui.preview.col_from"), num: true }, { key: "to", label: t("ui.preview.col_to"), num: true }],
    art: () => [{ key: "card", label: t("ui.preview.col_card") }, { key: "change", label: t("ui.preview.col_change") }],
    engine: () => [{ key: "what", label: t("ui.preview.col_what") }, { key: "from", label: t("ui.preview.col_from") }, { key: "to", label: t("ui.preview.col_to") }],
    title: () => [{ key: "what", label: t("ui.preview.col_what") }, { key: "file", label: t("ui.preview.col_file") },
      { key: "size", label: t("ui.preview.col_size") }, { key: "detail", label: t("ui.preview.col_detail") }],
  };
  function cell(cat, r) {
    const o = Object.assign({}, r);
    if (cat === "cards") o.field = fieldLabel()[r.field] || r.field;
    if (o.change) o.change = changeLabel()[r.change] || r.change;
    if (o.what) o.what = whatLabel()[r.what] || r.what;
    return o;
  }

  function headerActions() {
    refs.simBtn = UI.button(t("ui.preview.simulate"), { id: "preview-simulate", onclick: simulate });
    return [UI.button(t("ui.preview.save_md"), { kind: "secondary", id: "preview-save", onclick: saveMd }), refs.simBtn];
  }

  async function saveMd() {
    const path = await api().choose_markdown_output();
    if (!path) return;
    const r = await api().preview_save_markdown(path);
    if (r.ok) UI.toast("success", t("ui.preview.saved_md", { path: r.path })); else UI.toast("error", t("ui.preview.save_error", { error: r.error }));
  }

  async function simulate() {
    if (S.busy) return;
    S.busy = true; refs.simBtn.disabled = true; refs.simBtn.lastChild.textContent = t("ui.preview.simulating");
    try { S.sim = await api().preview_simulate(); } finally {
      S.busy = false; refs.simBtn.disabled = false; refs.simBtn.lastChild.textContent = t("ui.preview.simulate");
    }
    drawRight();
    const sc = document.getElementById("preview-sim"); if (sc) sc.scrollIntoView({ block: "nearest" });
  }

  function render() {
    S.sim = null;
    refs.root = el("div", { class: "panels preview-grid" });
    refs.side = el("div", { class: "card panel" });
    refs.main = el("div", { class: "side-col" });
    queueMicrotask(init);
    return [refs.root];
  }

  async function init() {
    S.cats = await api().preview_categories();
    if (!S.cats.categories.some(c => c.id === S.cat && c.count > 0)) {
      const first = S.cats.categories.find(c => c.count > 0);
      S.cat = first ? first.id : "cards";
    }
    await loadRows();
  }
  async function loadRows() {
    S.rows = (await api().preview_rows(S.cat)).rows;
    draw();
  }

  function draw() {
    if (S.cats.total === 0) {
      refs.root.classList.add("single");
      refs.root.replaceChildren(el("div", { class: "side-col" }, emptyCard(), simCard()));
      return;
    }
    refs.root.classList.remove("single");
    refs.side.replaceChildren(el("h2", { class: "big" }, t("ui.preview.categories")),
      el("div", { class: "cat-list" }, S.cats.categories.map(c => el("button", { type: "button", class: "cat-item" + (c.id === S.cat ? " selected" : ""), "data-cat": c.id,
        onclick: () => { S.cat = c.id; loadRows(); } }, el("span", { class: "grow" }, catLabel()[c.id]), el("span", { class: "cnt" }, c.badge)))));
    refs.root.replaceChildren(refs.side, refs.main);
    drawRight();
  }

  function emptyCard() {
    return el("div", { class: "card empty-card", id: "preview-empty" },
      svg("M6 4h12v16H6zM9 9h6M9 13h6", "ico big"), el("div", { class: "empty-title" }, t("ui.preview.empty_title")), el("div", { class: "muted" }, t("ui.preview.empty_desc")),
      UI.button(t("ui.preview.go_cards"), { kind: "secondary", id: "preview-go-cards", onclick: () => go("cards") }));
  }

  function changesCard() {
    const rows = S.rows.map(r => cell(S.cat, r));
    const shown = rows.slice(0, MAX_ROWS);
    const cat = S.cats.categories.find(c => c.id === S.cat);
    const title = headLabel()[S.cat] + (S.cat === "engine" || S.cat === "title" ? "" : " · " + fmt(cat.count));
    const kids = [el("h2", { class: "big" }, title)];
    if (!rows.length) kids.push(el("div", { class: "muted" }, t("ui.preview.empty_category")));
    else {
      kids.push(UI.table(COLS[S.cat](), shown, { maxHeight: 360 }));
      if (rows.length > MAX_ROWS) kids.push(el("div", { class: "muted" }, t("ui.preview.truncated", { shown: fmt(MAX_ROWS), total: fmt(rows.length) })));
    }
    return el("div", { class: "card", id: "preview-changes" }, ...kids);
  }

  function simCard() {
    const s = S.sim;
    if (!s) return null;
    const kids = [];
    if (s.reason === "bad_multiplier" || s.reason === "no_iso" || s.reason === "error") {
      kids.push(el("h2", { class: "big" }, t("ui.preview.sim_title")), UI.banner("error", s.error));
      return el("div", { class: "card", id: "preview-sim" }, ...kids);
    }
    const errs = s.errors.length ? plural(s.errors.length, "ui.preview.sim_errors_one", "ui.preview.sim_errors_other") : t("ui.preview.sim_no_errors");
    const warns = s.warnings.length ? plural(s.warnings.length, "ui.preview.sim_warns_one", "ui.preview.sim_warns_other") : null;
    kids.push(el("div", { class: "set-head" }, el("h2", { class: "big" }, t("ui.preview.sim_title")),
      el("div", { class: "tags" }, UI.tag(errs, "accent"), warns ? UI.tag(warns, "warn") : null)));
    if (s.rows.length) {
      const stateLabel = (x) => (x === "warning" ? t("ui.preview.sim_warning") : t("ui.preview.sim_ok"));
      kids.push(UI.table([{ key: "function", label: t("ui.preview.sim_function") }, { key: "file", label: t("ui.preview.sim_file") },
        { key: "bytes", label: t("ui.preview.sim_bytes"), num: true }, { key: "state", label: t("ui.preview.sim_state") }],
        s.rows.map(r => ({ function: r.function, file: r.file, bytes: fmt(r.bytes), state: stateLabel(r.state), _sort: { bytes: r.bytes } })), { maxHeight: 300 }));
    } else kids.push(el("div", { class: "muted" }, t("ui.preview.sim_nothing")));
    if (s.errors.length) kids.push(UI.banner("error", el("ul", { class: "plain small" }, s.errors.map(e => el("li", {}, e)))));
    if (s.warnings.length) kids.push(UI.banner("warn", el("ul", { class: "plain small" }, s.warnings.map(w => el("li", {}, w)))));
    kids.push(el("div", { class: "muted" }, t("ui.preview.sim_footer")));
    return el("div", { class: "card", id: "preview-sim" }, ...kids);
  }

  function drawRight() {
    if (S.cats.total === 0) { draw(); return; }
    refs.main.replaceChildren(...[changesCard(), simCard()].filter(Boolean));
  }
  return { render, headerActions };
})();

/* ================================================================ Tela inicial */
const TitleScreen = (() => {
  const S = { sum: null, logo: null, bg: null, disc: null, busyLogo: false, busyBg: false, fit: "stretch", dither: false, logoWa: false, pre: 0, seam: 0, bgWa: false,
    err: { logo: "", bg: "" } };
  const refs = {};
  const src = (b64) => "data:image/png;base64," + b64;
  const fits = () => [["stretch", t("ui.title.fit_stretch")], ["contain", t("ui.title.fit_contain")], ["none", t("ui.title.fit_none")]];
  const PRE_ON = 0.5, SEAM_ON = 32;

  function headerActions() {
    refs.tag = UI.tag(t("ui.title.changed"), "accent");
    refs.tag.id = "title-changed";
    refs.tag.hidden = !(S.sum && S.sum.changed);
    return [refs.tag];
  }
  function setSummary(sum) { S.sum = sum; if (refs.tag) refs.tag.hidden = !sum.changed; }

  function render() {
    refs.root = el("div", { class: "stack", id: "title-root" });
    queueMicrotask(async () => {
      setSummary(await api().title_get());
      const pv = await api().title_previews();      // prévias da sessão (p. ex. imagens vindas de um .fmproj) e a tela do disco
      S.logo = pv.logo; S.bg = pv.bg; S.disc = pv.disc;
      S.fit = S.sum.logo_fit; S.dither = S.sum.logo_dither; S.logoWa = S.sum.logo_write_wa;
      S.pre = S.sum.bg_prebrighten; S.seam = S.sum.bg_seam; S.bgWa = S.sum.bg_write_wa;
      draw();
    });
    return [refs.root];
  }

  function box(id, frame, placeholder, busy) {
    const b = el("div", { class: "preview-box" + (frame ? " has-img" : ""), id });
    if (busy) b.append(el("span", { class: "muted" }, t("ui.title.converting")));
    else if (frame) b.append(el("img", { class: "px", src: src(frame), alt: "" }));
    else b.append(el("span", { class: "muted" }, placeholder));
    return b;
  }

  async function pickLogo(refresh) {
    const path = refresh ? S.sum.logo_path : await api().title_choose_image();
    if (!path) return;
    S.busyLogo = true; S.err.logo = ""; draw();
    const r = await api().title_set_logo(path, S.fit, S.dither, S.logoWa);
    S.busyLogo = false;
    if (r.ok) { S.logo = r; setSummary(r.summary); } else S.err.logo = r.error;
    draw();
  }
  async function logoOptions(opts) {
    if (!S.sum.logo) { const r = await api().title_logo_options(opts.fit, opts.dither, opts.write_wa); setSummary(r.summary); return; }
    S.busyLogo = true; draw();
    const r = await api().title_logo_options(opts.fit, opts.dither, opts.write_wa);
    S.busyLogo = false;
    if (r.ok) { if (r.frames) S.logo = r; setSummary(r.summary); S.err.logo = ""; } else S.err.logo = r.error;
    draw();
  }
  async function clearLogo() { setSummary((await api().title_clear_logo()).summary); S.logo = null; S.err.logo = ""; draw(); }

  async function pickBg(refresh) {
    const path = refresh ? S.sum.bg_path : await api().title_choose_image();
    if (!path) return;
    S.busyBg = true; S.err.bg = ""; draw();
    const r = await api().title_set_background(path, S.pre, S.seam, S.bgWa);
    S.busyBg = false;
    if (r.ok) { S.bg = r; setSummary(r.summary); } else S.err.bg = r.error;
    draw();
  }
  const bgLater = debounce(async () => {
    if (!S.sum.bg) return;
    S.busyBg = true; draw();
    const r = await api().title_background_options(S.pre, S.seam, S.bgWa);
    S.busyBg = false;
    if (r.ok) { S.bg = r; setSummary(r.summary); S.err.bg = ""; } else S.err.bg = r.error;
    draw();
  }, 350);
  async function clearBg() { setSummary((await api().title_clear_background()).summary); S.bg = null; S.err.bg = ""; draw(); }

  function info(kind) {
    const lines = [];
    const st = kind === "logo" ? S.logo : S.bg;
    if (S.err[kind]) lines.push(el("div", { class: "field-error", role: "alert" }, t("ui.title.error", { error: S.err[kind] })));
    else if (!(kind === "logo" ? S.sum.logo : S.sum.bg)) lines.push(el("div", { class: "muted" }, t("ui.title.no_image")));
    else if (st) {
      lines.push(el("div", { class: "muted" }, t(kind === "logo" ? "ui.title.logo_ready" : "ui.title.bg_ready", { colours: st.colours })));
      if (st.warnings && st.warnings.length) lines.push(el("ul", { class: "plain small" }, st.warnings.map(w => el("li", {}, w))));
      else if (kind === "logo") lines.push(el("div", { class: "muted" }, t("ui.title.no_warnings")));
    }
    return el("div", { class: "title-info" }, ...lines);
  }

  function draw() {
    if (!S.sum) return;
    const chooseBtn = (id, fn, has, clear) => el("div", { class: "row tight" },
      has ? UI.button(t("ui.title.remove"), { kind: "ghost", id: id + "-clear", onclick: clear }) : null,
      UI.button(t("ui.title.choose"), { kind: "secondary", id, onclick: fn }));
    const fit = UI.field("", { type: "select", id: "title-fit", options: fits(), value: S.fit });
    fit.input.setAttribute("aria-label", t("ui.title.fit"));
    fit.input.addEventListener("change", () => { S.fit = fit.input.value; logoOptions({ fit: S.fit }); });
    const dither = UI.checkbox(t("ui.title.on"), { checked: S.dither, onchange: (v) => { S.dither = v; logoOptions({ dither: v }); } });
    dither.input.id = "title-dither";
    const logoWa = UI.checkbox(t("ui.title.write"), { checked: S.logoWa, onchange: (v) => { S.logoWa = v; logoOptions({ write_wa: v }); } });
    logoWa.input.id = "title-logo-wa";

    const preOn = S.pre > 0, seamOn = S.seam > 0;
    const preToggle = UI.checkbox(t("ui.title.on"), { checked: preOn, onchange: (v) => { S.pre = v ? PRE_ON : 0; bgLater(); draw(); } });
    preToggle.input.id = "title-pre-on";
    const seamToggle = UI.checkbox(t("ui.title.on"), { checked: seamOn, onchange: (v) => { S.seam = v ? SEAM_ON : 0; bgLater(); draw(); } });
    seamToggle.input.id = "title-seam-on";
    const preRange = el("input", { type: "range", id: "title-pre", min: 0.05, max: 1, step: 0.05, value: S.pre || PRE_ON, "aria-label": t("ui.title.prebrighten") });
    preRange.addEventListener("input", () => { S.pre = Number(preRange.value); bgLater(); });
    const seamNum = el("input", { type: "number", id: "title-seam", class: "input num", min: 8, max: 96, step: 8, value: S.seam || SEAM_ON, "aria-label": t("ui.title.seam") });
    seamNum.addEventListener("change", () => { S.seam = Math.min(96, Math.max(8, Number(seamNum.value) || SEAM_ON)); bgLater(); draw(); });
    const bgWa = UI.checkbox(t("ui.title.write"), { checked: S.bgWa, onchange: (v) => { S.bgWa = v; bgLater(); } });
    bgWa.input.id = "title-bg-wa";

    const logoCard = el("div", { class: "card", id: "title-logo-card" }, el("h2", {}, t("ui.title.logo")),
      box("title-logo-preview", S.logo ? S.logo.frames.title : (S.disc && S.disc.title), t("ui.title.preview_logo"), S.busyLogo),
      S.logo || !(S.disc && S.disc.title) ? null : el("div", { class: "muted small", id: "title-logo-disc-note" }, t("ui.title.disc_preview")),
      setRow(t("ui.title.image"), chooseBtn("title-logo-choose", () => pickLogo(false), S.sum.logo, clearLogo), S.sum.logo ? S.sum.logo_name : null),
      setRow(t("ui.title.fit"), fit), setRow(t("ui.title.dither"), dither), setRow(t("ui.title.write_wa"), logoWa), info("logo"));
    const bgCard = el("div", { class: "card", id: "title-bg-card" }, el("h2", {}, t("ui.title.background")),
      box("title-bg-preview", S.bg ? S.bg.frames.title : (S.disc && S.disc.title), t("ui.title.preview_bg"), S.busyBg),
      S.bg || !(S.disc && S.disc.title) ? null : el("div", { class: "muted small", id: "title-bg-disc-note" }, t("ui.title.disc_preview")),
      setRow(t("ui.title.tile_image"), chooseBtn("title-bg-choose", () => pickBg(false), S.sum.bg, clearBg), S.sum.bg ? S.sum.bg_name : null),
      setRow(t("ui.title.prebrighten"), el("div", { class: "row tight" }, preOn ? preRange : null, preToggle), preOn ? t("ui.title.prebrighten_desc") : null),
      setRow(t("ui.title.seam"), el("div", { class: "row tight" }, seamOn ? seamNum : null, seamToggle), seamOn ? t("ui.title.seam_desc") : null),
      setRow(t("ui.title.write_wa"), bgWa, t("ui.title.write_wa_bg")), info("bg"));

    const cap = (frame, label, extra) => el("div", { class: "frame-cell" },
      el("div", { class: "preview-box small" + (frame ? " has-img" : "") }, frame ? el("img", { class: "px", src: src(frame), alt: "" }) : null),
      el("div", { class: "muted" }, label + (extra ? " · " + extra : "")));
    const lost = S.logo ? t("ui.title.lost_pct", { pct: S.logo.lost_pct }) : null;
    const frames = (S.logo || S.bg) ? el("div", { class: "frames-row", id: "title-frames" },
      cap(S.logo && S.logo.frames.menu, t("ui.title.preview_menu")),
      cap(S.logo && S.logo.frames.mask, t("ui.title.preview_mask"), lost),
      cap(S.bg && S.bg.frames.tiling, t("ui.title.preview_tiling"))) : null;
    refs.root.replaceChildren(...[el("div", { class: "title-grid" }, logoCard, bgCard), frames].filter(Boolean));
  }
  return { render, headerActions };
})();

/* ================================================================ Preferências */
const Prefs = (() => {
  const S = { p: null, vanilla: null };

  function render() {
    const root = el("div", { class: "prefs-grid", id: "prefs-root" });
    queueMicrotask(async () => {
      S.p = await api().prefs_get(); S.vanilla = null;
      draw(root);
      S.vanilla = await api().prefs_vanilla_status();
      if (root.isConnected) draw(root);
    });
    return [root];
  }

  const shortPath = (p) => (p ? ".../" + p.replace(/^.*[\\/]/, "") : "");

  async function resetPrefs(root) {
    const r = await UI.modal({ title: t("ui.prefs.reset_title"), closeLabel: t("ui.common.close"), body: t("ui.prefs.reset_body"),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: t("ui.prefs.reset"), kind: "primary", value: true, id: "prefs-reset-ok" }] });
    if (!r) return;
    app.state = await api().prefs_reset();
    app.texts = await api().get_texts(app.state.language);
    renderAll();
    UI.toast("success", t("ui.prefs.reset_done"));
  }

  /* Card «Geração»: opciones por defecto del formulario de generación (se guardan al cambiar). */
  function genCard(root) {
    const save = async (changes) => { S.p = await api().prefs_set_generation(changes); draw(root); };
    const chk = (id, label, key, disabled) => {
      const c = UI.checkbox(label, { checked: S.p[key], disabled: !!disabled, onchange: (val) => save({ [key]: val }) });
      c.input.id = id;
      return c;
    };
    const pick = UI.button(t("ui.prefs.gen_pick"), { kind: "secondary", id: "prefs-gen-pick", onclick: async () => {
      const p = await api().choose_output_folder(S.p.gen_folder);
      if (p) await save({ gen_folder: p });
    } });
    const clear = UI.button(t("ui.prefs.gen_clear"), { kind: "ghost", id: "prefs-gen-clear", disabled: !S.p.gen_folder, onclick: () => save({ gen_folder: "" }) });
    return el("div", { class: "card", id: "prefs-gen" }, el("h2", {}, t("ui.prefs.gen_title")),
      setRow(t("ui.prefs.gen_folder"), el("div", { class: "row tight" }, pick, clear), el("span", { id: "prefs-gen-folder" }, S.p.gen_folder || t("ui.prefs.gen_folder_none"))),
      setRow(t("ui.prefs.gen_image"), chk("prefs-gen-image", t("ui.prefs.on"), "gen_write_image")),
      setRow(t("ui.prefs.gen_iso"), chk("prefs-gen-iso", t("ui.prefs.on"), "gen_write_iso")),
      setRow(t("ui.prefs.gen_changelog"), chk("prefs-gen-changelog", t("ui.prefs.on"), "gen_write_changelog")),
      setRow(t("ui.prefs.gen_patch"), chk("prefs-gen-patch", t("ui.prefs.on"), "gen_export_patch")),
      setRow(t("ui.prefs.gen_patcher"), chk("prefs-gen-patcher", t("ui.prefs.on"), "gen_include_patcher", !S.p.patcher_available)),
      setRow(t("ui.prefs.gen_project"), chk("prefs-gen-project", t("ui.prefs.on"), "gen_save_project")),
      setRow(t("ui.prefs.gen_verify_before"), chk("prefs-gen-before", t("ui.prefs.on"), "gen_verify_before")),
      setRow(t("ui.prefs.gen_verify_after"), chk("prefs-gen-after", t("ui.prefs.on"), "gen_verify_after")));
  }

  function draw(root) {
    const themeCard = (val, label, dot) => el("button", { type: "button", class: "theme-card " + val, "data-theme-pick": val, "aria-pressed": String(app.state.theme === val),
      onclick: () => setTheme(val) }, el("div", { class: "theme-swatch" }, el("span", { class: "dot", style: "background:" + dot })), el("span", {}, label));
    const lang = UI.field("", { type: "select", id: "prefs-language", options: app.state.languages.map(l => [l, langName(l)]), value: app.state.language });
    lang.input.setAttribute("aria-label", t("ui.prefs.language"));
    lang.input.addEventListener("change", () => setLanguage(lang.input.value));
    const left = el("div", { class: "stack" },
      el("div", { class: "card" }, el("h2", {}, t("ui.prefs.appearance")),
        el("div", { class: "theme-pick" }, themeCard("light", t("ui.theme.light"), "#942d34"), themeCard("dark", t("ui.theme.dark"), "#e0aa3e")),
        setRow(t("ui.prefs.language"), lang)),
      genCard(root));

    const v = S.vanilla;
    const verTag = v && v.remembered ? UI.tag(v.ok ? t("ui.prefs.tag_vanilla") : t("ui.prefs.tag_invalid"), v.ok ? "accent" : "warn") : null;
    const remember = UI.checkbox(t("ui.prefs.on"), { checked: S.p.remember_session, onchange: async (val) => { app.state = await api().set_remember_session(val); S.p = await api().prefs_get(); S.vanilla = await api().prefs_vanilla_status(); draw(root); } });
    remember.input.id = "prefs-remember";
    const change = UI.button(t("ui.prefs.change"), { kind: "secondary", id: "prefs-change-iso", onclick: async () => {
      const p = await api().choose_iso();
      if (p) { await Project.loadIso(p); S.p = await api().prefs_get(); S.vanilla = await api().prefs_vanilla_status(); const r = document.getElementById("prefs-root"); if (r) draw(r); }
    } });
    const pathLabel = S.p.last_iso ? shortPath(S.p.last_iso) : t("ui.prefs.none_saved");
    const right = el("div", { class: "stack" },
      el("div", { class: "card" }, el("h2", {}, t("ui.prefs.vanilla_title")),
        setRow(t("ui.prefs.path"), change, pathLabel),
        setRow(t("ui.prefs.verification"), verTag, S.p.last_iso ? (v ? v.text : t("ui.prefs.verifying")) : t("ui.prefs.none_saved")),
        setRow(t("ui.prefs.remember"), remember)),
      el("div", { class: "card" }, el("h2", {}, t("ui.prefs.data_title")),
        setRow(t("ui.prefs.config_file"), UI.button(t("ui.prefs.open_folder"), { kind: "secondary", id: "prefs-open-folder", onclick: async () => {
          const r = await api().prefs_open_folder();
          if (!r.ok) UI.toast("error", t("ui.prefs.open_error", { error: r.error }));
        } }), S.p.config_folder),
        setRow(t("ui.prefs.reset_label"), UI.button(t("ui.prefs.reset"), { kind: "secondary", id: "prefs-reset", onclick: () => resetPrefs(root) }))),
      Updates.card());
    root.replaceChildren(left, right);
  }
  return { render };
})();
