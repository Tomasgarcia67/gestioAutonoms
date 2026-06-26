"""
gestor_service.py — Compressió i enviament del lot de factures al gestor.

Envia el ZIP de factures al gestor pel proveïdor actiu (Gmail o Outlook).
La confirmació de recepció es marca manualment des de la UI (botó "Rebut").
"""

import os
import zipfile
import base64
from urllib.parse import quote
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.application import MIMEApplication
from src.services.mdn_service import SUBJECTE_BASE, PREFIX_CONFIRMACIO

_BASE_DIR = os.environ.get(
    'SMARTINVOICE_BASE_DIR',
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)


def _obtenir_correu_gestor(correu_gestor):
    if correu_gestor and str(correu_gestor).strip():
        return str(correu_gestor).strip()
    try:
        from src.config.config_service import llegir_config
        return (llegir_config().get("correu_gestor") or "").strip()
    except Exception:
        return ""


def _construir_subjecte(trimestre, any_folder):
    return f"{SUBJECTE_BASE} {trimestre} / {any_folder}"


def _subjecte_confirmacio(trimestre, any_folder):
    """Subjecte que tindrà la resposta de confirmació del gestor (detectable)."""
    return f"{PREFIX_CONFIRMACIO} {SUBJECTE_BASE} {trimestre} / {any_folder}"


def _enllac_mailto(remitent, trimestre, any_folder):
    """Enllaç mailto: que obre al gestor una resposta de confirmació ja escrita."""
    subj = _subjecte_confirmacio(trimestre, any_folder)
    cos = (
        f"Confirmo la recepció del lot de factures corresponent al "
        f"{trimestre} de l'any {any_folder}."
    )
    return f"mailto:{remitent}?subject={quote(subj)}&body={quote(cos)}"


def _construir_cos(trimestre, any_folder):
    """Versió text pla (fallback)."""
    return (
        f"Hola,\n\n"
        f"Adjunt trobaràs el lot de factures en format PDF "
        f"corresponent al {trimestre} de l'any {any_folder}.\n\n"
        f"Si us plau, confirma'n la recepció responent a aquest correu.\n\n"
        f"Generat automàticament per Synthétix SmartInvoice."
    )


def _construir_cos_html(trimestre, any_folder, remitent):
    """Versió HTML amb botó 'Confirmar recepció' (mailto)."""
    boto = ""
    if remitent:
        enllac = _enllac_mailto(remitent, trimestre, any_folder)
        boto = f"""
        <table cellpadding="0" cellspacing="0" style="margin:24px 0;">
          <tr><td style="border-radius:8px;background:#0284c7;">
            <a href="{enllac}"
               style="display:inline-block;padding:13px 28px;color:#ffffff;
                      font-family:Arial,sans-serif;font-size:15px;font-weight:bold;
                      text-decoration:none;border-radius:8px;">
              &#10003; Confirmar recepci&oacute;
            </a>
          </td></tr>
        </table>
        <p style="font-size:12px;color:#888;font-family:Arial,sans-serif;">
          En pr&eacute;mer el bot&oacute; s'obrir&agrave; el teu correu amb la confirmaci&oacute;
          ja escrita. Nom&eacute;s cal enviar-la i l'aut&ograve;nom rebr&agrave; l'av&iacute;s autom&agrave;ticament.
        </p>"""
    return f"""<html><body style="font-family:Arial,sans-serif;color:#333;line-height:1.5;">
      <p>Hola,</p>
      <p>Adjunt trobar&agrave;s el lot de factures en format PDF corresponent al
         <b>{trimestre}</b> de l'any <b>{any_folder}</b>.</p>
      {boto}
      <p style="color:#888;font-size:12px;margin-top:24px;">
        Generat autom&agrave;ticament per Synth&eacute;tix SmartInvoice.</p>
    </body></html>"""


# ─── Gmail ───────────────────────────────────────────────────────────────────

def _enviar_via_gmail(ruta_zip, nom_zip, trimestre, any_folder, correu_gestor):
    """Envia el ZIP via Gmail API amb capçaleres MDN."""
    from googleapiclient.errors import HttpError
    from src.config.gmail_auth import obtenir_servei_gmail, obtenir_email_connectat

    servei = obtenir_servei_gmail()
    remitent = obtenir_email_connectat() or ""
    subjecte = _construir_subjecte(trimestre, any_folder)

    missatge = MIMEMultipart('mixed')
    if remitent:
        missatge['From'] = remitent
    missatge['To'] = correu_gestor
    missatge['Subject'] = subjecte

    # Cos alternatiu: text pla + HTML (amb botó de confirmació mailto).
    alt = MIMEMultipart('alternative')
    alt.attach(MIMEText(_construir_cos(trimestre, any_folder), 'plain', 'utf-8'))
    alt.attach(MIMEText(_construir_cos_html(trimestre, any_folder, remitent), 'html', 'utf-8'))
    missatge.attach(alt)

    with open(ruta_zip, "rb") as f:
        part = MIMEApplication(f.read(), _subtype='zip')
    part.add_header("Content-Disposition", "attachment", filename=nom_zip)
    missatge.attach(part)

    raw = base64.urlsafe_b64encode(missatge.as_bytes()).decode('utf-8')
    try:
        resposta = servei.users().messages().send(
            userId='me', body={'raw': raw}
        ).execute()
    except HttpError as e:
        raise RuntimeError(f"Gmail API ({e.resp.status}): {e}") from e

    if not resposta.get('id'):
        raise RuntimeError("Gmail API no ha confirmat l'enviament.")

    return f"Correu enviat correctament a {correu_gestor}", subjecte


