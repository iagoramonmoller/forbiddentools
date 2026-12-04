"""Capa de servicios de la suite: lógica de orquestación SIN Tkinter (ni messagebox, ni after).

Entradas y salidas en tipos simples (dict, dataclass, listas); progreso y confirmaciones por callbacks.
Pensada para poder exponerse tal cual a una UI nueva (p. ej. pywebview js_api) y llamarse desde hilos.
"""
