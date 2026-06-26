"""
scheduler_service.py — Pilot automàtic de SmartInvoice.

Calcula el dia d'execució per a cada trimestre:
    últim dia del trimestre - dies_abans (configurable, per defecte 4)

    1T: 31 març   → executa el 27 març (amb 4 dies de marge)
    2T: 30 juny   → executa el 26 juny
    3T: 30 set    → executa el 26 set
    4T: 31 des    → executa el 27 des

A l'hora configurada (per defecte 08:00), el planificador:
    1. Busca totes les factures del trimestre actual
    2. Les descarrega i classifica
    3. Les envia al gestor pel mètode configurat (correu / api)
    4. Marca els xecs de trimestre a l'estat
"""

import os
import json
import logging
from datetime import date, datetime
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

log = logging.getLogger("smartinvoice.scheduler")

_scheduler = None


def _ultim_dia_trimestre(trimestre: int, any: int) -> date:
    if trimestre == 1:   return date(any, 3, 31)
    elif trimestre == 2: return date(any, 6, 30)
    elif trimestre == 3: return date(any, 9, 30)
    else:                return date(any, 12, 31)


def _trimestre_actual() -> tuple:
    """Retorna (trimestre: int, any: int) d'avui."""
    avui = date.today()
    mes = avui.month
    if mes <= 3:   return 1, avui.year
    elif mes <= 6: return 2, avui.year
    elif mes <= 9: return 3, avui.year
    else:          return 4, avui.year


def _dates_trimestre(trimestre: int, any: int) -> tuple:
    """Retorna (data_inici, data_fi) en format YYYY-MM-DD."""
    inicis = {1: f"{any}-01-01", 2: f"{any}-04-01", 3: f"{any}-07-01", 4: f"{any}-10-01"}
    fins   = {1: f"{any}-03-31", 2: f"{any}-06-30", 3: f"{any}-09-30", 4: f"{any}-12-31"}
    return inicis[trimestre], fins[trimestre]


def _executar_pilot():
    """Executa el flux complet: buscar → descarregar → enviar."""
    from src.config.config_service import llegir_config
    from src.services.mail_service import buscar_correus_factura, descarregar_pdf_adjunt
    from src.services.database_service import obtenir_proveidors
    from src.services.gestor_service import preparar_i_enviar_lot

    cfg = llegir_config()
    trimestre, any_actual = _trimestre_actual()
    trim_str = f"{trimestre}T"
    any_str  = str(any_actual)
    data_inici, data_fi = _dates_trimestre(trimestre, any_actual)

    log.info(f"[Pilot] Iniciant execució automàtica per {trim_str}/{any_str}")

    try:
        # 1. Buscar factures
        proveidors = obtenir_proveidors()
        factures = buscar_correus_factura(
            data_inici=data_inici,
            data_fi=data_fi,
            filtre_correus=proveidors
        )
        log.info(f"[Pilot] {len(factures)} factures trobades")

        # 2. Descarregar totes
        descarregades = 0
        for f in factures:
            resultat = descarregar_pdf_adjunt(f['id'])
            if resultat.get('exit'):
                descarregades += 1

        log.info(f"[Pilot] {descarregades}/{len(factures)} factures descarregades")

        # 3. Marcar trimestre com a processat
        _marcar_estat(any_str, trim_str, 'p', True)

        # 4. Enviar al gestor
        metode = cfg.get("metode_enviament", "correu")
        correu_gestor = cfg.get("correu_gestor", "")
        resultat_env = preparar_i_enviar_lot(any_str, trim_str, metode, correu_gestor=correu_gestor)
        if resultat_env.get("success"):
            _marcar_estat(any_str, trim_str, 'e', True)
            log.info(f"[Pilot] Enviament completat: {resultat_env.get('message')}")
        else:
            log.error(f"[Pilot] Error en l'enviament: {resultat_env.get('error')}")

    except Exception as e:
        log.error(f"[Pilot] Error inesperat: {e}")


def _marcar_estat(any_folder, trimestre, tipus, valor):
    """Desa l'estat del trimestre (delegat a estat_service)."""
    from src.services.estat_service import establir_flag
    establir_flag(any_folder, trimestre, tipus, valor)


def calcular_propers_dies_execucio(dies_abans: int = 4) -> list:
    """Retorna els 4 dies d'execució de l'any actual com a dates."""
    any_actual = date.today().year
    resultat = []
    for t in [1, 2, 3, 4]:
        ultim = _ultim_dia_trimestre(t, any_actual)
        dia_exec = ultim.replace(day=max(1, ultim.day - dies_abans))
        resultat.append({
            "trimestre": f"{t}T",
            "dia_execucio": dia_exec.strftime("%d/%m/%Y"),
            "ultim_dia": ultim.strftime("%d/%m/%Y"),
        })
    return resultat


def iniciar_scheduler(app=None):
    """Crea i arrenca el planificador. Cridar des de app.py en arrencar."""
    global _scheduler
    if _scheduler and _scheduler.running:
        return _scheduler

    from src.config.config_service import obtenir_pilot
    cfg_pilot = obtenir_pilot()

    _scheduler = BackgroundScheduler(timezone="Europe/Madrid")

    if cfg_pilot["actiu"]:
        _reprogramar_tasques(cfg_pilot)

    _scheduler.start()
    log.info("[Scheduler] Planificador iniciat")
    return _scheduler


def reprogramar(nova_config: dict = None):
    """Actualitza les tasques al vol quan l'usuari canvia la configuració."""
    global _scheduler
    if not _scheduler:
        return

    from src.config.config_service import obtenir_pilot
    cfg = nova_config or obtenir_pilot()

    # Esborrem totes les tasques anteriors
    _scheduler.remove_all_jobs()

    if cfg.get("actiu"):
        _reprogramar_tasques(cfg)
        log.info(f"[Scheduler] Reprogramat: {dies_str(cfg)}")
    else:
        log.info("[Scheduler] Pilot automàtic desactivat")


def _reprogramar_tasques(cfg: dict):
    """Afegeix les 4 tasques anuals al scheduler."""
    dies_abans = int(cfg.get("dies_abans", 4))
    hora = cfg.get("hora", "08:00")
    hora_h, hora_m = map(int, hora.split(":"))
    any_actual = date.today().year

    for t in [1, 2, 3, 4]:
        ultim = _ultim_dia_trimestre(t, any_actual)
        dia_exec = max(1, ultim.day - dies_abans)

        _scheduler.add_job(
            _executar_pilot,
            trigger=CronTrigger(
                month=ultim.month,
                day=dia_exec,
                hour=hora_h,
                minute=hora_m,
                timezone="Europe/Madrid"
            ),
            id=f"pilot_{t}T",
            replace_existing=True,
            name=f"Pilot automàtic {t}T"
        )
        log.info(f"[Scheduler] Programat {t}T: dia {dia_exec}/{ultim.month} a {hora}")


def dies_str(cfg):
    return f"dies_abans={cfg.get('dies_abans',4)}, hora={cfg.get('hora','08:00')}"


def aturar_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
