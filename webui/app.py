"""Abre la ventana pywebview con la nueva interfaz: ``python -m webui``."""
import os
import sys

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
INDEX = os.path.join(STATIC_DIR, "index.html")


def main(debug: bool = False) -> None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import webview
    from webui.api import Api

    api = Api()
    window = webview.create_window(
        "Forbidden Tools", INDEX, js_api=api,
        width=1440, height=820, min_size=(1200, 720), background_color="#1c1714")
    api.attach_window(window)
    window.events.closing += api.request_close   # False = la página pregunta si guardar los cambios
    from services import prefs
    storage = prefs.config_dir() / "webview"
    storage.mkdir(parents=True, exist_ok=True)
    webview.start(debug=debug, storage_path=str(storage))


if __name__ == "__main__":
    main(debug="--debug" in sys.argv)
