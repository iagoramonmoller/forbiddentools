"use strict";
/* Pantallas Oponentes (pool Deck + fusiones del CPU) y Baralho inicial, más los componentes que comparten con Drops:
   tabla de pool, selector de carta, confirmación y etiqueta de suma. Todos los textos salen de t() con claves literales.
   Depende de cards.js (Restore, typeName, fmt, pad3, debounce, cardOptions, LOCALES). */

const Pool = {
  api: () => window.pywebview.api,
  pct: (n) => Number(n).toLocaleString(LOCALES[app.state.language] || "en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " %",
  /* «Soma 2048 / 2048 · OK» o, si no cuadra, «Soma 2040 / 2048» (en aviso). */
  sumTag(p) {
    return UI.tag(t(p.ok ? "ui.pool.sum_ok" : "ui.pool.sum_bad", { sum: p.sum, target: p.target }), p.ok ? "accent" : "warn");
  },
  /* Tabla Carta / Tipo / Peso / Probabilidad. opts: {sel, onSelect(id), edit:{value, invalid, oninput, onenter}}. */
  sorts: {},
  table(raw, opts) {
    const edit = opts.edit;
    /* Ordenação por coluna (só visual): o estado vive por tela (opts.sortKey) e sobrevive a redesenhos; seleção, edição e setas seguem a ordem exibida. */
    const sortKey = opts.sortKey || "pool";
    const st = Pool.sorts[sortKey] || (Pool.sorts[sortKey] = UI.Sort.state());
    const rows = UI.Sort.apply(raw, st, { card: r => r.name, type: r => typeName(r.type_id), weight: r => Number(r.weight), pct: r => Number(r.pct) });
    const onSort = (n) => { Pool.sorts[sortKey] = n; wrap.replaceWith(Pool.table(raw, opts)); };
    const body = el("tbody", {}, rows.map(r => {
      const selected = r.id === opts.sel;
      let weightCell = fmt(r.weight);
      if (selected && edit) {
        const inp = el("input", { class: "input weight-input", type: "text", inputmode: "numeric", value: edit.value, "aria-label": t("ui.pool.col_weight"), "aria-invalid": edit.invalid ? "true" : false });
        inp.addEventListener("input", () => edit.oninput(inp.value, inp));
        inp.addEventListener("keydown", (e) => { if (e.key === "Enter") edit.onenter(); });
        inp.addEventListener("click", (e) => e.stopPropagation());
        weightCell = inp;
      }
      return el("tr", { "data-id": r.id, class: selected ? "selected" : "", "aria-selected": selected ? "true" : "false" },
        el("td", {}, "#" + pad3(r.id) + " " + r.name), el("td", {}, typeName(r.type_id)),
        el("td", { class: "num" }, weightCell), el("td", { class: "num" }, selected && edit ? Pool.pct(edit.pctNow != null ? edit.pctNow : r.pct) : Pool.pct(r.pct)));
    }));
    const table = el("table", { class: "table pool-table", tabindex: "0" },
      el("thead", {}, el("tr", {}, UI.Sort.th(t("ui.pool.col_card"), "card", st, onSort), UI.Sort.th(t("ui.pool.col_type"), "type", st, onSort),
        UI.Sort.th(t("ui.pool.col_weight"), "weight", st, onSort, { cls: "num" }), UI.Sort.th(t("ui.pool.col_prob"), "pct", st, onSort, { cls: "num" }))), body);
    table.addEventListener("click", (e) => { const tr = e.target.closest("tr[data-id]"); if (tr) opts.onSelect(Number(tr.dataset.id)); });
    table.addEventListener("keydown", (e) => {
      if (e.target.tagName === "INPUT" || (e.key !== "ArrowDown" && e.key !== "ArrowUp")) return;
      e.preventDefault();
      const i = rows.findIndex(r => r.id === opts.sel), j = Math.max(0, Math.min(rows.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
      if (rows[j]) opts.onSelect(rows[j].id);
    });
    const wrap = el("div", { class: "table-wrap pool-wrap" }, table);
    return wrap;
  },
  empty(onclear) {
    return UI.empty(t("ui.pool.empty_title"), t("ui.pool.empty_desc"), t("ui.pool.empty_clear"), onclear);
  },
  async confirm(title, text, okLabel, danger) {
    return (await UI.modal({ title, closeLabel: t("ui.common.close"), body: el("div", {}, text),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: okLabel, kind: danger ? "danger" : "primary", value: true }] })) === true;
  },
  /* Campo de búsqueda de carta con sugerencias (por número o por nombre). value() = id elegido o la primera sugerencia. */
  async picker(label, opts = {}) {
    const names = await cardOptions();
    const field = UI.field(label, { type: "search", placeholder: t("ui.pool.search_card"), id: opts.id });
    const list = el("div", { class: "picker-list", role: "listbox" });
    let chosen = null, matches = [];
    const input = field.input;
    const draw = () => {
      const q = input.value.trim().toLowerCase();
      matches = q && chosen == null ? names.filter(([id, l]) => l.toLowerCase().includes(q)).slice(0, 6) : [];
      list.replaceChildren(...matches.map(([id, l]) => el("button", { type: "button", class: "picker-item", role: "option", onclick: () => pick(id, l) }, l)));
    };
    const pick = (id, l) => { chosen = id; input.value = l; draw(); if (opts.onchange) opts.onchange(id); };
    input.addEventListener("input", () => { chosen = null; draw(); if (opts.onchange) opts.onchange(null); });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter" && matches.length) { e.preventDefault(); pick(matches[0][0], matches[0][1]); } });
    const root = el("div", { class: "picker" }, field, list);
    root.input = input; root.field = field;
    root.value = () => chosen != null ? chosen : (matches.length ? matches[0][0] : null);
    root.setError = (msg) => {
      field.classList.toggle("error", !!msg);
      for (const o of field.querySelectorAll(".field-error")) o.remove();
      if (msg) field.append(el("div", { class: "field-error", role: "alert" }, msg));
    };
    return root;
  },
  setFieldError(field, msg) {
    field.classList.toggle("error", !!msg);
    for (const o of field.querySelectorAll(".field-error")) o.remove();
    if (msg) field.append(el("div", { class: "field-error", role: "alert" }, msg));
  },
  /* «Adicionar carta ao pool»: elige carta y peso; send(cardId, weightText) -> respuesta de la API ({ok, error, message}). */
  async addDialog(defaultWeight, send) {
    const pick = await Pool.picker(t("ui.pool.add_card"));
    const weight = UI.field(t("ui.pool.add_weight"), { value: String(defaultWeight) });
    let result = null;
    await UI.modal({ title: t("ui.pool.add_title"), closeLabel: t("ui.common.close"), body: el("div", { class: "stack" }, pick, weight),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.pool.add_run"), kind: "primary", onclick: async (close) => {
          const id = pick.value();
          if (id == null) { pick.setError(t("ui.pool.card_required")); return; }
          pick.setError("");
          const r = await send(id, weight.input.value);
          if (!r.ok) { Pool.setFieldError(weight, r.error); return; }
          result = r; close(true);
        } }] });
    return result;
  },
};

