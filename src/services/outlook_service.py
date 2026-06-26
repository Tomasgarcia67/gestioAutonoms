"""
outlook_service.py — Cerca correus i descarrega PDFs adjunts via Microsoft Graph.

Exposa les mateixes funcions que gmail_service.py perquè mail_service.py
pugui cridar l'un o l'altre de forma transparent.
"""

import os
import requests
from datetime import datetime
from src.config.outlook_auth import obtenir_token_outlook
from src.services.download_service import processar_enllacos_correu

GRAPH_BASE = "https://graph.microsoft.com/v1.0"


def _capçaleres(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _carpeta_destí(data_iso):
    """Calcula any i trimestre a partir d'una data ISO (2026-03-15T...)."""
    any_folder = str(datetime.now().year)
    trimestre_folder = "2T"
    try:
        dt = datetime.fromisoformat(data_iso.replace("Z", "+00:00"))
        any_folder = str(dt.year)
        mes = dt.month
        if mes in [1, 2, 3]:   trimestre_folder = "1T"
        elif mes in [4, 5, 6]: trimestre_folder = "2T"
        elif mes in [7, 8, 9]: trimestre_folder = "3T"
        else:                   trimestre_folder = "4T"
    except Exception as e:
        print(f"[!] Avís al calcular el trimestre: {e}")
    return any_folder, trimestre_folder


def buscar_correus_factura(data_inici=None, data_fi=None, filtre_correus=None):
    """
    Cerca correus a Outlook/Hotmail.
    filtre_correus pot ser llista de dicts {email_remitent, metode_deteccio} o llista de strings.
    """
    try:
        token = obtenir_token_outlook()
        headers = _capçaleres(token)
        factures_trobades = []
        ids_processats = set()

        # Normalitzem filtre_correus
        mapa_remitent = {}  # email → metode_deteccio
        if filtre_correus:
            for p in filtre_correus:
                if isinstance(p, dict):
                    email = p.get('email_remitent', '').lower().strip()
                    metode = p.get('metode_deteccio', 'PDF_ADJUNT')
                    mapa_remitent[email] = metode
                else:
                    mapa_remitent[str(p).lower().strip()] = 'PDF_ADJUNT'

        # Filtres de data (comuns)
        filtres_data = []
        if data_inici:
            filtres_data.append(f"receivedDateTime ge {data_inici}T00:00:00Z")
        if data_fi:
            filtres_data.append(f"receivedDateTime le {data_fi}T23:59:59Z")
        if not data_inici and not data_fi:
            from datetime import timedelta
            fa_30_dies = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
            filtres_data.append(f"receivedDateTime ge {fa_30_dies}T00:00:00Z")

        def _cercar_outlook(filtre_odata):
            missatges = []
            url = f"{GRAPH_BASE}/me/messages"
            params = {
                "$filter": filtre_odata,
                "$select": "id,from,subject,receivedDateTime",
                "$top": 100,
            }
            print(f"[*] Query Outlook: {filtre_odata}")
            while url:
                r = requests.get(url, headers=headers, params=params, timeout=30)
                if not r.ok:
                    print(f"[-] Error Graph API: {r.status_code} {r.text}")
                    break
                dades = r.json()
                missatges.extend(dades.get("value", []))
                url = dades.get("@odata.nextLink")
                params = {}
            return missatges

        # Cerca 1: proveïdors tipus A → hasAttachments eq true
        filtre_a = " and ".join(["hasAttachments eq true"] + filtres_data)
        # Cerca 2: proveïdors tipus B/C → tots els correus (sense filtre d'adjunt)
        filtre_bc = " and ".join(filtres_data) if filtres_data else "isRead ne null"

        correus_a  = {e for e, m in mapa_remitent.items() if m == 'PDF_ADJUNT'}
        correus_bc = {e for e, m in mapa_remitent.items() if m in ('ENLLAÇ_DIRECTE', 'LOGIN_WEB')}

        tots = []
        if correus_a or not mapa_remitent:
            tots.extend(_cercar_outlook(filtre_a))
        if correus_bc:
            tots.extend(_cercar_outlook(filtre_bc))

        for msg in tots:
            if msg["id"] in ids_processats:
                continue

            emissor_obj = msg.get("from", {}).get("emailAddress", {})
            adreca = (emissor_obj.get("address") or "").lower()

            # Filtre per remitent en Python
            if mapa_remitent:
                coincideix = any(
                    adreca == f or adreca.endswith(f)
                    for f in mapa_remitent
                )
                if not coincideix:
                    continue

            ids_processats.add(msg["id"])
            factures_trobades.append({
                "id": msg["id"],
                "emissor": emissor_obj.get("name") or adreca or "Desconegut",
                "assumpte": msg.get("subject", "Sense assumpte"),
                "data": msg.get("receivedDateTime", ""),
                "estat": "Pendent",
                "import": "---"
            })

        factures_trobades.sort(key=lambda x: x["data"], reverse=True)
        return factures_trobades

    except Exception as e:
        print(f"[-] Error en buscar correus Outlook: {e}")
        return []


def descarregar_pdf_adjunt(missatge_id):
    """
    Descarrega tots els PDFs d'un correu d'Outlook.
    Mateixa signatura que gmail_service.descarregar_pdf_adjunt().
    """
    try:
        token = obtenir_token_outlook()
        headers = _capçaleres(token)

        # 1. Llegim la data del correu per calcular la carpeta de destí
        r = requests.get(
            f"{GRAPH_BASE}/me/messages/{missatge_id}",
            headers=headers,
            params={"$select": "receivedDateTime"},
            timeout=20
        )
        r.raise_for_status()
        data_iso = r.json().get("receivedDateTime", "")
        any_folder, trimestre_folder = _carpeta_destí(data_iso)

        base_dir = os.environ.get('SMARTINVOICE_BASE_DIR', os.path.join(os.path.dirname(__file__), "..", ".."))
        ruta_final = os.path.join(base_dir, "storage", "attachments", any_folder, trimestre_folder)
        os.makedirs(ruta_final, exist_ok=True)

        # 2. Llistem els adjunts del missatge
        r = requests.get(
            f"{GRAPH_BASE}/me/messages/{missatge_id}/attachments",
            headers=headers,
            timeout=20
        )
        r.raise_for_status()
        adjunts = r.json().get("value", [])

        noms_descarregats = []
        for adj in adjunts:
            nom = adj.get("name", "adjunt.pdf")
            content_type = adj.get("contentType", "")
            content_bytes = adj.get("contentBytes")  # Graph retorna base64 inline

            # Filtrem: volem PDFs (per extensió o per contentType)
            es_pdf = nom.lower().endswith(".pdf") or "pdf" in content_type
            if not es_pdf:
                continue

            if not content_bytes:
                # Si és un adjunt gran, cal fer una crida addicional
                r2 = requests.get(
                    f"{GRAPH_BASE}/me/messages/{missatge_id}/attachments/{adj['id']}",
                    headers=headers,
                    timeout=30
                )
                r2.raise_for_status()
                content_bytes = r2.json().get("contentBytes", "")

            import base64
            file_data = base64.b64decode(content_bytes)
            nom_net = nom.replace(" ", "_").replace("/", "-")
            fitxer_ruta = os.path.join(ruta_final, nom_net)

            with open(fitxer_ruta, "wb") as f:
                f.write(file_data)

            print(f"[+] Outlook -> desat: \\{any_folder}\\{trimestre_folder}\\{nom_net}")
            noms_descarregats.append(nom_net)

        if noms_descarregats:
            return {"exit": True, "nom": ", ".join(noms_descarregats)}

        # Cap PDF adjunt: cerquem enllaços al cos del correu
        print(f"[*] Cap PDF adjunt al correu Outlook {missatge_id} -> cercant enllacos...")
        cos_html, cos_text = _extreure_cos_outlook(missatge_id, headers)
        return processar_enllacos_correu(cos_html, cos_text, data_iso)

    except Exception as e:
        return {"exit": False, "error": str(e)}


def _extreure_cos_outlook(missatge_id, headers):
    """Descarrega el cos HTML i text pla d'un missatge d'Outlook via Graph."""
    try:
        token = headers["Authorization"].replace("Bearer ", "")
        from src.config.outlook_auth import obtenir_token_outlook
        hdrs = {"Authorization": f"Bearer {obtenir_token_outlook()}"}

        r = requests.get(
            f"{GRAPH_BASE}/me/messages/{missatge_id}",
            headers=hdrs,
            params={"$select": "body,bodyPreview"},
            timeout=20
        )
        if not r.ok:
            return "", ""
        dades = r.json()
        body = dades.get("body", {})
        content_type = body.get("contentType", "text")
        contingut = body.get("content", "")

        if content_type == "html":
            return contingut, dades.get("bodyPreview", "")
        else:
            return "", contingut
    except Exception as e:
        print(f"[!] Error extraient cos Outlook: {e}")
        return "", ""
