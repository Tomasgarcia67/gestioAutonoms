"""
provar_aplicacio.py — Proves exhaustives de Synthétix SmartInvoice.

Prova l'aplicació per FASES sense enviar correus reals ni necessitar login
OAuth. Fa servir el client de prova de Flask i monkeypatching dels enviaments.

Ús:
    python provar_aplicacio.py

Retorna codi de sortida 0 si totes les proves passen, 1 si alguna falla.
No modifica dades reals de l'usuari: fa snapshot i restaura l'estat i la
configuració, i usa un any/trimestre fictici (2099 / 9T) per a les proves de
fitxers.
"""

import io
import os
import re
import sys
import ast
import json
import shutil
import zipfile

# Sortida UTF-8 (igual que app.py) per evitar petar amb caràcters Unicode.
for _f in (sys.stdout, sys.stderr):
    try:
        _f.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ARREL = os.path.dirname(os.path.abspath(__file__))
os.chdir(ARREL)
sys.path.insert(0, ARREL)

# ── Comptadors i utilitats de report ─────────────────────────────────────────
_PASSADES = 0
_FALLADES = 0
_errors = []


def ok(nom):
    global _PASSADES
    _PASSADES += 1
    print(f"  [OK]   {nom}")


def fail(nom, detall=""):
    global _FALLADES
    _FALLADES += 1
    _errors.append((nom, detall))
    print(f"  [FAIL] {nom}  ->  {detall}")


def comprova(nom, condicio, detall=""):
    if condicio:
        ok(nom)
    else:
        fail(nom, detall or "condició falsa")


def fase(titol):
    print(f"\n=== {titol} ===")


# ═════════════════════════════════════════════════════════════════════════════
# FASE 1 — Sintaxi i integritat dels fitxers
# ═════════════════════════════════════════════════════════════════════════════
def fase_sintaxi():
    fase("FASE 1 — Sintaxi (Python, BOM, JavaScript)")

    # 1a. BOM a app.py
    raw = open("app.py", "rb").read()
    comprova("app.py sense BOM", raw[:3] != b"\xef\xbb\xbf",
             "app.py té un BOM al principi")

    # 1b. Python parseja
    fitxers_py = [
        "app.py",
        "src/services/gestor_service.py",
        "src/services/mdn_service.py",
        "src/services/outlook_service.py",
        "src/services/gmail_service.py",
        "src/services/estat_service.py",
    ]
    for f in fitxers_py:
        try:
            ast.parse(open(f, encoding="utf-8").read())
            ok(f"Python OK: {f}")
        except SyntaxError as e:
            fail(f"Python: {f}", str(e))

    # 1c. JavaScript del <script> valida amb node (si està disponible)
    try:
        from app import INTERFICIE_HTML
        blocs = re.findall(r"<script>(.+?)</script>", INTERFICIE_HTML, re.DOTALL)
        comprova("S'ha trobat el bloc <script>", len(blocs) > 0)
        js = blocs[-1] if blocs else ""
        ruta_js = os.path.join(ARREL, "_js_test_tmp.js")
        open(ruta_js, "w", encoding="utf-8").write(js)
        import subprocess
        try:
            r = subprocess.run(["node", "--check", ruta_js],
                               capture_output=True, text=True, timeout=30)
            comprova("JavaScript vàlid (node --check)", r.returncode == 0,
                     r.stderr.strip()[:300])
        except FileNotFoundError:
            print("  [skip] node no disponible: ometo la validació JS")
        finally:
            if os.path.exists(ruta_js):
                os.remove(ruta_js)
    except Exception as e:
        fail("Extracció/validació del JS", str(e))