/* Lista lateral de duelistas (buscador + lista). onPick(id). Devuelve {root, redraw(list, selectedId)}. */
function duelistPanel(onPick, onSearch, query) {
  const search = UI.field("", { type: "search", id: "opp-dq", placeholder: t("ui.opponents.search_duelist"), value: query, oninput: debounce((e) => onSearch(e.target.value), 140) });
  const list = el("div", { class: "panel-scroll duelist-list" });
  const root = el("div", { class: "card panel" }, el("div", { style: "margin-bottom:10px" }, search), list);
  root.redraw = (rows, sel) => {
    if (!rows.length) { list.replaceChildren(el("div", { class: "muted", style: "padding:12px" }, t("ui.opponents.no_duelist"))); return; }
    list.replaceChildren(...rows.map(d => el("button", { type: "button", class: "d-item" + (d.id === sel ? " selected" : ""), "data-id": d.id, onclick: () => onPick(d.id) },
      el("span", { class: "grow" }, d.name), d.ok ? null : el("span", { class: "warn-dot", title: t("ui.opponents.sum_warn_tip") }), el("span", { class: "num" }, "#" + String(d.id).padStart(2, "0")))));
  };
  return root;
}

/* ================================================================ Oponentes */
const Opponents = (() => {
  const S = { cpuSort: UI.Sort.state(), did: 1, dq: "", q: "", tab: "deck", list: [], pool: null, sel: null, edit: null, cpu: null, name: "" };
  const refs = {};

  function headerActions() {
    refs.count = UI.tag(t("ui.opponents.count", { n: 39 }), "accent");
    return [refs.count, Restore.button("opponents", () => [S.did], refreshAll)];
  }

  function render() {
    refs.root = el("div", { class: "panels opp-grid" });
    refs.left = refs.right = refs.body = null;
    queueMicrotask(init);
    return [refs.root];
  }

  async function init() {
    await loadList();
    await selectDuelist(S.did, true);
  }
  async function loadList() {
    S.list = await Pool.api().opp_duelists(S.dq);
    if (refs.left) refs.left.redraw(S.list, S.did);
  }
  async function refreshAll() { await loadList(); await selectDuelist(S.did, true); }

  async function selectDuelist(id, keep) {
    S.did = id; S.q = keep ? S.q : ""; S.edit = null;
    S.name = (await Pool.api().opp_duelists("")).find(d => d.id === id)?.name || "";
    if (!refs.left) {
      refs.left = duelistPanel((i) => selectDuelist(i), async (q) => { S.dq = q; await loadList(); }, S.dq);
      refs.right = el("div", { class: "card panel" });
      refs.root.replaceChildren(refs.left, refs.right);
    }
    refs.left.redraw(S.list, S.did);
    S.pool = await Pool.api().opp_pool(id, S.q);
    if (S.tab === "cpu") S.cpu = await Pool.api().opp_cpu_fusions(id, "");
    if (!S.pool.rows.some(r => r.id === S.sel)) S.sel = S.pool.rows.length ? S.pool.rows[0].id : null;
    syncEdit(); drawRight();
  }

  const current = () => (S.pool ? S.pool.rows.find(r => r.id === S.sel) : null);
  const syncEdit = () => { const r = current(); S.edit = r ? { value: String(r.weight) } : null; };
  function pending() {
    const r = current();
    if (!r || !S.edit) return { valid: false, value: null };
    const v = S.edit.value.trim();
    if (!/^\d+$/.test(v)) return { valid: false, value: null };
    return { valid: Number(v) !== r.weight, value: Number(v) };
  }

  function tabs() {
    const mk = (id, key) => el("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(S.tab === id), onclick: async () => {
      S.tab = id; if (id === "cpu" && !S.cpu) S.cpu = await Pool.api().opp_cpu_fusions(S.did, ""); drawRight(); } }, t(key));
    return el("div", { class: "tabs tabs-row", role: "tablist" }, mk("deck", "ui.opponents.tab_deck"), mk("cpu", "ui.opponents.tab_cpu"));
  }

  function drawRight() {
    const keep = refs.body ? refs.body.scrollTop : 0;
    const head = el("div", { class: "panel-head" }, el("h2", { class: "big" }, S.name),
      S.tab === "cpu" ? UI.tag(t("ui.opponents.readonly"), "accent") : Pool.sumTag(S.pool));
    refs.right.replaceChildren(head, tabs(), S.tab === "deck" ? deckBody() : cpuBody());
    if (refs.body) refs.body.scrollTop = keep;
  }

  function deckBody() {
    const kids = [];
    if (!S.pool.ok) kids.push(UI.banner("error", t("ui.pool.sum_banner", { sum: S.pool.sum, target: S.pool.target }), { id: "opp-banner" }));
    const search = UI.field("", { type: "search", id: "opp-q", placeholder: t("ui.pool.search_in_pool"), value: S.q,
      oninput: debounce(async (e) => { S.q = e.target.value; S.pool = await Pool.api().opp_pool(S.did, S.q); if (!S.pool.rows.some(r => r.id === S.sel)) S.sel = S.pool.rows.length ? S.pool.rows[0].id : null; syncEdit(); drawRight(); document.getElementById("opp-q").focus(); }, 160) });
    const p = pending();
    refs.apply = UI.button(t("ui.opponents.apply"), { id: "opp-apply", disabled: !p.valid, onclick: applyWeight });
    const addBtn = UI.button(t("ui.opponents.add"), { kind: "secondary", onclick: addCard });
    const rmBtn = UI.button(t("ui.opponents.remove"), { kind: "secondary", disabled: S.sel == null, onclick: removeCard });
    const normBtn = UI.button(t("ui.opponents.normalize"), { kind: "secondary", onclick: normalize });
    kids.push(el("div", { class: "toolbar wrap" }, search, addBtn, rmBtn, normBtn, refs.apply));
    if (!S.pool.rows.length) {
      kids.push(el("div", { class: "panel-scroll" }, Pool.empty(async () => { S.q = ""; S.pool = await Pool.api().opp_pool(S.did, ""); drawRight(); })));
    } else {
      const r = current();
      const edit = S.edit && r ? { value: S.edit.value, invalid: S.edit.value !== "" && !/^\d+$/.test(S.edit.value.trim()), pctNow: /^\d+$/.test(S.edit.value.trim()) ? Math.min(2048, Number(S.edit.value)) / 20.48 : null,
        oninput: (v) => { S.edit.value = v; const q = pending(); refs.apply.disabled = !q.valid; }, onenter: applyWeight } : null;
      kids.push(el("div", { class: "panel-scroll" }, Pool.table(S.pool.rows, { sortKey: "opponents", sel: S.sel, onSelect: selectRow, edit: S.edit ? edit : null })));
      refs.body = kids[kids.length - 1];
    }
    return el("div", { class: "pool-body" }, kids);
  }

  function selectRow(id) {
    S.sel = id; const r = current(); S.edit = r ? { value: String(r.weight) } : null;
    drawRight();
    const tr = document.querySelector(`.pool-table tr[data-id="${id}"] input`); if (tr) { tr.focus(); tr.select(); }
  }

  function cpuBody() {
    const c = S.cpu || { rows: [], count: 0, shown: 0 };
    const cs = S.cpuSort;
    const sorted = UI.Sort.apply(c.rows, cs, { a: r => r.name_a, b: r => r.name_b, result: r => r.name_r });
    const onSort = (n) => { S.cpuSort = n; drawRight(); };
    const rows = sorted.map(r => el("tr", {}, el("td", {}, "#" + pad3(r.a) + " " + r.name_a), el("td", {}, "#" + pad3(r.b) + " " + r.name_b), el("td", {}, "#" + pad3(r.result) + " " + r.name_r)));
    const table = el("table", { class: "table pool-table" },
      el("thead", {}, el("tr", {}, UI.Sort.th(t("ui.fusions.col_a"), "a", cs, onSort), UI.Sort.th(t("ui.fusions.col_b"), "b", cs, onSort), UI.Sort.th(t("ui.fusions.col_result"), "result", cs, onSort))), el("tbody", {}, rows));
    const kids = [el("div", { class: "panel-scroll" }, c.rows.length ? el("div", { class: "table-wrap pool-wrap" }, table) : el("div", { class: "muted", style: "padding:16px" }, t("ui.opponents.cpu_none")))];
    if (c.count > c.shown) kids.push(el("div", { class: "muted foot-note" }, t("ui.opponents.cpu_shown", { shown: fmt(c.shown), n: fmt(c.count) })));
    return el("div", { class: "pool-body" }, kids);
  }

  async function afterEdit(r) {
    if (r.pool) { S.pool = r.pool; if (!S.pool.rows.some(x => x.id === S.sel)) S.sel = S.pool.rows.length ? S.pool.rows[0].id : null; }
    S.cpu = null; syncEdit();
    await loadList(); drawRight();
  }
  async function applyWeight() {
    const p = pending();
    if (!p.valid) return;
    const r = await Pool.api().opp_set_weight(S.did, S.sel, S.edit.value);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    UI.toast(r.pool.ok ? "success" : "info", r.message);
    await afterEdit(r);
  }
  async function addCard() {
    const r = await Pool.addDialog(32, (id, w) => Pool.api().opp_add(S.did, id, w));
    if (!r) return;
    UI.toast("success", r.message);
    await afterEdit(r);
  }
  async function removeCard() {
    const row = current();
    if (!row) return;
    if (!await Pool.confirm(t("ui.pool.remove_title"), t("ui.pool.remove_body", { name: "#" + pad3(row.id) + " " + row.name }), t("ui.pool.remove_run"), true)) return;
    const r = await Pool.api().opp_remove(S.did, row.id);
    if (r.ok) UI.toast("success", r.message);
    await afterEdit(r);
  }
  async function normalize() {
    const r = await Pool.api().opp_normalize(S.did);
    if (!r.ok) { UI.toast("error", r.error || t("ui.pool.toast_failed")); return; }
    UI.toast("success", r.message);
    await afterEdit(r);
  }

  return { render, headerActions };
})();

