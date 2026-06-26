import os
import re
import base64
from datetime import datetime
from email.utils import parsedate_to_datetime
from src.config.gmail_auth import obtenir_servei_gmail
from src.services.download_service import processar_enllacos_correu

def buscar_correus_factura(data_inici=None, data_fi=None, filtre_correus=None):
    """
    Busca correus de factura a Gmail.
    filtre_correus pot ser:
      - llista de dicts {email_remitent, metode_deteccio} (nou format)
      - llista de strings d'adreces (compatibilitat enrere)
    """
    try:
        servei = obtenir_servei_gmail()
        factures_trobades = []
        ids_processats = set()

        # Normalitzem filtre_correus a llistes per tipus
        correus_adjunt = []   # Tipus A: filename:pdf
        correus_link   = []   # Tipus B i C: tots els correus del remitent

        if filtre_correus:
            for p in filtre_correus:
                if isinstance(p, dict):
                    email = p.get('email_remitent', '')
                    metode = p.get('metode_deteccio', 'PDF_ADJUNT')
                    if metode in ('ENLLAÇ_DIRECTE', 'LOGIN_WEB'):
                        correus_link.append(email)
                    else:
                        correus_adjunt.append(email)
                else:
                    # String simple → tractem com a tipus A (compatibilitat)
                    correus_adjunt.append(p)

        def _fer_cerca(llista_correus, amb_pdf=True):
            """Executa la cerca fragmentada i afegeix resultats a tots_els_missatges."""
            blocs = [llista_correus[i:i+10] for i in range(0, len(llista_correus), 10)] if llista_correus else [None]
            for bloc in blocs:
                if amb_pdf:
                    filtre_base = "filename:pdf"
                else:
                    filtre_base = "has:attachment OR -has:attachment"  # tots els correus

                if bloc:
                    bloc_from = " OR ".join([f"from:{c}" for c in bloc])
                    filtre_base = f"({bloc_from}) {filtre_base}" if amb_pdf else f"({bloc_from})"

                if data_inici:
                    filtre_base += f" after:{data_inici.replace('-', '/')}"
                if data_fi:
                    filtre_base += f" before:{data_fi.replace('-', '/')}"
                if not data_inici and not data_fi:
                    filtre_base += " newer_than:30d"

                print(f"[*] Query Gmail ({'PDF' if amb_pdf else 'LINK'}): {filtre_base}")
                resultat = servei.users().messages().list(userId='me', q=filtre_base, maxResults=100).execute()
                for m in resultat.get('messages', []):
                    if m['id'] not in ids_processats:
                        ids_processats.add(m['id'])
                        tots_els_missatges.append(m)

        tots_els_missatges = []

        if correus_adjunt:
            _fer_cerca(correus_adjunt, amb_pdf=True)
        if correus_link:
            _fer_cerca(correus_link, amb_pdf=False)
        # Si no hi ha filtre (cerca sense proveïdors), busquem tots amb PDF
        if not filtre_correus:
            _fer_cerca([], amb_pdf=True)

        if not tots_els_missatges:
            return factures_trobades

        for m in tots_els_missatges:
            msg = servei.users().messages().get(userId='me', id=m['id'], format='metadata', metadataHeaders=['From', 'Subject', 'Date']).execute()
            headers = msg.get('payload', {}).get('headers', [])
            emissor = next((h['value'] for h in headers if h['name'] == 'From'), 'Desconegut')
            assumpte = next((h['value'] for h in headers if h['name'] == 'Subject'), 'Sense assumpte')
            data = next((h['value'] for h in headers if h['name'] == 'Date'), 'Sense data')
            emissor_net = emissor.split("<")[0].strip().replace('"', '')

            factures_trobades.append({
                "id": m['id'],
                "emissor": emissor_net,
                "assumpte": assumpte,
                "data": data,
                "estat": "Pendent",
                "import": "---"
            })

        return factures_trobades
    except Exception as e:
        print(f"[-] Error en buscar correus: {e}")
        return []