# ═════════════════════════════════════════════════════════════════════════════
# FASE 2 — Gestió d'estat (xecs p/e/c) i persistència
# ═════════════════════════════════════════════════════════════════════════════
def fase_estat():
    fase("FASE 2 — Estat dels trimestres (xecs p/e/c)")
    from src.services import estat_service as es

    # Any fictici (2099) amb trimestre VÀLID (1T): el sistema d'estat només
    # admet 1T-4T, per això usem un any inexistent per no tocar dades reals.
    ANY, TRI = "2099", "1T"
    es.establir_flag(ANY, TRI, "p", True)
    es.establir_flag(ANY, TRI, "e", True)
    estat = es.obtenir_estat_any(ANY)
    comprova("Flag 'p' (descarregat) desat", estat.get(TRI, {}).get("p") is True,
             json.dumps(estat.get(TRI, {})))
    comprova("Flag 'e' (enviat) desat", estat.get(TRI, {}).get("e") is True)

    # Persistència: rellegim de disc.
    estat2 = es.obtenir_estat_any(ANY)
    comprova("Persistència de l'estat (rellegit de disc)",
             estat2.get(TRI, {}).get("e") is True)

    # Confirmació via marcar 'c'
    es.establir_flag(ANY, TRI, "c", True)
    estat3 = es.obtenir_estat_any(ANY)
    comprova("Flag 'c' (confirmat gestor) desat",
             estat3.get(TRI, {}).get("c") is True)


# ═════════════════════════════════════════════════════════════════════════════
# FASE 3 — Detecció de confirmacions (mdn_service)
# ═════════════════════════════════════════════════════════════════════════════
def fase_confirmacions():
    fase("FASE 3 — Detecció de confirmacions del gestor")
    from src.services import mdn_service as m

    comprova("Constant PREFIX_CONFIRMACIO = 'CONFIRMAT:'",
             m.PREFIX_CONFIRMACIO == "CONFIRMAT:")

    # Detecció del subjecte de confirmació (botó mailto)
    subj_conf = f"CONFIRMAT: {m.SUBJECTE_BASE} 2T / 2026"
    comprova("Detecta resposta 'CONFIRMAT: ...'", m._es_mdn(subj_conf), subj_conf)

    # Detecció amb prefix de resposta (RE:)
    comprova("Detecta 'RE: CONFIRMAT: ...'",
             m._es_mdn("RE: CONFIRMAT: " + m.SUBJECTE_BASE + " 1T / 2025"))

    # Compatibilitat amb MDN antic
    comprova("Detecta MDN antic 'Llegit: ...'",
             m._es_mdn("Llegit: " + m.SUBJECTE_BASE + " 3T / 2024"))

    # Extracció d'any i trimestre
    a, t = m._extreure_any_tri(subj_conf)
    comprova("Extreu any/trimestre correctes", (a, t) == ("2026", "2T"), f"{a}/{t}")

    a2, t2 = m._extreure_any_tri("CONFIRMAT: [Factures] Lot Documental 4T / 2023")
    comprova("Extreu 4T/2023", (a2, t2) == ("2023", "4T"), f"{a2}/{t2}")


# ═════════════════════════════════════════════════════════════════════════════
# FASE 4 — Construcció del correu (botó mailto, sense capçaleres MDN)
# ═════════════════════════════════════════════════════════════════════════════
def fase_correu():
    fase("FASE 4 — Construcció del correu al gestor")
    from src.services import gestor_service as g

    # Subjecte de confirmació
    subj = g._subjecte_confirmacio("2T", "2026")
    comprova("Subjecte de confirmació conté 'CONFIRMAT:'", "CONFIRMAT:" in subj, subj)

    # Enllaç mailto
    enllac = g._enllac_mailto("autonom@hotmail.com", "2T", "2026")
    comprova("Enllaç mailto correcte", enllac.startswith("mailto:autonom@hotmail.com?"),
             enllac[:60])
    comprova("Mailto inclou subjecte de confirmació codificat",
             "CONFIRMAT" in enllac and "subject=" in enllac)

    # Cos HTML amb botó
    html = g._construir_cos_html("2T", "2026", "autonom@hotmail.com")
    comprova("Cos HTML conté el botó 'Confirmar recepció'", "Confirmar recepci" in html)
    comprova("Cos HTML conté un enllaç mailto", "mailto:autonom@hotmail.com" in html)

    # Cos HTML sense remitent: no peta i no posa botó
    html_sense = g._construir_cos_html("2T", "2026", "")
    comprova("Cos HTML sense remitent no inclou mailto", "mailto:" not in html_sense)

    # ── Verifiquem que el payload d'Outlook NO porta capçaleres MDN ──────────
    import src.config.outlook_auth as oa
    capturat = {}

    class _RespFake:
        ok = True
        status_code = 202
        text = ""
        def json(self_inner):  # noqa
            return {}

    def _post_fake(url, headers=None, json=None, timeout=None):
        capturat["body"] = json
        return _RespFake()

    orig_token = getattr(oa, "obtenir_token_outlook", None)
    orig_email = getattr(oa, "obtenir_email_connectat", None)
    oa.obtenir_token_outlook = lambda: "fake-token"
    oa.obtenir_email_connectat = lambda: "autonom@hotmail.com"

    # Creem un ZIP de prova temporal
    tmp_zip = os.path.join(ARREL, "_zip_test_tmp.zip")
    with zipfile.ZipFile(tmp_zip, "w") as z:
        z.writestr("dummy.pdf", b"%PDF-1.4 test")

    import requests as _req
    orig_req_post = _req.post
    _req.post = _post_fake
    try:
        res = g._enviar_via_outlook(tmp_zip, "test.zip", "2T", "2026", "gestor@x.cat")
        body = capturat.get("body", {})
        msg = body.get("message", {})
        comprova("Outlook: NO inclou 'internetMessageHeaders'",
                 "internetMessageHeaders" not in msg,
                 str(list(msg.keys())))
        comprova("Outlook: cos és HTML amb botó",
                 msg.get("body", {}).get("contentType") == "HTML"
                 and "Confirmar recepci" in msg.get("body", {}).get("content", ""))
        comprova("Outlook: porta l'adjunt ZIP",
                 len(msg.get("attachments", [])) == 1)
    except Exception as e:
        fail("Enviament Outlook (simulat)", str(e))
    finally:
        _req.post = orig_req_post
        if orig_token:
            oa.obtenir_token_outlook = orig_token
        if orig_email:
            oa.obtenir_email_connectat = orig_email
        if os.path.exists(tmp_zip):
            os.remove(tmp_zip)


