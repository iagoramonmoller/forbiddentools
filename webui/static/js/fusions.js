"use strict";
/* Pantalla Fusiones: pestañas «Por par» y «Por resultado», diálogos de nueva fusión / cambiar resultado / excluir.
   Depende de cards.js (CardView, Restore, fmt, plural, cardOptions). */

const Fusions = (() => {
  const S = {
    tab: "pair",
    pair: { query: "", rows: [], total: 0, sel: new Set(), anchor: null, loading: false, role: "result", sort: UI.Sort.state() },
    res: { gsort: UI.Sort.state(), query: "", sort: "count", ghosts: false, list: [], id: null, detail: null, pairQuery: "", sel: new Map(), open: new Set(), first: true },
  };
  const refs = {};
  const api_ = () => window.pywebview.api;
  const key = (a, b) => a + "-" + b;

  function headerActions() {
    refs.count = UI.tag("", "accent");
    updateCount();
    return [refs.count, Restore.button("fusions", selectedPairs, refreshAll)];
  }
  async function updateCount() {
    const st = await api_().get_state();
    if (refs.count) refs.count.textContent = t("ui.fusions.count", { n: fmt(st.counts ? st.counts.fusions : 0) });
  }

  /* pares seleccionados en la pestaña activa, con los nombres para los diálogos */
  function selectedItems() {
    if (S.tab === "pair") return S.pair.rows.filter(r => S.pair.sel.has(key(r.a, r.b)));
    return [...S.res.sel.values()];
  }
  const selectedPairs = () => selectedItems().map(r => [r.a, r.b]);

  function render() {
    refs.root = el("div", { class: "fusions-root", style: "display:flex;flex-direction:column;flex:1;min-height:0" });
    queueMicrotask(draw);
    return [refs.root];
  }

  function tabs() {
    const mk = (id, label) => el("button", { class: "tab", type: "button", role: "tab", "aria-selected": String(S.tab === id), onclick: () => { S.tab = id; draw(); } }, t(label));
    return el("div", { class: "tabs tabs-row", role: "tablist" }, mk("pair", "ui.fusions.tab_pair"), mk("result", "ui.fusions.tab_result"));
  }

  function draw() {
    refs.root.replaceChildren(tabs());
    if (S.tab === "pair") drawPair(); else drawResult();
  }
  async function refreshAll() {
    CardView.cache.clear();
    updateCount();
    if (S.tab === "pair") await loadPairs(true); else await loadResults(true);
  }

  /* ================================================================ Por par */
  function drawPair() {
    const P = S.pair;
    const search = UI.field("", { type: "search", id: "pair-q", placeholder: t("ui.fusions.search"), value: P.query,
      oninput: debounce((e) => { P.query = e.target.value; loadPairs(true); }, 180) });
    refs.pairBtns = {
      nw: UI.button(t("ui.fusions.new"), { kind: "secondary", onclick: () => newDialog() }),
      ch: UI.button(t("ui.fusions.change"), { kind: "secondary", onclick: () => changeDialog() }),
      del: UI.button(t("ui.fusions.delete"), { kind: "secondary", onclick: () => deleteDialog() }),
    };
    refs.pairBtns.nw.classList.add("beige");
    refs.pairList = el("div", { class: "panel-scroll list-wrap" });
    refs.pairList.addEventListener("scroll", () => {
      const L = refs.pairList;
      if (L.scrollTop + L.clientHeight > L.scrollHeight - 240) loadMorePairs();
    });
    refs.pairPreview = el("div", { class: "card panel" });
    const listPanel = el("div", { class: "card panel" },
      el("div", { class: "toolbar" }, search, refs.pairBtns.nw, refs.pairBtns.ch, refs.pairBtns.del), refs.pairList);
    refs.root.append(el("div", { class: "panels pair-grid" }, listPanel, refs.pairPreview));
    loadPairs(true);
  }

  async function loadPairs(reset) {
    const P = S.pair;
    if (reset) { P.rows = []; P.anchor = null; }
    const r = await api_().fusions_pairs(P.query, 0, 200, P.sort.key || "", P.sort.dir || 1);
    P.rows = r.rows; P.total = r.total;
    const keys = new Set(P.rows.map(x => key(x.a, x.b)));
    P.sel = new Set([...P.sel].filter(k => keys.has(k)));
    if (!P.sel.size && P.rows.length) { P.sel = new Set([key(P.rows[0].a, P.rows[0].b)]); P.anchor = 0; }
    drawPairList(); updatePairButtons(); drawPairPreview();
  }
  async function loadMorePairs() {
    const P = S.pair;
    if (P.loading || P.rows.length >= P.total) return;
    P.loading = true;
    const r = await api_().fusions_pairs(P.query, P.rows.length, 200, P.sort.key || "", P.sort.dir || 1);
    P.rows = P.rows.concat(r.rows);
    for (const x of r.rows) refs.pairBody.append(pairRow(x, P.rows.length));
    P.loading = false;
  }

  function pairRow(r) {
    const k = key(r.a, r.b);
    const tr = el("tr", { "data-k": k, class: S.pair.sel.has(k) ? "selected" : "" },
      el("td", {}, "#" + pad3(r.a) + " " + r.name_a), el("td", {}, "#" + pad3(r.b) + " " + r.name_b), el("td", { class: "muted-cell" }, "➔"),
      el("td", {}, "#" + pad3(r.result) + " " + r.name_r, r.phantom ? [" ", el("span", { class: "tag", title: t("ui.fusions.ghost_tip") }, t("ui.fusions.ghost"))] : null));
    return tr;
  }

  /* A lista é paginada no servidor: a ordenação por coluna vale para TODA a lista (o servidor ordena e a página 1 é recarregada). */
  const pairTh = (label, key) => UI.Sort.th(t(label), key, S.pair.sort, (n) => { S.pair.sort = n; loadPairs(true); });
  function drawPairList() {
    const P = S.pair;
    if (!P.rows.length) {
      refs.pairList.replaceChildren(UI.empty(t("ui.fusions.empty_title"), t("ui.fusions.empty_desc"), t("ui.fusions.empty_clear"), () => {
        P.query = ""; const q = document.getElementById("pair-q"); if (q) q.value = ""; loadPairs(true);
      }));
      return;
    }
    refs.pairBody = el("tbody", {}, P.rows.map(pairRow));
    const table = el("table", { class: "table compact", tabindex: "0" },
      el("thead", {}, el("tr", {}, [pairTh("ui.fusions.col_a", "a"), pairTh("ui.fusions.col_b", "b"), el("th", {}, "➔"), pairTh("ui.fusions.col_result", "result")])), refs.pairBody);
    table.addEventListener("click", onPairClick);
    table.addEventListener("keydown", onPairKey);
    refs.pairList.replaceChildren(table);
  }

  function paintPairSel() {
    for (const tr of refs.pairBody.children) tr.classList.toggle("selected", S.pair.sel.has(tr.dataset.k));
  }
  function onPairClick(e) {
    const tr = e.target.closest("tr[data-k]");
    if (!tr) return;
    const P = S.pair, idx = P.rows.findIndex(r => key(r.a, r.b) === tr.dataset.k);
    if (e.shiftKey && P.anchor != null) {
      const lo = Math.min(P.anchor, idx), hi = Math.max(P.anchor, idx);
      P.sel = new Set(P.rows.slice(lo, hi + 1).map(r => key(r.a, r.b)));
    } else if (e.ctrlKey || e.metaKey) {
      if (P.sel.has(tr.dataset.k) && P.sel.size > 1) P.sel.delete(tr.dataset.k); else P.sel.add(tr.dataset.k);
      P.anchor = idx;
    } else { P.sel = new Set([tr.dataset.k]); P.anchor = idx; }
    P.last = idx;
    paintPairSel(); updatePairButtons(); drawPairPreview();
  }
  function onPairKey(e) {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    const P = S.pair, cur = P.last != null ? P.last : (P.anchor || 0);
    const j = Math.max(0, Math.min(P.rows.length - 1, cur + (e.key === "ArrowDown" ? 1 : -1)));
    P.sel = new Set([key(P.rows[j].a, P.rows[j].b)]); P.anchor = P.last = j;
    paintPairSel(); updatePairButtons(); drawPairPreview();
    const tr = refs.pairBody.children[j]; if (tr) tr.scrollIntoView({ block: "nearest" });
    if (j > P.rows.length - 20) loadMorePairs();
  }
  function updatePairButtons() {
    const none = S.pair.sel.size === 0;
    refs.pairBtns.ch.disabled = none; refs.pairBtns.del.disabled = none;
  }

  async function drawPairPreview() {
    const P = S.pair, rows = selectedItems();
    const cur = P.rows.find(r => P.sel.has(key(r.a, r.b)));
    const head = el("div", { class: "panel-head" }, el("h2", {}, t("ui.fusions.preview_title")));
    if (!cur) { refs.pairPreview.replaceChildren(head, el("div", { class: "muted" }, t("ui.fusions.pick"))); return; }
    const roles = [["a", "ui.fusions.preview_a", cur.a, cur.name_a], ["b", "ui.fusions.preview_b", cur.b, cur.name_b], ["result", "ui.fusions.preview_result", cur.result, cur.name_r]];
    const role = roles.find(r => r[0] === P.role) || roles[2];
    const view = await CardView.get(role[2]);
    const tabsEl = el("div", { class: "role-tabs" }, roles.map(r => el("button", { type: "button", "aria-pressed": String(r[0] === role[0]), onclick: () => { P.role = r[0]; drawPairPreview(); } }, t(r[1]))));
    refs.pairPreview.replaceChildren(head, tabsEl, el("div", { class: "card-stage fusion-stage" },
      el("div", { class: "role-line" }, t("ui.fusions.preview_of", { role: t(role[1]), id: pad3(role[2]) })),
      el("div", { class: "card-title" }, role[3]), CardView.render(view)));
  }

  /* ================================================================ Por resultado */
  function drawResult() {
    const R = S.res;
    const search = UI.field("", { type: "search", id: "res-q", placeholder: t("ui.fusions.res_search"), value: R.query,
      oninput: debounce((e) => { R.query = e.target.value; loadResults(false); }, 160) });
    const sort = UI.field("", { type: "select", id: "res-sort", options: [["count", t("ui.fusions.sort_count")], ["id", t("ui.fusions.sort_id")], ["name", t("ui.fusions.sort_name")]], value: R.sort,
      oninput: (e) => { R.sort = e.target.value; loadResults(false); } });
    const ghosts = UI.checkbox(t("ui.fusions.ghosts_only"), { checked: R.ghosts, onchange: (v) => { R.ghosts = v; loadResults(false); } });
    refs.resList = el("div", { class: "panel-scroll" });
    refs.resDetail = el("div", { class: "card panel" });
    const left = el("div", { class: "card panel" }, el("div", { class: "stack", style: "margin-bottom:10px" }, search, el("div", { class: "toolbar", style: "margin:0" }, el("div", { style: "flex:1" }, sort), ghosts)), refs.resList);
    refs.root.append(el("div", { class: "panels result-grid" }, left, refs.resDetail));
    loadResults(false);
  }

  async function loadResults(reloadDetail) {
    const R = S.res;
    R.list = await api_().fusion_results(R.query, R.sort, R.ghosts);
    if (!R.list.some(x => x.id === R.id)) { R.id = R.list.length ? R.list[0].id : null; R.sel = new Map(); R.first = true; reloadDetail = true; }
    drawResultList();
    if (reloadDetail || !R.detail) await loadDetailRes(); else drawResultDetail();
  }
  function drawResultList() {
    const R = S.res;
    if (!R.list.length) { refs.resList.replaceChildren(UI.empty(t("ui.fusions.empty_title"), t("ui.fusions.empty_desc"), t("ui.fusions.empty_clear"), () => { R.query = ""; R.ghosts = false; draw(); })); return; }
    refs.resList.replaceChildren(el("div", { class: "result-list" }, R.list.map(x =>
      el("button", { class: "result-item" + (x.id === R.id ? " selected" : ""), type: "button", "data-id": x.id, onclick: () => selectResult(x.id) },
        el("span", { class: "grow" }, "#" + pad3(x.id) + " " + x.name),
        x.phantoms ? el("span", { class: "ghost-n" }, t("ui.fusions.ghost_short", { n: x.phantoms })) : null,
        el("span", { class: "n" }, fmt(x.pairs))))));
  }
  async function selectResult(id) {
    const R = S.res;
    R.id = id; R.sel = new Map(); R.pairQuery = ""; R.open = new Set(); R.first = true;
    for (const b of refs.resList.querySelectorAll(".result-item")) b.classList.toggle("selected", Number(b.dataset.id) === id);
    await loadDetailRes();
  }
  async function loadDetailRes() {
    const R = S.res;
    if (R.id == null) { refs.resDetail.replaceChildren(el("div", { class: "muted" }, t("ui.fusions.res_pick"))); R.detail = null; return; }
    R.detail = await api_().fusion_result_detail(R.id, R.pairQuery);
    if (R.first && R.detail.groups.length) { R.open = new Set([R.detail.groups[0].a]); R.first = false; }
    drawResultDetail();
  }
  function drawResultDetail() {
    const R = S.res, d = R.detail;
    const head = el("div", { class: "detail-head" },
      el("div", {}, el("h2", {}, "#" + pad3(d.id) + " " + d.name), el("div", { class: "muted" }, t("ui.fusions.res_subtitle"))),
      el("div", { class: "tags" }, UI.tag(plural(d.pairs, "ui.fusions.pairs_one", "ui.fusions.pairs_other"), "accent"),
        d.phantoms ? UI.tag(plural(d.phantoms, "ui.fusions.ghosts_one", "ui.fusions.ghosts_other")) : null));
    const search = UI.field("", { type: "search", id: "res-pq", placeholder: t("ui.fusions.pairs_search"), value: R.pairQuery,
      oninput: debounce(async (e) => { R.pairQuery = e.target.value; await loadDetailRes(); const i = document.getElementById("res-pq"); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }, 180) });
    refs.resBtns = {
      nw: UI.button(t("ui.fusions.new_short"), { kind: "secondary", onclick: () => newDialog({ result: d.id }) }),
      ch: UI.button(t("ui.fusions.change"), { kind: "secondary", disabled: !R.sel.size, onclick: () => changeDialog() }),
      del: UI.button(t("ui.fusions.delete_short"), { kind: "secondary", disabled: !R.sel.size, onclick: () => deleteDialog() }),
    };
    const gs = R.gsort;                                   // ordenação só visual: grupos por Material A / nº de pares; itens por Material B
    const gList = UI.Sort.apply(d.groups, gs.key === "b" ? UI.Sort.state() : gs, { a: g => g.name, count: g => g.count });
    const gHead = el("div", { class: "groups-sort", role: "group", "aria-label": t("ui.fusions.group_sort") },
      UI.Sort.button(t("ui.fusions.col_a"), "a", gs, (n) => { R.gsort = n; drawResultDetail(); }),
      UI.Sort.button(t("ui.fusions.col_b"), "b", gs, (n) => { R.gsort = n; drawResultDetail(); }),
      UI.Sort.button(t("ui.fusions.group_count"), "count", gs, (n) => { R.gsort = n; drawResultDetail(); }));
    const groups = d.groups.length ? el("div", { class: "groups" }, gHead, gList.map(g => groupEl(g, d))) : UI.empty(t("ui.fusions.empty_title"), t("ui.fusions.empty_desc"), "", null);
    refs.resDetail.replaceChildren(head, el("div", { class: "toolbar" }, search, refs.resBtns.nw, refs.resBtns.ch, refs.resBtns.del), el("div", { class: "panel-scroll" }, groups));
  }
  function groupEl(g, d) {
    const R = S.res, open = R.open.has(g.a);
    const frag = document.createDocumentFragment();
    const hd = el("button", { class: "group-head", type: "button", "aria-expanded": String(open), onclick: () => { if (R.open.has(g.a)) R.open.delete(g.a); else R.open.add(g.a); drawResultDetail(); } },
      svg(UI.icons.tri, "tri"), el("span", { class: "grow" }, "#" + pad3(g.a) + " " + g.name), el("span", { class: "cnt" }, plural(g.count, "ui.fusions.pairs_one", "ui.fusions.pairs_other")));
    frag.append(hd);
    const items = R.gsort.key === "b" ? UI.Sort.apply(g.items, R.gsort, { b: x => x.name_b }) : g.items;
    if (open) for (const it of items) {
      const k = key(it.a, it.b);
      const cb = UI.checkbox("#" + pad3(it.b) + " " + it.name_b, { checked: R.sel.has(k), onchange: (v) => {
        if (v) R.sel.set(k, { a: it.a, b: it.b, name_a: g.name, name_b: it.name_b, result: d.id, name_r: d.name }); else R.sel.delete(k);
        refs.resBtns.ch.disabled = refs.resBtns.del.disabled = !R.sel.size;
      } });
      frag.append(el("div", { class: "group-item" }, cb, it.phantom ? el("span", { class: "tag", title: t("ui.fusions.ghost_tip") }, t("ui.fusions.ghost")) : null));
    }
    return frag;
  }

  /* ================================================================ Diálogos */
  async function newDialog(pre) {
    const opts = await cardOptions();
    const cur = S.tab === "pair" ? S.pair.rows.find(r => S.pair.sel.has(key(r.a, r.b))) : null;
    const init = { a: String(cur ? cur.a : opts[0][0]), b: String(cur ? cur.b : opts[0][0]), r: String((pre && pre.result) || (cur ? cur.result : opts[0][0])) };
    const fa = UI.field(t("ui.fusions.new_a"), { type: "select", options: opts, value: init.a });
    const fb = UI.field(t("ui.fusions.new_b"), { type: "select", options: opts, value: init.b });
    const fr = UI.field(t("ui.fusions.new_result"), { type: "select", options: opts, value: init.r });
    const note = el("div", {});
    const err = el("div", {});
    const check = async () => {
      const info = await api_().fusion_pair_info(parseInt(fa.input.value, 10), parseInt(fb.input.value, 10));
      note.replaceChildren(info.exists ? UI.banner("warn", t("ui.fusions.new_exists", { id: pad3(info.result), name: info.name_r })) : "");
    };
    fa.input.addEventListener("change", check); fb.input.addEventListener("change", check);
    const done = UI.modal({ title: t("ui.fusions.new_title"), closeLabel: t("ui.common.close"), body: el("div", { class: "stack" }, fa, fb, fr, note, err),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: t("ui.fusions.new_save"), kind: "primary", onclick: async (close) => {
          const a = parseInt(fa.input.value, 10), b = parseInt(fb.input.value, 10), r = parseInt(fr.input.value, 10);
          const res = await api_().fusion_create(a, b, r);
          if (!res.ok) { err.replaceChildren(UI.banner("error", res.error)); return; }
          close(true);
          UI.toast("success", t("ui.fusions.toast_created", { a: pad3(Math.min(a, b)), b: pad3(Math.max(a, b)), r: pad3(r) }));
          await refreshAll();
        } }] });
    check();
    await done;
  }

  async function changeDialog() {
    const items = selectedItems();
    if (!items.length) return;
    const opts = await cardOptions();
    const sel = UI.field(t("ui.fusions.change_new"), { type: "select", options: [["", t("ui.fusions.change_placeholder")]].concat(opts), value: "" });
    const lines = el("div", { class: "pair-lines" }, items.map(it => el("div", {}, "#" + pad3(it.a) + " " + it.name_a + " + #" + pad3(it.b) + " " + it.name_b,
      el("span", {}, "➔ #" + pad3(it.result) + " " + it.name_r))));
    const err = el("div", {});
    const done = UI.modal({ title: plural(items.length, "ui.fusions.change_title_one", "ui.fusions.change_title_other"), closeLabel: t("ui.common.close"),
      body: el("div", { class: "stack" }, lines, sel, err),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false },
        { label: plural(items.length, "ui.fusions.change_run_one", "ui.fusions.change_run_other"), kind: "primary", id: "change-run", disabled: true, onclick: async (close) => {
          const res = await api_().fusion_change_result(items.map(i => [i.a, i.b]), parseInt(sel.input.value, 10));
          if (!res.ok) { err.replaceChildren(UI.banner("error", res.error)); return; }
          close(true); S.res.sel = new Map();
          UI.toast("success", plural(res.changed, "ui.fusions.toast_changed_one", "ui.fusions.toast_changed_other"));
          await refreshAll();
        } }] });
    sel.input.addEventListener("change", () => { const b = document.getElementById("change-run"); if (b) b.disabled = !sel.input.value; });
    await done;
  }

  async function deleteDialog() {
    const items = selectedItems();
    if (!items.length) return;
    const ok = await UI.modal({ title: plural(items.length, "ui.fusions.delete_title_one", "ui.fusions.delete_title_other"), closeLabel: t("ui.common.close"),
      body: el("div", {}, t("ui.fusions.delete_body")),
      buttons: [{ label: t("ui.common.cancel"), kind: "secondary", value: false }, { label: plural(items.length, "ui.fusions.delete_run_one", "ui.fusions.delete_run_other"), kind: "primary", value: true }] });
    if (ok !== true) return;
    const res = await api_().fusion_delete(items.map(i => [i.a, i.b]));
    S.pair.sel = new Set(); S.res.sel = new Map();
    UI.toast("success", plural(res.deleted, "ui.fusions.toast_deleted_one", "ui.fusions.toast_deleted_other"));
    await refreshAll();
  }

  return { render, headerActions };
})();
