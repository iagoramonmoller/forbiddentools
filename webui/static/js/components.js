"use strict";
/* Componentes base (JS vanilla, sin framework). Ningún texto fijo: quien llama pasa los textos ya traducidos con t(). */

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "value") e.value = v;
    else if (v !== false && v != null) e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(c));
  return e;
}
function svg(path, cls) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("fill", "none");
  s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.8");
  s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round");
  s.setAttribute("class", cls || "ico"); s.setAttribute("aria-hidden", "true");
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", path); s.appendChild(p);
  return s;
}

const UI = {};
UI.icons = {
  disc: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  save: "M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6",
  tool: "M14 6a4 4 0 0 0 5 5l-9 9a2 2 0 0 1-3-3l9-9a4 4 0 0 0-2-2zM14 6l3-3",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  close: "M6 6l12 12M18 6L6 18",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8v.5",
  warn: "M12 3l10 18H2zM12 10v5M12 18v.5",
  error: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9 9l6 6M15 9l-6 6",
  ok: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12.5l3 3 5-6",
  play: "M8 5l11 7-11 7z",
};

/* Botón: kind = primary | secondary | ghost | danger. */
UI.button = function (label, opts = {}) {
  const kind = opts.kind || "primary";
  const cls = "btn" + (kind === "primary" ? "" : " " + kind);
  const b = el("button", { class: cls, type: "button", id: opts.id, disabled: !!opts.disabled, onclick: opts.onclick, title: opts.title || false });
  if (opts.icon) b.append(svg(UI.icons[opts.icon] || opts.icon, "ico"));
  b.append(label);
  return b;
};

/* Campo: type = text | select | search. options (select) = [[valor, texto], ...]. error = mensaje o "". */
UI.field = function (label, opts = {}) {
  const id = opts.id || "f" + Math.random().toString(36).slice(2, 8);
  let input;
  if (opts.type === "select") {
    input = el("select", { class: "select", id, disabled: !!opts.disabled },
      (opts.options || []).map(([v, txt]) => el("option", { value: v, selected: v === opts.value }, txt)));
  } else {
    input = el("input", { class: "input", id, type: "text", value: opts.value ?? "", placeholder: opts.placeholder || false, disabled: !!opts.disabled, "aria-invalid": opts.error ? "true" : false });
  }
  if (opts.oninput) input.addEventListener("input", opts.oninput);
  const control = opts.type === "search" ? el("div", { class: "search" }, svg(UI.icons.search, "ico"), input) : input;
  const f = el("div", { class: "field" + (opts.error ? " error" : "") }, label ? el("label", { for: id }, label) : null, control);
  if (opts.error) f.append(el("div", { class: "field-error", role: "alert" }, opts.error));
  f.input = input;
  return f;
};

UI.tag = (text, kind) => el("span", { class: "tag" + (kind ? " " + kind : "") }, text);

UI.checkbox = function (label, opts = {}) {
  const i = el("input", { type: "checkbox", checked: !!opts.checked, disabled: !!opts.disabled });
  if (opts.onchange) i.addEventListener("change", () => opts.onchange(i.checked));
  const l = el("label", { class: "check" }, i, label);
  l.input = i;
  return l;
};
UI.switch = function (label, opts = {}) {
  const i = el("input", { type: "checkbox", role: "switch", checked: !!opts.checked, disabled: !!opts.disabled });
  if (opts.onchange) i.addEventListener("change", () => opts.onchange(i.checked));
  const l = el("label", { class: "switch" }, i, label);
  l.input = i;
  return l;
};

/* Banner: kind = info | warn | error | success. */
UI.banner = function (kind, text, opts = {}) {
  const icon = { info: "info", warn: "warn", error: "error", success: "ok" }[kind] || "info";
  const body = el("div", { class: "banner-body" }, opts.title ? el("div", { class: "banner-title" }, opts.title) : null, text);
  if (opts.actions && opts.actions.length) body.append(el("div", { class: "banner-actions" }, opts.actions));
  return el("div", { class: "banner " + kind, role: kind === "error" ? "alert" : "status", id: opts.id || false }, svg(UI.icons[icon], "ico"), body);
};