# ═════════════════════════════════════════════════════════════════════════════
# FASE 5 — Empaquetat del lot (ZIP a partir de PDFs reals al disc)
# ═════════════════════════════════════════════════════════════════════════════
def fase_empaquetat():
    fase("FASE 5 — Empaquetat del lot de factures (ZIP)")
    from src.services import gestor_service as g

    ANY, TRI = "2099", "9T"
    dir_att = os.path.join(ARREL, "storage", "attachments", ANY, TRI)
    os.makedirs(dir_att, exist_ok=True)
    # Creem 3 PDFs ficticis
    for i in range(3):
        with open(os.path.join(dir_att, f"factura_{i}.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 contingut de prova " + str(i).encode())

    # Monkeypatch de l'enviament per NO enviar res de veritat.
    orig_send = g.enviar_correu_amb_zip
    g.enviar_correu_amb_zip = lambda *a, **k: {
        "success": True, "exit": True,
        "message": "enviament simulat", "missatge": "enviament simulat",
        "subjecte_enviat": g._construir_subjecte(TRI, ANY),
    }
    try:
        res = g.preparar_i_enviar_lot(ANY, TRI, "correu", correu_gestor="gestor@x.cat")
        comprova("preparar_i_enviar_lot retorna èxit", res.get("exit") is True,
                 json.dumps(res))
        # Verifiquem que el ZIP s'ha creat amb 3 PDFs
        ruta_zip = os.path.join(ARREL, "storage", "exports",
                                f"Factures_{ANY}_{TRI}.zip")
        comprova("S'ha creat el ZIP del lot", os.path.exists(ruta_zip))
        if os.path.exists(ruta_zip):
            with zipfile.ZipFile(ruta_zip) as z:
                comprova("El ZIP conté 3 PDFs", len(z.namelist()) == 3,
                         str(z.namelist()))
    finally:
        g.enviar_correu_amb_zip = orig_send
        # Neteja del període fictici
        shutil.rmtree(os.path.join(ARREL, "storage", "attachments", ANY),
                      ignore_errors=True)
        ruta_zip = os.path.join(ARREL, "storage", "exports",
                                f"Factures_{ANY}_{TRI}.zip")
        if os.path.exists(ruta_zip):
            os.remove(ruta_zip)


# ═════════════════════════════════════════════════════════════════════════════
# FASE 6 — Endpoints HTTP (client de prova de Flask, sense servidor)
# ═════════════════════════════════════════════════════════════════════════════
def fase_endpoints():
    fase("FASE 6 — Endpoints HTTP (Flask test client)")
    import app as appmod
    client = appmod.app.test_client()

    # 6a. Pàgina principal
    r = client.get("/")
    comprova("GET / retorna 200", r.status_code == 200, str(r.status_code))
    comprova("La pàgina conté el branding SmartInvoice",
             b"SmartInvoice" in r.data or b"Synth" in r.data)

    # 6b. Estat del compte
    r = client.get("/api/compte")
    comprova("GET /api/compte retorna JSON amb 'connectat'",
             r.is_json and "connectat" in r.get_json())

    # 6c. Comptador de PDFs (període inexistent -> 0)
    r = client.get("/api/comptar-pdfs?any=2099&trimestre=9T")
    comprova("GET /api/comptar-pdfs retorna total=0 per període buit",
             r.is_json and r.get_json().get("total") == 0)

    # 6d. Configuració
    r = client.get("/api/configuracio")
    comprova("GET /api/configuracio retorna JSON", r.is_json)

    # 6e. Proveïdors: alta, llistat i baixa
    nom_test = "ZZZ_Proveidor_Test_Auto"
    r = client.post("/api/proveidors", json={
        "nom": nom_test,
        "email_remitent": "test-auto@example.com",
        "metode_deteccio": "A",
    })
    creat_ok = r.status_code in (200, 201)
    comprova("POST /api/proveidors crea proveïdor", creat_ok, str(r.status_code))
    nou_id = None
    if creat_ok and r.is_json:
        nou_id = r.get_json().get("id")

    r = client.get("/api/proveidors")
    llista = r.get_json() if r.is_json else []
    comprova("GET /api/proveidors inclou el de prova",
             any(p.get("nom") == nom_test for p in llista))

    if nou_id is not None:
        r = client.delete(f"/api/proveidors/{nou_id}")
        comprova("DELETE /api/proveidors elimina el de prova",
                 r.status_code == 200, str(r.status_code))

    # 6f. Estat via API (POST flag + confirmar-lot) sobre any fictici 2099/1T
    r = client.post("/api/estat", json={
        "any": "2099", "trimestre": "1T", "tipus": "e", "valor": True})
    comprova("POST /api/estat marca flag", r.is_json and r.get_json().get("success"))

    r = client.post("/api/estat/confirmar-lot", json={"any": "2099", "trimestre": "1T"})
    comprova("POST /api/estat/confirmar-lot OK", r.is_json and r.get_json().get("success"))


# ═════════════════════════════════════════════════════════════════════════════
def main():
    print("====================================================")
    print(" PROVES EXHAUSTIVES — Synthétix SmartInvoice")
    print("====================================================")

    # Snapshot global del fitxer d'estat per no alterar mai dades reals.
    ruta_estat = os.path.join(ARREL, "storage", "estat_trimestres.json")
    backup_estat = open(ruta_estat, "rb").read() if os.path.exists(ruta_estat) else None

    fases = [
        fase_sintaxi,
        fase_estat,
        fase_confirmacions,
        fase_correu,
        fase_empaquetat,
        fase_endpoints,
    ]
    for f in fases:
        try:
            f()
        except Exception as e:
            import traceback
            fail(f"FASE {f.__name__} ha llançat excepció", str(e))
            traceback.print_exc()

    # Restaurem el fitxer d'estat real exactament com estava.
    if backup_estat is not None:
        open(ruta_estat, "wb").write(backup_estat)
        print("\n[info] Fitxer d'estat real restaurat (cap dada modificada).")
    elif os.path.exists(ruta_estat):
        # No existia abans: eliminem l'any fictici 2099 que hagin pogut crear les proves.
        try:
            dades = json.loads(open(ruta_estat, encoding="utf-8").read())
            for compte in dades.get("_comptes", {}).values():
                compte.pop("2099", None)
            open(ruta_estat, "w", encoding="utf-8").write(
                json.dumps(dades, ensure_ascii=False, indent=4))
        except Exception:
            pass

    print("\n====================================================")
    print(f" RESULTAT: {_PASSADES} OK, {_FALLADES} FALLADES")
    print("====================================================")
    if _FALLADES:
        print("\nDetall de les fallades:")
        for nom, detall in _errors:
            print(f"  - {nom}: {detall}")
    return 0 if _FALLADES == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
