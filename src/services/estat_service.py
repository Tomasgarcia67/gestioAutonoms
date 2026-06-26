"""
estat_service.py — Estat trimestral per compte de correu.

Estructura JSON:
{
  "_meta": {"compte_actiu": "user@gmail.com"},
  "_comptes": {
    "user@gmail.com": {
      "2026": {
        "1T": {"p":true,"e":true,"c":false,"missatges":[],"confirmats":[],"sent_subject":""}
      }
    },
    "_legacy": { ... dades migrades del format antic ... }
  }
}

Flags per trimestre:
  p  → processat/descarregat
  e  → enviat al gestor
  c  → confirmat pel gestor (MDN)
"""

import os
import json

_BASE_DIR = os.environ.get(
    'SMARTINVOICE_BASE_DIR',
    os.path.join(os.path.dirname(__file__), "..", "..")
)
ESTAT_FILE = os.path.join(_BASE_DIR, "storage", "estat_trimestres.json")

_TRIMESTRES = ("1T", "2T", "3T", "4T")


# ─── Helpers interns ─────────────────────────────────────────────────────────

def _trimestre_buit():
    return {"p": False, "e": False, "c": False,
            "missatges": [], "confirmats": [], "sent_subject": ""}


def _any_buit():
    return {t: _trimestre_buit() for t in _TRIMESTRES}


def _normalitzar_trimestre(src):
    if not isinstance(src, dict):
        src = {}
    msgs = src.get("missatges", [])
    if isinstance(msgs, dict):
        msgs = list(msgs.keys())
    conf = src.get("confirmats", [])
    if isinstance(conf, dict):
        conf = list(conf.keys())
    return {
        "p": bool(src.get("p", False)),
        "e": bool(src.get("e", False)),
        "c": bool(src.get("c", False)),
        "missatges":  list(msgs),
        "confirmats": list(conf),
        "sent_subject": src.get("sent_subject", ""),
    }


def _normalitzar_any(trims):
    resultat = {}
    for t in _TRIMESTRES:
        src = trims.get(t, {}) if isinstance(trims, dict) else {}
        resultat[t] = _normalitzar_trimestre(src)
    return resultat


def _obtenir_compte():
    try:
        from src.services.mail_service import obtenir_email_connectat
        email = obtenir_email_connectat()
        return email or "_sense_compte"
    except Exception:
        return "_sense_compte"


# ─── Migració de formats antics ───────────────────────────────────────────────

def _migrar_format(data):
    """
    Converteix qualsevol format antic al format per compte.
    Gestiona tres casos:
      A) Format completament antic: claus numèriques d'any a l'arrel
      B) Format mixt: _comptes ja existeix però hi ha TAMBÉ claus numèriques a l'arrel
      C) Format intermedi: claus @email directament a l'arrel
    """
    if not isinstance(data, dict):
        return {"_meta": {"compte_actiu": None}, "_comptes": {}}

    numeric_keys = [k for k in data if str(k).isdigit()]

    # ── Cas B: format mixt (la migració anterior va ser parcial) ─────────────
    if "_comptes" in data and numeric_keys:
        nous = {k: v for k, v in data.items() if not str(k).isdigit()}
        legacy = nous["_comptes"].setdefault("_legacy", {})
        for any_k in numeric_keys:
            any_str = str(any_k)
            if any_str not in legacy:
                legacy[any_str] = _normalitzar_any(data[any_k])
        return nous

    # ── Cas A: format completament antic ─────────────────────────────────────
    if numeric_keys and "_comptes" not in data:
        compte = data.get("_meta", {}).get("compte_actiu") or "_legacy"
        nous = {"_meta": {"compte_actiu": compte}, "_comptes": {compte: {}}}
        for any_k in numeric_keys:
            nous["_comptes"][compte][str(any_k)] = _normalitzar_any(data[any_k])
        return nous

    # ── Cas C: format intermedi (@email keys a l'arrel) ──────────────────────
    if any("@" in str(k) for k in data if k != "_meta"):
        compte_actiu = data.get("_meta", {}).get("compte_actiu")
        nous = {"_meta": {"compte_actiu": compte_actiu}, "_comptes": {}}
        for k, v in data.items():
            if k != "_meta" and isinstance(v, dict):
                nous["_comptes"][k] = v
        return nous

    # Format correcte
    return data


# ─── IO ───────────────────────────────────────────────────────────────────────

