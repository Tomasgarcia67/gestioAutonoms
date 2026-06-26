"""
launcher.py — Punt d'entrada per a SmartInvoice (exe o script).

Defineix SMARTINVOICE_BASE_DIR abans d'importar res més.
"""
import os
import sys


def _base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


if __name__ == "__main__":
    os.environ["SMARTINVOICE_BASE_DIR"] = _base_dir()
    os.chdir(_base_dir())

    import threading
    import webbrowser
    from waitress import serve
    from app import app

    PORT = int(os.getenv("PORT", 5000))
    URL = f"http://127.0.0.1:{PORT}"

    def obrir_navegador():
        import time
        time.sleep(1.2)
        webbrowser.open(URL)

    threading.Thread(target=obrir_navegador, daemon=True).start()
    print(f"[*] Synthétix SmartInvoice arrencant a {URL}")
    serve(app, host="127.0.0.1", port=PORT, threads=4)
