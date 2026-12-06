"""Pantalla «Tela inicial» (sin Tkinter): logo (320x240) y fondo (tile 256x240) del título.

``TitleState`` guarda lo que antes vivía en la pestaña Tk (imagen convertida, opciones) y devuelve las previas como PNG en
base64 y los avisos como texto ya traducido. Sin imagen elegida la compilación no toca la pantalla inicial.
"""
import base64
import os
from typing import Any, Dict, List, Optional

from core import title_background as tb
from core import title_screen as ts
from core.cdrom import PS1DiscImage
from services.core_text import local, local_all
from services.i18n import msg

LOGO_FITS = ("stretch", "contain", "none")
BG_FITS = ("stretch", "cover", "contain", "none")
PREBRIGHTEN_MAX = 1.0
SEAM_MAX = 96


def _png(frame) -> str:
    return base64.b64encode(ts.frame_to_png_bytes(frame)).decode("ascii")


class TitleState:
    def __init__(self):
        self.logo_path = ""
        self.logo_fit = "stretch"
        self.logo_dither = False
        self.logo_write_wa = False
        self.logo_picture = None
        self.logo_result = None
        self.logo_name = ""
        self.logo_frames: Optional[Dict[str, str]] = None      # prévias da última conversão (a aba as pede ao abrir)
        self.logo_report: Dict[str, Any] = {}
        self.bg_path = ""
        self.bg_fit = "stretch"
        self.bg_dither = False
        self.bg_prebrighten = 0.0
        self.bg_seam = 0
        self.bg_write_wa = False
        self.bg_spec = None
        self.bg_result = None
        self.bg_name = ""
        self.bg_frames: Optional[Dict[str, str]] = None
        self.bg_report: Dict[str, Any] = {}
        self._su_cache = (None, None)

    # ------------------------------------------------------------------ helpers
    def _su(self, iso_path: str) -> bytes:
        """SU.MRG de la ISO base (cacheado por ruta)."""
        if not iso_path or not os.path.isfile(iso_path):
            raise RuntimeError(str(msg("title.need_iso")))
        if self._su_cache[0] != iso_path:
            disc = PS1DiscImage(iso_path)
            key = next((k for k in disc.file_table if "SU.MRG" in k.upper()), None)
            if key is None:
                raise RuntimeError(str(msg("title.no_su")))
            self._su_cache = (iso_path, disc.extract_file(key))
        return self._su_cache[1]

    def summary(self) -> Dict[str, Any]:
        return {
            "logo": bool(self.logo_picture is not None),
            "logo_path": self.logo_path,
            "logo_name": self.logo_name,
            "logo_fit": self.logo_fit,
            "logo_dither": self.logo_dither,
            "logo_write_wa": self.logo_write_wa,
            "bg": bool(self.bg_spec is not None),
            "bg_path": self.bg_path,
            "bg_name": self.bg_name,
            "bg_prebrighten": self.bg_prebrighten,
            "bg_seam": self.bg_seam,
            "bg_write_wa": self.bg_write_wa,
            "changed": bool(self.logo_picture is not None or self.bg_spec is not None),
        }

    # ------------------------------------------------------------------ logo
    def set_logo(self, iso_path: str, path: str, fit: str = "stretch", dither: bool = False,
                 write_wa: bool = False, picture: Any = None, name: str = "") -> Dict[str, Any]:
        """Convierte la imagen del logo. Devuelve previas (título, menú, máscara), avisos y % de píxeles perdidos.
        ``picture`` (ya 320x240, p. ej. la de un proyecto) reemplaza al archivo."""
        if fit not in LOGO_FITS:
            fit = "stretch"
        try:
            su = self._su(iso_path)
            pic = picture if picture is not None else ts.load_image(path, fit=fit)
            parts = ts.read_layout(su)
            base = ts.read_atlas(su, ts.SU_ATLAS_LEFT, ts.SU_ATLAS_RIGHT)
            res = ts.convert_picture(pic, base, parts, dither=bool(dither))
            frames = {"title": _png(ts.render_preview(su, res, menu=False)),
                      "menu": _png(ts.render_preview(su, res, menu=True)),
                      "mask": _png(ts.mask_overlay(pic, parts))}
        except (RuntimeError, ValueError, OSError) as exc:
            return {"ok": False, "error": local(str(exc) or exc.__class__.__name__)}
        except Exception as exc:  # noqa: BLE001  (layout ajeno, imagen inválida...)
            return {"ok": False, "error": local(str(exc) or exc.__class__.__name__)}
        self.logo_path, self.logo_fit, self.logo_dither, self.logo_write_wa = path, fit, bool(dither), bool(write_wa)
        self.logo_name = name or os.path.basename(path)
        self.logo_picture, self.logo_result = pic, res
        opaque = sum(1 for p in pic.pixels if p[3] >= 128)
        lost_pct = round(res.lost_pixels * 100.0 / opaque, 1) if opaque else 0.0
        warnings: List[str] = []
        if res.lost_pixels:
            x0, y0, x1, y1 = res.lost_bbox
            warnings.append(str(msg("title.lost_pixels", n=res.lost_pixels, x0=x0, y0=y0, x1=x1, y1=y1)))
        warnings += local_all(res.warnings)
        self.logo_frames = frames
        self.logo_report = {"warnings": warnings, "colours": res.colours_used, "lost_pixels": res.lost_pixels, "lost_pct": lost_pct}
        return {"ok": True, "error": "", "frames": frames, "warnings": warnings, "colours": res.colours_used,
                "lost_pixels": res.lost_pixels, "lost_pct": lost_pct, "summary": self.summary()}

    def load_logo_from_project(self, iso_path: str, picture: Any, dither: bool = False, write_wa: bool = False,
                               name: str = "title.png") -> Dict[str, Any]:
        """Usa el logo de un proyecto (imagen ya 320x240, sin archivo en disco) como imagen propia de la sesión."""
        return self.set_logo(iso_path, "", "none", dither, write_wa, picture=picture, name=name)

    def set_logo_options(self, iso_path: str, fit: Optional[str] = None, dither: Optional[bool] = None,
                         write_wa: Optional[bool] = None) -> Dict[str, Any]:
        """Cambia ajuste/dithering/WA del logo y reconvierte si ya hay imagen (WA no exige reconvertir)."""
        if write_wa is not None:
            self.logo_write_wa = bool(write_wa)
        if self.logo_picture is None:
            if fit in LOGO_FITS:
                self.logo_fit = fit
            if dither is not None:
                self.logo_dither = bool(dither)
            return {"ok": True, "error": "", "summary": self.summary()}
        if fit is None and dither is None:
            return {"ok": True, "error": "", "summary": self.summary()}
        return self.set_logo(iso_path, self.logo_path, self.logo_fit if fit is None else fit,
                             self.logo_dither if dither is None else dither, self.logo_write_wa,
                             picture=None if self.logo_path else self.logo_picture, name=self.logo_name)

    def clear_logo(self) -> Dict[str, Any]:
        self.logo_path, self.logo_picture, self.logo_result, self.logo_name = "", None, None, ""
        self.logo_frames, self.logo_report = None, {}
        return {"ok": True, "error": "", "summary": self.summary()}

    # ------------------------------------------------------------------ fondo
    def set_background(self, iso_path: str, path: str, fit: Optional[str] = None, dither: Optional[bool] = None,
                       prebrighten: Optional[float] = None, seam: Optional[int] = None,
                       write_wa: Optional[bool] = None, picture: Any = None, name: str = "") -> Dict[str, Any]:
        fit = self.bg_fit if fit is None else (fit if fit in BG_FITS else "stretch")
        dither = self.bg_dither if dither is None else bool(dither)
        try:
            pre = self.bg_prebrighten if prebrighten is None else float(prebrighten)
            seam_v = self.bg_seam if seam is None else int(seam)
        except (TypeError, ValueError):
            return {"ok": False, "error": str(msg("title.bg_bad_number"))}
        pre = round(min(max(pre, 0.0), PREBRIGHTEN_MAX), 2)
        seam_v = min(max(seam_v, 0), SEAM_MAX)
        wa = self.bg_write_wa if write_wa is None else bool(write_wa)
        try:
            su = self._su(iso_path)
            pic = picture if picture is not None else tb.load_background_image(path, fit=fit)
            tile, _pal = tb.read_background_layout(su)
            res = tb.convert_background(pic, dither=dither, prebrighten=pre, seamless=seam_v, base_tile=tile)
            logo = self.logo_result
            frames = {"title": _png(tb.render_background_preview(su, res, logo)),
                      "menu": _png(tb.render_background_preview(su, res, logo, menu=True)),
                      "tiling": _png(tb.render_background_preview(su, res, None, gradient=False, mark_repeat=True))}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": local(str(exc) or exc.__class__.__name__)}
        self.bg_path, self.bg_fit, self.bg_dither, self.bg_prebrighten, self.bg_seam, self.bg_write_wa = path, fit, dither, pre, seam_v, wa
        self.bg_spec = tb.BackgroundSpec(picture=pic, dither=dither, prebrighten=pre, seamless=seam_v, write_wa=wa)
        self.bg_name = name or os.path.basename(path)
        self.bg_result = res
        warnings = local_all(res.warnings) + local_all(res.notes)
        self.bg_frames = frames
        self.bg_report = {"warnings": warnings, "colours": res.colours_used}
        return {"ok": True, "error": "", "frames": frames, "warnings": warnings, "colours": res.colours_used,
                "summary": self.summary()}

    def load_background_from_project(self, iso_path: str, spec: Any, name: str = "title_bg.png") -> Dict[str, Any]:
        """Usa el fondo de un proyecto (BackgroundSpec con su imagen y opciones) como fondo propio de la sesión."""
        return self.set_background(iso_path, "", "none", spec.dither, spec.prebrighten, spec.seamless, spec.write_wa,
                                   picture=spec.picture, name=name)

    def set_background_options(self, iso_path: str, **opts) -> Dict[str, Any]:
        """Reconvierte el fondo con opciones nuevas (si no hay imagen, solo las recuerda)."""
        if self.bg_spec is None:
            if opts.get("write_wa") is not None:
                self.bg_write_wa = bool(opts["write_wa"])
            return {"ok": True, "error": "", "summary": self.summary()}
        return self.set_background(iso_path, self.bg_path, picture=None if self.bg_path else self.bg_spec.picture,
                                   name=self.bg_name, **opts)

    def clear_background(self) -> Dict[str, Any]:
        self.bg_path, self.bg_spec, self.bg_result, self.bg_name = "", None, None, ""
        self.bg_frames, self.bg_report = None, {}
        return {"ok": True, "error": "", "summary": self.summary()}

    # ------------------------------------------------------------------ prévias para a aba
    def previews(self, iso_path: str) -> Dict[str, Any]:
        """Prévias já calculadas (logo/fundo próprios) e, sempre que a ISO base existe, a tela inicial do disco como o jogo a desenha."""
        out: Dict[str, Any] = {
            "logo": dict(self.logo_report, frames=self.logo_frames) if self.logo_frames else None,
            "bg": dict(self.bg_report, frames=self.bg_frames) if self.bg_frames else None,
            "disc": None}
        try:
            su = self._su(iso_path)
            out["disc"] = {"title": _png(ts.render_preview(su, None, menu=False)), "menu": _png(ts.render_preview(su, None, menu=True))}
        except Exception:  # noqa: BLE001  (sem ISO válida a aba apenas não mostra a prévia do disco)
            pass
        return out

    # ------------------------------------------------------------------ compilación
    def build_extra(self) -> Dict[str, Any]:
        """Argumentos extra de ``SuiteSession.build_params`` (vacío si no hay logo ni fondo)."""
        return {"title_picture": self.logo_picture, "title_dither": self.logo_dither,
                "title_write_wa": self.logo_write_wa, "title_background": self.bg_spec}

    def reset(self) -> None:
        self.__init__()


def logo_log_line(name: str) -> str:
    return str(msg("title.log_logo_ready", name=name))


def background_log_line(name: str) -> str:
    return str(msg("title.log_bg_ready", name=name))
