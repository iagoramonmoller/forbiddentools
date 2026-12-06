"""
Botones de proyecto (.fmproj) de la barra superior: Salvar, Abrir y Extraer de ISO.

Toda la lógica vive en core/project.py; aquí solo está el pegamento con la GUI. Se mantiene en un archivo aparte
para tocar lo mínimo en gui.py: basta con `ProjectActions(self, top_row)` tras crear la barra superior.

Un proyecto siempre es relativo a la ISO Vanilla (SLUS-01411). La Vanilla se pide una vez por sesión y se guarda
en memoria (estado + hash) para Salvar y Extraer.
"""

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import project as P


class ProjectActions:
    def __init__(self, app, parent):
        self.app = app
        self._vanilla = None            # {"path", "state", "hash"} en memoria durante la sesión
        self._busy = False
        for text, cmd, tip in (
            ("💾 Salvar proyecto", self.save, "Guarda tus ediciones (.fmproj) sin compilar la ROM."),
            ("📂 Abrir proyecto", self.open, "Aplica un .fmproj sobre la ROM Vanilla cargada."),
            ("⛏ Extraer de ISO", self.extract, "Crea un .fmproj comparando una ISO ya modificada (mod) con la Vanilla."),
        ):
            b = ttk.Button(parent, text=text, command=cmd)
            b.pack(side=tk.LEFT, padx=3)
            try:
                from ui.gui import ToolTip  # import tardío: gui importa este módulo
                ToolTip(b, tip)
            except Exception:
                pass

    # ------------------------------------------------------------------ utilidades
    def _status(self, text: str):
        self.app.status_var.set(text)
        self.app.log(text)

    def _busy_start(self, text: str):
        self._busy = True
        self._status(text)
        self.app.progress_bar.configure(mode="indeterminate")
        self.app.progress_bar.start(10)

    def _busy_end(self):
        self._busy = False
        self.app.progress_bar.stop()
        self.app.progress_bar.configure(mode="determinate", value=100)

    def _run(self, work, done, start_text: str):
        """work() en un hilo; done(result) / error en el hilo de la GUI."""
        if self._busy:
            messagebox.showinfo("Proyecto", "Ya hay una operación de proyecto en curso.")
            return
        self._busy_start(start_text)

        def task():
            try:
                res = work()
            except Exception as exc:  # noqa: BLE001
                def fail(e=exc):
                    self._busy_end()
                    self._status("Error en la operación de proyecto.")
                    messagebox.showerror("Proyecto", str(e))
                self.app.after(0, fail)
                return

            def ok():
                self._busy_end()
                done(res)
            self.app.after(0, ok)

        threading.Thread(target=task, daemon=True).start()

    def _ask_vanilla_path(self) -> str:
        if self._vanilla:
            return self._vanilla["path"]
        return filedialog.askopenfilename(
            title="Selecciona la ISO VANILLA (SLUS-01411): el proyecto se guarda relativo a ella",
            filetypes=[("Imágenes de Disco PS1", "*.iso *.bin *.img"), ("Todos los archivos", "*.*")])

    def _ensure_vanilla(self, path: str):
        if self._vanilla and self._vanilla["path"] == path:
            return self._vanilla
        state, exe, wa, _su = P._load_iso(path)
        self._vanilla = {"path": path, "state": state, "hash": P.hash_base(exe, wa)}
        return self._vanilla

    def _engine_from_gui(self) -> dict:
        a = self.app

        def num(var, default):
            try:
                return int(str(var.get()).strip() or default)
            except (ValueError, tk.TclError):
                return default
        return P.normalize_engine({
            "mode": a.engine_mode_var.get(),
            "drop_multiplier": num(a.drop_multiplier_var, 1),
            "starchip_bonus": num(a.starchip_bonus_var, 0),
            "allow_8bit_drops": bool(a.allow_8bit_var.get()),
            "restore_atan_table": bool(getattr(a, "restore_atan_table", False)),
            "remove_engine": bool(a.remove_engine_var.get()),
        })

    # ------------------------------------------------------------------ Salvar
    def save(self):
        a = self.app
        if not a.card_db.cards:
            messagebox.showinfo("Salvar proyecto", "Carga primero una ROM Vanilla (o un mod) para tener datos que guardar.")
            return
        van_path = self._ask_vanilla_path()
        if not van_path:
            return
        out = filedialog.asksaveasfilename(
            title="Salvar proyecto", defaultextension=P.EXTENSION,
            filetypes=[("Proyecto de la suite", "*" + P.EXTENSION)])
        if not out:
            return
        # Se captura ahora (hilo de la GUI) para que sea coherente con lo que ve el usuario.
        current = P.capture_state(card_db=a.card_db, fusion_db=a.fusion_db, deck_db=a.deck_db, drop_db=a.drop_db,
                                  starter_deck_db=a.starter_deck_db, graphics_db=a.graphics_db,
                                  field_spells_db=a.field_spells_db)
        engine = self._engine_from_gui()
        pic = getattr(a, "title_picture", None)
        dither = bool(a.title_dither_var.get()) if hasattr(a, "title_dither_var") else False
        wa = bool(a.title_write_wa_var.get()) if hasattr(a, "title_write_wa_var") else False
        bg = getattr(a, "title_background_spec", None)

        def work():
            van = self._ensure_vanilla(van_path)
            proj, warns = P.build_project(van["state"], current, engine=engine, title_picture=pic,
                                          title_dither=dither, title_write_wa=wa, title_background=bg,
                                          base_hash=van["hash"],
                                          name=os.path.splitext(os.path.basename(out))[0])
            return P.save_project(out, proj), proj, warns

        def done(res):
            path, proj, warns = res
            s = proj.summary()
            self._status(f"Proyecto guardado: {os.path.basename(path)} ({s['cards']} cartas, "
                         f"{s['fusions_added'] + s['fusions_removed'] + s['fusions_changed']} fusiones, "
                         f"{s['drop_pools']} pools de drop editados; logo: {'sí' if s['title'] else 'no'}, "
                         f"fondo: {'sí' if s['title_background'] else 'no'}).")
            if warns:
                messagebox.showwarning("Salvar proyecto", "Se guardó, pero:\n\n- " + "\n- ".join(warns))

        self._run(work, done, "Calculando diferencias contra la Vanilla y guardando el proyecto...")

    # ------------------------------------------------------------------ Abrir
    def open(self):
        a = self.app
        if not a.card_db.cards or not a.base_iso_path:
            messagebox.showinfo("Abrir proyecto", "Carga primero la ROM Vanilla limpia con «📂 Cargar ROM / Mod»: "
                                "el proyecto se aplica sobre ella.")
            return
        path = filedialog.askopenfilename(title="Abrir proyecto", filetypes=[("Proyecto de la suite", "*" + P.EXTENSION)])
        if not path:
            return
        base_path = a.base_iso_path

        def work():
            proj = P.load_project(path)
            from core.cdrom import PS1DiscImage
            d = PS1DiscImage(base_path)
            slus, wa_k, _su = P._find_keys(d)
            mismatch = P.check_base(proj, d.extract_file(slus or "SLUS_014.11"), d.extract_file(wa_k or "DATA/WA_MRG.MRG"))
            return proj, mismatch

        def done(res):
            proj, mismatch = res
            policy = "keep"
            if mismatch:
                ans = messagebox.askyesnocancel(
                    "Abrir proyecto",
                    mismatch + "\n\n¿Sobrescribir los valores en conflicto con los del proyecto?\n"
                    "Sí = sobrescribir · No = conservar los valores actuales · Cancelar = no abrir.")
                if ans is None:
                    return
                policy = "overwrite" if ans else "keep"
            self._apply(proj, policy, os.path.basename(path))

        self._run(work, done, f"Leyendo {os.path.basename(path)}...")

    def _apply(self, proj, policy: str, name: str):
        a = self.app
        rep = P.apply_project(proj, card_db=a.card_db, fusion_db=a.fusion_db, deck_db=a.deck_db, drop_db=a.drop_db,
                              starter_deck_db=a.starter_deck_db, graphics_db=a.graphics_db,
                              field_spells_db=a.field_spells_db, conflict_policy=policy)
        e = rep.engine
        a.engine_mode_var.set("suite")
        a.drop_multiplier_var.set(str(e["drop_multiplier"]))
        a.starchip_bonus_var.set(str(e["starchip_bonus"]))
        a.allow_8bit_var.set(bool(e["allow_8bit_drops"]))
        a.remove_engine_var.set(bool(e["remove_engine"]))
        a.restore_atan_table = bool(e["restore_atan_table"])
        if rep.title_picture is not None:
            a.title_picture = rep.title_picture
            a.title_dither_var.set(rep.title_dither)
            a.title_write_wa_var.set(rep.title_write_wa)
            try:
                a.title_tab.refresh()
            except Exception:
                pass
        spec = rep.title_background
        if spec is not None:
            a.title_background_spec = spec
            a.title_bg_dither_var.set(spec.dither)
            a.title_bg_bright_var.set(spec.prebrighten)
            a.title_bg_seam_var.set(spec.seamless)
            a.title_bg_wa_var.set(spec.write_wa)
            try:
                a.title_tab.bg_info_var.set("Fondo cargado desde el proyecto (se compilará tal cual).")
            except Exception:
                pass
        if rep.title_picture is not None:
            try:
                a.title_tab.info_var.set("Logo cargado desde el proyecto (se compilará tal cual).")
            except Exception:
                pass
        for fn in ("_populate_cards_tree", "_populate_fusions_tree", "_populate_opponents_tree",
                   "_populate_drop_duelists_tree", "_refresh_drops_table", "_refresh_starter_deck_table"):
            try:
                getattr(a, fn)()
            except Exception as exc:  # noqa: BLE001
                a.log(f"Aviso al refrescar la interfaz ({fn}): {exc}")
        total = sum(rep.applied.values())
        self._status(f"Proyecto «{name}» aplicado: {total} ediciones, {len(rep.conflicts)} conflicto(s).")
        lines = [f"{k}: {v}" for k, v in sorted(rep.applied.items())]
        msgs = list(proj.warnings) + list(rep.warnings)
        if rep.conflicts:
            verb = "sobrescritos" if policy == "overwrite" else "conservados (no se aplicó la edición)"
            msgs.append(f"{len(rep.conflicts)} conflicto(s) {verb}; primeros: " + "; ".join(
                f"{c['section']} {c['key']} esperaba {c['expected']!r}, había {c['actual']!r}" for c in rep.conflicts[:5]))
        if rep.export_errors:
            msgs.append("Problemas que bloquearían la exportación:\n  · " + "\n  · ".join(rep.export_errors[:10]))
        box = messagebox.showwarning if msgs else messagebox.showinfo
        box("Abrir proyecto", "Aplicado:\n" + ("\n".join(lines) or "(el proyecto no tenía ediciones)")
            + ("\n\nAvisos:\n- " + "\n- ".join(msgs) if msgs else ""))

    # ------------------------------------------------------------------ Extraer de ISO
    def extract(self):
        mod = filedialog.askopenfilename(
            title="ISO modificada (mod) de la que extraer el proyecto",
            filetypes=[("Imágenes de Disco PS1", "*.iso *.bin *.img"), ("Todos los archivos", "*.*")])
        if not mod:
            return
        van = self._ask_vanilla_path()
        if not van:
            return
        out = filedialog.asksaveasfilename(title="Guardar el proyecto extraído", defaultextension=P.EXTENSION,
                                           initialfile=os.path.splitext(os.path.basename(mod))[0] + P.EXTENSION,
                                           filetypes=[("Proyecto de la suite", "*" + P.EXTENSION)])
        if not out:
            return

        def work():
            proj, rep = P.extract_project(mod, van, name=os.path.splitext(os.path.basename(out))[0])
            return P.save_project(out, proj), proj, rep

        def done(res):
            path, proj, rep = res
            s = proj.summary()
            head = (f"Proyecto extraído: {os.path.basename(path)}\n"
                    f"{s['cards']} cartas · {s['fusions_added'] + s['fusions_removed'] + s['fusions_changed']} fusiones · "
                    f"{s['drop_pools']} pools de drop · motor x{proj.engine['drop_multiplier']}")
            if rep.complete and not rep.warnings:
                messagebox.showinfo("Extraer de ISO", head + "\n\nTodo lo distinto de la Vanilla quedó cubierto por el proyecto.")
            else:
                body = "\n- ".join(rep.warnings)
                messagebox.showwarning(
                    "Extraer de ISO",
                    head + ("\n\nOJO: el proyecto NO reproduce el mod completo." if not rep.complete else "")
                    + ("\n\nAvisos:\n- " + body if body else ""))
            self._status(f"Proyecto extraído de {os.path.basename(mod)}.")

        self._run(work, done, f"Comparando {os.path.basename(mod)} con la Vanilla (puede tardar ~1-2 min)...")
