"""Dónde está el aplicador de parches (``FM_Patcher``) para copiarlo junto al parche exportado (sin Tkinter).

Se busca, por orden: la variable ``FM_SUITE_PATCHER_DIR``; la carpeta ``Aplicador`` junto al ejecutable de la suite (build
empaquetado); ``dist/FM_Patcher`` del proyecto (desarrollo). Una carpeta sirve si contiene ``FM_Patcher.exe``.
"""
import os
import shutil
import sys
from pathlib import Path
from typing import List, Optional

ENV_DIR = "FM_SUITE_PATCHER_DIR"
EXE_NAME = "FM_Patcher.exe"
ROOT = Path(__file__).resolve().parent.parent


def _candidates() -> List[Path]:
    out: List[Path] = []
    if os.environ.get(ENV_DIR):
        out.append(Path(os.environ[ENV_DIR]))
    if getattr(sys, "frozen", False):
        out.append(Path(sys.executable).resolve().parent / "Aplicador")
    out.append(ROOT / "dist" / "FM_Patcher")
    return out


def find_patcher_dir() -> Optional[Path]:
    return next((p for p in _candidates() if (p / EXE_NAME).is_file()), None)


def available() -> bool:
    return find_patcher_dir() is not None


def copy_to(folder: str) -> List[str]:
    """Copia el aplicador (``FM_Patcher.exe`` + ``_internal``) a ``folder``. Devuelve el exe copiado."""
    src = find_patcher_dir()
    if src is None:
        raise FileNotFoundError(EXE_NAME)
    os.makedirs(folder, exist_ok=True)
    shutil.copytree(src, folder, dirs_exist_ok=True)
    return [os.path.join(folder, EXE_NAME)]
