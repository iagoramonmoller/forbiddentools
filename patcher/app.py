"""Ventana del aplicador de parches (tkinter, solo biblioteca estándar). La lógica está en ``patcher.logic``; aquí solo hay interfaz.

Flujo: el parche se busca junto al ejecutable (o se elige con «Escolher patch…»); el usuario elige la imagen Vanilla (.bin); se comprueba
contra el manifest (tamaño, CRC32, SHA-1, SHA-256) con un mensaje claro si no coincide; «Aplicar patch» escribe ``<nombre>.bin`` y
``<nombre>.cue`` y comprueba el hash del resultado. Sin red.
"""
import ctypes
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Optional

from patcher import logic
from services import i18n
from services.i18n import t

LANGS = ("pt", "en", "es")


def lang_name(lang: str) -> str:
    return {"pt": lambda: t("ui.prefs.lang_pt"), "en": lambda: t("ui.prefs.lang_en"), "es": lambda: t("ui.prefs.lang_es")}[lang]()


def system_language() -> str:
    """Idioma de la interfaz de Windows (portugués/español); inglés en cualquier otro caso. ``FM_SUITE_LANG`` manda."""
    env = (os.environ.get(i18n.ENV_VAR) or "").strip().lower()
    if env in LANGS:
        return env
    try:
        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF   # type: ignore[attr-defined]
        return {0x16: "pt", 0x0A: "es"}.get(primary, "en")
    except (AttributeError, OSError):
        return "en"


