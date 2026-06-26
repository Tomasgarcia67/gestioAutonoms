"""
download_service.py — Descàrrega de PDFs via enllaç directe.

Estratègia per ordre de prioritat:
  1. PDF adjunt al correu (ho gestiona gmail_service / outlook_service)
  2. URL directa al cos del correu → descarrega automàticament
  3. Si falla o requereix login → retorna ENLLAÇ_MANUAL perquè l'usuari ho faci manualment

Aquest mòdul s'ocupa dels casos 2 i 3.
"""

import os
import re
import base64
import requests
from bs4 import BeautifulSoup
from datetime import datetime

# Headers que simulen un navegador normal per evitar bloquejos simples
HEADERS_NAVEGADOR = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/pdf,application/octet-stream,*/*;q=0.8",
    "Accept-Language": "ca-ES,ca;q=0.9,es;q=0.8",
}

# Paraules clau que indiquen que un enllaç és una factura/document
PARAULES_CLAU_URL = [
    "factura", "invoice", "facture", "rechnung",
    "descarrega", "download", "pdf", "document",
    "rebut", "recibo", "receipt", "bill",
]

# Paraules clau al text visible del link (anchor text)
PARAULES_CLAU_TEXT = [
    "factura", "invoice", "descarrega", "download",
    "pdf", "document", "rebut", "recibo", "veure", "ver",
    "aquí", "aqui", "here", "clic", "click",
]


def _calcular_carpeta(data_iso=None):
    """Retorna (any_folder, trimestre_folder) a partir d'una data ISO o de la data actual."""
    try:
        if data_iso:
            dt = datetime.fromisoformat(str(data_iso).replace("Z", "+00:00"))
        else:
            dt = datetime.now()
        any_f = str(dt.year)
        mes = dt.month
        if mes in [1, 2, 3]:   trim = "1T"
        elif mes in [4, 5, 6]: trim = "2T"
        elif mes in [7, 8, 9]: trim = "3T"
        else:                   trim = "4T"
        return any_f, trim
    except Exception:
        return str(datetime.now().year), "2T"


def _ruta_desti(any_folder, trimestre_folder):
    """Retorna la ruta absoluta on s'ha de desar el PDF."""
    base_dir = os.environ.get(
        'SMARTINVOICE_BASE_DIR',
        os.path.join(os.path.dirname(__file__), "..", "..")
    )
    ruta = os.path.join(base_dir, "storage", "attachments", any_folder, trimestre_folder)
    os.makedirs(ruta, exist_ok=True)
    return ruta


def _nom_fitxer_de_url(url, index=0):
    """Extreu o genera un nom de fitxer raonable a partir de la URL."""
    try:
        segment = url.split("?")[0].rstrip("/").split("/")[-1]
        if segment.lower().endswith(".pdf"):
            return segment.replace(" ", "_")
    except Exception:
        pass
    return f"factura_enlla{index+1}.pdf"


def _es_pdf_real(contingut, content_type=""):
    """Comprova que el contingut descarregat és realment un PDF (magic bytes)."""
    if b"%PDF" in contingut[:10]:
        return True
    if "pdf" in content_type.lower():
        return True
    return False


def extreure_urls_cos_correu(cos_html="", cos_text=""):
    """
    Extreu URLs candidates a ser factures del cos d'un correu.
    Prioritza links amb text o URL que continguin paraules clau de factura.
    Retorna una llista ordenada: primer els més rellevants.
    """
    candidates = []    # (puntuació, url, text_anchor)
    urls_vistes = set()

    # --- Cerca al HTML (més fiable: agafa text del link) ---
    if cos_html:
        try:
            soup = BeautifulSoup(cos_html, "html.parser")
            for a in soup.find_all("a", href=True):
                url = a["href"].strip()
                text = a.get_text(strip=True).lower()

                if not url.startswith("http") or url in urls_vistes:
                    continue
                urls_vistes.add(url)

                puntuació = 0
                url_lower = url.lower()

                # Bonus si la URL acaba en .pdf
                if url_lower.endswith(".pdf") or ".pdf?" in url_lower:
                    puntuació += 10

                # Bonus per paraules clau a la URL
                for kw in PARAULES_CLAU_URL:
                    if kw in url_lower:
                        puntuació += 2

                # Bonus per paraules clau al text del link
                for kw in PARAULES_CLAU_TEXT:
                    if kw in text:
                        puntuació += 3

                if puntuació > 0:
                    candidates.append((puntuació, url, text))
        except Exception as e:
            print(f"[!] Error parsejant HTML del correu: {e}")

    # --- Cerca al text pla (fallback) ---
    if cos_text:
        for url in re.findall(r'https?://[^\s<>"\']+', cos_text):
            if url not in urls_vistes:
                urls_vistes.add(url)
                url_lower = url.lower()
                puntuació = 0
                if url_lower.endswith(".pdf") or ".pdf?" in url_lower:
                    puntuació += 10
                for kw in PARAULES_CLAU_URL:
                    if kw in url_lower:
                        puntuació += 2
                if puntuació > 0:
                    candidates.append((puntuació, url, ""))

    # Ordenem per puntuació descendent
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [(url, text) for _, url, text in candidates]


def descarregar_pdf_des_de_url(url, nom_fitxer, ruta_desti, timeout=20):
    """
    Intenta descarregar un PDF directament des d'una URL.
    Retorna (True, ruta_fitxer) o (False, missatge_error).
    """
    try:
        sessio = requests.Session()
        sessio.headers.update(HEADERS_NAVEGADOR)

        # Primer fem un HEAD per comprovar el content-type sense baixar tot el fitxer
        try:
            head = sessio.head(url, timeout=10, allow_redirects=True)
            ct = head.headers.get("Content-Type", "")
            if head.status_code == 200 and "text/html" in ct and "pdf" not in ct:
                # Probablement és una pàgina de login, no un PDF directe
                return False, f"L'enllaç apunta a una pàgina web (requereix login): {url}"
        except Exception:
            pass  # Si el HEAD falla, ho intentem igualment amb GET

        r = sessio.get(url, timeout=timeout, allow_redirects=True, stream=True)

        if r.status_code != 200:
            return False, f"HTTP {r.status_code} en intentar baixar: {url}"

        contingut = r.content
        content_type = r.headers.get("Content-Type", "")

        if not _es_pdf_real(contingut, content_type):
            return False, f"El contingut descarregat no és un PDF vàlid: {url}"

        fitxer_ruta = os.path.join(ruta_desti, nom_fitxer)
        with open(fitxer_ruta, "wb") as f:
            f.write(contingut)

        print(f"[+] PDF via URL desat: {fitxer_ruta}")
        return True, fitxer_ruta

    except requests.exceptions.Timeout:
        return False, f"Temps d'espera superat en intentar baixar: {url}"
    except requests.exceptions.ConnectionError:
        return False, f"No s'ha pogut connectar a: {url}"
    except Exception as e:
        return False, str(e)


def processar_enllacos_correu(cos_html, cos_text, data_correu=None):
    """
    Punt d'entrada principal. Crida'l quan un correu NO té PDFs adjunts.

    Retorna un dict compatible amb el format de gmail_service/outlook_service:
      - exit: True  → PDF descarregat automàticament
      - exit: False, manual: True  → cal que l'usuari ho faci manualment (llista d'URLs)
      - exit: False, manual: False → cap URL de factura trobada
    """
    any_folder, trim_folder = _calcular_carpeta(data_correu)
    ruta_desti = _ruta_desti(any_folder, trim_folder)

    urls = extreure_urls_cos_correu(cos_html, cos_text)

    if not urls:
        return {
            "exit": False,
            "manual": False,
            "error": "No s'ha trobat cap PDF adjunt ni cap enllaç de descàrrega al correu."
        }

    noms_descarregats = []
    urls_manuals = []

    for i, (url, text_anchor) in enumerate(urls):
        nom = _nom_fitxer_de_url(url, i)
        ok, resultat = descarregar_pdf_des_de_url(url, nom, ruta_desti)

        if ok:
            noms_descarregats.append(nom)
        else:
            print(f"[!] Descàrrega directa fallida ({resultat}) → ENLLAÇ_MANUAL")
            urls_manuals.append({"url": url, "text": text_anchor or url})

    if noms_descarregats:
        return {
            "exit": True,
            "nom": ", ".join(noms_descarregats),
            "manual": False,
        }

    # Cap descàrrega automàtica ha funcionat → retornem les URLs perquè l'usuari les obri
    return {
        "exit": False,
        "manual": True,
        "urls": urls_manuals,
        "error": "Les factures requereixen accés manual (portal privat o login)."
    }