def descarregar_pdf_adjunt(missatge_id):
    """Descarrega TOTS els PDFs d'un correu a la seva respectiva carpeta /storage/attachments/ANY/XT/"""
    try:
        servei = obtenir_servei_gmail()
        msg = servei.users().messages().get(userId='me', id=missatge_id).execute()
        
        payload = msg.get('payload', {})
        headers = payload.get('headers', [])
        
        # 1. Llegim la data del correu per extreure l'Any i el Trimestre de destí
        data_correu = next((h['value'] for h in headers if h['name'] == 'Date'), None)
        any_folder = str(datetime.now().year)  # Any dinàmic per defecte del sistema
        trimestre_folder = "2T"
        
        if data_correu:
            try:
                dt = parsedate_to_datetime(data_correu)
                any_folder = str(dt.year)
                mes = dt.month
                if mes in [1, 2, 3]: trimestre_folder = "1T"
                elif mes in [4, 5, 6]: trimestre_folder = "2T"
                elif mes in [7, 8, 9]: trimestre_folder = "3T"
                else: trimestre_folder = "4T"
            except Exception as e:
                print(f"[!] Avís al calcular el trimestre de la data: {e}")

        # 2. Definim la ruta dinàmica relativa a la posició d'aquest fitxer
        ruta_base = os.path.join(os.path.dirname(__file__), "..", "..", "storage", "attachments")
        ruta_final = os.path.join(ruta_base, any_folder, trimestre_folder)
        os.makedirs(ruta_final, exist_ok=True)
        
        # 3. Funció de rastreig agressiu i profund de fitxers PDF
        def extreure_parts_recursiva(part):
            pdf_trobats = []
            filename = part.get('filename', '')
            mime_type = part.get('mimeType', '')
            body = part.get('body', {})
            
            # Validació dual: comprovem l'extensió del text o el tipus MIME oficial de Google
            is_pdf = False
            if filename and filename.lower().endswith('.pdf'):
                is_pdf = True
            elif mime_type == 'application/pdf':
                is_pdf = True
                
            if is_pdf:
                att_id = body.get('attachmentId')
                if att_id:
                    pdf_trobats.append((att_id, filename))
            
            # Si el missatge conté estructures imbricades, seguim baixant de nivell
            if 'parts' in part:
                for subpart in part['parts']:
                    pdf_trobats.extend(extreure_parts_recursiva(subpart))
            
            # SI EL CORREU ÉS UN REENVIAT COM A VALISA (message/rfc822), obrim el paquet ocult
            elif mime_type == 'message/rfc822' and 'messages' in body:
                for nested_message in body.get('messages', []):
                    if 'payload' in nested_message:
                        pdf_trobats.extend(extreure_parts_recursiva(nested_message['payload']))
                        
            return pdf_trobats

        llista_pdf = extreure_parts_recursiva(payload)
        
        # 4. Processament i descàrrega en lot de tots els arxius detectats
        if llista_pdf:
            noms_descarregats = []
            
            for att_id, filename in llista_pdf:
                adjunt = servei.users().messages().attachments().get(
                    userId='me', messageId=missatge_id, id=att_id
                ).execute()
                
                file_data = base64.urlsafe_b64decode(adjunt.get('data').encode('UTF-8'))
                nom_net = filename.replace(" ", "_").replace("/", "-")
                fitxer_ruta = os.path.join(ruta_final, nom_net)
                
                with open(fitxer_ruta, 'wb') as f:
                    f.write(file_data)
                    
                print(f"[+] Desat correctament a: \\{any_folder}\\{trimestre_folder}\\{nom_net}")
                noms_descarregats.append(nom_net)
                
            return {"exit": True, "nom": ", ".join(noms_descarregats)}

        # 5. Cap PDF adjunt: cerquem enllaços de descàrrega al cos del correu
        print(f"[*] Cap PDF adjunt al correu {missatge_id} -> cercant enllacos al cos...")
        cos_html, cos_text = _extreure_cos_correu(payload)
        return processar_enllacos_correu(cos_html, cos_text, data_correu)
        
    except Exception as e:
        return {"exit": False, "error": str(e)}


def _extreure_cos_correu(payload):
    """Extreu el cos HTML i text pla d'un payload de Gmail de forma recursiva."""
    html_parts = []
    text_parts = []

    def _recurs(part):
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        data = body.get("data", "")

        if data:
            try:
                contingut = base64.urlsafe_b64decode(data + "==").decode("utf-8", errors="replace")
                if mime == "text/html":
                    html_parts.append(contingut)
                elif mime == "text/plain":
                    text_parts.append(contingut)
            except Exception:
                pass

        for sub in part.get("parts", []):
            _recurs(sub)

    _recurs(payload)
    return "\n".join(html_parts), "\n".join(text_parts)