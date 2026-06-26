"""
mail_service.py — Capa d'abstracció de correu.

Tota la resta de l'app (app.py, gestor_service.py...) ha de cridar
NOMÉS aquest mòdul. Mai ha d'importar gmail_service o outlook_service
directament. Així podem canviar de proveïdor sense tocar res més.

Proveïdors suportats:
    "gmail"   → Google Gmail (per defecte)
    "outlook" → Microsoft Outlook / Hotmail / Live
"""

import os
import json

_BASE_DIR    = os.environ.get('SMARTINVOICE_BASE_DIR', os.path.join(os.path.dirname(__file__), "..", ".."))
_CONFIG_FILE = os.path.join(_BASE_DIR, "storage", "db", "config.json")

_PROVEIDOR_PER_DEFECTE = "gmail"


# ── Persistència de la configuració ────────────────────────────────────────

def llegir_config():
    """Retorna el diccionari de configuració global de l'app."""
    if os.path.exists(_CONFIG_FILE):
        try:
            with open(_CONFIG_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def desar_config(data: dict):
    """Desa el diccionari de configuració global de l'app."""
    os.makedirs(os.path.dirname(_CONFIG_FILE), exist_ok=True)
    cfg = llegir_config()
    cfg.update(data)
    with open(_CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def obtenir_proveidor() -> str:
    """Retorna el proveïdor de correu actiu: 'gmail' o 'outlook'."""
    return llegir_config().get("proveidor_correu", _PROVEIDOR_PER_DEFECTE)


def desar_proveidor(proveidor: str):
    """Canvia el proveïdor de correu actiu i ho persiteix."""
    if proveidor not in ("gmail", "outlook"):
        raise ValueError(f"Proveïdor no reconegut: '{proveidor}'")
    desar_config({"proveidor_correu": proveidor})


# ── Selecció dinàmica del mòdul ────────────────────────────────────────────

def _servei():
    """Retorna el mòdul de servei actiu (gmail_service o outlook_service)."""
    proveidor = obtenir_proveidor()
    if proveidor == "outlook":
        from src.services import outlook_service
        return outlook_service
    else:
        from src.services import gmail_service
        return gmail_service


def _auth():
    """Retorna el mòdul d'autenticació actiu (gmail_auth o outlook_auth)."""
    proveidor = obtenir_proveidor()
    if proveidor == "outlook":
        from src.config import outlook_auth
        return outlook_auth
    else:
        from src.config import gmail_auth
        return gmail_auth


# ── API pública (idèntica independentment del proveïdor) ───────────────────

def buscar_correus_factura(data_inici=None, data_fi=None, filtre_correus=None):
    return _servei().buscar_correus_factura(
        data_inici=data_inici,
        data_fi=data_fi,
        filtre_correus=filtre_correus
    )


def descarregar_pdf_adjunt(missatge_id):
    return _servei().descarregar_pdf_adjunt(missatge_id)


def obtenir_email_connectat():
    return _auth().obtenir_email_connectat()


def desconnectar_compte():
    return _auth().desconnectar_compte()


def connectar_compte():
    """
    Obre la finestra de selecció de compte (Gmail o Outlook).
    NO esborra el token actual fins que el login sigui correcte.
    Retorna l'email del compte connectat.
    """
    proveidor = obtenir_proveidor()
    if proveidor == "outlook":
        from src.config.outlook_auth import forçar_login_nou
        return forçar_login_nou()
    else:
        from src.config.gmail_auth import forçar_login_nou
        return forçar_login_nou()
