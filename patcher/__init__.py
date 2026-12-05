"""Aplicador de parches BPS de Forbidden Tools: programa pequeño y separado (solo biblioteca estándar, sin pywebview, sin red).

``patcher.logic`` (sin Tk) lee el ``.bps`` y su ``manifest.json``, comprueba que la imagen elegida es la base esperada y aplica el parche;
``patcher.app`` es la ventana mínima en tkinter. Textos por ``services.i18n`` (claves ``patcher.*``).
"""