def _carregar():
    if not os.path.exists(ESTAT_FILE):
        return {"_meta": {"compte_actiu": None}, "_comptes": {}}
    try:
        with open(ESTAT_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return {"_meta": {"compte_actiu": None}, "_comptes": {}}
    return _migrar_format(data)


def _desar(data):
    os.makedirs(os.path.dirname(ESTAT_FILE), exist_ok=True)
    with open(ESTAT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


# ─── API pública ─────────────────────────────────────────────────────────────

def _assegurar_trimestre(data, compte, any_sel, tri):
    data.setdefault("_comptes", {})
    data["_comptes"].setdefault(compte, {})
    data["_comptes"][compte].setdefault(str(any_sel), _any_buit())
    if tri not in data["_comptes"][compte][str(any_sel)]:
        data["_comptes"][compte][str(any_sel)][tri] = _trimestre_buit()
    return data["_comptes"][compte][str(any_sel)][tri]


def obtenir_estat_any(any_sel, compte=None):
    """
    Retorna l'estat dels 4 trimestres d'un any per al compte actiu.

    Estratègia de fusió:
    - Si el compte actual té dades per a l'any → les usa com a base
    - Si _legacy també té dades → aplica OR per als flags p/e/c
      (garanteix que la migració del format antic no perdi xecs)
    - Si el compte no té dades → usa _legacy directament
    """
    data = _carregar()
    compte = compte or data.get("_meta", {}).get("compte_actiu") or _obtenir_compte()
    any_str = str(any_sel)
    comptes = data.get("_comptes", {})

    estat_compte = comptes.get(compte, {}).get(any_str)
    estat_legacy  = comptes.get("_legacy", {}).get(any_str) if compte != "_legacy" else None

    # Cas simple: un sol origen
    if estat_compte is None and estat_legacy is None:
        return _any_buit()
    if estat_compte is None:
        return _normalitzar_any(estat_legacy)
    if estat_legacy is None:
        return _normalitzar_any(estat_compte)

    # Fusió: OR per flags, preferim les llistes del compte actiu si no estan buides
    resultat = {}
    for tri in _TRIMESTRES:
        c = estat_compte.get(tri, {}) if isinstance(estat_compte, dict) else {}
        l = estat_legacy.get(tri, {})  if isinstance(estat_legacy, dict) else {}
        msgs = list(c.get("missatges", [])) or list(l.get("missatges", []))
        conf = list(c.get("confirmats", [])) or list(l.get("confirmats", []))
        resultat[tri] = {
            "p":           bool(c.get("p") or l.get("p")),
            "e":           bool(c.get("e") or l.get("e")),
            "c":           bool(c.get("c") or l.get("c")),
            "missatges":   msgs,
            "confirmats":  conf,
            "sent_subject": c.get("sent_subject") or l.get("sent_subject") or "",
        }
    return resultat


def establir_flag(any_sel, tri, tipus, valor, compte=None):
    """Canvia p, e o c d'un trimestre per al compte actiu."""
    if tipus not in ("p", "e", "c"):
        raise ValueError(f"Tipus d'estat no vàlid: {tipus}")

    data = _carregar()
    compte = compte or _obtenir_compte()
    data.setdefault("_meta", {})["compte_actiu"] = compte

    tri_estat = _assegurar_trimestre(data, compte, any_sel, tri)
    tri_estat[tipus] = bool(valor)

    if tipus == "c" and valor:
        tri_estat["confirmats"] = list(dict.fromkeys(tri_estat.get("missatges", [])))
    elif tipus == "c" and not valor:
        tri_estat["confirmats"] = []

    _desar(data)
    return True


def desar_sent_subject(any_sel, tri, subject, compte=None):
    """Desa el subjecte del correu enviat al gestor per poder identificar l'MDN."""
    data = _carregar()
    compte = compte or _obtenir_compte()
    tri_estat = _assegurar_trimestre(data, compte, any_sel, tri)
    tri_estat["sent_subject"] = subject
    _desar(data)


def obtenir_sent_subject(any_sel, tri, compte=None):
    estat = obtenir_estat_any(any_sel, compte).get(tri, _trimestre_buit())
    return estat.get("sent_subject", "")


def missatge_ja_processat(any_sel, tri, missatge_id, compte=None):
    estat = obtenir_estat_any(any_sel, compte).get(tri, _trimestre_buit())
    return missatge_id in estat.get("missatges", [])


def missatge_confirmat(any_sel, tri, missatge_id, compte=None):
    estat = obtenir_estat_any(any_sel, compte).get(tri, _trimestre_buit())
    return missatge_id in estat.get("confirmats", [])


def registrar_missatge(any_sel, tri, missatge_id, compte=None):
    data = _carregar()
    compte = compte or _obtenir_compte()
    data.setdefault("_meta", {})["compte_actiu"] = compte
    tri_estat = _assegurar_trimestre(data, compte, any_sel, tri)
    if missatge_id not in tri_estat["missatges"]:
        tri_estat["missatges"].append(missatge_id)
    tri_estat["p"] = True
    _desar(data)


def confirmar_missatge(any_sel, tri, missatge_id, valor=True, compte=None):
    data = _carregar()
    compte = compte or _obtenir_compte()
    tri_estat = _assegurar_trimestre(data, compte, any_sel, tri)
    if valor and missatge_id not in tri_estat["confirmats"]:
        tri_estat["confirmats"].append(missatge_id)
    elif not valor and missatge_id in tri_estat["confirmats"]:
        tri_estat["confirmats"].remove(missatge_id)
    total = len(tri_estat["missatges"])
    conf = len(tri_estat["confirmats"])
    tri_estat["c"] = conf > 0 and conf >= total if total > 0 else conf > 0
    _desar(data)


def te_arxius_trimestre(any_sel, tri):
    ruta = os.path.join(_BASE_DIR, "storage", "attachments", str(any_sel), str(tri))
    if not os.path.exists(ruta):
        return False
    return any(f.lower().endswith(".pdf") for f in os.listdir(ruta))


def actualitzar_compte_actiu(email):
    data = _carregar()
    anterior = data.get("_meta", {}).get("compte_actiu")
    nou = email or "_sense_compte"
    data.setdefault("_meta", {})["compte_actiu"] = nou
    data.setdefault("_comptes", {}).setdefault(nou, {})
    _desar(data)
    return anterior, nou


def reiniciar_estat_compte(compte=None):
    """Esborra tot l'estat del compte (xecs i registre de missatges)."""
    data = _carregar()
    compte = compte or _obtenir_compte()
    if "_comptes" in data and compte in data["_comptes"]:
        del data["_comptes"][compte]
    _desar(data)
