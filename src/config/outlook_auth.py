"""
outlook_auth.py — Autenticació Microsoft Graph via MSAL.

El client ha de crear una app a https://portal.azure.com:
  1. Azure Active Directory → App registrations → New registration
  2. Supported account types: "Personal Microsoft accounts only" (o "Any" si vols comptes corporatius)
  3. Redirect URI: http://localhost  (tipus "Public client / native")
  4. A "API permissions": afegir Mail.Read i Mail.Send (Microsoft Graph, Delegated)
  5. A "Authentication": activar "Allow public client flows" = Yes
  6. Copiar el "Application (client) ID" i posar-lo al .env com OUTLOOK_CLIENT_ID

No cal client_secret per a aplicacions de desktop (flux públic).
"""

import os
import json
import msal
from dotenv import load_dotenv

load_dotenv()

_BASE_DIR = os.environ.get(
    'SMARTINVOICE_BASE_DIR',
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

CLIENT_ID    = os.getenv("OUTLOOK_CLIENT_ID", "")
AUTHORITY    = "https://login.microsoftonline.com/consumers"   # Comptes personals Hotmail/Outlook
SCOPES       = ["Mail.Read", "Mail.Send", "User.Read"]
TOKEN_FILE   = os.path.join(_BASE_DIR, "storage", "db", "outlook_token.json")

# Temps màxim (segons) que esperem que l'usuari completi el login al navegador.
LOGIN_TIMEOUT_SEGONS = 180


def _obtenir_navegador_configurat():
    """Retorna el executable del navegador configurat, o None per al default."""
    try:
        from src.config.config_service import obtenir_navegador
        nav = obtenir_navegador()
        navegadors = {
            "chrome":  "chrome",
            "firefox": "firefox",
            "edge":    "msedge",
        }
        return navegadors.get(nav)
    except Exception:
        return None


def _carregar_cache():
    cache = msal.SerializableTokenCache()
    if os.path.exists(TOKEN_FILE):
        cache.deserialize(open(TOKEN_FILE).read())
    return cache


def _desar_cache(cache):
    if cache.has_state_changed:
        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        with open(TOKEN_FILE, "w") as f:
            f.write(cache.serialize())


def _crear_app(cache):
    if not CLIENT_ID:
        raise ValueError(
            "OUTLOOK_CLIENT_ID no configurat al .env. "
            "Registra una app a https://portal.azure.com i afegeix-ne el client_id."
        )
    return msal.PublicClientApplication(CLIENT_ID, authority=AUTHORITY, token_cache=cache)


def obtenir_token_outlook():
    """Retorna un access_token vàlid. Si no n'hi ha, obre el navegador per fer login."""
    cache = _carregar_cache()
    app = _crear_app(cache)

    # 1. Intent silenciós (token en cache)
    comptes = app.get_accounts()
    if comptes:
        resultat = app.acquire_token_silent(SCOPES, account=comptes[0])
        if resultat and "access_token" in resultat:
            _desar_cache(cache)
            return resultat["access_token"]

    # 2. Login interactiu via navegador (localhost redirect)
    #    timeout perquè no es quedi penjat per sempre si l'usuari no acaba.
    resultat = app.acquire_token_interactive(scopes=SCOPES, timeout=LOGIN_TIMEOUT_SEGONS)
    if "access_token" not in resultat:
        raise PermissionError(
            f"No s'ha pogut obtenir el token de Microsoft: "
            f"{resultat.get('error_description', resultat.get('error', 'Error desconegut'))}"
        )
    _desar_cache(cache)
    return resultat["access_token"]


def obtenir_email_connectat():
    """Retorna l'email del compte Outlook/Hotmail connectat, o None si no n'hi ha."""
    if not os.path.exists(TOKEN_FILE):
        return None
    try:
        cache = _carregar_cache()
        app = _crear_app(cache)
        comptes = app.get_accounts()
        if not comptes:
            return None
        # Intentem refrescar silenciosament
        resultat = app.acquire_token_silent(SCOPES, account=comptes[0])
        if not resultat or "access_token" not in resultat:
            return None
        _desar_cache(cache)
        # Preguntem a Graph qui és l'usuari
        import requests
        r = requests.get(
            "https://graph.microsoft.com/v1.0/me",
            headers={"Authorization": f"Bearer {resultat['access_token']}"},
            timeout=10
        )
        if r.ok:
            return r.json().get("mail") or r.json().get("userPrincipalName")
        return None
    except Exception:
        return None


def desconnectar_compte():
    """Esborra el token guardat de Microsoft."""
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)
    return True


def forçar_login_nou():
    """
    Obre el selector de compte de Microsoft. NO esborra el token guardat
    fins que el login sigui correcte — si l'usuari cancel·la, la sessió
    anterior segueix intacta.
    """
    cache = msal.SerializableTokenCache()
    app = _crear_app(cache)

    resultat = app.acquire_token_interactive(
        scopes=SCOPES,
        prompt="select_account",
        timeout=LOGIN_TIMEOUT_SEGONS,
    )

    if "access_token" not in resultat:
        raise PermissionError(
            f"No s'ha pogut obtenir el token de Microsoft: "
            f"{resultat.get('error_description', resultat.get('error', 'Error desconegut'))}"
        )

    _desar_cache(cache)

    import requests
    r = requests.get(
        "https://graph.microsoft.com/v1.0/me",
        headers={"Authorization": f"Bearer {resultat['access_token']}"},
        timeout=10
    )
    if r.ok:
        return r.json().get("mail") or r.json().get("userPrincipalName")
    raise RuntimeError("No s'ha pogut obtenir el perfil de l'usuari de Microsoft.")


if __name__ == "__main__":
    print("[*] Provant connexió amb Microsoft Graph...")
    try:
        token = obtenir_token_outlook()
        email = obtenir_email_connectat()
        print(f"[+] Connectat com: {email}")
    except Exception as e:
        print(f"[-] Error: {e}")
