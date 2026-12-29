"""Autoverificación del paquete (sin Tkinter): carga la Vanilla, valida su firma, aplica el proyecto de referencia y compila una
ROM; el SHA-256 debe ser el de la build de referencia (el mismo de la GUI Tk, ``tools/baseline/build_ref.txt``).

La usa ``FM_Suite.exe --selftest <Vanilla.img> <carpeta>`` para comprobar en otro PC que el ejecutable empaquetado funciona."""
import os
import threading
from typing import Any, Dict

from services import generation
from services.i18n import msg
from services.project_flow import ProjectFlow

REFERENCE_SHA256 = "20b87b3cba3fb1363fbda2f2f537dcc37573387f40f2fc956dd07c290b8fe172"
REFERENCE_SIZE = 517872768


def apply_reference_project(flow: ProjectFlow) -> None:
    """Las mismas ediciones que ``tools/gui_build_ref.py``."""
    s = flow.session
    s.card_db.get(1).atk = 3100
    s.drop_db.get_duelist(1).add_cards_scaled("SA-POW", {700: 32})
    s.fusion_db.add_fusion(1, 2, 3)
    s.options.drop_multiplier = "10"


def run(vanilla_path: str, out_dir: str) -> Dict[str, Any]:
    """Ejecuta la verificación completa y devuelve ``{ok, sha256, lines}`` (``lines``: texto del informe en el idioma activo)."""
    lines = []
    flow = ProjectFlow()
    res = flow.load_original(vanilla_path)
    if not res.get("ok"):
        lines.append(str(msg("selftest.vanilla_bad", path=vanilla_path)))
        return {"ok": False, "sha256": "", "lines": lines}
    lines.append(str(msg("selftest.vanilla_ok")))
    apply_reference_project(flow)
    out = generation.output_path(out_dir, "selftest")
    if not out["ok"]:
        lines.append(out["error"])
        return {"ok": False, "sha256": "", "lines": lines}
    events = []
    job = generation.GenerationJob(flow, out["path"], events.append)
    job.start()
    for _ in range(36000):
        if any(e["phase"] == "warnings" for e in events):
            job.decide(True)
            break
        if any(e["phase"] == "done" for e in events):
            break
        threading.Event().wait(0.05)
    job.join(900)
    result = (events[-1] or {}).get("result", {}) if events else {}
    if not result.get("ok"):
        lines.append(str(msg("selftest.build_failed", error=result.get("error") or result.get("motivo") or "")))
        return {"ok": False, "sha256": "", "lines": lines}
    sha = result["sha256"]
    size = os.path.getsize(result["image"])
    same = sha == REFERENCE_SHA256 and size == REFERENCE_SIZE
    lines.append(str(msg("selftest.sha", sha=sha)))
    lines.append(str(msg("selftest.match" if same else "selftest.mismatch", expected=REFERENCE_SHA256)))
    return {"ok": same, "sha256": sha, "lines": lines}