def app_folder() -> str:
    return os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class App:
    def __init__(self, root: tk.Tk, patch: str = "", language: Optional[str] = None):
        self.root = root
        self.lang = language or system_language()
        i18n.set_language(self.lang)
        self.pack: Optional[logic.Pack] = None
        self.pack_error = ""
        self.base_var = tk.StringVar()
        self.out_var = tk.StringVar()
        self.out_custom = False
        self.state = "idle"          # idle | checking | ready | applying | done
        self.status_text = ""
        self.status_kind = "info"    # info | ok | error
        self.cancel = threading.Event()
        self.q: queue.Queue = queue.Queue()      # los hilos de trabajo dejan aquí lo que debe ejecutar el hilo de la interfaz
        self.done_info: Optional[dict] = None
        ico = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "forbiddentools.ico")
        try:
            self.root.iconbitmap(ico)
        except tk.TclError:
            pass
        self.root.geometry("640x470")
        self.root.minsize(560, 430)
        self.load_patch(patch or self._auto_patch())
        self.build()
        self._poll()

    def _poll(self) -> None:
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        try:
            self.root.after(40, self._poll)
        except tk.TclError:
            pass

    # -- datos
    def _auto_patch(self) -> str:
        found = logic.find_patches(app_folder())
        return found[0] if len(found) == 1 else ""

    def load_patch(self, path: str) -> None:
        self.pack, self.pack_error = None, ""
        if not path:
            self.pack_error = "no_patch"
            return
        try:
            self.pack = logic.load_pack(path)
        except logic.PackError as exc:
            self.pack_error = exc.code

    # -- interfaz
    def build(self) -> None:
        for w in self.root.winfo_children():
            w.destroy()
        self.root.title(t("patcher.title"))
        f = ttk.Frame(self.root, padding=18)
        f.pack(fill="both", expand=True)
        head = ttk.Frame(f)
        head.pack(fill="x")
        ttk.Label(head, text=t("patcher.heading"), font=("Segoe UI", 14, "bold")).pack(side="left")
        self.lang_box = ttk.Combobox(head, state="readonly", width=22, values=[lang_name(x) for x in LANGS])
        self.lang_box.set(lang_name(self.lang))
        self.lang_box.pack(side="right")
        self.lang_box.bind("<<ComboboxSelected>>", self._lang_changed)
        ttk.Label(head, text=t("patcher.language") + " ").pack(side="right")
        ttk.Label(f, text=t("patcher.intro"), wraplength=580, justify="left").pack(fill="x", pady=(6, 12))

        pbox = ttk.Frame(f)
        pbox.pack(fill="x")
        ttk.Label(pbox, text=t("patcher.patch_label"), font=("Segoe UI", 9, "bold")).pack(side="left")
        self.patch_btn = ttk.Button(pbox, text=t("patcher.patch_choose"), command=self.pick_patch)
        self.patch_btn.pack(side="right")
        self.patch_info = ttk.Label(f, text=self._patch_text(), wraplength=580, justify="left")
        self.patch_info.pack(fill="x", pady=(2, 10))

        ttk.Label(f, text=t("patcher.base_label"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        brow = ttk.Frame(f)
        brow.pack(fill="x", pady=(2, 10))
        self.base_entry = ttk.Entry(brow, textvariable=self.base_var)
        self.base_entry.pack(side="left", fill="x", expand=True)
        self.base_btn = ttk.Button(brow, text=t("patcher.base_choose"), command=self.pick_base)
        self.base_btn.pack(side="left", padx=(6, 0))

        ttk.Label(f, text=t("patcher.out_label"), font=("Segoe UI", 9, "bold")).pack(anchor="w")
        orow = ttk.Frame(f)
        orow.pack(fill="x", pady=(2, 10))
        self.out_entry = ttk.Entry(orow, textvariable=self.out_var, state="readonly")
        self.out_entry.pack(side="left", fill="x", expand=True)
        self.out_btn = ttk.Button(orow, text=t("patcher.out_choose"), command=self.pick_out)
        self.out_btn.pack(side="left", padx=(6, 0))

        self.status = ttk.Label(f, text=self.status_text, wraplength=580, justify="left")
        self.status.pack(fill="x", pady=(4, 6))
        self.bar = ttk.Progressbar(f, mode="determinate", maximum=100)
        self.bar.pack(fill="x")
        btns = ttk.Frame(f)
        btns.pack(fill="x", side="bottom", pady=(12, 0))
        self.close_btn = ttk.Button(btns, text=t("patcher.close"), command=self.root.destroy)
        self.close_btn.pack(side="right")
        self.apply_btn = ttk.Button(btns, text=t("patcher.apply"), command=self.apply)
        self.apply_btn.pack(side="right", padx=(0, 8))
        self.open_btn = ttk.Button(btns, text=t("patcher.open_folder"), command=self.open_folder)
        self.open_btn.pack(side="left")
        self.refresh()

    def _patch_text(self) -> str:
        if self.pack is None:
            return logic.describe(self.pack_error or "no_patch")
        m = self.pack.manifest
        return t("patcher.patch_info", name=self.pack.name, version=str(m.get("suite", {}).get("version", "?")), date=str(m.get("created", "?"))[:10])

    def _lang_changed(self, _event=None) -> None:
        lang = LANGS[self.lang_box.current()]
        if lang == self.lang:
            return
        self.lang = lang
        i18n.set_language(lang)
        self.status_text = ""
        self.build()
        if self.base_var.get() and self.state in ("ready", "idle"):
            self.check_base()

    def set_status(self, text: str, kind: str = "info") -> None:
        self.status_text, self.status_kind = text, kind
        self.status.configure(text=text, foreground={"ok": "#1a7f37", "error": "#b3261e"}.get(kind, ""))

    def refresh(self) -> None:
        busy = self.state in ("checking", "applying")
        self.apply_btn.configure(state="normal" if self.state == "ready" and self.pack else "disabled", text=t("patcher.apply") if self.state != "applying" else t("patcher.cancel"),
                                 command=self.apply if self.state != "applying" else self.request_cancel)
        if self.state == "applying":
            self.apply_btn.configure(state="normal")
        for w in (self.base_btn, self.out_btn, self.patch_btn, self.base_entry, self.lang_box):
            w.configure(state="disabled" if busy else ("readonly" if w is self.lang_box else "normal"))
        self.open_btn.configure(state="normal" if self.done_info else "disabled")
        if not self.status_text:
            self.set_status(self._patch_text() if self.pack is None else t("patcher.status_idle"), "error" if self.pack is None else "info")

    # -- acciones
    def pick_patch(self) -> None:
        p = filedialog.askopenfilename(title=t("patcher.patch_pick_title"), filetypes=[(t("patcher.files_bps"), "*.bps"), (t("patcher.files_all"), "*.*")])
        if not p:
            return
        self.load_patch(p)
        self.status_text, self.done_info = "", None
        self.patch_info.configure(text=self._patch_text())
        if self.base_var.get():
            self.check_base()
        else:
            self.refresh()

    def pick_base(self) -> None:
        p = filedialog.askopenfilename(title=t("patcher.base_pick_title"), filetypes=[(t("patcher.files_bin"), "*.bin *.img"), (t("patcher.files_all"), "*.*")])
        if p:
            self.set_base(p)

    def set_base(self, path: str) -> None:
        self.base_var.set(path)
        if not self.out_custom:
            self.out_var.set(os.path.dirname(path))
        self.done_info = None
        self.check_base()

    def pick_out(self) -> None:
        p = filedialog.askdirectory(title=t("patcher.out_pick_title"), initialdir=self.out_var.get() or None)
        if p:
            self.out_var.set(os.path.normpath(p))
            self.out_custom = True

    def check_base(self) -> None:
        if self.pack is None:
            self.state = "idle"
            self.set_status(self._patch_text(), "error")
            return self.refresh()
        self.state = "checking"
        self._check_id = getattr(self, "_check_id", 0) + 1
        mine = self._check_id
        self.set_status(t("patcher.status_checking"))
        self.bar.configure(value=0)
        self.refresh()
        path, pack = self.base_var.get(), self.pack
        result: dict = {}

        def work() -> None:
            result.update(logic.inspect_base(pack, path, progress=lambda f: self.q.put(lambda: self.bar.configure(value=f * 100))))
            self.q.put(finish)

        def finish() -> None:
            if mine != self._check_id:      # llegó tarde: ya se eligió otra imagen
                return
            self.bar.configure(value=0)
            self.state = "ready" if result["ok"] else "idle"
            self.set_status(logic.describe(result["code"], **{k: v for k, v in result.items() if k not in ("ok", "code")}), "ok" if result["ok"] else "error")
            self.refresh()

        threading.Thread(target=work, daemon=True).start()

    def apply(self) -> None:
        if self.pack is None or self.state != "ready":
            return
        out_dir = self.out_var.get()
        existing = logic.existing_outputs(self.pack, out_dir)
        if existing and not messagebox.askyesno(t("patcher.overwrite_title"), t("patcher.overwrite_body", files=", ".join(existing))):
            return
        self.cancel.clear()
        self.state = "applying"
        self.set_status(t("patcher.status_applying", pct=0))
        self.refresh()
        pack, base = self.pack, self.base_var.get()
        result: dict = {}

        def progress(f: float) -> None:
            self.q.put(lambda: self._progress(f))

        def work() -> None:
            result.update(logic.apply_pack(pack, base, out_dir, cancel=self.cancel.is_set, progress=progress))
            self.q.put(finish)

        def finish() -> None:
            self.bar.configure(value=100 if result["ok"] else 0)
            self.state = "done" if result["ok"] else "ready"
            if result["ok"]:
                self.done_info = result
                self.set_status(t("patcher.done", bin=result["bin"], sha=result["sha256"]), "ok")
                self.state = "ready"
            else:
                self.set_status(logic.describe(result["code"], **{k: v for k, v in result.items() if k not in ("ok", "code")}), "error" if result["code"] != "cancelled" else "info")
            self.refresh()

        threading.Thread(target=work, daemon=True).start()

    def _progress(self, f: float) -> None:
        if self.state == "applying":
            self.bar.configure(value=f * 100)
            self.set_status(t("patcher.status_applying", pct=int(f * 100)))

    def request_cancel(self) -> None:
        self.cancel.set()

    def open_folder(self) -> None:
        if self.done_info:
            try:
                os.startfile(os.path.dirname(self.done_info["bin"]))   # type: ignore[attr-defined]
            except (AttributeError, OSError):
                pass


def run_headless(patch: str, base: str, out_dir: str) -> int:
    """``--apply <patch.bps> <base.bin> <pasta>``: mismo camino que la ventana pero sin ella (para pruebas y scripts). Escribe el
    resultado en ``<pasta>/aplicador.txt``; código de salida 0 si la ROM quedó escrita y verificada."""
    i18n.set_language(system_language())
    lines, code = [], 1
    try:
        pack = logic.load_pack(patch)
        chk = logic.inspect_base(pack, base)
        lines.append(logic.describe(chk["code"], **{k: v for k, v in chk.items() if k not in ("ok", "code")}))
        if chk["ok"]:
            res = logic.apply_pack(pack, base, out_dir)
            if res["ok"]:
                lines.append(t("patcher.done", bin=res["bin"], sha=res["sha256"]))
                code = 0
            else:
                lines.append(logic.describe(res["code"], **{k: v for k, v in res.items() if k not in ("ok", "code")}))
    except logic.PackError as exc:
        lines.append(logic.describe(exc.code))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "aplicador.txt"), "w", encoding="utf-8") as fh:
        fh.write(chr(10).join(lines) + chr(10))
    return code


def main(argv: Optional[list] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--apply"]:
        return run_headless(*(args[1:4] + [""] * (3 - len(args[1:4]))))
    patch = next((a for a in args if a.lower().endswith(".bps")), "")
    root = tk.Tk()
    app = App(root, patch=patch)
    base = next((a for a in args if a.lower().endswith((".bin", ".img"))), "")
    if base:
        app.set_base(base)
    root.mainloop()
    return 0
