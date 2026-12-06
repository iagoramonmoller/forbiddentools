"""
Pestaña «Tela inicial»: reemplaza el logo del título (PUSH START / menú principal).

Elige una imagen final 320x240 (PNG/JPG); se corta en las 7 tiras del logo del juego, se genera la CLUT 241
(255 colores + transparente) y se muestran: la previa del título, la previa del menú oscurecido, la máscara de lo
que el juego puede dibujar y los avisos. Sin imagen elegida la compilación no toca nada.
"""

import base64
import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core import title_background as tb
from core import title_screen as ts
from core.cdrom import PS1DiscImage

ZOOM = 2


class TitleScreenTab:
    """Construye la pestaña dentro de app.notebook y guarda el estado en la app (app.title_*)."""

    def __init__(self, app):
        self.app = app
        app.title_picture = None            # core.title_screen.Picture o None (= no tocar la pantalla inicial)
        app.title_result = None
        app.title_dither_var = tk.BooleanVar(value=False)
        app.title_write_wa_var = tk.BooleanVar(value=False)     # «Gravar también en WA_MRG»: desmarcada por defecto
        app.title_fit_var = tk.StringVar(value="stretch")
        self.path_var = tk.StringVar(value="")
        self.info_var = tk.StringVar(value="Sin imagen: la compilación no modifica la pantalla inicial.")
        self._su_cache = (None, None)
        self._photos = {}
        self._busy = False
        # --- fondo (tile de jeroglificos) ---
        app.title_background_spec = None     # core.title_background.BackgroundSpec o None (= no tocar el fondo)
        app.title_bg_result = None
        app.title_bg_dither_var = tk.BooleanVar(value=False)
        app.title_bg_wa_var = tk.BooleanVar(value=False)      # «Grabar también en WA_MRG»: desmarcada por defecto
        app.title_bg_fit_var = tk.StringVar(value="stretch")
        app.title_bg_bright_var = tk.DoubleVar(value=0.0)
        app.title_bg_seam_var = tk.IntVar(value=0)
        self.bg_path_var = tk.StringVar(value="")
        self.bg_info_var = tk.StringVar(value="Sin fondo: la compilación no modifica el tile de jeroglíficos.")
        self._bg_busy = False
        self._build()

    # ------------------------------------------------------------------ UI
    def _build(self):
        app = self.app
        tab = ttk.Frame(app.notebook)
        app.notebook.add(tab, text=" 🖼️ Tela inicial ")
        inner = ttk.Notebook(tab)
        inner.pack(fill=tk.BOTH, expand=True)
        # Cada sub-pestaña es un marco con scroll. NO se debe llamar a pack/grid sobre el marco que se añade
        # con inner.add(): el Notebook lo pierde (la sub-pestaña «Logo» desaparecía y el marco quedaba como un
        # botoncito dentro del propio Notebook).
        page_logo, box = self._scroll_page(inner)
        inner.add(page_logo, text=" Logo ")
        page_bg, bgbox = self._scroll_page(inner)
        inner.add(page_bg, text=" Fundo ")
        self.subnotebook = inner
        self._build_background(bgbox)

        top = ttk.LabelFrame(box, text=" Imagen del título (pantalla final 320x240) ")
        top.pack(fill=tk.X, pady=4)
        row = ttk.Frame(top)
        row.pack(fill=tk.X, padx=10, pady=6)
        ttk.Button(row, text="Elegir PNG/JPG...", command=self.choose).pack(side=tk.LEFT)
        ttk.Button(row, text="Quitar imagen", command=self.clear).pack(side=tk.LEFT, padx=6)
        ttk.Label(row, textvariable=self.path_var, foreground="#A0A0A0").pack(side=tk.LEFT, padx=8)
        opts = ttk.Frame(top)
        opts.pack(fill=tk.X, padx=10, pady=(0, 6))
        ttk.Checkbutton(opts, text="Dithering (Floyd-Steinberg)", variable=app.title_dither_var,
                        command=self.refresh).pack(side=tk.LEFT)
        ttk.Label(opts, text="  Ajuste:").pack(side=tk.LEFT)
        for val, label in (("stretch", "Estirar"), ("contain", "Mantener proporción"), ("none", "Exacta 320x240")):
            ttk.Radiobutton(opts, text=label, value=val, variable=app.title_fit_var,
                            command=self.refresh).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(top, text="Grabar también en WA_MRG (otro paquete que usa el mismo arte; por defecto solo SU.MRG)",
                        variable=app.title_write_wa_var).pack(anchor="w", padx=10, pady=(0, 6))

        ttk.Label(box, textvariable=self.info_var, wraplength=1000, justify=tk.LEFT).pack(anchor="w", pady=2)

        prev = ttk.Frame(box)
        prev.pack(fill=tk.X, pady=4)
        self.labels = {}
        for key, title in (("title", "Título"), ("menu", "Menú (oscurecido)"), ("mask", "Máscara (rojo = se perdería)")):
            f = ttk.LabelFrame(prev, text=f" {title} ")
            f.pack(side=tk.LEFT, padx=4)
            lbl = tk.Label(f, bg="#121214", width=40, height=12)
            lbl.pack(padx=4, pady=4)
            self.labels[key] = lbl

        ttk.Label(box, text="Avisos y píxeles perdidos:").pack(anchor="w")
        self.warn_text = tk.Text(box, height=6, bg="#121214", fg="#E0E0E0", font=("Consolas", 9), wrap=tk.WORD)
        self.warn_text.pack(fill=tk.BOTH, expand=True, pady=(0, 4))

    @staticmethod
    def _scroll_page(nb):
        """(page, content): page va a nb.add(); content es el marco interior desplazable (vertical y horizontal)."""
        page = ttk.Frame(nb)
        canvas = tk.Canvas(page, highlightthickness=0, bd=0, bg="#1E1E24")
        vbar = ttk.Scrollbar(page, orient=tk.VERTICAL, command=canvas.yview)
        hbar = ttk.Scrollbar(page, orient=tk.HORIZONTAL, command=canvas.xview)
        canvas.configure(yscrollcommand=vbar.set, xscrollcommand=hbar.set)
        hbar.pack(side=tk.BOTTOM, fill=tk.X)
        vbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        content = ttk.Frame(canvas, padding=(16, 10))
        win = canvas.create_window(0, 0, window=content, anchor="nw")

        def _sync(_e=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            canvas.itemconfigure(win, width=max(canvas.winfo_width(), content.winfo_reqwidth()),
                                 height=max(canvas.winfo_height(), content.winfo_reqheight()))

        content.bind("<Configure>", _sync)
        canvas.bind("<Configure>", _sync)

        def _wheel(e):
            canvas.yview_scroll(-1 * (e.delta // 120), "units")

        canvas.bind("<Enter>", lambda _e: canvas.bind_all("<MouseWheel>", _wheel))
        canvas.bind("<Leave>", lambda _e: canvas.unbind_all("<MouseWheel>"))
        return page, content

    def _build_background(self, parent):
        app = self.app
        box = parent
        top = ttk.LabelFrame(box, text=" Fondo de jeroglíficos (tile 256x240, se repite en pantalla) ")
        top.pack(fill=tk.X, pady=4)
        row = ttk.Frame(top)
        row.pack(fill=tk.X, padx=10, pady=6)
        ttk.Button(row, text="Elegir PNG/JPG...", command=self.bg_choose).pack(side=tk.LEFT)
        ttk.Button(row, text="Quitar fondo", command=self.bg_clear).pack(side=tk.LEFT, padx=6)
        ttk.Label(row, textvariable=self.bg_path_var, foreground="#A0A0A0").pack(side=tk.LEFT, padx=8)
        opts = ttk.Frame(top)
        opts.pack(fill=tk.X, padx=10, pady=(0, 4))
        ttk.Checkbutton(opts, text="Dithering", variable=app.title_bg_dither_var,
                        command=self.bg_refresh).pack(side=tk.LEFT)
        ttk.Label(opts, text="  Ajuste:").pack(side=tk.LEFT)
        for val, label in (("stretch", "Estirar"), ("cover", "Recortar"), ("contain", "Mantener proporción"),
                           ("none", "Exacta 256x240")):
            ttk.Radiobutton(opts, text=label, value=val, variable=app.title_bg_fit_var,
                            command=self.bg_refresh).pack(side=tk.LEFT, padx=4)
        sl = ttk.Frame(top)
        sl.pack(fill=tk.X, padx=10, pady=(0, 4))
        ttk.Label(sl, text="Pre-aclarar (compensa el degradado):").pack(side=tk.LEFT)
        ttk.Scale(sl, from_=0.0, to=1.0, variable=app.title_bg_bright_var, length=140,
                  command=lambda _v: self._bg_later()).pack(side=tk.LEFT, padx=6)
        ttk.Label(sl, text="   Suavizar costura (px):").pack(side=tk.LEFT)
        ttk.Spinbox(sl, from_=0, to=96, increment=8, width=5, textvariable=app.title_bg_seam_var,
                    command=self.bg_refresh).pack(side=tk.LEFT, padx=6)
        ttk.Checkbutton(top, text="Grabar también en WA_MRG (copia del paquete 0x1FA7; escena que lo usa sin identificar; por defecto solo SU.MRG)",
                        variable=app.title_bg_wa_var, command=self.bg_refresh).pack(anchor="w", padx=10, pady=(0, 6))
        ttk.Label(box, textvariable=self.bg_info_var, wraplength=1000, justify=tk.LEFT).pack(anchor="w", pady=2)
        prev = ttk.Frame(box)
        prev.pack(fill=tk.X, pady=4)
        self.bg_labels = {}
        for key, title in (("title", "Título (con degradado)"), ("menu", "Menú (oscurecido)"),
                           ("tiling", "Repetición sin degradado (rojo = x256)")):
            f = ttk.LabelFrame(prev, text=f" {title} ")
            f.pack(side=tk.LEFT, padx=4)
            lbl = tk.Label(f, bg="#121214", width=40, height=12)
            lbl.pack(padx=4, pady=4)
            self.bg_labels[key] = lbl
        ttk.Label(box, text="Avisos:").pack(anchor="w")
        self.bg_warn_text = tk.Text(box, height=7, bg="#121214", fg="#E0E0E0", font=("Consolas", 9), wrap=tk.WORD)
        self.bg_warn_text.pack(fill=tk.BOTH, expand=True, pady=(0, 4))
        self._bg_after = None

    # ------------------------------------------------------------------ helpers
    def _su(self):
        """SU.MRG de la ISO base cargada (cacheado por ruta)."""
        path = self.app.base_iso_path
        if not path or not os.path.isfile(path):
            raise RuntimeError("Carga primero una ROM / ISO base: la previa usa su SU.MRG.")
        if self._su_cache[0] != path:
            disc = PS1DiscImage(path)
            key = next((k for k in disc.file_table if "SU.MRG" in k.upper()), None)
            if key is None:
                raise RuntimeError("La imagen no contiene DATA/SU.MRG.")
            self._su_cache = (path, disc.extract_file(key))
        return self._su_cache[1]

    def _photo(self, frame):
        png = ts.frame_to_png_bytes(frame)
        return tk.PhotoImage(data=base64.b64encode(png)).zoom(ZOOM, ZOOM)

    def _set_img(self, key, frame):
        photo = self._photo(frame)
        self._photos[key] = photo
        self.labels[key].configure(image=photo, width=ts.SCREEN_W * ZOOM, height=ts.SCREEN_H * ZOOM)

    def _set_warn(self, text):
        self.warn_text.delete("1.0", tk.END)
        self.warn_text.insert("1.0", text)

    # ------------------------------------------------------------------ actions
    def choose(self):
        path = filedialog.askopenfilename(
            title="Imagen de la pantalla de título",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")])
        if not path:
            return
        self.path_var.set(path)
        self.refresh()

    def clear(self):
        app = self.app
        app.title_picture = None
        app.title_result = None
        self.path_var.set("")
        self.info_var.set("Sin imagen: la compilación no modifica la pantalla inicial.")
        self._set_warn("")
        for key, lbl in self.labels.items():
            lbl.configure(image="", width=40, height=12)
        self._photos.clear()

    def refresh(self):
        path = self.path_var.get()
        if not path or self._busy:
            return
        app = self.app
        try:
            su = self._su()
            pic = ts.load_image(path, fit=app.title_fit_var.get())
        except (RuntimeError, ValueError, OSError) as exc:
            messagebox.showerror("Tela inicial", str(exc))
            return
        dither = bool(app.title_dither_var.get())
        self._busy = True
        self.info_var.set("Convirtiendo... (el dithering puede tardar unos segundos)")

        def task():
            try:
                parts = ts.read_layout(su)
                base = ts.read_atlas(su, ts.SU_ATLAS_LEFT, ts.SU_ATLAS_RIGHT)
                res = ts.convert_picture(pic, base, parts, dither=dither)
                frames = {"title": ts.render_preview(su, res, menu=False),
                          "menu": ts.render_preview(su, res, menu=True),
                          "mask": ts.mask_overlay(pic, parts)}
                self.app.after(0, lambda: self._done(pic, res, frames, None))
            except Exception as exc:  # layout ajeno, imagen inválida...
                self.app.after(0, lambda e=exc: self._done(None, None, None, e))

        threading.Thread(target=task, daemon=True).start()

    def _done(self, pic, res, frames, err):
        self._busy = False
        app = self.app
        if err is not None:
            app.title_picture = None
            app.title_result = None
            self.info_var.set(f"No se pudo usar la imagen: {err}")
            self._set_warn(str(err))
            return
        app.title_picture = pic
        app.title_result = res
        for key, frame in frames.items():
            self._set_img(key, frame)
        if self.bg_path_var.get():
            self.bg_refresh()      # la previa del fondo muestra el logo convertido
        self.info_var.set(f"Imagen lista: {res.colours_used} colores + transparente en la CLUT 241. "
                          "Se grabará en SU.MRG al compilar (mismo tamaño y offsets).")
        lines = []
        if res.lost_pixels:
            x0, y0, x1, y1 = res.lost_bbox
            lines.append(f"Píxeles perdidos: {res.lost_pixels} (bbox x{x0}-{x1}, y{y0}-{y1}); caen fuera de las tiras del logo.")
        lines += [f"- {w}" for w in res.warnings]
        self._set_warn("\n".join(lines) if lines else "Sin avisos: todo el contenido opaco cabe en las tiras del logo.")

    # ------------------------------------------------------------------ fondo
    def _bg_later(self):
        """Debounce for the slider."""
        if self._bg_after is not None:
            self.app.after_cancel(self._bg_after)
        self._bg_after = self.app.after(350, self.bg_refresh)

    def bg_choose(self):
        path = filedialog.askopenfilename(
            title="Imagen del fondo (tile repetible)",
            filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")])
        if not path:
            return
        self.bg_path_var.set(path)
        self.bg_refresh()

    def bg_clear(self):
        app = self.app
        app.title_background_spec = None
        app.title_bg_result = None
        self.bg_path_var.set("")
        self.bg_info_var.set("Sin fondo: la compilación no modifica el tile de jeroglíficos.")
        self.bg_warn_text.delete("1.0", tk.END)
        for lbl in self.bg_labels.values():
            lbl.configure(image="", width=40, height=12)

    def bg_refresh(self):
        path = self.bg_path_var.get()
        if not path or self._bg_busy:
            return
        app = self.app
        try:
            su = self._su()
            pic = tb.load_background_image(path, fit=app.title_bg_fit_var.get())
        except (RuntimeError, ValueError, OSError) as exc:
            messagebox.showerror("Tela inicial - fondo", str(exc))
            return
        try:
            seam = int(app.title_bg_seam_var.get())
        except (tk.TclError, ValueError):
            seam = 0
        spec = tb.BackgroundSpec(picture=pic, dither=bool(app.title_bg_dither_var.get()),
                                 prebrighten=round(float(app.title_bg_bright_var.get()), 2), seamless=seam,
                                 write_wa=bool(app.title_bg_wa_var.get()))
        logo = app.title_result
        self._bg_busy = True
        self.bg_info_var.set("Convirtiendo el fondo...")

        def task():
            try:
                tile, _pal = tb.read_background_layout(su)
                res = tb.convert_background(pic, dither=spec.dither, prebrighten=spec.prebrighten,
                                            seamless=spec.seamless, base_tile=tile)
                frames = {"title": tb.render_background_preview(su, res, logo),
                          "menu": tb.render_background_preview(su, res, logo, menu=True),
                          "tiling": tb.render_background_preview(su, res, None, gradient=False, mark_repeat=True)}
                self.app.after(0, lambda: self._bg_done(spec, res, frames, None))
            except Exception as exc:
                self.app.after(0, lambda e=exc: self._bg_done(None, None, None, e))

        threading.Thread(target=task, daemon=True).start()

    def _bg_done(self, spec, res, frames, err):
        self._bg_busy = False
        app = self.app
        if err is not None:
            app.title_background_spec = None
            app.title_bg_result = None
            self.bg_info_var.set(f"No se pudo usar el fondo: {err}")
            self.bg_warn_text.delete("1.0", tk.END)
            self.bg_warn_text.insert("1.0", str(err))
            return
        app.title_background_spec = spec
        app.title_bg_result = res
        for key, frame in frames.items():
            photo = self._photo(frame)
            self._photos["bg_" + key] = photo
            self.bg_labels[key].configure(image=photo, width=ts.SCREEN_W * ZOOM, height=ts.SCREEN_H * ZOOM)
        self.bg_info_var.set(f"Fondo listo: {res.colours_used} colores en la CLUT 244. Se grabará en SU.MRG al compilar "
                             "(tile de los sectores 80..95 y CLUT 244; mismo tamaño y offsets).")
        lines = [f"- {w}" for w in res.warnings] + [f"· {n}" for n in res.notes]
        self.bg_warn_text.delete("1.0", tk.END)
        self.bg_warn_text.insert("1.0", "\n".join(lines))
