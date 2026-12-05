"use strict";
/* Pantalla Drops y clasificaciones: tabla por duelista y pool, buscador inverso, cartas ausentes y ajuste en masa.
   Depende de cards.js y pools.js (Pool, Restore, fmt, pad3, debounce, cardOptions). Textos solo con t() y claves literales. */

const Drops = (() => {
  const S = { did: 1, pool: "SA-POW", ov: null, data: null, sel: null, edit: null, all: false, rq: "", rev: null, undo: false };
  const refs = {};

  function headerActions() {
    refs.count = UI.tag(t("ui.drops.count", { n: 39 }), "accent");
    return [refs.count, Restore.button("drops", () => [S.did], refreshAll, () => [S.pool])];
  }

  function render() {
    refs.root = el("div", { class: "panels drops-grid" });
    refs.body = null;
    refs.main = el("div", { class: "card panel" });
    refs.side = el("div", { class: "side-col" });
    refs.root.append(refs.main, refs.side);
    queueMicrotask(init);
    return [refs.root];
  }

  async function init() {
    S.ov = await Pool.api().drops_overview();
    S.undo = S.ov.can_undo;
    await loadTable();
    drawSide();
  }
  async function refreshAll() {
    S.ov = await Pool.api().drops_overview(); S.undo = S.ov.can_undo;
    await loadTable(); drawSide();
  }
  async function loadTable() {
    S.data = await Pool.api().drops_table(S.did, S.pool, "");
    if (!S.data.rows.some(r => r.id === S.sel)) S.sel = S.data.rows.length ? S.data.rows[0].id : null;
    syncEdit(); drawMain();
  }

  const current = () => (S.data ? S.data.rows.find(r => r.id === S.sel) : null);
  const syncEdit = () => { const r = current(); S.edit = r ? { value: String(r.weight) } : null; };
  function pending() {
    const r = current();
    if (!r || !S.edit) return { valid: false, value: null };
    const v = S.edit.value.trim();
    if (!/^\d+$/.test(v)) return { valid: false, value: null };
    return { valid: Number(v) !== r.weight, value: Number(v) };
  }
  const duelistName = () => (S.ov.duelists.find(d => d.id === S.did) || { name: "" }).name;

  /* ---------------------------------------------------------------- panel principal */
  function drawMain() {
    const keep = refs.body ? refs.body.scrollTop : 0;
    const kids = [];
    if (!S.data.ok) kids.push(UI.banner("error", t("ui.pool.sum_banner", { sum: S.data.sum, target: S.data.target }), { id: "drops-banner" }));
    const sel = UI.field("", { type: "select", id: "drops-duelist", options: S.ov.duelists.map(d => [String(d.id), d.name]), value: String(S.did),
      oninput: async (e) => { S.did = Number(e.target.value); S.sel = null; await loadTable(); } });
    kids.push(el("div", { class: "panel-head" }, el("h2", { class: "big" }, duelistName()), el("div", { class: "head-right" }, sel, Pool.sumTag(S.data))));
    kids.push(el("div", { class: "tabs tabs-row", role: "tablist" }, S.ov.pools.map(p => el("button", { class: "tab", type: "button", role: "tab", "data-pool": p, "aria-selected": String(S.pool === p),
      onclick: async () => { S.pool = p; S.sel = null; await loadTable(); } }, p))));
    const p = pending();
    refs.save = UI.button(t("ui.drops.save"), { id: "drops-save", disabled: !p.valid, onclick: saveWeight });
    kids.push(el("div", { class: "toolbar wrap" },
      UI.button(t("ui.drops.replace"), { kind: "secondary", disabled: S.sel == null, onclick: replaceDialog }),
      UI.button(t("ui.drops.auto_normalize"), { kind: "secondary", onclick: normalize }),
      UI.button(t("ui.drops.undo"), { id: "drops-undo", kind: "secondary", disabled: !S.undo, onclick: undo }), refs.save));
    if (!S.data.rows.length) kids.push(el("div", { class: "panel-scroll" }, UI.empty(t("ui.drops.empty_title"), t("ui.drops.empty_desc"))));
    else {
      const r = current();
      const edit = S.edit && r ? { value: S.edit.value, invalid: S.edit.value !== "" && !/^\d+$/.test(S.edit.value.trim()),
        pctNow: /^\d+$/.test(S.edit.value.trim()) ? Math.min(2048, Number(S.edit.value)) / 20.48 : null,
        oninput: (v) => { S.edit.value = v; refs.save.disabled = !pending().valid; }, onenter: saveWeight } : null;
      refs.body = el("div", { class: "panel-scroll" }, Pool.table(S.data.rows, { sel: S.sel, onSelect: (id) => { S.sel = id; syncEdit(); drawMain(); }, edit }));
      kids.push(refs.body);
    }
    refs.main.replaceChildren(...kids);
    if (refs.body) refs.body.scrollTop = keep;
  }

  async function saveWeight() {
    const p = pending();
    if (!p.valid) return;
    const row = current();
    const r = await Pool.api().drops_save(S.did, S.pool, S.sel, S.edit.value);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    const m = r.summary, name = "#" + pad3(row.id) + " " + row.name;
    /* Mensaje con el estado real: peso guardado, suma del pool y que el cambio queda en memoria hasta generar la ROM. */
    if (m.removed) UI.toast("info", t("ui.drops.toast_removed", { name, pool: S.pool, sum: m.sum, target: 2048 }));
    else if (m.ok) UI.toast("success", t("ui.drops.toast_saved", { name, pool: S.pool, weight: m.weight, pct: Pool.pct(m.pct), sum: m.sum, target: 2048 }));
    else UI.toast("info", t("ui.drops.toast_saved_bad", { name, pool: S.pool, weight: m.weight, pct: Pool.pct(m.pct), sum: m.sum, target: 2048 }));
    S.data = r.table; S.undo = r.can_undo;
    if (!S.data.rows.some(x => x.id === S.sel)) S.sel = S.data.rows.length ? S.data.rows[0].id : null;
    syncEdit(); drawMain();
  }
  async function normalize() {
    const r = await Pool.api().drops_normalize(S.did, S.pool);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    UI.toast("success", t("ui.drops.toast_normalized", { name: duelistName(), pool: S.pool }));
    S.data = r.table; S.undo = r.can_undo; syncEdit(); drawMain();
  }
  async function undo() {
    const r = await Pool.api().drops_undo();
    if (!r.ok) return;
    UI.toast("success", t("ui.drops.toast_undone"));
    await refreshAll();
  }

  async function replaceDialog() {
    const row = current();
    if (!row) return;
    const cur = UI.field(t("ui.drops.replace_current"), { type: "select", options: [[String(row.id), "#" + pad3(row.id) + " " + row.name]], value: String(row.id), disabled: true });
    const pick = await Pool.picker(t("ui.drops.replace_new"));
    await UI.modal({ title: t("ui.drops.replace_title"), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, cur, pick, el("div", {}, t("ui.drops.replace_keep", { w: row.weight }))),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.drops.replace_run"), kind: "primary", onclick: async (close) => {
          const id = pick.value();
          if (id == null) { pick.setError(t("ui.pool.card_required")); return; }
          const r = await Pool.api().drops_replace(S.did, S.pool, row.id, id);
          if (!r.ok) { pick.setError(r.error); return; }
          close(true);
          UI.toast("success", t("ui.drops.toast_replaced", { name: "#" + pad3(row.id) + " " + row.name, pool: S.pool }));
          S.data = r.table; S.undo = r.can_undo; S.sel = r.card_id; syncEdit(); drawMain();
          const tr = document.querySelector(`.pool-table tr[data-id="${r.card_id}"]`); if (tr) tr.scrollIntoView({ block: "nearest" });
        } }] });
  }

  /* ---------------------------------------------------------------- columna derecha */
  function drawSide() {
    const search = UI.field("", { type: "search", id: "drops-rq", placeholder: t("ui.drops.reverse_search"), value: S.rq,
      oninput: debounce(async (e) => { S.rq = e.target.value; S.rev = await Pool.api().drops_reverse(S.rq); drawReverse(); }, 180) });
    refs.rev = el("div", { class: "rev-list" });
    const reverse = el("div", { class: "card panel side-card" }, el("h3", {}, t("ui.drops.reverse_title")), search, refs.rev);

    const n = S.ov.missing;
    const missing = el("div", { class: "card panel side-card" },
      el("div", { class: "panel-head" }, el("h3", {}, t("ui.drops.missing_title")), UI.tag(plural(n, "ui.drops.missing_count_one", "ui.drops.missing_count_other"), "accent")),
      UI.button(t("ui.drops.missing_add"), { kind: "secondary", disabled: n === 0, onclick: missingDialog }));

    const sw = UI.switch(t("ui.drops.apply_all", { n: 39 }), { checked: S.all, onchange: (v) => { S.all = v; } });
    const bulk = el("div", { class: "card panel side-card" }, el("h3", {}, t("ui.drops.bulk_title")),
      UI.button(t("ui.drops.eq_categories"), { kind: "secondary", onclick: () => equalizeDialog("categories") }),
      UI.button(t("ui.drops.eq_tec_pow"), { kind: "secondary", onclick: () => equalizeDialog("tec_pow") }),
      UI.button(t("ui.drops.eq_weights"), { kind: "secondary", id: "drops-eq-weights", onclick: () => equalizeDialog("weights") }), sw);
    refs.side.replaceChildren(reverse, missing, bulk);
    drawReverse();
  }
  function drawReverse() {
    if (!S.rq.trim()) { refs.rev.replaceChildren(el("div", { class: "muted" }, t("ui.drops.reverse_hint"))); return; }
    const r = S.rev;
    if (!r) return;
    if (!r.rows.length) { refs.rev.replaceChildren(el("div", { class: "muted" }, t("ui.drops.reverse_none"))); return; }
    const rows = r.rows.map(x => el("div", { class: "rev-row" }, el("span", { class: "grow" }, x.name), el("span", { class: "muted" }, x.pool + " · " + fmt(x.weight))));
    if (r.total > r.rows.length) rows.push(el("div", { class: "muted foot-note" }, t("ui.drops.reverse_more", { n: fmt(r.total - r.rows.length) })));
    refs.rev.replaceChildren(...rows);
  }

  async function missingDialog() {
    const n = S.ov.missing;
    const checks = S.ov.pools.map((p, i) => UI.checkbox(p, { checked: i < 2 }));
    const scope = S.all ? t("ui.drops.scope_all", { n: 39 }) : t("ui.drops.scope_one", { name: duelistName() });
    await UI.modal({ title: plural(n, "ui.drops.missing_dlg_one", "ui.drops.missing_dlg_other"), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, el("div", {}, t("ui.drops.missing_dlg_body")), el("div", { class: "stack tight" }, checks),
        el("div", { class: "muted" }, t("ui.drops.missing_dlg_note", { w: 16, scope }))),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.drops.missing_dlg_run"), kind: "primary", onclick: async (close) => {
          const pools = S.ov.pools.filter((p, i) => checks[i].input.checked);
          const r = await Pool.api().drops_missing_add(pools, S.all, S.did);
          if (!r.ok) { UI.toast("error", r.error); return; }
          close(true);
          UI.toast("success", t("ui.drops.toast_missing", { cards: r.cards, duelists: r.duelists, pools: r.pools, w: r.weight }));
          await refreshAll();
        } }] });
  }

  async function equalizeDialog(op) {
    const info = await Pool.api().drops_equalize_info(op, S.pool, S.all, S.did);
    const all = UI.checkbox(t("ui.drops.apply_all", { n: 39 }), { checked: S.all });
    const kids = [el("div", {}, info.desc)];
    if (op === "weights" && info.preview) {
      const v = info.preview;
      kids.push(el("div", { class: "muted", id: "drops-eq-preview" }, !v.n ? t("ui.drops.eq_weights_empty") : v.remainder
        ? t("ui.drops.eq_weights_preview", { pool: S.pool, n: v.n, base: v.base, rem: v.remainder }) : t("ui.drops.eq_weights_preview_even", { pool: S.pool, n: v.n, base: v.base })));
    }
    kids.push(all);
    const body = el("div", { class: "stack" }, kids);
    const titleKey = { categories: "ui.drops.eq_categories_q", tec_pow: "ui.drops.eq_tec_pow_q", weights: "ui.drops.eq_weights_q" }[op];
    const ok = await UI.modal({ title: t(titleKey), closeLabel: t("ui.common.close"), body,
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: t("ui.drops.eq_run"), kind: "primary", value: true }] });
    if (ok !== true) return;
    const r = await Pool.api().drops_equalize(op, S.pool, all.input.checked, S.did);
    if (!r.ok) { UI.toast("error", r.error); return; }
    UI.toast("success", t(op === "weights" ? "ui.drops.toast_weights" : "ui.drops.toast_equalized", { touched: r.touched }));
    S.undo = r.can_undo; S.ov = await Pool.api().drops_overview(); await loadTable(); drawSide();
  }

  return { render, headerActions };
})();
