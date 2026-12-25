/* ================================================================ Atualizações
   Confere as releases do GitHub (services/updates.py). Nunca instala sozinho: avisa, mostra as novidades e só baixa/instala
   quando o usuário pede. Sem internet a conferência falha em silêncio (ao abrir) ou com um aviso curto (ao pedir). */
const Updates = (() => {
  const S = { res: null, busy: false, bar: null };

  const errText = (code) => ({
    offline: t("ui.update.err_offline"), rate_limit: t("ui.update.err_rate_limit"), invalid: t("ui.update.err_invalid"),
    no_asset: t("ui.update.err_no_asset"), bad_asset: t("ui.update.err_no_asset"), hash_mismatch: t("ui.update.err_hash"),
    network: t("ui.update.err_network"), dirty: t("ui.update.err_dirty"), launch: t("ui.update.err_launch"),
  })[code] || t("ui.update.err_network");

  const mb = (n) => (n / 1048576).toFixed(1) + " MB";

  function onProgress(p) {
    if (S.bar && p.total > 0) S.bar.set(100 * p.done / p.total, null, mb(p.done) + " / " + mb(p.total));
  }

  async function install() {
    if (app.state.dirty) { UI.toast("error", errText("dirty"), 7000); return; }
    S.busy = true;
    S.bar = UI.progress(null, { label: t("ui.update.downloading"), detail: "" });
    const dlg = UI.modal({ title: t("ui.update.modal_title"), body: S.bar, dismissible: false, closeLabel: t("ui.common.close"), buttons: [] });
    let r;
    try { r = await api().update_download(); if (r.ok) r = await api().update_install(); }
    catch (e) { r = { ok: false, error: "network" }; }
    S.busy = false; S.bar = null;
    if (!r.ok) { dlg.close(null); UI.toast("error", errText(r.error), 8000); }
    /* con éxito el instalador ya está abierto y la app se cierra sola */
  }

  /* Diálogo «nueva versión»: res es el resultado de update_check con status "available". */
  async function offer(res) {
    S.res = res;
    const canInstall = !!res.asset;
    const body = el("div", { class: "stack", id: "upd-body" },
      el("p", {}, t("ui.update.body", { latest: res.latest, current: res.current })),
      res.prerelease ? el("p", { class: "muted" }, t("ui.update.beta")) : null,
      res.notes ? el("pre", { class: "upd-notes" }, res.notes) : null,
      canInstall ? el("p", { class: "muted" }, t("ui.update.smartscreen")) : el("p", { class: "muted" }, t("ui.update.err_no_asset")));
    const buttons = [{ label: t("ui.update.later"), kind: "secondary", value: "later" },
      { label: t("ui.update.open_page"), kind: "secondary", value: "page", id: "upd-page" }];
    if (canInstall) buttons.push({ label: t("ui.update.download"), kind: "primary", value: "download", id: "upd-download" });
    const r = await UI.modal({ title: t("ui.update.modal_title"), closeLabel: t("ui.common.close"), body, buttons });
    if (r === "page") await api().update_open_page();
    if (r === "download") await install();
  }

  /* Conferência pedida (botão de Preferências). Devuelve el resultado. */
  async function checkNow() {
    let res;
    try { res = await api().update_check(); } catch (e) { res = { status: "error", error: "network" }; }
    return res;
  }

  /* Al abrir: la conferencia silenciosa corre en segundo plano (Python) y avisa por el evento update_available. */
  function startup() { try { api().update_startup_check(); } catch (e) { /* sin puente: no pasa nada */ } }

  function onAvailable(res) { if (!S.busy) offer(res); }

  /* Card de Preferências. */
  function card() {
    const st = { info: null };
    const root = el("div", { class: "card", id: "prefs-updates" });
    const draw = () => {
      const i = st.info;
      const res = i.result;
      let status = t("ui.update.never_checked");
      if (res && res.status === "available") status = t("ui.update.available", { latest: res.latest });
      else if (res && res.status === "current") status = t("ui.update.up_to_date");
      const check = UI.button(t("ui.update.check"), { kind: "secondary", id: "upd-check", onclick: async () => {
        check.disabled = true; check.textContent = t("ui.update.checking");
        const r = await checkNow();
        st.info = await api().update_info();
        draw();
        if (r.status === "error") UI.toast("error", errText(r.error), 6000);
        else if (r.status === "available") offer(r);
      } });
      const auto = UI.checkbox(t("ui.update.on_start"), { checked: i.check_on_start, onchange: async (val) => { st.info = await api().update_set_check_on_start(val); draw(); } });
      auto.input.id = "upd-auto";
      const kids = [el("h2", {}, t("ui.update.title")),
        setRow(t("ui.update.current"), el("span", { id: "upd-current" }, i.current)),
        setRow(t("ui.update.check_label"), check, el("span", { id: "upd-status" }, status)),
        setRow(t("ui.update.auto_label"), auto)];
      if (res && res.status === "available") kids.splice(3, 0, setRow(t("ui.update.modal_title"), UI.button(t("ui.update.details"), { kind: "primary", id: "upd-details", onclick: () => offer(res) })));
      root.replaceChildren(...kids);
    };
    queueMicrotask(async () => { st.info = await api().update_info(); if (root.isConnected) draw(); });
    return root;
  }

  return { card, startup, onAvailable, onProgress };
})();