# ─── Outlook ─────────────────────────────────────────────────────────────────

def _enviar_via_outlook(ruta_zip, nom_zip, trimestre, any_folder, correu_gestor):
    """Envia el ZIP via Microsoft Graph API amb capçaleres MDN."""
    import requests as req
    from src.config.outlook_auth import obtenir_token_outlook, obtenir_email_connectat

    token = obtenir_token_outlook()
    remitent = obtenir_email_connectat() or ""
    subjecte = _construir_subjecte(trimestre, any_folder)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    with open(ruta_zip, "rb") as f:
        contingut_b64 = base64.b64encode(f.read()).decode('utf-8')

    missatge_body = {
        "message": {
            "subject": subjecte,
            "body": {
                "contentType": "HTML",
                "content": _construir_cos_html(trimestre, any_folder, remitent),
            },
            "toRecipients": [{"emailAddress": {"address": correu_gestor}}],
            "attachments": [{
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": nom_zip,
                "contentType": "application/zip",
                "contentBytes": contingut_b64,
            }],
        },
        "saveToSentItems": True,
    }

    r = req.post(
        "https://graph.microsoft.com/v1.0/me/sendMail",
        headers=headers, json=missatge_body, timeout=60,
    )
    if not r.ok:
        try:
            detall = r.json().get("error", {}).get("message", r.text)
        except Exception:
            detall = r.text
        raise RuntimeError(f"Microsoft Graph ({r.status_code}): {detall}")

    return f"Correu enviat correctament a {correu_gestor}", subjecte


# ─── Enviament unificat ───────────────────────────────────────────────────────

def enviar_correu_amb_zip(ruta_zip, nom_zip, trimestre, any_folder, correu_gestor):
    """Envia el ZIP al gestor usant el proveïdor de correu actiu."""
    try:
        try:
            from src.services.mail_service import obtenir_proveidor
            proveidor = obtenir_proveidor()
        except Exception:
            proveidor = "gmail"

        if proveidor == "outlook":
            text, subjecte = _enviar_via_outlook(
                ruta_zip, nom_zip, trimestre, any_folder, correu_gestor
            )
        else:
            text, subjecte = _enviar_via_gmail(
                ruta_zip, nom_zip, trimestre, any_folder, correu_gestor
            )

        return {
            "success": True, "exit": True,
            "message": text, "missatge": text,
            "subjecte_enviat": subjecte,
        }
    except Exception as e:
        return {"success": False, "exit": False, "error": f"Error en l'enviament: {str(e)}"}


# ─── Preparació i enviament del lot ──────────────────────────────────────────

def preparar_i_enviar_lot(any_folder, trimestre_folder, metode, correu_gestor=""):
    """Comprimeix les factures del trimestre i les envia al gestor."""
    try:
        ruta_attachments = os.path.join(
            _BASE_DIR, "storage", "attachments", any_folder, trimestre_folder
        )
        ruta_exports = os.path.join(_BASE_DIR, "storage", "exports")
        os.makedirs(ruta_exports, exist_ok=True)

        if not os.path.exists(ruta_attachments) or not os.listdir(ruta_attachments):
            return {
                "success": False, "exit": False,
                "error": f"No hi ha factures descarregades per al "
                         f"{trimestre_folder} de {any_folder}.",
            }

        nom_zip = f"Factures_{any_folder}_{trimestre_folder}.zip"
        ruta_zip_final = os.path.join(ruta_exports, nom_zip)

        with zipfile.ZipFile(ruta_zip_final, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for arxiu in os.listdir(ruta_attachments):
                if arxiu.lower().endswith('.pdf'):
                    zipf.write(os.path.join(ruta_attachments, arxiu), arxiu)

        total = len([
            f for f in os.listdir(ruta_attachments) if f.lower().endswith('.pdf')
        ])

        if metode == "correu":
            correu_gestor = _obtenir_correu_gestor(correu_gestor)
            if not correu_gestor:
                return {
                    "success": False, "exit": False,
                    "error": "Has d'introduir l'email del gestor per enviar per correu.",
                }
            env = enviar_correu_amb_zip(
                ruta_zip_final, nom_zip, trimestre_folder, any_folder, correu_gestor
            )
            if not env["success"]:
                return {"success": False, "exit": False, "error": env["error"]}

            msg = (
                f"Lot generat ({total} PDFs) i enviat per correu a "
                f"{correu_gestor} correctament!"
            )
            return {
                "success": True, "exit": True,
                "message": msg, "missatge": msg,
                "subjecte_enviat": env.get("subjecte_enviat", ""),
            }

        elif metode == "api":
            return {
                "success": False, "exit": False,
                "error": "L'enviament via API del gestor encara no està implementat. "
                         "Selecciona «Enviar ZIP per Correu Adjunt».",
            }

        else:
            return {"success": False, "exit": False, "error": "Mètode d'enviament no reconegut."}

    except Exception as e:
        return {"success": False, "exit": False, "error": str(e)}
