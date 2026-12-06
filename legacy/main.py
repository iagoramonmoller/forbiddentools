"""
Entrada da interface LEGADA (Tk) do Yu-Gi-Oh! Forbidden Memories ROM Suite & ISO Recompiler.

A interface atual é a web (`python -m webui`). Esta é mantida só como referência até o 1.0.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for p in (ROOT, HERE):          # ROOT: core/ e services/; HERE: o pacote `ui` (legacy/ui)
    if p not in sys.path:
        sys.path.insert(0, p)


def main():
    from ui.gui import run_gui
    run_gui()


if __name__ == "__main__":
    main()
