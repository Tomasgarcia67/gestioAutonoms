"""
config_service.py — Gestió centralitzada de la configuració de SmartInvoice.

Llegeix i desa tota la configuració de l'usuari a storage/db/config.json.
Importat per gmail_auth, outlook_auth, scheduler_service i app.py.
"""

import os
import json

_BASE_DIR    = os.environ.get(
    'SMARTINVOICE_BASE_DIR',
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
_CONFIG_FILE = os.path.join(_BASE_DIR, "storage", "db", "config.json")

_DEFAULTS = {
    "proveidor_correu":     "gmail",
    "navegador":            "default",   # default | chrome | firefox | edge
    "pilot_automatic":      False,
    "dies_abans_trimestre": 4,           # executa X dies abans de l'últim dia del trimestre
    "hora_execucio":        "08:00",     # HH:MM
    "metode_enviament":     "correu",    # correu | api
    "correu_gestor":        "tgvpapers@gmail.com",
}


def llegir_config() -> dict:
    cfg = dict(_DEFAULTS)
    if os.path.exists(_CONFIG_FILE):
        try:
            with open(_CONFIG_FILE, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    return cfg


def desar_config(data: dict):
    cfg = llegir_config()
    cfg.update(data)
    os.makedirs(os.path.dirname(_CONFIG_FILE), exist_ok=True)
    with open(_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def obtenir_navegador() -> str:
    return llegir_config().get("navegador", "default")


def obtenir_pilot() -> dict:
    cfg = llegir_config()
    return {
        "actiu":               cfg.get("pilot_automatic", False),
        "dies_abans":          cfg.get("dies_abans_trimestre", 4),
        "hora":                cfg.get("hora_execucio", "08:00"),
        "metode_enviament":    cfg.get("metode_enviament", "correu"),
    }
