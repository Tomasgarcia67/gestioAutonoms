"""
mdn_service.py — Detecció de confirmacions de recepció del gestor.

Detecta dos tipus de confirmació que marquen el xec "c" (confirmat pel gestor):

1. Resposta amb el botó "Confirmar recepció" (mailto) del correu enviat.
   Subjecte: "CONFIRMAT: [Factures] Lot Documental 2T / 2026"
   → Funciona amb qualsevol proveïdor (Gmail i Hotmail/Outlook).

2. Rebuts MDN automàtics (Message Disposition Notification), per compatibilitat
   amb enviaments antics fets via Gmail:
   "Llegit: [Factures] Lot Documental 2T / 2026"   ← Outlook en català
   "Read: ..."  ← anglès, "Gelesen: ..." ← alemany, etc.
"""

import re

# Subjecte base que usem als enviaments → facilita el matching
SUBJECTE_BASE = "[Factures] Lot Documental"

# Prefix de la resposta de confirmació generada pel botó mailto.
PREFIX_CONFIRMACIO = "CONFIRMAT:"

# Prefixos reconeguts (confirmació mailto + rebuts MDN multiidioma), en minúscules.
_PREFIXOS_MDN = [
    'confirmat:', 'confirmado:', 'confirmed:', 'confirmé:',
    'llegit:', 'read:', 'lu :', 'lu:', 'gelesen:', 'letto:',
    'leído:', 'lido:', 'lektürebestätigung',
    'διαβάστηκε:', 'прочитано:', 'okunan:', 'openen:',
]


def _es_mdn(subjecte: str) -> bool:
    s = subjecte.lower().strip()
    return any(s.startswith(p) or p in s[:30] for p in _PREFIXOS_MDN)


def _extreure_any_tri(subjecte: str):
    """
    Extreu (any:str, tri:str) del subjecte.
    Ex: 'Llegit: [Factures] Lot Documental 2T / 2026' → ('2026', '2T')
    """
    m = re.search(r'([1-4])T\s*/?\s*(\d{4})', subjecte, re.IGNORECASE)
    if m:
        return m.group(2), m.group(1) + 'T'
    # Ordre invers: any / trimestre
    m2 = re.search(r'(\d{4})\s*/?\s*([1-4])T', subjecte, re.IGNORECASE)
    if m2:
        return m2.group(1), m2.group(2) + 'T'
    return None, None


# ─── Gmail ───────────────────────────────────────────────────────────────────

def buscar_mdn_gmail():
    """
    Escaneja la bústia Gmail buscant correus MDN i marca el xec 'c'.
    Retorna llista de (any, tri) marcats.
    """
    from src.config.gmail_auth import obtenir_servei_gmail
    from src.services.estat_service import establir_flag

    try:
        servei = obtenir_servei_gmail()
    except Exception as e:
        print(f"[MDN] No es pot connectar a Gmail: {e}")
        return []

    # Query: subjectes tipus "Llegit: [Factures]..." dels últims 180 dies
    query = (
        'subject:("CONFIRMAT:" OR "Llegit:" OR "Read:" OR "Gelesen:" OR "Lu :" OR "Letto:" OR "Leído:")'
        f' subject:("{SUBJECTE_BASE}") newer_than:180d'
    )
    try:
        res = servei.users().messages().list(userId='me', q=query, maxResults=50).execute()
        missatges = res.get('messages', [])
    except Exception as e:
        print(f"[MDN] Error cercant MDNs Gmail: {e}")
        return []

    marcats = []
    for m in missatges:
        try:
            msg = servei.users().messages().get(
                userId='me', id=m['id'], format='metadata',
                metadataHeaders=['Subject', 'Date']
            ).execute()
            headers = {h['name'].lower(): h['value']
                       for h in msg.get('payload', {}).get('headers', [])}
            subjecte = headers.get('subject', '')
            if not _es_mdn(subjecte):
                continue
            any_sel, tri = _extreure_any_tri(subjecte)
            if not any_sel or not tri:
                continue
            establir_flag(any_sel, tri, 'c', True)
            entrada = (any_sel, tri)
            if entrada not in marcats:
                marcats.append(entrada)
                print(f"[MDN] ✅ Confirmat pel gestor: {tri}/{any_sel}")
        except Exception as e:
            print(f"[MDN] Error processant missatge MDN: {e}")
            continue

    return marcats


# ─── Outlook ─────────────────────────────────────────────────────────────────

def buscar_mdn_outlook():
    """
    Escaneja la bústia Outlook buscant correus MDN.
    """
    from src.config.outlook_auth import obtenir_token_outlook
    from src.services.estat_service import establir_flag
    import requests

    try:
        token = obtenir_token_outlook()
    except Exception as e:
        print(f"[MDN] No es pot connectar a Outlook: {e}")
        return []

    headers = {"Authorization": f"Bearer {token}"}
    # Graph API filter — OR no és directament suportat, fem dues crides
    marcats = []
    for prefix in ['CONFIRMAT:', 'Llegit:', 'Read:', 'Gelesen:']:
        try:
            r = requests.get(
                "https://graph.microsoft.com/v1.0/me/messages",
                headers=headers,
                params={
                    "$filter": f"startswith(subject, '{prefix}') and contains(subject, 'Lot Documental')",
                    "$select": "subject,receivedDateTime",
                    "$top": 20,
                },
                timeout=20,
            )
            if not r.ok:
                continue
            for item in r.json().get('value', []):
                subjecte = item.get('subject', '')
                any_sel, tri = _extreure_any_tri(subjecte)
                if not any_sel or not tri:
                    continue
                establir_flag(any_sel, tri, 'c', True)
                entrada = (any_sel, tri)
                if entrada not in marcats:
                    marcats.append(entrada)
                    print(f"[MDN] ✅ Confirmat pel gestor (Outlook): {tri}/{any_sel}")
        except Exception as e:
            print(f"[MDN] Error Outlook MDN ({prefix}): {e}")

    return marcats


# ─── Punt d'entrada unificat ─────────────────────────────────────────────────

def buscar_mdn():
    """
    Busca MDN usant el proveïdor de correu actiu.
    Retorna {'marcats': [(any,tri),...], 'total': int}
    """
    try:
        from src.services.mail_service import obtenir_proveidor
        proveidor = obtenir_proveidor()
    except Exception:
        proveidor = 'gmail'

    if proveidor == 'outlook':
        marcats = buscar_mdn_outlook()
    else:
        marcats = buscar_mdn_gmail()

    return {
        "marcats": [{"any": a, "trimestre": t} for a, t in marcats],
        "total": len(marcats),
    }
