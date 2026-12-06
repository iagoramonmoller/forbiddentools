"use strict";
/* Pantalla Drops y clasificaciones: tabla por duelista y pool, buscador inverso, cartas ausentes y ajuste en masa.
   Depende de cards.js y pools.js (Pool, Restore, fmt, pad3, debounce, cardOptions). Textos solo con t() y claves literales. */

const Drops = (() => {
  const S = { did: 1, pool: "SA-POW", ov: null, data: null, sel: null, edit: null, all: false, rq: "", rev: null, undo: false,
    union: null, cells: {}, aq: "", sort: { key: "id", dir: 1 },
    miss: { data: null, q: "", type: -1, buy: "all", sort: { key: "id", dir: 1 }, pick: {}, w: {}, info: null } };
  const ALL = "ALL";      /* pestaña «Todos»: tabla con los drops de los 3 pools */
  const MISS = "MISSING"; /* pestaña «Ausentes»: cartas sin drop, asignadas una a una a sus pools */
  const refs = {};

  function headerActions() {
    refs.count = UI.tag(t("ui.drops.count", { n: 39 }), "accent");
    return [refs.count, Restore.button("drops", () => [S.did], refreshAll, () => (S.pool === ALL ? S.ov.pools : [S.pool]))];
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
    if (S.pool === ALL) { S.cells = {}; S.union = await Pool.api().drops_union(S.did, S.aq); drawAll(); return; }
    if (S.pool === MISS) { await loadMissing(); return; }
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

  function duelistSelect() {
    return UI.field("", { type: "select", id: "drops-duelist", options: S.ov.duelists.map(d => [String(d.id), d.name]), value: String(S.did),
      oninput: async (e) => { S.did = Number(e.target.value); S.sel = null; await loadTable(); } });
  }
  function poolTabs() {
    return el("div", { class: "tabs tabs-row", role: "tablist" }, S.ov.pools.map(p => el("button", { class: "tab", type: "button", role: "tab", "data-pool": p, "aria-selected": String(S.pool === p),
      onclick: async () => { S.pool = p; S.sel = null; await loadTable(); } }, p)),
      el("button", { class: "tab", type: "button", role: "tab", id: "drops-tab-all", "data-pool": ALL, "aria-selected": String(S.pool === ALL),
        onclick: async () => { S.pool = ALL; await loadTable(); } }, t("ui.drops.tab_all")),
      el("button", { class: "tab", type: "button", role: "tab", id: "drops-tab-missing", "data-pool": MISS, "aria-selected": String(S.pool === MISS),
        onclick: async () => { S.pool = MISS; await loadTable(); } }, t("ui.drops.tab_missing", { n: S.ov.missing })));
  }

  /* ---------------------------------------------------------------- panel principal */
  function drawMain() {
    const keep = refs.body ? refs.body.scrollTop : 0;
    const kids = [];
    if (!S.data.ok) kids.push(UI.banner("error", t("ui.pool.sum_banner", { sum: S.data.sum, target: S.data.target }), { id: "drops-banner" }));
    const sel = duelistSelect();
    kids.push(el("div", { class: "panel-head" }, el("h2", { class: "big" }, duelistName()), el("div", { class: "head-right" }, sel, Pool.sumTag(S.data))));
    kids.push(poolTabs());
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
    syncSide();
  }
  /* «Igualar pesos» e «Auto-normalizar» trabalham sobre UM pool: ficam desligados na aba «Todos». */
  function syncSide() { const b = document.getElementById("drops-eq-weights"); if (b) b.disabled = S.pool === ALL || S.pool === MISS; }

  /* ---------------------------------------------------------------- aba «Todos»: uma linha por carta, uma coluna por pool */
  const cellKey = (pool, id) => pool + ":" + id;
  const clampW = (txt) => { const v = txt.trim(); if (v === "") return 0; if (!/^\d+$/.test(v)) return null; return Math.min(2048, Number(v)); };
  function cellValue(r, pool) { const k = cellKey(pool, r.id); return k in S.cells ? S.cells[k] : (r.weights[pool] ? String(r.weights[pool]) : ""); }
  function dirtyCount() { return Object.keys(S.cells).length; }
  function liveSums() {
    const sums = Object.assign({}, S.union.sums);
    for (const k of Object.keys(S.cells)) {
      const [pool, id] = k.split(":");
      const row = S.union.rows.find(r => r.id === Number(id));
      const nw = clampW(S.cells[k]);
      if (row && nw != null) sums[pool] += nw - row.weights[pool];
    }
    return sums;
  }
  function setCell(r, pool, text, inp) {
    const k = cellKey(pool, r.id);
    const orig = r.weights[pool] ? String(r.weights[pool]) : "";
    const same = text.trim() === orig || (text.trim() === "0" && orig === "");
    if (same) delete S.cells[k]; else S.cells[k] = text;
    inp.classList.toggle("dirty", !same);
    inp.setAttribute("aria-invalid", clampW(text) == null ? "true" : "false");
    refreshAllBar();
  }
  function sortedRows() {
    const { key, dir } = S.sort;
    const rows = S.union.rows.slice();
    rows.sort((a, b) => {
      let c;
      if (key === "name") c = a.name.localeCompare(b.name);
      else if (key === "id") c = a.id - b.id;
      else c = a.weights[key] - b.weights[key];
      return (c || a.id - b.id) * dir;
    });
    return rows;
  }
  function refreshAllBar() {
    const n = dirtyCount(), sums = liveSums();
    const invalid = Object.values(S.cells).some(v => clampW(v) == null);
    if (refs.allSave) refs.allSave.disabled = n === 0 || invalid;
    if (refs.allDiscard) refs.allDiscard.disabled = n === 0;
    if (refs.allPending) refs.allPending.textContent = n ? t("ui.drops.all_pending", { n }) : "";
    for (const p of S.union.pools) {
      const c = refs.foot && refs.foot[p]; if (!c) continue;
      c.replaceChildren(Pool.sumTag({ ok: sums[p] === S.union.target, sum: sums[p], target: S.union.target }));
    }
  }
  function drawAll() {
    const keep = refs.body ? refs.body.scrollTop : 0;
    const u = S.union, kids = [];
    const allOk = Object.values(liveSums()).every(v => v === u.target);
    if (!u.all_ok) kids.push(UI.banner("error", t("ui.drops.all_banner"), { id: "drops-banner" }));
    kids.push(el("div", { class: "panel-head" }, el("h2", { class: "big" }, duelistName()), el("div", { class: "head-right" }, duelistSelect(), UI.tag(t("ui.drops.all_count", { n: u.rows.length }), "accent"))));
    kids.push(poolTabs());
    const search = UI.field("", { type: "search", id: "drops-aq", placeholder: t("ui.drops.all_search"), value: S.aq,
      oninput: debounce(async (e) => { S.aq = e.target.value; S.cells = {}; S.union = await Pool.api().drops_union(S.did, S.aq); drawAll(); const f = document.getElementById("drops-aq"); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 180) });
    refs.allSave = UI.button(t("ui.drops.all_save"), { id: "drops-all-save", disabled: true, onclick: saveCells });
    refs.allDiscard = UI.button(t("ui.drops.all_discard"), { id: "drops-all-discard", kind: "secondary", disabled: true, onclick: () => { S.cells = {}; drawAll(); } });
    refs.allPending = el("span", { class: "muted", id: "drops-all-pending" });
    kids.push(el("div", { class: "toolbar wrap" }, search, refs.allPending,
      UI.button(t("ui.drops.undo"), { id: "drops-undo", kind: "secondary", disabled: !S.undo, onclick: undo }), refs.allDiscard, refs.allSave));
    kids.push(el("div", { class: "muted" }, t("ui.drops.all_hint")));
    if (!u.rows.length) kids.push(el("div", { class: "panel-scroll" }, UI.empty(t("ui.drops.all_empty"), "")));
    else {
      const th = (key, label, cls) => el("th", { class: cls || "", "aria-sort": S.sort.key === key ? (S.sort.dir === 1 ? "ascending" : "descending") : "none" },
        el("button", { class: "th-sort", type: "button", "data-sort": key, onclick: () => { S.sort = { key, dir: S.sort.key === key ? -S.sort.dir : (key === "name" || key === "id" ? 1 : -1) }; drawAll(); } },
          label + (S.sort.key === key ? (S.sort.dir === 1 ? " ▲" : " ▼") : "")));
      const body = el("tbody", {}, sortedRows().map(r => el("tr", { "data-id": r.id },
        el("td", {}, "#" + pad3(r.id) + " " + r.name),
        u.pools.map(p => {
          const inp = el("input", { class: "input weight-input" + (cellKey(p, r.id) in S.cells ? " dirty" : ""), type: "text", inputmode: "numeric", "data-pool": p, "data-id": r.id,
            value: cellValue(r, p), "aria-label": r.name + " — " + p });
          inp.addEventListener("input", () => setCell(r, p, inp.value, inp));
          inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && !refs.allSave.disabled) saveCells(); });
          return el("td", { class: "num" }, inp);
        }))));
      refs.foot = {};
      const foot = el("tfoot", {}, el("tr", {}, el("th", {}, t("ui.drops.all_sum")), u.pools.map(p => { const c = el("td", { class: "num", "data-sum": p }); refs.foot[p] = c; return c; })));
      refs.body = el("div", { class: "panel-scroll" }, el("table", { class: "table pool-table all-table" },
        el("thead", {}, el("tr", {}, th("name", t("ui.drops.all_col_card")), u.pools.map(p => th(p, p, "num")))), body, foot));
      kids.push(refs.body);
    }
    refs.main.replaceChildren(...kids);
    if (refs.body) refs.body.scrollTop = keep;
    refreshAllBar(); syncSide();
  }
  async function saveCells() {
    const edits = Object.keys(S.cells).map(k => { const [pool, id] = k.split(":"); return { pool, id: Number(id), weight: S.cells[k] }; });
    if (!edits.length) return;
    const r = await Pool.api().drops_save_cells(S.did, edits);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    const sums = r.table.pools.map(p => p + " " + r.table.sums[p]).join(" · ");
    UI.toast(r.table.all_ok ? "success" : "info", t(r.table.all_ok ? "ui.drops.toast_cells" : "ui.drops.toast_cells_bad", { n: r.changed, sums }));
    S.cells = {}; S.undo = r.can_undo;
    S.union = S.aq ? await Pool.api().drops_union(S.did, S.aq) : r.table;
    drawAll();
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

    const sw = UI.switch(t("ui.drops.apply_all", { n: 39 }), { checked: S.all, onchange: (v) => { S.all = v; } });
    const bulk = el("div", { class: "card panel side-card" }, el("h3", {}, t("ui.drops.bulk_title")),
      UI.button(t("ui.drops.eq_categories"), { kind: "secondary", onclick: () => equalizeDialog("categories") }),
      UI.button(t("ui.drops.eq_tec_pow"), { kind: "secondary", onclick: () => equalizeDialog("tec_pow") }),
      UI.button(t("ui.drops.eq_weights"), { kind: "secondary", id: "drops-eq-weights", onclick: () => equalizeDialog("weights") }),
      UI.button(t("ui.drops.eq_deck"), { kind: "secondary", id: "drops-eq-deck", onclick: alignDeckDialog }), sw);
    refs.side.replaceChildren(reverse, bulk);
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

  /* ---------------------------------------------------------------- aba «Ausentes»: carta a carta, pool(s) de destino + peso */
  async function loadMissing() {
    const m = S.miss;
    m.data = await Pool.api().drops_missing_list(m.q, m.type, m.buy);
    S.ov.missing = m.data.total;
    drawMissing();
  }
  const missItems = () => Object.keys(S.miss.pick).filter(id => S.miss.pick[id].length).map(id =>
    ({ id: Number(id), pools: S.miss.pick[id], weight: id in S.miss.w ? S.miss.w[id] : String(S.miss.data.default_weight) }));
  const missWeightOk = (id) => { const v = (id in S.miss.w ? S.miss.w[id] : String(S.miss.data.default_weight)).trim(); return /^\d+$/.test(v) && Number(v) >= 1 && Number(v) <= 2048; };
  function missSorted() {
    const { key, dir } = S.miss.sort, rows = S.miss.data.rows.slice();
    const val = (r) => (key === "name" ? r.name : key === "type" ? r.type_id : key === "cost" ? r.cost : key === "atk" ? r.atk : r.id);
    rows.sort((a, b) => { const x = val(a), y = val(b); const c = typeof x === "string" ? x.localeCompare(y) : x - y; return (c || a.id - b.id) * dir; });
    return rows;
  }
  let missTimer = null;
  function missRefresh() {
    const items = missItems(), bad = items.some(it => !missWeightOk(it.id));
    if (refs.missApply) refs.missApply.disabled = !items.length || bad;
    if (refs.missClear) refs.missClear.disabled = !items.length;
    clearTimeout(missTimer);
    missTimer = setTimeout(async () => {
      if (!refs.missSummary) return;
      if (!items.length) { refs.missSummary.replaceChildren(el("span", { class: "muted" }, t("ui.drops.miss_hint"))); S.miss.info = null; return; }
      if (bad) { refs.missSummary.replaceChildren(el("span", { class: "muted" }, t("ui.drops.miss_bad_weight"))); return; }
      const info = await Pool.api().drops_missing_info(items, S.all, S.did);
      S.miss.info = info;
      if (!refs.missSummary) return;
      if (!info.ok) { refs.missSummary.replaceChildren(el("span", { class: "muted" }, info.error)); return; }
      const parts = [el("span", {}, t("ui.drops.miss_pending", { n: items.length, scope: S.all ? t("ui.drops.scope_all", { n: 39 }) : duelistName() }))];
      for (const p of S.ov.pools) {
        const v = info.pools[p]; if (!v) continue;
        const txt = S.all ? t("ui.drops.miss_pool_all", { pool: p, n: v.cards }) : t("ui.drops.miss_pool_one", { pool: p, n: v.cards, before: v.before, after: v.after });
        parts.push(UI.tag(txt, S.all || v.after === 2048 ? "accent" : "warn"));
      }
      if (info.clipped) parts.push(el("span", { class: "muted" }, t("ui.drops.miss_clipped", { n: info.clipped })));
      else if (S.all && info.bad_before) parts.push(el("span", { class: "muted" }, t("ui.drops.miss_fixed", { n: info.bad_before })));
      refs.missSummary.replaceChildren(...parts);
    }, 120);
  }
  function drawMissing() {
    const m = S.miss, d = m.data, keep = refs.body ? refs.body.scrollTop : 0, kids = [];
    kids.push(el("div", { class: "panel-head" }, el("h2", { class: "big" }, duelistName()), el("div", { class: "head-right" }, duelistSelect(),
      UI.tag(t("ui.drops.miss_count", { shown: d.shown, total: d.total }), "accent"))));
    kids.push(poolTabs());
    const search = UI.field("", { type: "search", id: "drops-mq", placeholder: t("ui.drops.miss_search"), value: m.q,
      oninput: debounce(async (e) => { m.q = e.target.value; await loadMissing(); const f = document.getElementById("drops-mq"); if (f) { f.focus(); f.setSelectionRange(f.value.length, f.value.length); } }, 180) });
    const typeSel = UI.field("", { type: "select", id: "drops-mtype", options: [["-1", t("ui.drops.miss_all_types")]].concat(d.types.map(x => [String(x), typeName(x)])), value: String(m.type),
      oninput: async (e) => { m.type = Number(e.target.value); await loadMissing(); } });
    const buySel = UI.field("", { type: "select", id: "drops-mbuy", options: [["all", t("ui.drops.miss_buy_all")], ["yes", t("ui.drops.miss_buy_yes")], ["no", t("ui.drops.miss_buy_no")]], value: m.buy,
      oninput: async (e) => { m.buy = e.target.value; await loadMissing(); } });
    refs.missClear = UI.button(t("ui.drops.miss_clear"), { id: "drops-miss-clear", kind: "secondary", disabled: true, onclick: () => { m.pick = {}; m.w = {}; drawMissing(); } });
    kids.push(el("div", { class: "toolbar wrap" }, search, typeSel, buySel, refs.missClear));
    if (!d.rows.length) kids.push(el("div", { class: "panel-scroll" }, UI.empty(t(d.total ? "ui.drops.miss_none_filter" : "ui.drops.miss_none_title"), d.total ? "" : t("ui.drops.miss_none_desc"))));
    else {
      const th = (key, label, cls) => el("th", { class: cls || "", "aria-sort": m.sort.key === key ? (m.sort.dir === 1 ? "ascending" : "descending") : "none" },
        el("button", { class: "th-sort", type: "button", "data-sort": key, onclick: () => { m.sort = { key, dir: m.sort.key === key ? -m.sort.dir : 1 }; drawMissing(); } },
          label + (m.sort.key === key ? (m.sort.dir === 1 ? " ▲" : " ▼") : "")));
      const colAll = (p) => { const c = el("input", { type: "checkbox", class: "miss-chk", "data-col": p, "aria-label": t("ui.drops.miss_col_all", { pool: p }) });
        const vis = d.rows.map(r => r.id);
        c.checked = vis.length > 0 && vis.every(id => (m.pick[id] || []).includes(p));
        c.addEventListener("change", () => { for (const id of vis) { const a = new Set(m.pick[id] || []); if (c.checked) a.add(p); else a.delete(p); m.pick[id] = S.ov.pools.filter(x => a.has(x)); } drawMissing(); });
        return el("th", { class: "chk" }, el("label", { class: "chk-head" }, c, el("span", {}, p))); };
      const body = el("tbody", {}, missSorted().map(r => {
        const picked = m.pick[r.id] || [];
        const w = el("input", { class: "input weight-input", type: "text", inputmode: "numeric", "data-id": r.id, "aria-label": t("ui.drops.miss_weight") + " — " + r.name,
          value: r.id in m.w ? m.w[r.id] : String(d.default_weight), "aria-invalid": missWeightOk(r.id) ? "false" : "true" });
        w.addEventListener("input", () => { m.w[r.id] = w.value; w.setAttribute("aria-invalid", missWeightOk(r.id) ? "false" : "true"); missRefresh(); });
        return el("tr", { "data-id": r.id },
          el("td", {}, "#" + pad3(r.id) + " " + r.name), el("td", {}, typeName(r.type_id)), el("td", { class: "num" }, r.atk + "/" + r.def),
          el("td", { class: "num" }, fmt(r.cost)), el("td", {}, t(r.buyable ? "ui.drops.miss_yes" : "ui.drops.miss_no")),
          S.ov.pools.map(p => { const c = el("input", { type: "checkbox", class: "miss-chk", "data-id": r.id, "data-pool": p, "aria-label": "#" + pad3(r.id) + " → " + p });
            c.checked = picked.includes(p);
            c.addEventListener("change", () => { const a = new Set(m.pick[r.id] || []); if (c.checked) a.add(p); else a.delete(p); m.pick[r.id] = S.ov.pools.filter(x => a.has(x)); missRefresh(); });
            return el("td", { class: "chk" }, c); }),
          el("td", { class: "num" }, w));
      }));
      refs.body = el("div", { class: "panel-scroll" }, el("table", { class: "table pool-table all-table miss-table" },
        el("thead", {}, el("tr", {}, th("name", t("ui.drops.all_col_card")), th("type", t("ui.pool.col_type")), th("atk", "ATK/DEF", "num"), th("cost", t("ui.drops.miss_cost"), "num"),
          el("th", {}, t("ui.drops.miss_buy")), S.ov.pools.map(colAll), el("th", { class: "num" }, t("ui.drops.miss_weight")))), body));
      kids.push(refs.body);
    }
    refs.missSummary = el("div", { class: "miss-summary", id: "drops-miss-summary" });
    refs.missApply = UI.button(t("ui.drops.miss_apply"), { id: "drops-miss-apply", disabled: true, onclick: applyMissing });
    kids.push(el("div", { class: "miss-foot" }, refs.missSummary,
      el("div", { class: "toolbar" }, UI.button(t("ui.drops.undo"), { id: "drops-undo", kind: "secondary", disabled: !S.undo, onclick: undo }), refs.missApply)));
    refs.main.replaceChildren(...kids);
    if (refs.body) refs.body.scrollTop = keep;
    missRefresh(); syncSide();
  }
  async function applyMissing() {
    const items = missItems();
    if (!items.length) return;
    const r = await Pool.api().drops_missing_apply(items, S.all, S.did);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    UI.toast("success", t("ui.drops.toast_miss", { cards: items.length, added: r.added }));
    S.miss.pick = {}; S.miss.w = {}; S.undo = r.can_undo; S.ov.missing = r.missing;
    await loadMissing();
  }

  /* «Igualar ao baralho»: SUBSTITUI as categorias escolhidas pelas cartas do baralho do oponente (peso igual). */
  async function alignDeckDialog() {
    const checks = S.ov.pools.map(p => UI.checkbox(p, { checked: S.pool === ALL || S.pool === MISS || S.pool === p }));
    const all = UI.checkbox(t("ui.drops.apply_all", { n: 39 }), { checked: S.all });
    const preview = el("div", { class: "muted", id: "drops-deck-preview" });
    const pickedPools = () => S.ov.pools.filter((p, i) => checks[i].input.checked);
    const runBtn = { label: t("ui.drops.deck_run"), kind: "primary", id: "drops-deck-run" };
    let info = null;
    const refreshPreview = async () => {
      info = await Pool.api().drops_align_info(pickedPools(), all.input.checked, S.did);
      const bad = !info.ok || info.empty.length > 0;
      let text;
      if (!info.ok) text = info.error;
      else if (info.empty.length) text = t("ui.drops.deck_empty", { names: info.empty.join(", ") });
      else if (all.input.checked) text = t("ui.drops.deck_preview_all", { targets: info.targets, min: info.min_n, max: info.max_n });
      else {
        const v = info.selected;
        const list = info.pools.map(p => p + " " + v.before[p] + " → " + v.after[p]).join(" · ");
        text = (v.remainder ? t("ui.drops.deck_preview_one", { name: v.name, n: v.n, base: v.base, rem: v.remainder })
          : t("ui.drops.deck_preview_even", { name: v.name, n: v.n, base: v.base })) + " " + t("ui.drops.deck_sums", { list });
      }
      preview.textContent = text;
      const b = document.getElementById("drops-deck-run"); if (b) b.disabled = bad;
    };
    checks.forEach(c => c.input.addEventListener("change", refreshPreview));
    all.input.addEventListener("change", refreshPreview);
    await refreshPreview();
    const ok = await UI.modal({ title: t("ui.drops.deck_title"), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, el("div", {}, t("ui.drops.deck_body")), el("div", { class: "muted" }, t("ui.drops.deck_cats")),
        el("div", { class: "stack tight" }, checks), all, preview),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: runBtn.label, kind: "primary", id: runBtn.id, disabled: !info.ok || info.empty.length > 0, value: true }] });
    if (ok !== true) return;
    const r = await Pool.api().drops_align_deck(pickedPools(), all.input.checked, S.did);
    if (!r.ok) { UI.toast("error", r.error); return; }
    UI.toast("success", t("ui.drops.toast_deck", { touched: r.touched }));
    S.undo = r.can_undo; S.ov = await Pool.api().drops_overview(); await loadTable(); drawSide();
  }

  async function equalizeDialog(op) {
    if ((S.pool === ALL || S.pool === MISS) && op === "weights") return;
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
