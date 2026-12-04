"use strict";
/* Página interna: todos los componentes y estados en los dos temas. No está enlazada en la navegación (abrir dev.html). */

function sect(title, ...kids) { return el("section", {}, el("h3", {}, title), ...kids); }
function staticModal(title, body, buttons) {
  return el("div", { class: "modal static", role: "group" },
    el("div", { class: "modal-head" }, el("h2", { class: "modal-title" }, title), el("button", { class: "modal-close", type: "button" }, svg(UI.icons.close, "ico"))),
    el("div", { class: "modal-body" }, body),
    el("div", { class: "modal-foot" }, buttons.map(([l, k]) => UI.button(l, { kind: k }))));
}

function buildPanel(theme) {
  const p = el("div", { class: "panel theme-scope", "data-theme": theme }, el("h1", {}, "Componentes · " + theme));
  const S = [["", "Padrão"], ["is-hover", "Hover"], ["is-focus", "Foco"], ["is-disabled", "Desabilitado"]];
  for (const kind of ["primary", "secondary", "ghost"]) {
    p.append(sect("Botão · " + kind, el("div", { class: "row" }, S.map(([cls, label]) => {
      const b = UI.button(label, { kind, icon: kind === "primary" ? "disc" : null, disabled: cls === "is-disabled" });
      if (cls && cls !== "is-disabled") b.classList.add(cls);
      return b;
    }))));
  }
  const fs = [["Texto", "text", ""], ["Seletor", "select", ""], ["Busca", "search", ""]];
  p.append(sect("Campo", el("div", { class: "grid2" }, [
    ...fs.map(([lab, type]) => UI.field(lab + " · padrão", { type, value: type === "select" ? "a" : "", placeholder: "…", options: [["a", "Opção A"], ["b", "Opção B"]] })),
    ...fs.map(([lab, type]) => { const f = UI.field(lab + " · foco", { type, value: type === "select" ? "a" : "Texto", options: [["a", "Opção A"]] }); f.input.classList.add("is-focus"); return f; }),
    ...fs.map(([lab, type]) => UI.field(lab + " · erro", { type, value: type === "select" ? "a" : "abc", error: "Mensagem de erro do campo", options: [["a", "Opção A"]] })),
    ...fs.map(([lab, type]) => UI.field(lab + " · desabilitado", { type, value: type === "select" ? "a" : "abc", disabled: true, options: [["a", "Opção A"]] })),
  ])));
  p.append(sect("Etiqueta", el("div", { class: "row" }, [UI.tag("Neutra"), UI.tag("Acento", "accent"), UI.tag("Carregada", "ok"), UI.tag("Pendente", "warn")])));
  p.append(sect("Checkbox e Switch", el("div", { class: "row" }, [
    UI.checkbox("Desmarcado"), UI.checkbox("Marcado", { checked: true }), UI.checkbox("Desabilitado", { disabled: true }),
    UI.switch("Desligado"), UI.switch("Ligado", { checked: true }), UI.switch("Desabilitado", { disabled: true })])));
  p.append(sect("Banner", el("div", { class: "stack" }, [
    UI.banner("info", "Mensagem informativa."), UI.banner("warn", "Alerta com ação.", { title: "Atenção", actions: [UI.button("Ação", { kind: "secondary" })] }),
    UI.banner("error", "Mensagem de erro."), UI.banner("success", "Operação concluída.")])));
  p.append(sect("Toast", el("div", { class: "stack" }, ["success", "error", "info"].map(k => { const t = UI.toast(k, "Toast " + k, 0); t.classList.add("static"); t.remove(); return t; }))));
  p.append(sect("Tooltip (aberto)", el("div", { class: "row", style: "padding-top:34px" }, [
    (() => { const t = UI.tooltip(UI.button("Passe o mouse", { kind: "secondary" }), "Texto da dica"); t.classList.add("is-open"); return t; })()])));
  const pr = UI.progress(62, { label: "Etapa 2 de 4", detail: "62%" });
  p.append(sect("Barra de progresso", el("div", { class: "stack" }, [pr, UI.progress(null, { label: "Indeterminada" })])));
  p.append(sect("Diálogo modal", staticModal("Título do diálogo", "Conteúdo do diálogo com texto explicativo em duas linhas para mostrar a altura mínima do corpo.", [["Cancelar", "secondary"], ["Confirmar", "primary"]])));
  p.append(sect("Tabela", UI.table([{ key: "a", label: "Nome" }, { key: "b", label: "Valor", num: true }],
    [{ a: "Linha 1", b: "10" }, { a: "Selecionada", b: "2048" }, { a: "Linha 3", b: "7" }, { a: "Linha 4", b: "99" }], { selected: 1, maxHeight: 140 })));
  p.append(sect("Card", UI.card({ title: "Título do card" }, "Conteúdo do card: raio 12, borda 1 px, padding 17.")));
  p.append(sect("Ao vivo", el("div", { class: "row" }, [
    UI.button("Abrir diálogo", { kind: "secondary", onclick: () => UI.modal({ title: "Diálogo real", body: "Fecha com Esc; o foco fica preso.", buttons: [{ label: "Cancelar", value: "c" }, { label: "OK", kind: "primary", value: "ok" }] }) }),
    UI.button("Disparar toast", { kind: "secondary", onclick: () => UI.toast("success", "Projeto salvo") })])));
  return p;
}
document.getElementById("themes").append(buildPanel("light"), buildPanel("dark"));