/* Toast: kind = success | error | info. Desaparece solo (ms = 0 -> se queda). */
UI.toast = function (kind, text, ms = 4000) {
  let host = document.getElementById("toast-host");
  if (!host) { host = el("div", { class: "toast-host", id: "toast-host", "aria-live": "polite" }); document.body.append(host); }
  const icon = { success: "ok", error: "error", info: "info" }[kind] || "info";
  const t = el("div", { class: "toast " + kind, role: "status" }, svg(UI.icons[icon], "ico"), el("span", {}, text));
  host.append(t);
  if (ms) setTimeout(() => t.remove(), ms);
  return t;
};

/* Tooltip: envuelve `target` y muestra `text` al pasar el ratón o enfocar. */
UI.tooltip = function (target, text) {
  return el("span", { class: "has-tip" }, target, el("span", { class: "tip-bubble", role: "tooltip" }, text));
};

/* Barra de progreso: value 0..100 o null (indeterminada). */
UI.progress = function (value, opts = {}) {
  const ind = value == null;
  const fill = el("div", { class: "progress-fill", style: ind ? false : `width:${Math.max(0, Math.min(100, value))}%` });
  const root = el("div", { class: "progress" + (ind ? " indeterminate" : ""), role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": ind ? false : Math.round(value) },
    (opts.label || opts.detail) ? el("div", { class: "progress-head" }, el("span", {}, opts.label || ""), el("span", {}, opts.detail || "")) : null,
    el("div", { class: "progress-track" }, fill));
  root.set = (v, label, detail) => {
    fill.style.width = Math.max(0, Math.min(100, v)) + "%";
    root.classList.remove("indeterminate");
    root.setAttribute("aria-valuenow", String(Math.round(v)));
    const spans = root.querySelectorAll(".progress-head span");
    if (spans.length) { if (label != null) spans[0].textContent = label; if (detail != null) spans[1].textContent = detail; }
  };
  return root;
};

/* Card. */
UI.card = function (opts = {}, ...kids) {
  const c = el("div", { class: "card", id: opts.id || false });
  if (opts.title) c.append(el("h2", {}, opts.title));
  c.append(...kids);
  return c;
};

/* Ordenação por coluna (só de visualização: nunca altera os dados nem a seleção). Um clique no cabeçalho ordena de forma
   ascendente, o segundo inverte e o terceiro volta à ordem original. Números comparam como números; o resto, por texto com a
   regra do idioma da interface (e «10» depois de «9»); vazios ficam sempre por último; o desempate é estável (ordem original).
   Uso: const st = UI.Sort.state(); rows = UI.Sort.apply(raw, st, { col: r => valor });
        UI.Sort.th(rótulo, "col", st, (novo) => { st = novo; redesenhar(); }, { cls: "num" }). */
UI.Sort = {
  state(key = null, dir = 0) { return { key, dir }; },
  next(state, key, first = 1) {            // first: sentido do 1º clique (1 ascendente, -1 descendente)
    if (!state || state.key !== key) return { key, dir: first };
    return state.dir === first ? { key, dir: -first } : { key: null, dir: 0 };
  },
  collator() {
    const loc = (typeof LOCALES !== "undefined" && typeof app !== "undefined" && app.state && LOCALES[app.state.language]) || undefined;
    if (!UI.Sort._c || UI.Sort._loc !== loc) { UI.Sort._loc = loc; UI.Sort._c = new Intl.Collator(loc, { numeric: true, sensitivity: "base" }); }
    return UI.Sort._c;
  },
  empty: (v) => v === null || v === undefined || v === "" || (typeof v === "number" && Number.isNaN(v)),
  apply(rows, state, getters) {
    const g = state && state.key && state.dir ? getters[state.key] : null;
    if (!g) return rows.slice();
    const col = UI.Sort.collator(), dir = state.dir;
    const dec = rows.map((r, i) => ({ r, i, v: g(r) }));
    dec.sort((x, y) => {
      const ex = UI.Sort.empty(x.v), ey = UI.Sort.empty(y.v);
      if (ex || ey) return ex === ey ? x.i - y.i : (ex ? 1 : -1);
      const c = (typeof x.v === "number" && typeof y.v === "number") ? x.v - y.v : col.compare(String(x.v), String(y.v));
      return c ? c * dir : x.i - y.i;
    });
    return dec.map(d => d.r);
  },
  arrow: (state, key) => (state && state.key === key && state.dir ? (state.dir === 1 ? " ▲" : " ▼") : ""),
  button(label, key, state, onSort, first = 1) {
    return el("button", { class: "th-sort", type: "button", "data-sort": key, onclick: () => onSort(UI.Sort.next(state, key, first)) }, label + UI.Sort.arrow(state, key));
  },
  th(label, key, state, onSort, opts = {}) {
    const active = state && state.key === key && state.dir !== 0;
    return el("th", { class: ((opts.cls || "") + " sortable").trim(), "aria-sort": active ? (state.dir === 1 ? "ascending" : "descending") : "none" },
      UI.Sort.button(label, key, state, onSort, opts.first || 1));
  },
};

/* Tabla: columns = [{key, label, num, sort?}], rows = [{..., _sort?: {coluna: valor}}]; selected = índice de fila ou -1.
   Os cabeçalhos ordenam (opts.sortable === false desliga; coluna com sort: false fica fixa). O valor de ordenação vem de
   column.sort(row), de row._sort[key] (p. ex. o número cru de um texto formatado) ou do próprio texto da célula.
   onselect/selected sempre usam o índice ORIGINAL da linha. */
UI.table = function (columns, rows, opts = {}) {
  let st = UI.Sort.state();
  const getters = {};
  for (const c of columns) getters[c.key] = typeof c.sort === "function" ? c.sort : (r) => (r._sort && c.key in r._sort ? r._sort[c.key] : r[c.key]);
  const wrap = el("div", { class: "table-wrap", style: opts.maxHeight ? `max-height:${opts.maxHeight}px` : false });
  const build = () => {
    const order = UI.Sort.apply(rows.map((r, i) => ({ r, i })), st, Object.fromEntries(Object.entries(getters).map(([k, f]) => [k, (x) => f(x.r)])));
    const body = el("tbody", {}, order.map(({ r, i }) => {
      const tr = el("tr", { class: i === opts.selected ? "selected" : "", "data-row": i, "aria-selected": i === opts.selected ? "true" : false },
        columns.map(c => el("td", { class: c.num ? "num" : "" }, r[c.key] ?? "")));
      if (opts.onselect) tr.addEventListener("click", () => opts.onselect(i, r));
      return tr;
    }));
    const head = columns.map(c => (opts.sortable === false || c.sort === false) ? el("th", { class: c.num ? "num" : "" }, c.label)
      : UI.Sort.th(c.label, c.key, st, (n) => { st = n; build(); }, { cls: c.num ? "num" : "" }));
    wrap.replaceChildren(el("table", { class: "table" }, el("thead", {}, el("tr", {}, head)), body));
  };
  build();
  return wrap;
};

/* Diálogo modal. buttons = [{label, kind, value, left, disabled}]. Devuelve una promesa con el `value` del botón
   pulsado, o null si se cierra con Esc / la X / el fondo (si dismissible). Esc cierra, Tab queda dentro del diálogo.
   El resultado trae además .close(value) y .root para poder cerrarlo desde fuera (p. ej. al terminar una tarea). */
UI.modal = function (opts) {
  const prevFocus = document.activeElement;
  const dismissible = opts.dismissible !== false;
  let done;
  const promise = new Promise(res => { done = res; });
  const titleId = "m" + Math.random().toString(36).slice(2, 8);
  const close = (value) => {
    document.removeEventListener("keydown", onKey, true);
    overlay.remove();
    if (prevFocus && prevFocus.focus) prevFocus.focus();
    done(value === undefined ? null : value);
  };
  const foot = el("div", { class: "modal-foot" }, (opts.buttons || []).map(b => {
    /* b.onclick(close, btn): manejador propio (el diálogo no se cierra solo); si no, el botón cierra con su `value`. */
    const btn = UI.button(b.label, { kind: b.kind || "secondary", disabled: b.disabled,
      onclick: () => (b.onclick ? b.onclick(close, btn) : close(b.value === undefined ? b.label : b.value)) });
    if (b.left) btn.classList.add("left");
    if (b.id) btn.id = b.id;
    return btn;
  }));
  const modal = el("div", { class: "modal" + (opts.wide ? " wide" : ""), role: "dialog", "aria-modal": "true", "aria-labelledby": titleId },
    el("div", { class: "modal-head" },
      el("h2", { class: "modal-title", id: titleId }, opts.title || ""),
      dismissible ? el("button", { class: "modal-close", type: "button", "aria-label": opts.closeLabel || "", onclick: () => close(null) }, svg(UI.icons.close, "ico")) : null),
    el("div", { class: "modal-body" }, opts.body || ""),
    (opts.buttons && opts.buttons.length) ? foot : null);
  const overlay = el("div", { class: "modal-overlay", onmousedown: (e) => { if (e.target === overlay && dismissible) close(null); } }, modal);
  const focusables = () => [...modal.querySelectorAll('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')];
  function onKey(e) {
    if (e.key === "Escape") { if (dismissible) { e.preventDefault(); e.stopPropagation(); close(null); } return; }
    if (e.key === "Tab") {
      const f = focusables();
      if (!f.length) { e.preventDefault(); return; }
      const first = f[0], last = f[f.length - 1];
      if (!modal.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }
  document.addEventListener("keydown", onKey, true);
  document.body.append(overlay);
  const f = focusables();
  const primary = modal.querySelector(".modal-foot .btn:not(.secondary):not(.ghost)") || f.find(x => !x.classList.contains("modal-close")) || f[0];
  if (primary) primary.focus();
  promise.close = close; promise.root = overlay; promise.modal = modal;
  return promise;
};

UI.icons.caret = "M6 9l6 6 6-6";
UI.icons.tri = "M9 5l8 7-8 7z";

/* Menú desplegable: `trigger` es el botón; `items` = [{label, onclick, disabled}] o una función (puede ser async) que los da al abrir. */
UI.menu = function (trigger, items) {
  const host = el("span", { class: "menu-host" }, trigger);
  let list = null;
  const close = () => {
    if (!list) return;
    list.remove(); list = null;
    document.removeEventListener("mousedown", onDoc, true);
    document.removeEventListener("keydown", onKey, true);
  };
  const onDoc = (e) => { if (list && !host.contains(e.target)) close(); };
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); trigger.focus(); } };
  trigger.addEventListener("click", async () => {
    if (list) return close();
    const its = typeof items === "function" ? await items() : items;
    list = el("div", { class: "menu-list", role: "menu" }, its.map(it =>
      el("button", { class: "menu-item", type: "button", role: "menuitem", disabled: !!it.disabled, onclick: () => { close(); if (it.onclick) it.onclick(); } }, it.label)));
    host.append(list);
    document.addEventListener("mousedown", onDoc, true);
    document.addEventListener("keydown", onKey, true);
    const first = list.querySelector(".menu-item:not(:disabled)");
    if (first) first.focus();
  });
  host.close = close;
  return host;
};

/* Estado vacío (búsqueda sin resultados): icono, título, texto y botón opcional. */
UI.empty = function (title, desc, actionLabel, onaction) {
  return el("div", { class: "empty" }, svg(UI.icons.search, "ico"), el("div", { class: "empty-title" }, title), el("div", {}, desc),
    actionLabel ? UI.button(actionLabel, { kind: "secondary", onclick: onaction }) : null);
};
