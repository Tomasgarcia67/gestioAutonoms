import os
import webbrowser
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from dotenv import load_dotenv

load_dotenv()

_BASE_DIR = os.environ.get(
    'SMARTINVOICE_BASE_DIR',
    # Pujem dos nivells des de src/config/ fins a l'arrel del projecte
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/gmail.send'
]

CREDENTIALS_FILE = os.path.join(_BASE_DIR, os.getenv("GMAIL_CREDENTIALS_FILE", "src/config/credentials.json"))
TOKEN_FILE = os.path.join(_BASE_DIR, "storage", "db", "token.json")


def _obtenir_navegador_configurat():
    """Retorna el nom del navegador configurat per l'usuari, o None per al default del sistema."""
    try:
        from src.config.config_service import obtenir_navegador
        nav = obtenir_navegador()
        if nav == "default":
            return None
        return nav  # "chrome", "firefox", "edge"
    except Exception:
        return None

def obtenir_email_connectat():
    """Retorna l'email del compte actualment connectat, o None si no n'hi ha cap.

    A diferència de obtenir_servei_gmail(), aquesta funció MAI obre el
    navegador per fer login: si no hi ha token vàlid o refrescable,
    simplement diem que no hi ha sessió activa.
    """
    if not os.path.exists(TOKEN_FILE):
        return None
    try:
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(TOKEN_FILE, 'w') as token:
                    token.write(creds.to_json())
            else:
                return None
        servei = build('gmail', 'v1', credentials=creds)
        perfil = servei.users().getProfile(userId='me').execute()
        return perfil.get('emailAddress')
    except Exception:
        return None


def desconnectar_compte():
    """Esborra el token guardat. La propera acció que faci falta Gmail
    tornarà a obrir la pantalla de login de Google (i així es pot triar
    un altre compte)."""
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)
    return True


# Temps màxim (segons) que esperem que l'usuari completi el login al navegador
# abans de desistir, per no deixar la connexió penjada per sempre.
LOGIN_TIMEOUT_SEGONS = 180


def forçar_login_nou():
    """
    Obre el selector de compte de Google. NO esborra el token actual
    fins que el login sigui correcte — si l'usuari cancel·la, la sessió
    anterior segueix intacta.
    """
    if not os.path.exists(CREDENTIALS_FILE):
        raise FileNotFoundError(
            f"No es troba el fitxer de credencials de Google: {CREDENTIALS_FILE}"
        )
    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
    try:
        creds = flow.run_local_server(
            port=0,
            open_browser=True,
            timeout_seconds=LOGIN_TIMEOUT_SEGONS,
            prompt='select_account',
        )
    except Exception as e:
        raise TimeoutError(
            "No s'ha completat el login de Google a temps. "
            "Torna-ho a provar i acaba el procés a la finestra del navegador."
        ) from e
    if not creds:
        raise TimeoutError("No s'ha rebut resposta del login de Google.")
    os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
    with open(TOKEN_FILE, 'w') as token:
        token.write(creds.to_json())
    servei = build('gmail', 'v1', credentials=creds)
    return servei.users().getProfile(userId='me').execute().get('emailAddress')


def obtenir_servei_gmail():
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(CREDENTIALS_FILE):
                raise FileNotFoundError(f"No es troba el fitxer de credencials de Google: {CREDENTIALS_FILE}")
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)

            # Usem SEMPRE el navegador per defecte del sistema (open_browser=True),
            # que és el mètode més fiable. Provar d'obrir un navegador concret
            # (chrome/firefox/edge) pot fallar silenciosament i deixar el servidor
            # local esperant per sempre un redirect que no arribarà mai.
            # El timeout garanteix que la connexió MAI es quedi penjada.
            try:
                creds = flow.run_local_server(
                    port=0,
                    open_browser=True,
                    timeout_seconds=LOGIN_TIMEOUT_SEGONS,
                )
            except Exception as e:
                raise TimeoutError(
                    "No s'ha completat el login de Google a temps. "
                    "Torna-ho a provar i acaba el procés a la finestra del navegador."
                ) from e

            if not creds:
                raise TimeoutError(
                    "No s'ha rebut resposta del login de Google. "
                    "Torna-ho a provar i completa el procés al navegador."
                )

        os.makedirs(os.path.dirname(TOKEN_FILE), exist_ok=True)
        with open(TOKEN_FILE, 'w') as token:
            token.write(creds.to_json())
    return build('gmail', 'v1', credentials=creds)

# ATENCIÓ: Això ha d'estar tocant a la paret de l'esquerra de tot!
if __name__ == "__main__":
    print("[*] Provant la connexió oficial amb Gmail...")
    try:
        servei = obtenir_servei_gmail()
        print("[+] Connexió establerta amb èxit!")
    except Exception as e:
        print(f"[-] Error: {e}")