/* ================================================================ Baralho inicial */
const Starter = (() => {
  const S = { pool: 0, q: "", pools: [], data: null, sel: null };
  const refs = {};

  function headerActions() {
    refs.count = UI.tag(t("ui.starter.count", { n: 7 }), "accent");
    return [refs.count, UI.button(t("ui.starter.reset"), { kind: "secondary", onclick: resetVanilla })];
  }
  function render() {
    refs.root = el("div", { class: "panels starter-grid" });
    refs.body = null;
    queueMicrotask(init);
    return [refs.root];
  }
  async function init() {
    S.pools = await Pool.api().starter_pools();
    refs.left = el("div", { class: "card panel" });
    refs.right = el("div", { class: "card panel" });
    refs.root.replaceChildren(refs.left, refs.right);
    await loadPool();
  }
  async function loadPool() {
    S.data = await Pool.api().starter_pool(S.pool, S.q);
    if (!S.data.rows.some(r => r.id === S.sel)) S.sel = S.data.rows.length ? S.data.rows[0].id : null;
    drawLeft(); drawRight();
  }
  /* «Pool N · conteúdo»: o nome do conteúdo vem do POOL_METADATA do núcleo, mapeado por índice (textos só em locales/). */
  function poolName(i) {
    return [t("ui.starter.pool_name_0"), t("ui.starter.pool_name_1"), t("ui.starter.pool_name_2"), t("ui.starter.pool_name_3"),
      t("ui.starter.pool_name_4"), t("ui.starter.pool_name_5"), t("ui.starter.pool_name_6")][i] || "";
  }
  const poolTitle = (i) => t("ui.starter.pool_n", { n: i }) + " · " + poolName(i);
  function drawLeft() {
    const total = S.pools.reduce((a, p) => a + p.draws, 0);
    const parts = S.pools.map(p => p.draws).join(" + ");
    refs.left.replaceChildren(el("div", { class: "panel-head" }, el("h2", {}, t("ui.starter.pools"))),
      el("div", { class: "panel-scroll duelist-list" }, S.pools.map(p => el("button", { type: "button", class: "d-item" + (p.index === S.pool ? " selected" : ""), "data-pool": p.index,
        onclick: async () => { S.pool = p.index; S.q = ""; S.sel = null; await loadPool(); } },
        el("span", { class: "grow" }, el("span", { class: "d-title" }, poolTitle(p.index)),
          el("span", { class: "d-sub" }, plural(p.draws, "ui.starter.draws_one", "ui.starter.draws_other") + " · " + plural(p.cards, "ui.starter.distinct_one", "ui.starter.distinct_other"))),
        el("span", { class: "pool-state" + (p.edited ? " edited" : "") }, t(p.edited ? "ui.starter.edited" : "ui.starter.vanilla"))))),
      el("div", { class: "pool-total" + (total === 40 ? "" : " bad"), id: "st-total" }, t(total === 40 ? "ui.starter.total" : "ui.starter.total_bad", { parts, n: total })));
  }
  const current = () => (S.data ? S.data.rows.find(r => r.id === S.sel) : null);

  function drawRight() {
    const keep = refs.body ? refs.body.scrollTop : 0;
    const head = el("div", { class: "panel-head" }, el("div", {}, el("h2", { class: "big" }, poolTitle(S.pool)),
      el("div", { class: "muted draws-head" }, plural(S.data.draws, "ui.starter.draws_head_one", "ui.starter.draws_head_other"))), Pool.sumTag(S.data));
    const search = UI.field("", { type: "search", id: "st-q", placeholder: t("ui.pool.search_in_pool"), value: S.q,
      oninput: debounce(async (e) => { S.q = e.target.value; await loadPool(); document.getElementById("st-q").focus(); }, 160) });
    const row = current();
    const bar = el("div", { class: "toolbar wrap" }, search,
      UI.button(t("ui.pool.add_btn"), { kind: "secondary", onclick: addCard }),
      UI.button(t("ui.starter.remove"), { kind: "secondary", disabled: !row, onclick: removeCard }),
      UI.button(t("ui.starter.normalize"), { kind: "secondary", onclick: normalize }),
      UI.button(t("ui.starter.apply"), { id: "st-apply", disabled: !row, onclick: probabilityDialog }));
    const kids = [head, bar];
    if (!S.data.rows.length) kids.push(el("div", { class: "panel-scroll" }, Pool.empty(async () => { S.q = ""; await loadPool(); })));
    else {
      refs.body = el("div", { class: "panel-scroll" }, Pool.table(S.data.rows, { sortKey: "starter", sel: S.sel, onSelect: (id) => { S.sel = id; drawRight(); } }));
      kids.push(refs.body);
    }
    refs.right.replaceChildren(...kids);
    if (refs.body) refs.body.scrollTop = keep;
  }

  async function after(r) {
    if (r.pools) S.pools = r.pools;
    if (r.pool) S.data = r.pool; else S.data = await Pool.api().starter_pool(S.pool, S.q);
    if (!S.data.rows.some(x => x.id === S.sel)) S.sel = S.data.rows.length ? S.data.rows[0].id : null;
    drawLeft(); drawRight();
  }
  async function addCard() {
    const r = await Pool.addDialog(32, (id, w) => Pool.api().starter_add(S.pool, id, w));
    if (!r) return;
    UI.toast("success", r.message);
    await after(r);
  }
  async function removeCard() {
    const row = current();
    if (!row) return;
    if (!await Pool.confirm(t("ui.pool.remove_title"), t("ui.pool.remove_body", { name: "#" + pad3(row.id) + " " + row.name }), t("ui.pool.remove_run"), true)) return;
    const r = await Pool.api().starter_remove(S.pool, row.id);
    UI.toast("success", r.message);
    await after(r);
  }
  async function normalize() {
    const r = await Pool.api().starter_normalize(null);
    UI.toast("success", r.message);
    await after(r);
  }
  async function probabilityDialog() {
    const row = current();
    if (!row) return;
    const pctInput = UI.field(t("ui.starter.pct_label"), { value: Number(row.pct).toLocaleString(LOCALES[app.state.language] || "en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) });
    const cardSel = UI.field(t("ui.pool.card_label"), { type: "select", options: [[String(row.id), "#" + pad3(row.id) + " " + row.name]], value: String(row.id), disabled: true });
    const result = el("div", { class: "muted", id: "st-result" });
    let weight = row.weight;
    const refresh = async () => {
      const r = await Pool.api().starter_pct_to_weight(S.pool, pctInput.input.value);
      Pool.setFieldError(pctInput, r.ok ? "" : r.error);
      if (r.ok) { weight = r.weight; result.textContent = t("ui.starter.pct_result", { w: r.weight, target: r.target }); } else { weight = null; result.textContent = ""; }
    };
    pctInput.input.addEventListener("input", debounce(refresh, 100));
    await UI.modal({ title: t("ui.starter.pct_title"), closeLabel: t("ui.common.close"), body: el("div", { class: "stack" }, cardSel, pctInput, result),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.starter.pct_run"), kind: "primary", onclick: async (close) => {
          await refresh();
          if (weight == null) return;
          const r = await Pool.api().starter_set_weight(S.pool, row.id, weight);
          if (!r.ok) { Pool.setFieldError(pctInput, r.error); return; }
          close(true); UI.toast("success", r.message); await after(r);
        } }] });
  }
  async function resetVanilla() {
    if (!await Pool.confirm(t("ui.starter.reset_title"), t("ui.starter.reset_body"), t("ui.starter.reset_run"), true)) return;
    const r = await Pool.api().starter_reset();
    UI.toast("success", r.message);
    S.sel = null; await after(r);
  }

  return { render, headerActions };
})();
