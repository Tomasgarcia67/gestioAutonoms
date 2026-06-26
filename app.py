import sys as _sys
# Windows usa cp1252 a la consola per defecte: qualsevol print() amb caràcters
# Unicode (→, ✅, accents...) peta amb 'charmap codec'. Forcem UTF-8 a la sortida
# perquè els logs de descàrrega no tombin mai el procés.
for _flux in (_sys.stdout, _sys.stderr):
    try:
        _flux.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from flask import Flask, render_template_string, jsonify, request, send_from_directory
from src.services.mail_service import (
    buscar_correus_factura, descarregar_pdf_adjunt,
    obtenir_email_connectat, desconnectar_compte, connectar_compte,
    obtenir_proveidor, desar_proveidor
)
from src.services.database_service import inicialitzar_db, obtenir_proveidors, afegir_proveidor, eliminar_proveidor
from src.services.gestor_service import preparar_i_enviar_lot
from src.services.mdn_service import buscar_mdn
from src.services.estat_service import (
    obtenir_estat_any, establir_flag, registrar_missatge, missatge_ja_processat,
    missatge_confirmat, confirmar_missatge, te_arxius_trimestre,
    actualitzar_compte_actiu, reiniciar_estat_compte, desar_sent_subject,
)

# Imports opcionals — fallen de forma silenciosa si les dependències no estan instal·lades
try:
    from src.config.config_service import llegir_config, desar_config
    _CONFIG_OK = True
except ImportError as e:
    print(f"[!] config_service no disponible: {e}")
    _CONFIG_OK = False
    def llegir_config(): return {"navegador": "default", "pilot_automatic": False, "dies_abans_trimestre": 4, "hora_execucio": "08:00", "metode_enviament": "correu"}
    def desar_config(d): pass

try:
    from src.services.scheduler_service import iniciar_scheduler, reprogramar, calcular_propers_dies_execucio, aturar_scheduler
    _SCHEDULER_OK = True
except ImportError as e:
    print(f"[!] scheduler_service no disponible (pip install apscheduler): {e}")
    _SCHEDULER_OK = False
    def iniciar_scheduler(app=None): pass
    def reprogramar(): pass
    def calcular_propers_dies_execucio(dies=4): return []
    def aturar_scheduler(): pass
app = Flask(__name__)

# Executem la creació de la base de dades només engegar l'aplicació
inicialitzar_db()

# Arranquem el planificador automàtic en segon pla
iniciar_scheduler(app)

INTERFICIE_HTML = """
<!DOCTYPE html>
<html lang="ca">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Synthétix Systems — Gestió de Factures</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
    <style>
        * { font-family: 'Inter', system-ui, sans-serif; }

        /* ── Fons amb xarxa de punts estil Synthétix ── */
        body {
            background-color: #f0f4f8;
            background-image:
                radial-gradient(circle, rgba(14,165,233,0.18) 1px, transparent 1px),
                radial-gradient(circle at 80% 20%, rgba(2,132,199,0.04) 0%, transparent 55%),
                radial-gradient(circle at 20% 80%, rgba(56,189,248,0.05) 0%, transparent 55%);
            background-size: 28px 28px, 100% 100%, 100% 100%;
        }

        /* ── Targetes estil Synthétix ── */
        .sx-card {
            background: rgba(255,255,255,0.96);
            border: 1px solid rgba(14,165,233,0.14);
            box-shadow: 0 2px 16px rgba(2,132,199,0.07), 0 1px 3px rgba(0,0,0,0.04);
            border-radius: 1rem;
        }
        .sx-card-sm {
            background: rgba(255,255,255,0.96);
            border: 1px solid rgba(14,165,233,0.14);
            box-shadow: 0 1px 8px rgba(2,132,199,0.05);
            border-radius: 0.75rem;
        }

        /* ── Botó primari amb gradient Synthétix ── */
        .sx-btn {
            background: linear-gradient(135deg, #38bdf8 0%, #0284c7 60%, #075985 100%);
            color: white; font-weight: 700; border: none;
            transition: filter 0.15s, transform 0.1s;
        }
        .sx-btn:hover  { filter: brightness(1.08); }
        .sx-btn:active { transform: scale(0.98); }

        /* ── Insígnia ── */
        .sx-badge-blue   { background:#eff6ff; color:#1d4ed8; border:1px solid #bfdbfe; }
        .sx-badge-green  { background:#f0fdf4; color:#16a34a; border:1px solid #bbf7d0; }
        .sx-badge-amber  { background:#fffbeb; color:#b45309; border:1px solid #fde68a; }
        .sx-badge-rose   { background:#fff1f2; color:#be123c; border:1px solid #fecdd3; }
        .sx-badge-violet { background:#f5f3ff; color:#7c3aed; border:1px solid #ddd6fe; }

        /* ── Icones de check als botons de trimestre ── */
        .check-legend { font-size: 9px; color: #64748b; }

        /* ── Animació de scan ── */
        @keyframes scan-pulse { 0%,100%{opacity:.6} 50%{opacity:1} }
        .sx-scanning { animation: scan-pulse 1.2s ease-in-out infinite; }
    </style>
</head>
<body class="text-slate-800 antialiased min-h-screen">

    <header class="bg-white/95 backdrop-blur-md sticky top-0 z-50" style="border-bottom:1px solid rgba(14,165,233,0.15);box-shadow:0 2px 12px rgba(2,132,199,0.07)">
        <div class="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
            <div class="flex items-center space-x-3">
                <img src="/assets/synthetix-logo.png" alt="Synthétix" class="h-10 w-auto object-contain"
                     onerror="this.style.display='none';this.nextElementSibling.style.display='flex'">
                <div class="hidden items-center justify-center h-10 w-10 rounded-xl sx-btn shadow-md text-white text-lg">
                    <i class="fa-solid fa-hexagon-nodes"></i>
                </div>
                <div>
                    <h1 class="text-sm font-black text-slate-900 tracking-[0.08em] uppercase">Synthétix <span class="font-semibold text-sky-600">Systems</span></h1>
                    <p class="text-[9px] text-slate-400 font-semibold tracking-[0.3em] uppercase">Smart Invoice · Gestió Trimestral</p>
                </div>
            </div>
            
            <nav class="flex space-x-1 p-1 rounded-xl" style="background:rgba(240,244,248,0.8);border:1px solid rgba(14,165,233,0.12)">
                <button onclick="canviarPestanya('bustia')" id="tab-bustia" class="px-4 py-1.5 text-xs font-bold rounded-lg bg-white text-sky-600 transition-all flex items-center space-x-1.5" style="box-shadow:0 1px 4px rgba(2,132,199,0.12)">
                    <i class="fa-solid fa-envelope-open-text"></i>
                    <span>Bústia</span>
                </button>
                <button onclick="canviarPestanya('proveidors')" id="tab-proveidors" class="px-4 py-1.5 text-xs font-bold rounded-lg text-slate-500 hover:text-sky-600 hover:bg-white/70 transition-all flex items-center space-x-1.5">
                    <i class="fa-solid fa-address-book"></i>
                    <span>Proveïdors</span>
                </button>
                <button onclick="canviarPestanya('compte')" id="tab-compte" class="px-4 py-1.5 text-xs font-bold rounded-lg text-slate-500 hover:text-sky-600 hover:bg-white/70 transition-all flex items-center space-x-1.5">
                    <i class="fa-solid fa-user-gear"></i>
                    <span>Compte</span>
                </button>
                <button onclick="canviarPestanya('configuracio')" id="tab-configuracio" class="px-4 py-1.5 text-xs font-bold rounded-lg text-slate-500 hover:text-sky-600 hover:bg-white/70 transition-all flex items-center space-x-1.5">
                    <i class="fa-solid fa-sliders"></i>
                    <span>Config</span>
                </button>
            </nav>

            <div id="badge-compte" class="flex items-center gap-1.5 bg-slate-100 text-slate-500 px-3 py-1.5 rounded-full text-xs font-semibold border border-slate-200">
                <span class="w-2 h-2 rounded-full bg-slate-400"></span>
                <span id="badge-compte-text">Comprovant...</span>
            </div>
        </div>
    </header>

    <main class="max-w-7xl mx-auto px-6 py-8">
        
        <div id="seccio-bustia" class="space-y-6">
            <div class="grid grid-cols-1 md:grid-cols-3 gap-6">
                <div class="p-6 sx-card flex items-center justify-between">
                    <div>
                        <p class="text-sm font-medium text-slate-400 uppercase tracking-wider">Documents Localitzats</p>
                        <h3 class="text-3xl font-black text-slate-900 mt-1" id="count-factures">0</h3>
                    </div>
                    <div class="bg-sky-50 text-sky-500 p-4 rounded-xl border border-sky-100"><i class="fa-solid fa-folder-tree text-2xl"></i></div>
                </div>
                <div class="p-6 sx-card flex items-center justify-between">
                    <div>
                        <p class="text-sm font-medium text-slate-500">Destí de Descàrrega</p>
                        <h3 class="text-xs font-mono text-slate-600 mt-2 bg-slate-100 p-2 rounded border border-slate-200 break-all">
                            storage/attachments/<span id="lbl-any">2026</span>/<span id="lbl-trimestre">Mural</span>/
                    </h3>
                    </div>
                </div>
                <div class="p-5 sx-card flex flex-col gap-2">
                    <p class="text-xs font-semibold text-slate-400 uppercase tracking-wider">Accions Trimestrals</p>
                    <button onclick="processarTotElTrimestre()" id="btn-processar-tot"
                        class="w-full sx-btn text-sm font-bold py-2.5 px-4 rounded-xl flex items-center justify-center gap-2">
                        <i class="fa-solid fa-cloud-arrow-down"></i>
                        <span>Descarregar i Classificar Tot</span>
                    </button>
                    <button onclick="obrirModalGestor()"
                        class="w-full bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-bold py-2.5 px-4 rounded-xl transition-colors flex items-center justify-center gap-2">
                        <i class="fa-solid fa-paper-plane"></i>
                        <span>Enviar PDFs al Gestor</span>
                    </button>
                    <button onclick="comprovarConfirmacionsMDN()" id="btn-mdn"
                        class="w-full bg-violet-600 hover:bg-violet-700 text-white text-sm font-bold py-2.5 px-4 rounded-xl transition-colors flex items-center justify-center gap-2"
                        title="Comprova si el gestor ha obert el correu (MDN)">
                        <i class="fa-solid fa-handshake"></i>
                        <span>Comprovar Confirmació Gestor</span>
                    </button>
                </div>
            </div>

            <div class="sx-card overflow-hidden">
                <div class="p-5 flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4" style="border-bottom:1px solid rgba(14,165,233,0.1);background:rgba(248,252,255,0.8)">
                    <div>
                        <h2 class="text-xl font-bold text-slate-900">Bústia de Factures</h2>
                        <p class="text-sm text-slate-500">Selecciona l'any i el trimestre de treball.</p>
                    </div>
                    
                    <div class="flex flex-wrap items-center gap-4">
                        <div class="flex items-center space-x-2 bg-white px-3 py-1.5 rounded-xl border border-slate-200 shadow-sm">
                            <label class="text-[10px] font-bold text-slate-400 uppercase">Any:</label>
                            <select id="selector-any" onchange="actualitzarAnySeleccionat()" class="text-sm font-bold text-slate-700 bg-transparent outline-none cursor-pointer">
                            </select>
                        </div>

                       
                        <div class="flex flex-col gap-1">
                        <div class="flex items-center bg-slate-100/80 p-1 rounded-xl border border-sky-100 space-x-1 shadow-inner">
                            <button onclick="fixarTrimestre(1, this)" class="btn-trimestre px-2 py-1.5 text-xs font-bold rounded-lg text-slate-600 hover:bg-white hover:text-sky-600 hover:shadow-sm transition-all" title="1er Trimestre">
                            1T <i id="check-1T-p" class="fa-solid fa-circle-check text-slate-300 ml-0.5" title="Descarregat"></i> <i id="check-1T-e" class="fa-solid fa-paper-plane text-slate-300 ml-0.5" title="Enviat"></i> <i id="check-1T-c" class="fa-solid fa-handshake text-slate-300 ml-0.5" title="Confirmat pel gestor"></i>
                            </button>
    <button onclick="fixarTrimestre(2, this)" class="btn-trimestre px-2 py-1.5 text-xs font-bold rounded-lg text-slate-600 hover:bg-white hover:text-sky-600 hover:shadow-sm transition-all">
        2T <i id="check-2T-p" class="fa-solid fa-circle-check text-slate-300 ml-0.5"></i> <i id="check-2T-e" class="fa-solid fa-paper-plane text-slate-300 ml-0.5"></i> <i id="check-2T-c" class="fa-solid fa-handshake text-slate-300 ml-0.5"></i>
    </button>
    <button onclick="fixarTrimestre(3, this)" class="btn-trimestre px-2 py-1.5 text-xs font-bold rounded-lg text-slate-600 hover:bg-white hover:text-sky-600 hover:shadow-sm transition-all">
        3T <i id="check-3T-p" class="fa-solid fa-circle-check text-slate-300 ml-0.5"></i> <i id="check-3T-e" class="fa-solid fa-paper-plane text-slate-300 ml-0.5"></i> <i id="check-3T-c" class="fa-solid fa-handshake text-slate-300 ml-0.5"></i>
    </button>
    <button onclick="fixarTrimestre(4, this)" class="btn-trimestre px-2 py-1.5 text-xs font-bold rounded-lg text-slate-600 hover:bg-white hover:text-sky-600 hover:shadow-sm transition-all">
        4T <i id="check-4T-p" class="fa-solid fa-circle-check text-slate-300 ml-0.5"></i> <i id="check-4T-e" class="fa-solid fa-paper-plane text-slate-300 ml-0.5"></i> <i id="check-4T-c" class="fa-solid fa-handshake text-slate-300 ml-0.5"></i>
    </button>
</div>
                        <p class="check-legend px-1"><i class="fa-solid fa-circle-check text-emerald-500"></i> descarregat · <i class="fa-solid fa-paper-plane text-blue-500"></i> enviat · <i class="fa-solid fa-handshake text-violet-500"></i> confirmat gestor</p>
                        </div>

                        <div class="flex items-center gap-3 bg-white p-2 rounded-xl border border-slate-200 shadow-sm">
                            <div class="flex items-center space-x-1.5">
                                <label class="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Des de:</label>
                                <input type="date" id="data-inici" class="border border-slate-200 rounded-lg px-2 py-1 text-sm font-medium text-slate-700 focus:outline-none">
                            </div>
                            <div class="flex items-center space-x-1.5">
                                <label class="text-[10px] font-bold text-slate-400 uppercase tracking-wider">Fins a:</label>
                                <input type="date" id="data-fi" class="border border-slate-200 rounded-lg px-2 py-1 text-sm font-medium text-slate-700 focus:outline-none">
                            </div>
                            <button onclick="escanejarFactures()" id="btn-scan" class="bg-sky-600 hover:bg-sky-700 text-white font-semibold px-4 py-1.5 rounded-lg transition-all flex items-center space-x-1.5 text-sm">
                                <i class="fa-solid fa-magnifying-glass" id="scan-icon"></i>
                                <span id="btn-text">Buscar</span>
                            </button>
                        </div>
                    </div>
                </div>

                <div class="overflow-x-auto">
                    <table class="w-full text-left border-collapse">
                        <thead>
                            <tr class="bg-slate-50 text-slate-500 text-xs font-semibold uppercase tracking-wider border-b border-slate-200">
                                <th class="py-4 px-6">Emissor / Proveïdor</th>
                                <th class="py-4 px-6">Assumpte del Correu</th>
                                <th class="py-4 px-6">Data Recepció</th>
                                <th class="py-4 px-6 text-center">Estat</th>
                                <th class="py-4 px-6 text-right">Accions</th>
                            </tr>
                        </thead>
                        <tbody id="taula-cos" class="divide-y divide-slate-100 text-sm font-medium text-slate-700">
                            <tr>
                                <td colspan="5" class="py-12 text-center text-slate-400 font-normal">
                                    <i class="fa-solid fa-hourglass text-3xl mb-2 block text-slate-300"></i>
                                    Selecciona un any i trimestre de dalt per carregar la bústia.
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
        </div>

        <div id="seccio-proveidors" class="hidden grid grid-cols-1 lg:grid-cols-3 gap-8">
            
            <div class="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm h-max space-y-4">
                <div>
                    <h3 class="text-lg font-bold text-slate-900">Nou Proveïdor</h3>
                    <p class="text-xs text-slate-500">Afegeix proveïdors per controlar l'escaneig.</p>
                </div>
                
                <div>
                    <label class="block text-xs font-bold text-slate-500 uppercase mb-1">Nom Comercial:</label>
                    <input type="text" id="prov-nom" placeholder="Ex: Endesa, Vodafone..." class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm text-slate-800 focus:outline-none focus:border-sky-500 bg-slate-50 focus:bg-white transition-all">
                </div>
                
                <div>
                    <label class="block text-xs font-bold text-slate-500 uppercase mb-1">Adreça de Correu o Domini:</label>
                    <input type="text" id="prov-correu" placeholder="Ex: @vodafone.es o facturas@endesa.es" class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm text-slate-800 focus:outline-none focus:border-sky-500 bg-slate-50 focus:bg-white transition-all">
                    <p class="text-[10px] text-slate-400 mt-1">Consell: Pots posar el domini complet amb un @ davant per agafar qualsevol bústia de la seva empresa.</p>
                </div>

                <div>
                    <label class="block text-xs font-bold text-slate-500 uppercase mb-1">Tipus de Factura / Descàrrega:</label>
                    <select id="prov-tipus" class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm text-slate-700 focus:outline-none focus:border-sky-500 bg-slate-50 focus:bg-white cursor-pointer">
                        <option value="PDF_ADJUNT" selected>A) Ve adjunta en PDF de sèrie</option>
                        <option value="ENLLAÇ_DIRECTE">B) Ve com a enllaç de descàrrega directe (Sense contrasenya)</option>
                        <option value="LOGIN_WEB">C) Requereix entrar a la seva Web / Àrea de client</option>
                    </select>
                </div>

                <button onclick="executarGuardarProveidor()" class="w-full bg-sky-600 hover:bg-sky-700 text-white font-bold py-2.5 rounded-xl transition-all flex items-center justify-center space-x-2 shadow-md shadow-sky-100">
                    <i class="fa-solid fa-plus"></i>
                    <span>Guardar Proveïdor</span>
                </button>
            </div>

            <div class="lg:col-span-2 bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
                <div class="p-6 border-b border-slate-200">
                    <h3 class="text-lg font-bold text-slate-900">Proveïdors Homologats</h3>
                    <p class="text-xs text-slate-500">Només es processaran factures d'aquesta llista.</p>
                </div>
                
                <div class="overflow-x-auto">
                    <table class="w-full text-left border-collapse">
                        <thead>
                            <tr class="bg-slate-50 text-slate-500 text-xs font-semibold uppercase tracking-wider border-b border-slate-200">
                                <th class="py-4 px-6">Nom</th>
                                <th class="py-4 px-6">Correu / Domini</th>
                                <th class="py-4 px-6">Mètode</th>
                                <th class="py-4 px-6 text-center">Acció</th>
                            </tr>
                        </thead>
                        <tbody id="taula-proveidors-cos" class="divide-y divide-slate-100 text-sm font-medium text-slate-700">
                            </tbody>
                    </table>
                </div>
            </div>
        </div>

        <div id="seccio-compte" class="hidden max-w-2xl space-y-6">

            <!-- Selector de proveïdor -->
            <div class="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                <div>
                    <h3 class="text-lg font-bold text-slate-900">Proveïdor de correu</h3>
                    <p class="text-xs text-slate-500">Tria quin tipus de bústia vols inspeccionar. Canviar de proveïdor tancarà la sessió actual.</p>
                </div>
                <div class="flex gap-3">
                    <button onclick="seleccionarProveidor('gmail')" id="btn-prov-gmail"
                        class="flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl border-2 font-bold text-sm transition-all border-sky-500 bg-sky-50 text-sky-700">
                        <i class="fa-brands fa-google"></i> Gmail
                    </button>
                    <button onclick="seleccionarProveidor('outlook')" id="btn-prov-outlook"
                        class="flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl border-2 font-bold text-sm transition-all border-slate-200 bg-white text-slate-500 hover:border-blue-400 hover:text-blue-600">
                        <i class="fa-brands fa-microsoft"></i> Outlook / Hotmail
                    </button>
                </div>
                <p id="nota-outlook" class="hidden text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg p-3">
                    <i class="fa-solid fa-circle-info mr-1"></i>
                    Per a Outlook cal registrar una app a <strong>portal.azure.com</strong> i afegir <code>OUTLOOK_CLIENT_ID</code> al fitxer <code>.env</code>.
                </p>
            </div>

            <!-- Compte connectat -->
            <div class="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-5">
                <div>
                    <h3 class="text-lg font-bold text-slate-900">Compte connectat</h3>
                    <p class="text-xs text-slate-500">L'aplicació inspecciona la bústia d'aquest compte.</p>
                </div>
                <div class="bg-slate-50 border border-slate-200 rounded-xl p-4 flex items-center justify-between">
                    <div class="flex items-center space-x-3">
                        <div class="bg-white p-2.5 rounded-lg border border-slate-200">
                            <i id="compte-icona-prov" class="fa-brands fa-google text-lg text-slate-500"></i>
                        </div>
                        <div>
                            <p class="text-[10px] font-bold text-slate-400 uppercase">Compte actual</p>
                            <p id="compte-email-actual" class="text-sm font-bold text-slate-800">Comprovant...</p>
                        </div>
                    </div>
                </div>
                <div class="flex flex-wrap gap-3">
                    <button onclick="executarConnectarCompte()" id="btn-connectar-compte"
                        class="bg-sky-600 hover:bg-sky-700 text-white text-sm font-bold py-2.5 px-4 rounded-xl transition-all flex items-center space-x-2 shadow-md shadow-sky-100">
                        <i class="fa-solid fa-right-to-bracket"></i>
                        <span>Connectar / Canviar de compte</span>
                    </button>
                    <button onclick="executarDesconnectarCompte()" id="btn-desconnectar-compte"
                        class="bg-rose-50 hover:bg-rose-100 text-rose-600 text-sm font-bold py-2.5 px-4 rounded-xl transition-all flex items-center space-x-2 border border-rose-200">
                        <i class="fa-solid fa-right-from-bracket"></i>
                        <span>Desconnectar</span>
                    </button>
                </div>
                <div id="connexio-estat-caixa" class="hidden mt-4 p-4 rounded-xl bg-sky-50 border border-sky-200 flex items-center justify-between gap-3">
                    <div class="flex items-center gap-3 text-sm text-sky-800">
                        <i class="fa-solid fa-spinner animate-spin"></i>
                        <span id="connexio-estat-text">Esperant que completis el login al navegador...</span>
                    </div>
                    <button onclick="cancellarConnexio()" id="btn-cancellar-connexio"
                        class="bg-white hover:bg-rose-50 text-rose-600 text-xs font-bold py-1.5 px-3 rounded-lg border border-rose-200 transition-all whitespace-nowrap">
                        Cancel·lar
                    </button>
                </div>
            </div>
        </div>
        <div id="seccio-configuracio" class="hidden max-w-2xl space-y-6">

            <!-- Navegador -->
            <div class="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-4">
                <div>
                    <h3 class="text-lg font-bold text-slate-900">Navegador per al login</h3>
                    <p class="text-xs text-slate-500">Quin navegador s'obre quan has de connectar un compte de Gmail o Outlook.</p>
                </div>
                <div class="grid grid-cols-2 gap-3" id="btns-navegador">
                    <button onclick="seleccionarNavegador('default')" id="nav-default" class="flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-sky-500 bg-sky-50 text-sky-700">
                        <i class="fa-solid fa-globe"></i> Per defecte del sistema
                    </button>
                    <button onclick="seleccionarNavegador('chrome')" id="nav-chrome" class="flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-slate-200 text-slate-600 hover:border-sky-300">
                        <i class="fa-brands fa-chrome"></i> Google Chrome
                    </button>
                    <button onclick="seleccionarNavegador('firefox')" id="nav-firefox" class="flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-slate-200 text-slate-600 hover:border-sky-300">
                        <i class="fa-brands fa-firefox-browser"></i> Mozilla Firefox
                    </button>
                    <button onclick="seleccionarNavegador('edge')" id="nav-edge" class="flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-slate-200 text-slate-600 hover:border-sky-300">
                        <i class="fa-brands fa-edge"></i> Microsoft Edge
                    </button>
                </div>
            </div>

            <!-- Pilot automàtic -->
            <div class="bg-white p-6 rounded-2xl border border-slate-200 shadow-sm space-y-5">
                <div class="flex items-center justify-between">
                    <div>
                        <h3 class="text-lg font-bold text-slate-900">Pilot automàtic</h3>
                        <p class="text-xs text-slate-500">Descarrega i envia les factures automàticament uns dies abans de cada fi de trimestre.</p>
                    </div>
                    <label class="relative inline-flex items-center cursor-pointer">
                        <input type="checkbox" id="toggle-pilot" class="sr-only peer" onchange="togglePilot(this.checked)">
                        <div class="w-11 h-6 bg-slate-200 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:rounded-full after:h-5 after:w-5 after:transition-all peer-checked:bg-sky-600"></div>
                    </label>
                </div>

                <div id="pilot-opcions" class="space-y-4 opacity-50 pointer-events-none">
                    <div class="grid grid-cols-2 gap-4">
                        <div>
                            <label class="text-xs font-bold text-slate-500 uppercase block mb-1">Dies abans del fi de trimestre</label>
                            <input type="number" id="pilot-dies" min="1" max="30" value="4"
                                class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm font-bold text-slate-700 focus:outline-none focus:border-sky-400">
                        </div>
                        <div>
                            <label class="text-xs font-bold text-slate-500 uppercase block mb-1">Hora d'execució</label>
                            <input type="time" id="pilot-hora" value="08:00"
                                class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm font-bold text-slate-700 focus:outline-none focus:border-sky-400">
                        </div>
                    </div>
                    <div>
                        <label class="text-xs font-bold text-slate-500 uppercase block mb-1">Mètode d'enviament al gestor</label>
                        <select id="pilot-metode" class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm font-bold text-slate-700 focus:outline-none focus:border-sky-400">
                            <option value="correu">Per correu electrònic</option>
                            <option value="api">Via API del gestor</option>
                        </select>
                    </div>
                    <div id="pilot-calendari" class="bg-slate-50 rounded-xl p-4 space-y-2">
                        <p class="text-xs font-bold text-slate-500 uppercase">Properes execucions automàtiques</p>
                        <div id="pilot-dies-llista" class="space-y-1 text-xs text-slate-600"></div>
                    </div>
                    <button onclick="desarConfigPilot()" class="bg-sky-600 hover:bg-sky-700 text-white font-bold text-sm px-4 py-2.5 rounded-xl transition-all shadow-md shadow-sky-100">
                        <i class="fa-solid fa-floppy-disk mr-2"></i>Desar configuració
                    </button>
                </div>
            </div>
        </div>
    </main>

    <div id="modal-gestor" class="fixed inset-0 bg-slate-900/40 backdrop-blur-sm z-50 flex items-center justify-center hidden">
        <div class="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-md w-full p-6">
            <div class="flex items-center justify-between border-b border-slate-100 pb-4 mb-4">
                <div class="flex items-center space-x-2.5 text-slate-900">
                    <i class="fa-solid fa-paper-plane text-emerald-600 text-lg"></i>
                    <h3 class="font-bold text-lg">Enviar tancament al Gestor</h3>
                </div>
                <button onclick="tancarModalGestor()" class="text-slate-400 hover:text-slate-600"><i class="fa-solid fa-xmark text-lg"></i></button>
            </div>
            
            <div class="mb-4 bg-slate-50 p-3 rounded-xl border border-slate-200 text-xs text-slate-600">
                <p><strong>Període actiu:</strong> Any <span id="modal-any" class="font-bold">2026</span> - Trimestre <span id="modal-tri" class="font-bold">Cap</span></p>
                <p class="mt-1">S'enviaran automàticament com a adjunts els fitxers d'aquest període.</p>
            </div>

          <div class="space-y-4">
                <div>
                    <label class="block text-xs font-bold text-slate-500 uppercase mb-1">Email del Gestor:</label>
                    <input type="email" id="email-gestor" placeholder="Ex: gestoria@empresa.com" class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm text-slate-800 focus:outline-none focus:border-sky-500 bg-slate-50 focus:bg-white transition-all">
                </div>
                <div>
                    <label class="block text-xs font-bold text-slate-500 uppercase mb-1">Mètode d'enviament:</label>
                    <select id="metode-gestor" class="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm text-slate-800 focus:outline-none focus:border-sky-500 bg-slate-50 focus:bg-white transition-all">
                        <option value="correu">📬 Enviar ZIP per Correu Adjunt</option>
                        <option value="api">⚡ Connexió directa via API</option>
                    </select>
                </div>
                
                <div class="flex items-center space-x-3 pt-2">
                    <button onclick="tancarModalGestor()" class="w-1/3 bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-sm py-2 rounded-xl transition-all">Cancel·lar</button>
                    <button onclick="marcarConfirmatGestor()" id="btn-confirmar-gestor" class="w-1/3 bg-violet-50 hover:bg-violet-100 text-violet-700 font-bold text-sm py-2 rounded-xl transition-all border border-violet-200 flex items-center justify-center gap-1">
                        <i class="fa-solid fa-handshake"></i> <span>Rebut</span>
                    </button>
                    <button onclick="enviarAlGestorExecutar()" id="btn-enviar-final" class="w-1/3 sx-btn text-white font-bold text-sm py-2 rounded-xl transition-all shadow-md flex items-center justify-center space-x-1">
                        <i class="fa-solid fa-check"></i> <span>Enviar</span>
                    </button>
                </div>
            </div>
       
        
          </div>
    </div>

  <script>
        let trimestreActiu = null;

        // --- NOU SISTEMA DE CHECKS ---
        function actualitzarXecsIndicadors() {
            const any = document.getElementById('selector-any').value;
            fetch(`/api/estat?any=${any}`)
                .then(res => res.json())
                .then(data => {
                    ["1T", "2T", "3T", "4T"].forEach(t => {
                        const pCheck = document.getElementById(`check-${t}-p`);
                        const eCheck = document.getElementById(`check-${t}-e`);
                        const cCheck = document.getElementById(`check-${t}-c`);
                        if (pCheck) pCheck.className = `fa-solid fa-circle-check ml-0.5 ${data[t]?.p ? 'text-emerald-500' : 'text-slate-300'}`;
                        if (eCheck) eCheck.className = `fa-solid fa-paper-plane ml-0.5 ${data[t]?.e ? 'text-blue-500' : 'text-slate-300'}`;
                        if (cCheck) cCheck.className = `fa-solid fa-handshake ml-0.5 ${data[t]?.c ? 'text-violet-500' : 'text-slate-300'}`;
                    });
                })
                .catch(err => console.log("Error carregant estats:", err));
        }

        function marcarEstatTrimestre(tri, tipus, valor) {
            const any = document.getElementById('selector-any').value;
            fetch(`/api/estat`, {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({any: any, trimestre: tri, tipus: tipus, valor: valor})
            })
            .then(() => actualitzarXecsIndicadors())
            .catch(err => console.log("Error guardant estat:", err));
        }

        // --- GESTIÓ DEL COMPTE DE CORREU CONNECTAT ---
        function pintarBadgeCompte(connectat, email) {
            const badge = document.getElementById('badge-compte');
            if (!badge) return;
            if (connectat) {
                badge.className = "flex items-center space-x-2 bg-emerald-50 text-emerald-700 px-3 py-1.5 rounded-full text-xs font-semibold border border-emerald-200";
                badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-emerald-500 animate-pulse mr-1"></span><span>${email}</span>`;
            } else {
                badge.className = "flex items-center space-x-2 bg-amber-50 text-amber-700 px-3 py-1.5 rounded-full text-xs font-semibold border border-amber-200";
                badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-amber-500 mr-1"></span><span>Sense compte connectat</span>`;
            }
        }

        function actualitzarBotonsProveidor(proveidor) {
            const btnGmail   = document.getElementById('btn-prov-gmail');
            const btnOutlook = document.getElementById('btn-prov-outlook');
            const notaOutlook = document.getElementById('nota-outlook');
            const icona = document.getElementById('compte-icona-prov');

            const actiu   = "flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl border-2 font-bold text-sm transition-all border-sky-500 bg-sky-50 text-sky-700";
            const inactiu = "flex-1 flex items-center justify-center gap-2 py-3 px-4 rounded-xl border-2 font-bold text-sm transition-all border-slate-200 bg-white text-slate-500 hover:border-blue-400 hover:text-blue-600";

            if (proveidor === 'outlook') {
                btnGmail.className = inactiu;
                btnOutlook.className = actiu.replace('indigo', 'blue');
                notaOutlook.classList.remove('hidden');
                if (icona) { icona.className = 'fa-brands fa-microsoft text-lg text-blue-500'; }
            } else {
                btnGmail.className = actiu;
                btnOutlook.className = inactiu;
                notaOutlook.classList.add('hidden');
                if (icona) { icona.className = 'fa-brands fa-google text-lg text-slate-500'; }
            }
        }

        function carregarEstatCompte() {
            const elEmail = document.getElementById('compte-email-actual');
            if (elEmail) elEmail.innerText = "Comprovant...";

            fetch(`/api/compte`)
                .then(res => res.json())
                .then(data => {
                    pintarBadgeCompte(data.connectat, data.email);
                    actualitzarBotonsProveidor(data.proveidor || 'gmail');
                    if (elEmail) elEmail.innerText = data.connectat ? data.email : "Cap compte connectat";
                })
                .catch(() => {
                    pintarBadgeCompte(false, null);
                    if (elEmail) elEmail.innerText = "Error comprovant l'estat";
                });
        }

        // --- Estat global del login (polling) ---
        let _pollConnexio = null;

        function _aturarPollConnexio() {
            if (_pollConnexio) { clearInterval(_pollConnexio); _pollConnexio = null; }
        }

        function _mostrarCaixaConnexio(mostrar, text) {
            const caixa = document.getElementById('connexio-estat-caixa');
            const txt = document.getElementById('connexio-estat-text');
            if (!caixa) return;
            if (mostrar) {
                if (text && txt) txt.innerText = text;
                caixa.classList.remove('hidden');
            } else {
                caixa.classList.add('hidden');
            }
        }

        function _setBotoConnectar(ocupat) {
            const btn = document.getElementById('btn-connectar-compte');
            if (!btn) return;
            btn.disabled = ocupat;
            btn.innerHTML = ocupat
                ? `<i class="fa-solid fa-spinner animate-spin"></i> <span>Connectant...</span>`
                : `<i class="fa-solid fa-right-to-bracket"></i> <span>Connectar / Canviar de compte</span>`;
        }

        function seleccionarProveidor(proveidor) {
            if (!confirm(`Canviaràs a ${proveidor === 'outlook' ? 'Outlook / Hotmail' : 'Gmail'}. La sessió actual es tancarà. Continuar?`)) return;
            // Per si hi havia un login a mig fer, l'aturem i netegem la UI.
            _aturarPollConnexio();
            _mostrarCaixaConnexio(false);
            _setBotoConnectar(false);
            fetch('/api/compte/proveidor', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ proveidor })
            })
            .then(res => res.json())
            .then(data => {
                if (data.success) {
                    actualitzarBotonsProveidor(proveidor);
                    const elEmail = document.getElementById('compte-email-actual');
                    if (elEmail) elEmail.innerText = "Cap compte connectat";
                    pintarBadgeCompte(false, null);
                    actualitzarXecsIndicadors();
                } else {
                    alert("Error: " + (data.error || 'desconegut'));
                }
            })
            .catch(() => alert("❌ Error de connexió amb el servidor."));
        }

        function executarConnectarCompte() {
            _aturarPollConnexio();
            _setBotoConnectar(true);
            _mostrarCaixaConnexio(true, "S'està obrint el navegador. Completa el login i torna aquí...");

            fetch(`/api/compte/connectar`, { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (!data.success) {
                        _finalitzarConnexioError(data.error || "No s'ha pogut iniciar el login.");
                        return;
                    }
                    // El login va en segon pla: consultem l'estat cada 2 segons.
                    _pollConnexio = setInterval(_comprovarEstatConnexio, 2000);
                })
                .catch(() => _finalitzarConnexioError("Error de connexió amb el servidor."));
        }

        function _comprovarEstatConnexio() {
            fetch('/api/compte/connexio-estat')
                .then(res => res.json())
                .then(data => {
                    if (data.estat === 'ok') {
                        _aturarPollConnexio();
                        _mostrarCaixaConnexio(false);
                        _setBotoConnectar(false);
                        carregarEstatCompte();
                        actualitzarXecsIndicadors();
                        // Sense alerta: actualitzem la UI directament
                    } else if (data.estat === 'error') {
                        _finalitzarConnexioError(data.error || "No s'ha pogut connectar.");
                    } else if (data.estat === 'idle') {
                        // S'ha cancel·lat des d'un altre lloc.
                        _aturarPollConnexio();
                        _mostrarCaixaConnexio(false);
                        _setBotoConnectar(false);
                    }
                    // si 'en_progres' seguim esperant
                })
                .catch(() => {/* reintentem al següent tick */});
        }

        function _finalitzarConnexioError(missatge) {
            _aturarPollConnexio();
            _mostrarCaixaConnexio(false);
            _setBotoConnectar(false);
            alert("❌ " + missatge);
        }

        function cancellarConnexio() {
            _aturarPollConnexio();
            fetch(`/api/compte/cancelar`, { method: 'POST' })
                .finally(() => {
                    _mostrarCaixaConnexio(false);
                    _setBotoConnectar(false);
                });
        }

        function executarDesconnectarCompte() {
            if (!confirm("Es tancarà la sessió guardada. Vols continuar?")) return;
            _aturarPollConnexio();
            _mostrarCaixaConnexio(false);
            _setBotoConnectar(false);
            fetch(`/api/compte/desconnectar`, { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (data.success) { carregarEstatCompte(); actualitzarXecsIndicadors(); }
                    else alert("❌ No s'ha pogut desconnectar: " + data.error);
                })
                .catch(() => alert("❌ Error de connexió amb el servidor."));
        }

        // --- CONTROL DE PESTANYES ---
        function canviarPestanya(pestanya) {
            const seccions = {
                bustia: document.getElementById('seccio-bustia'),
                proveidors: document.getElementById('seccio-proveidors'),
                compte: document.getElementById('seccio-compte'),
                configuracio: document.getElementById('seccio-configuracio'),
            };
            const tabs = {
                bustia: document.getElementById('tab-bustia'),
                proveidors: document.getElementById('tab-proveidors'),
                compte: document.getElementById('tab-compte'),
                configuracio: document.getElementById('tab-configuracio'),
            };

            const actiu  = "px-4 py-1.5 text-xs font-bold rounded-lg bg-white text-sky-600 transition-all flex items-center space-x-1.5";
            const inactiu = "px-4 py-1.5 text-xs font-bold rounded-lg text-slate-500 hover:text-sky-600 hover:bg-white/70 transition-all flex items-center space-x-1.5";

            Object.keys(seccions).forEach(key => {
                if (key === pestanya) {
                    seccions[key].classList.remove('hidden');
                    tabs[key].className = actiu;
                } else {
                    seccions[key].classList.add('hidden');
                    tabs[key].className = inactiu;
                }
            });

            if (pestanya === 'proveidors') carregarProveidors();
            if (pestanya === 'compte') carregarEstatCompte();
            if (pestanya === 'configuracio') carregarConfiguracio();
        }

        // --- CONFIGURACIÓ: NAVEGADOR I PILOT AUTOMÀTIC ---
        function carregarConfiguracio() {
            fetch('/api/configuracio')
                .then(r => r.json())
                .then(cfg => {
                    // Navegador
                    pintarNavegador(cfg.navegador || 'default');

                    // Pilot
                    const toggle = document.getElementById('toggle-pilot');
                    const opcions = document.getElementById('pilot-opcions');
                    toggle.checked = cfg.pilot_automatic || false;
                    opcions.className = toggle.checked
                        ? "space-y-4"
                        : "space-y-4 opacity-50 pointer-events-none";

                    document.getElementById('pilot-dies').value = cfg.dies_abans_trimestre || 4;
                    document.getElementById('pilot-hora').value = cfg.hora_execucio || '08:00';
                    document.getElementById('pilot-metode').value = cfg.metode_enviament || 'correu';

                    // Calendari d'execucions
                    const llista = document.getElementById('pilot-dies-llista');
                    llista.innerHTML = (cfg.propers_dies || []).map(d =>
                        `<div class="flex justify-between">
                            <span class="font-bold text-slate-700">${d.trimestre}</span>
                            <span>Execució: <strong>${d.dia_execucio}</strong></span>
                            <span class="text-slate-400">Fi: ${d.ultim_dia}</span>
                        </div>`
                    ).join('');
                });
        }

        function pintarNavegador(nav) {
            ['default','chrome','firefox','edge'].forEach(n => {
                const btn = document.getElementById('nav-' + n);
                if (!btn) return;
                btn.className = n === nav
                    ? "flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-sky-500 bg-sky-50 text-sky-700"
                    : "flex items-center gap-2 p-3 rounded-xl border-2 font-semibold text-sm transition-all border-slate-200 text-slate-600 hover:border-sky-300";
            });
        }

        function seleccionarNavegador(nav) {
            pintarNavegador(nav);
            fetch('/api/configuracio', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ navegador: nav })
            });
        }

        function togglePilot(actiu) {
            const opcions = document.getElementById('pilot-opcions');
            opcions.className = actiu
                ? "space-y-4"
                : "space-y-4 opacity-50 pointer-events-none";
        }

        function desarConfigPilot() {
            const dies = parseInt(document.getElementById('pilot-dies').value) || 4;
            const hora = document.getElementById('pilot-hora').value || '08:00';
            const metode = document.getElementById('pilot-metode').value;
            const actiu = document.getElementById('toggle-pilot').checked;

            fetch('/api/configuracio', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    pilot_automatic: actiu,
                    dies_abans_trimestre: dies,
                    hora_execucio: hora,
                    metode_enviament: metode,
                })
            })
            .then(r => r.json())
            .then(d => {
                if (d.success) {
                    carregarConfiguracio(); // recarrega per mostrar el calendari actualitzat
                    alert('✅ Configuració desada correctament.');
                } else {
                    alert('❌ Error: ' + d.error);
                }
            });
        }

        // --- LÒGICA DE PROVEÏDORS ---
        function carregarProveidors() {
            const tbody = document.getElementById('taula-proveidors-cos');
            tbody.innerHTML = `<tr><td colspan="4" class="py-8 text-center text-slate-400"><i class="fa-solid fa-sync animate-spin mr-2"></i>Llegint Base de Dades...</td></tr>`;

            fetch(`/api/proveidors`)
                .then(res => res.json())
                .then(data => {
                    tbody.innerHTML = "";
                    if(data.length === 0) {
                        tbody.innerHTML = `<tr><td colspan="4" class="py-8 text-center text-slate-400 font-normal"><i class="fa-solid fa-address-card text-2xl mb-1 block"></i>Encara no has afegit cap proveïdor.</td></tr>`;
                        return;
                    }
                    data.forEach(p => {
                        let badgeMetode = "";
                        if(p.metode_deteccio === "PDF_ADJUNT") badgeMetode = '<span class="bg-sky-50 text-sky-700 border border-sky-200 text-xs px-2 py-0.5 rounded-md font-semibold">A) PDF Adjunt</span>';
                        if(p.metode_deteccio === "ENLLAÇ_DIRECTE") badgeMetode = '<span class="bg-amber-50 text-amber-700 border border-amber-200 text-xs px-2 py-0.5 rounded-md font-semibold">B) Enllaç web</span>';
                        if(p.metode_deteccio === "LOGIN_WEB") badgeMetode = '<span class="bg-rose-50 text-rose-700 border border-rose-200 text-xs px-2 py-0.5 rounded-md font-semibold">C) Login Web</span>';

                        tbody.innerHTML += `
                            <tr class="hover:bg-slate-50/50 transition-colors">
                                <td class="py-4 px-6 font-bold text-slate-900">${p.nom}</td>
                                <td class="py-4 px-6 text-slate-500 font-mono text-xs">${p.email_remitent}</td>
                                <td class="py-4 px-6">${badgeMetode}</td>
                                <td class="py-4 px-6 text-center">
                                    <button onclick="executarEliminarProveidor(${p.id}, this)" class="text-slate-400 hover:text-rose-600 p-1.5 rounded-lg hover:bg-rose-50 transition-all">
                                        <i class="fa-solid fa-trash-can"></i>
                                    </button>
                                </td>
                            </tr>
                        `;
                    });
                })
                .catch(() => alert("Error connectant amb la base de dades."));
        }

        function executarGuardarProveidor() {
            const nom = document.getElementById('prov-nom').value.trim();
            const correu = document.getElementById('prov-correu').value.trim();
            const tipus = document.getElementById('prov-tipus').value;

            if(!nom || !correu) {
                alert("Has d'omplir el nom i l'adreça de correu o domini.");
                return;
            }

            fetch(`/api/proveidors`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ nom: nom, email_remitent: correu, metode_deteccio: tipus })
            })
            .then(res => res.json().then(data => ({ ok: res.ok, data })))
            .then(({ ok, data }) => {
                if(ok) {
                    document.getElementById('prov-nom').value = "";
                    document.getElementById('prov-correu').value = "";
                    carregarProveidors();
                } else {
                    alert(data.error || "Error al guardar el proveïdor.");
                }
            });
        }

        function executarEliminarProveidor(id, boto) {
            if(!confirm("Estàs segur que vols eliminar aquest proveïdor?")) return;

            fetch(`/api/proveidors/${id}`, { method: 'DELETE' })
                .then(res => {
                    if(res.ok) {
                        boto.closest('tr').remove();
                    } else {
                        alert("No s'ha pogut eliminar.");
                    }
                });
        }

        // --- LÒGICA BÚSTIA TRIMESTRAL ---
        function actualitzarAnySeleccionat() {
            const any = document.getElementById('selector-any').value;
            document.getElementById('lbl-any').innerText = any;
            document.getElementById('modal-any').innerText = any;
            actualitzarXecsIndicadors();
            
            if (trimestreActiu) {
                const botons = document.querySelectorAll('.btn-trimestre');
                botons.forEach(b => {
                    if(b.innerHTML.includes(trimestreActiu + "T")) b.click();
                });
            }
        }

        function fixarTrimestre(trimestre, boto) {
            trimestreActiu = trimestre;
            actualitzarXecsIndicadors();
            
            const anySeleccionat = document.getElementById('selector-any').value;
            const iniciInput = document.getElementById('data-inici');
            const fiInput = document.getElementById('data-fi');
            
            document.querySelectorAll('.btn-trimestre').forEach(b => {
                b.className = "btn-trimestre px-3 py-1.5 text-xs font-bold rounded-lg text-slate-600 hover:bg-white hover:text-sky-600 hover:shadow-sm transition-all";
            });
            boto.className = "btn-trimestre px-3 py-1.5 text-xs font-bold rounded-lg bg-sky-600 text-white shadow-sm transition-all";

            if (trimestre == 1) { iniciInput.value = anySeleccionat + "-01-01"; fiInput.value = anySeleccionat + "-03-31"; }
            if (trimestre == 2) { iniciInput.value = anySeleccionat + "-04-01"; fiInput.value = anySeleccionat + "-06-30"; }
            if (trimestre == 3) { iniciInput.value = anySeleccionat + "-07-01"; fiInput.value = anySeleccionat + "-09-30"; }
            if (trimestre == 4) { iniciInput.value = anySeleccionat + "-10-01"; fiInput.value = anySeleccionat + "-12-31"; }
            
            document.getElementById('lbl-trimestre').innerText = trimestre + "T";
            document.getElementById('modal-tri').innerText = trimestre + "T";
            
            escanejarFactures();
        }

        // Actualitza el comptador "Documents Localitzats" amb els PDFs reals al disc.
        function actualitzarComptadorPDF() {
            const countElem = document.getElementById('count-factures');
            if (!countElem) return;
            const any = document.getElementById('selector-any').value;
            const tri = trimestreActiu ? trimestreActiu + 'T' : '';
            if (!tri) { countElem.innerText = '0'; return; }
            fetch(`/api/comptar-pdfs?any=${any}&trimestre=${tri}`)
                .then(r => r.json())
                .then(d => { countElem.innerText = d.total; })
                .catch(() => {});
        }

  function escanejarFactures() {
            const tbody = document.getElementById('taula-cos');
            const inici = document.getElementById('data-inici').value;
            const fi = document.getElementById('data-fi').value;
            const btn = document.getElementById('btn-scan');

            // Posem l'animació al botó només si existeix, sense trencar res
            let textOriginal = "";
            if (btn) {
                textOriginal = btn.innerHTML;
                btn.disabled = true;
                btn.innerHTML = `<i class="fa-solid fa-sync animate-spin mr-1"></i> Buscant...`;
            }

            // Avisem a la taula que estem buscant
            tbody.innerHTML = `<tr><td colspan="5" class="py-12 text-center text-slate-400 font-normal"><i class="fa-solid fa-sync animate-spin text-3xl mb-2 block"></i>Buscant correus...</td></tr>`;

            return fetch(`/api/buscar?inici=${inici}&fi=${fi}&any=${document.getElementById('selector-any').value}&trimestre=${trimestreActiu ? trimestreActiu + 'T' : ''}`)
                .then(response => response.json())
                .then(data => {
                    tbody.innerHTML = "";

                    // "Documents Localitzats" reflecteix els PDFs realment desats al disc.
                    actualitzarComptadorPDF();

                    if (data.length === 0) {
                        tbody.innerHTML = `<tr><td colspan="5" class="py-12 text-center text-slate-400 font-normal"><i class="fa-solid fa-folder-open text-3xl mb-2 block"></i>No s'ha localitzat cap factura per aquest trimestre.</td></tr>`;
                    } else {
                        data.forEach(factura => {
                            let badge = '<span class="bg-amber-50 text-amber-700 px-2.5 py-1 rounded-md text-xs font-semibold border border-amber-200">Pendent</span>';
                            let btnAccio = `<button onclick="processarFactura('` + factura.id + `', this)" class="bg-sky-50 text-sky-600 hover:bg-sky-600 hover:text-white font-semibold text-xs px-3 py-1.5 rounded-lg border border-sky-100 transition-all flex items-center space-x-1 ml-auto"><span>Processar</span> <i class="fa-solid fa-arrow-down text-[10px]"></i></button>`;
                            if (factura.confirmat) {
                                badge = '<span class="bg-violet-50 text-violet-700 px-2.5 py-1 rounded-md text-xs font-semibold border border-violet-200 flex items-center w-max gap-1"><i class="fa-solid fa-handshake"></i> Confirmat gestor</span>';
                                btnAccio = `<button onclick="toggleConfirmacio('` + factura.id + `', this)" class="bg-violet-50 text-violet-600 font-semibold text-xs px-3 py-1.5 rounded-lg border border-violet-100 ml-auto"><i class="fa-solid fa-handshake mr-1"></i> Confirmat</button>`;
                            } else if (factura.ja_processat) {
                                badge = '<span class="bg-emerald-50 text-emerald-700 px-2.5 py-1 rounded-md text-xs font-semibold border border-emerald-100 flex items-center w-max gap-1"><i class="fa-solid fa-folder-check"></i> Ja descarregat</span>';
                                btnAccio = `<button onclick="toggleConfirmacio('` + factura.id + `', this, true)" class="bg-violet-50 text-violet-600 hover:bg-violet-100 font-semibold text-xs px-2 py-1 rounded-lg border border-violet-100 ml-auto" title="Marcar com confirmat pel gestor"><i class="fa-solid fa-handshake"></i></button>`;
                            }
                            tbody.innerHTML += `
                                <tr class="hover:bg-slate-50/70 transition-colors border-b border-slate-100 last:border-0" data-id="` + factura.id + `">
                                    <td class="py-4 px-6 font-semibold text-slate-900">` + factura.emissor + `</td>
                                    <td class="py-4 px-6 text-slate-500 font-normal">` + factura.assumpte + `</td>
                                    <td class="py-4 px-6 text-slate-500">` + factura.data.substring(0,16) + `</td>
                                    <td class="py-4 px-6 text-center">` + badge + `</td>
                                    <td class="py-4 px-6 text-right">` + btnAccio + `</td>
                                </tr>
                            `;
                        });
                    }
                })
                .catch(() => {
                    tbody.innerHTML = `<tr><td colspan="5" class="py-12 text-center text-rose-500 font-normal"><i class="fa-solid fa-triangle-exclamation text-3xl mb-2 block"></i>Error de connexió al buscar les factures.</td></tr>`;
                })
                .finally(() => {
                    if (btn) {
                        btn.disabled = false;
                        btn.innerHTML = textOriginal;
                    }
                });
        }

        // --- CÀRREGA DE FACTURES 100% LÒGICA I SENSE BLOQUEJAR ---
        function processarFactura(id, boto) {
            boto.disabled = true;
            boto.innerHTML = `<i class="fa-solid fa-spinner animate-spin mr-1"></i> Classificant...`;
            
            return fetch(`/api/processar/${id}?any=${document.getElementById('selector-any').value}&trimestre=${trimestreActiu ? trimestreActiu + 'T' : ''}`)
                .then(response => {
                    if (!response.ok) {
                        return response.json().then(d => { throw new Error(d.missatge || "Error servidor"); });
                    }
                    return response.json();
                })
                .then(data => {
                    if (data.estat === "Error") throw new Error(data.missatge);
                    
                    const fila = boto.closest('tr');

                    if (data.estat === "EnllaçManual") {
                        // El proveïdor usa portal privat → mostrem els botons d'obertura manual
                        const urls = data.urls || [];
                        const botosManuals = urls.map((u, i) =>
                            `<a href="${u.url}" target="_blank"
                                class="bg-amber-50 text-amber-700 hover:bg-amber-100 font-semibold text-xs px-2.5 py-1.5 rounded-lg border border-amber-200 transition-all flex items-center gap-1">
                                <i class="fa-solid fa-arrow-up-right-from-square"></i>
                                ${u.text || 'Obrir factura ' + (i+1)}
                            </a>`
                        ).join("");
                        fila.cells[3].innerHTML = `<span class="bg-amber-50 text-amber-700 px-2 py-1 rounded-md text-xs font-semibold border border-amber-200 flex items-center w-max gap-1"><i class="fa-solid fa-link mr-1"></i> Enllaç Manual</span>`;
                        boto.className = "flex gap-1 flex-wrap ml-auto";
                        boto.innerHTML = botosManuals || `<span class="text-xs text-slate-400">Sense URLs</span>`;
                        boto.disabled = false;
                    } else {
                        // PDF descarregat correctament
                        fila.cells[3].innerHTML = `<span class="bg-emerald-50 text-emerald-700 px-2.5 py-1 rounded-md text-xs font-semibold border border-emerald-100 flex items-center justify-center w-max"><i class="fa-solid fa-folder-check mr-1"></i> Classificat</span>`;
                        boto.className = "bg-emerald-50 text-emerald-600 font-semibold text-xs px-3 py-1.5 rounded-lg border border-emerald-100 pointer-events-none ml-auto";
                        boto.innerHTML = `<i class="fa-solid fa-check mr-1"></i> Desat`;
                        actualitzarComptadorPDF();
                    }
                })
                .catch((err) => {
                    const fila = boto.closest('tr');
                    fila.cells[3].innerHTML = `<span class="bg-rose-50 text-rose-700 px-2.5 py-1 rounded-md text-xs font-semibold border border-rose-100 flex items-center justify-center w-max"><i class="fa-solid fa-triangle-exclamation mr-1"></i> Error</span>`;
                    boto.className = "bg-rose-50 text-rose-600 hover:bg-rose-600 hover:text-white font-semibold text-xs px-3 py-1.5 rounded-lg border border-rose-100 transition-all ml-auto";
                    boto.innerHTML = `<i class="fa-solid fa-rotate-right mr-1"></i> Reintentar`;
                    boto.disabled = false; 
                    boto.title = err.message;
                });
        }

        // --- GESTIÓ ENVIAMENT AL GESTOR ---
        function obrirModalGestor() {
            if(!trimestreActiu) {
                alert("Si us plau, selecciona primer quin trimestre vols enviar.");
                return;
            }
            fetch('/api/configuracio')
                .then(r => r.json())
                .then(cfg => {
                    const camp = document.getElementById('email-gestor');
                    if (camp && cfg.correu_gestor) camp.value = cfg.correu_gestor;
                })
                .catch(() => {});
            document.getElementById('modal-gestor').classList.remove('hidden');
        }

        function tancarModalGestor() {
            document.getElementById('modal-gestor').classList.add('hidden');
        }

        function enviarAlGestorExecutar() {
            const any = document.getElementById('selector-any') ? document.getElementById('selector-any').value : new Date().getFullYear();
            const trimestre = trimestreActiu ? trimestreActiu + "T" : "1T";
            const metode = document.getElementById('metode-gestor').value;
            const email_gestor = document.getElementById('email-gestor').value.trim();
            const btn = document.getElementById('btn-enviar-final');

            if (!email_gestor) {
                alert("Si us plau, introdueix l'email del gestor.");
                return;
            }

            btn.disabled = true;
            btn.innerHTML = `<i class="fa-solid fa-spinner animate-spin"></i> <span>Enviant...</span>`;

            fetch(`/api/enviar-gestor`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ any: any, trimestre: trimestre, metode: metode, email_gestor: email_gestor })
            })
            .then(response => response.json().then(data => ({ ok: response.ok, data })))
            .then(({ ok, data }) => {
                if (ok && data.success) {
                    fetch('/api/configuracio', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ correu_gestor: email_gestor })
                    }).catch(() => {});
                    alert("✅ Èxit: " + data.message);
                    tancarModalGestor();
                    marcarEstatTrimestre(trimestre, 'e', true);
                } else {
                    alert("❌ Error de processament intern: " + (data.error || data.message || "Error desconegut"));
                }
            })
            .catch(error => {
                alert("❌ Error crític de connexió amb el servidor.");
            })
            .finally(() => {
                btn.disabled = false;
                btn.innerHTML = `<i class="fa-solid fa-check"></i> <span>Enviar ara</span>`;
            });
        }

        // Escaneig silenciós de confirmacions en obrir l'app (sense alertes).
        // Així el xec 🤝 apareix sol si el gestor ja ha confirmat.
        function comprovarConfirmacionsSilenci() {
            fetch('/api/compte')
                .then(r => r.json())
                .then(c => {
                    if (!c.connectat) return;
                    return fetch('/api/comprovar-confirmacions', { method: 'POST' })
                        .then(r => r.json())
                        .then(() => actualitzarXecsIndicadors());
                })
                .catch(() => {});
        }

        // ── COMPROVACIÓ MANUAL DE CONFIRMACIONS (botó opcional) ─────────────
        function comprovarConfirmacionsMDN() {
            const btn = document.getElementById('btn-mdn');
            const origHTML = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = `<i class="fa-solid fa-spinner animate-spin"></i> <span>Cercant rebuts...</span>`;

            fetch('/api/comprovar-confirmacions', { method: 'POST' })
                .then(r => r.json())
                .then(d => {
                    actualitzarXecsIndicadors();
                    if (d.total > 0) {
                        const llista = d.marcats.map(m => `${m.trimestre}/${m.any}`).join(', ');
                        alert(`✅ ${d.total} confirmació(ns) trobada(es): ${llista}\\nEl xec 🤝 ja s'ha marcat automàticament.`);
                    } else {
                        alert('Cap confirmació del gestor trobada a la bústia.\\n\\nAixò pot ser perquè:\\n• El gestor encara no ha premut «Confirmar recepció»\\n• Encara no ha enviat la resposta\\n• La resposta ha anat a la carpeta de correu brossa');
                    }
                })
                .catch(() => alert('❌ Error de connexió.'))
                .finally(() => { btn.disabled = false; btn.innerHTML = origHTML; });
        }

        function marcarConfirmatGestor() {
            if (!trimestreActiu) return;
            const tri = trimestreActiu + "T";
            if (!confirm("Confirmes que el gestor ha rebut i validat el lot d'aquest trimestre?")) return;
            marcarEstatTrimestre(tri, 'c', true);
            fetch('/api/estat/confirmar-lot', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    any: document.getElementById('selector-any').value,
                    trimestre: tri
                })
            }).then(() => { tancarModalGestor(); escanejarFactures(); alert('✅ Marcat com a rebut pel gestor.'); });
        }

        function toggleConfirmacio(id, boto, valor) {
            const any = document.getElementById('selector-any').value;
            const tri = trimestreActiu ? trimestreActiu + "T" : "1T";
            fetch('/api/estat/confirmar-missatge', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({ any, trimestre: tri, missatge_id: id, valor: valor !== false })
            }).then(() => { escanejarFactures(); actualitzarXecsIndicadors(); });
        }

        // --- PROCESSAMENT DEL LOT (amb progrés gràfic per factura) ---
        async function processarTotElTrimestre() {
            if (!trimestreActiu) {
                alert("Selecciona primer un trimestre.");
                return;
            }
            const tri = trimestreActiu + "T";
            const btnTot = document.getElementById('btn-processar-tot');
            const restaurarBtn = () => {
                btnTot.disabled = false;
                btnTot.innerHTML = `<i class="fa-solid fa-cloud-arrow-down mr-2"></i> <span>Descarregar i Classificar Tot</span>`;
            };

            btnTot.disabled = true;
            btnTot.innerHTML = `<i class="fa-solid fa-spinner animate-spin mr-2"></i> Cercant factures...`;

            try {
                // 1) Cerquem i omplim la taula (mostra cada factura trobada).
                await escanejarFactures();

                // 2) Recollim les files encara pendents de descarregar.
                const filesPendents = Array.from(
                    document.querySelectorAll('#taula-cos tr[data-id]')
                ).filter(tr => {
                    const b = tr.querySelector('button[onclick^="processarFactura"]');
                    return !!b;
                });

                if (filesPendents.length === 0) {
                    // Cap nova: si ja hi ha PDFs al disc, oferim reenviar.
                    const any = document.getElementById('selector-any').value;
                    const resp = await fetch(`/api/comptar-pdfs?any=${any}&trimestre=${tri}`);
                    const cnt = (await resp.json()).total || 0;
                    if (cnt > 0) {
                        if (confirm(`No hi ha factures noves. Ja tens ${cnt} PDF(s) descarregat(s) en aquest trimestre.\\n\\nVols reenviar-los al gestor?`)) {
                            obrirModalGestor();
                        }
                    } else {
                        alert("No s'ha trobat cap factura nova per descarregar en aquest trimestre.");
                    }
                    return;
                }

                // 3) Processem cada factura una per una, amb progrés visible.
                let fets = 0;
                for (const tr of filesPendents) {
                    const boto = tr.querySelector('button[onclick^="processarFactura"]');
                    if (!boto) continue;
                    fets++;
                    btnTot.innerHTML = `<i class="fa-solid fa-spinner animate-spin mr-2"></i> Descarregant ${fets}/${filesPendents.length}...`;
                    const id = tr.getAttribute('data-id');
                    try { await processarFactura(id, boto); } catch (e) { /* la fila ja mostra l'error */ }
                }

                // 4) Marquem el trimestre com a descarregat i refresquem comptador/xecs.
                marcarEstatTrimestre(tri, 'p', true);
                actualitzarComptadorPDF();
                actualitzarXecsIndicadors();

                if (confirm(`✅ Procés acabat: ${fets} factura(es) processada(es).\\n\\nVols enviar-les al gestor ara?`)) {
                    obrirModalGestor();
                }
            } catch (e) {
                alert("❌ Error durant el procés: " + (e.message || e));
            } finally {
                restaurarBtn();
            }
        }

        // --- SELECTOR D'ANYS DINÀMIC ---
        function inicialitzarSelectorAnys() {
            const sel = document.getElementById('selector-any');
            if (!sel) return;
            const anyActual = new Date().getFullYear();
            const primerAny = 2020;
            const darrerAny = anyActual + 2;
            for (let a = darrerAny; a >= primerAny; a--) {
                const opt = document.createElement('option');
                opt.value = a;
                opt.textContent = a;
                if (a === anyActual) opt.selected = true;
                sel.appendChild(opt);
            }
        }

        // --- INICIALITZACIÓ EN CARREGAR LA PÀGINA ---
        // Així, en obrir (o recarregar) l'app, els xecs dels trimestres ja
        // processats/enviats surten marcats sense haver de clicar-los abans,
        // i la bombolla de dalt ja diu quin compte de Gmail hi ha connectat.
        document.addEventListener('DOMContentLoaded', () => {
            inicialitzarSelectorAnys();
            actualitzarXecsIndicadors();
            carregarEstatCompte();
            comprovarConfirmacionsSilenci();
        });
    </script>
</body>
</html>
"""

@app.route('/assets/<path:filename>')
def serve_assets(filename):
    return send_from_directory('assets', filename)

@app.route('/')
def home():
    return render_template_string(INTERFICIE_HTML)

@app.route('/api/buscar')
def api_buscar():
    data_inici = request.args.get('inici', '')
    data_fi = request.args.get('fi', '')
    any_sel = request.args.get('any', '')
    tri = request.args.get('trimestre', '')
    
    try:
        proveidors = obtenir_proveidors()
        
        if not proveidors:
            return jsonify([])
        
        factures = buscar_correus_factura(
            data_inici=data_inici, 
            data_fi=data_fi, 
            filtre_correus=proveidors
        )

        if any_sel and tri:
            for f in factures:
                f['ja_processat'] = missatge_ja_processat(any_sel, tri, f['id'])
                f['confirmat'] = missatge_confirmat(any_sel, tri, f['id'])

        return jsonify(factures)
        
    except Exception as e:
        print(f"Error a la cerca d'api_buscar: {str(e)}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/processar/<id_correu>')
def api_processar(id_correu):
    any_sel = request.args.get('any', '')
    tri = request.args.get('trimestre', '')
    resultat = descarregar_pdf_adjunt(id_correu)
    if resultat.get("exit"):
        if any_sel and tri:
            registrar_missatge(any_sel, tri, id_correu)
        return jsonify({"estat": "Descarregat", "missatge": resultat["nom"]})
    elif resultat.get("manual"):
        return jsonify({
            "estat": "EnllaçManual",
            "missatge": "Cal descarregar manualment",
            "urls": resultat.get("urls", [])
        })
    else:
        return jsonify({"estat": "Error", "missatge": resultat.get("error", "Error desconegut")}), 400

@app.route('/api/comptar-pdfs', methods=['GET'])
def api_comptar_pdfs():
    """Compta els PDFs realment desats al disc per a un any/trimestre."""
    import os as _os
    any_sel = str(request.args.get('any', ''))
    tri = str(request.args.get('trimestre', ''))
    base = _os.environ.get('SMARTINVOICE_BASE_DIR', _os.path.dirname(_os.path.abspath(__file__)))
    ruta = _os.path.join(base, "storage", "attachments", any_sel, tri)
    total = 0
    if any_sel and tri and _os.path.isdir(ruta):
        total = len([f for f in _os.listdir(ruta) if f.lower().endswith('.pdf')])
    return jsonify({"total": total}), 200


@app.route('/api/processar-lot', methods=['POST'])
def api_processar_lot():
    dades = request.get_json() or {}
    any_sel = str(dades.get('any', ''))
    tri = str(dades.get('trimestre', ''))
    data_inici = dades.get('inici', '')
    data_fi = dades.get('fi', '')

    if not any_sel or not tri:
        return jsonify({"error": "Cal indicar any i trimestre."}), 400

    try:
        proveidors = obtenir_proveidors()
        if not proveidors:
            return jsonify({"error": "No hi ha proveïdors configurats."}), 400

        factures = buscar_correus_factura(
            data_inici=data_inici,
            data_fi=data_fi,
            filtre_correus=proveidors
        )
        noves = [f for f in factures if not missatge_ja_processat(any_sel, tri, f['id'])]

        if not noves:
            return jsonify({
                "accio": "cap_nou",
                "te_arxius": te_arxius_trimestre(any_sel, tri),
                "total_cercats": len(factures),
                "ja_processats": len(factures) - len(noves),
            })

        descarregades = 0
        errors = 0
        manuals = 0
        for f in noves:
            r = descarregar_pdf_adjunt(f['id'])
            if r.get('exit'):
                registrar_missatge(any_sel, tri, f['id'])
                descarregades += 1
            elif r.get('manual'):
                manuals += 1
            else:
                errors += 1

        return jsonify({
            "accio": "descarregat",
            "nous": descarregades,
            "manuals": manuals,
            "errors": errors,
            "total_noves": len(noves),
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
  # --- RUTES PER A LA GESTIÓ DE PROVEÏDORS (SQLITE) ---

@app.route('/api/proveidors', methods=['GET'])
def api_obtenir_proveidors():
    try:
        llista = obtenir_proveidors()
        return jsonify(llista), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/proveidors', methods=['POST'])
def api_afegir_proveidor():
    dades = request.get_json()
    if not dades or 'nom' not in dades or 'email_remitent' not in dades or 'metode_deteccio' not in dades:
        return jsonify({"error": "Falten dades obligatòries"}), 400
    try:
        nou_id = afegir_proveidor(
            nom=dades['nom'],
            email_remitent=dades['email_remitent'],
            metode_deteccio=dades['metode_deteccio']
        )
        return jsonify({"success": True, "id": nou_id, "message": "Proveïdor desat"}), 201
    except ValueError as e:
        return jsonify({"error": str(e)}), 409
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/proveidors/<int:id_proveidor>', methods=['DELETE'])
def api_eliminar_proveidor(id_proveidor):
    try:
        eliminar_proveidor(id_proveidor)
        return jsonify({"success": True, "message": "Proveïdor eliminat"}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500  
@app.route('/api/enviar-gestor', methods=['POST'])
def api_enviar_gestor():
    dades = request.get_json()
    if not dades or 'any' not in dades or 'trimestre' not in dades or 'metode' not in dades:
        return jsonify({"error": "Falten paràmetres obligatoris (any, trimestre o metode)"}), 400
        
    try:
        resultat = preparar_i_enviar_lot(
            str(dades['any']), 
            str(dades['trimestre']), 
            str(dades['metode']),
            correu_gestor=dades.get('email_gestor', '')
        )
        
        if resultat.get("exit"):
            # Desa el subjecte enviat per a la detecció MDN posterior
            try:
                subjecte_enviat = resultat.get("subjecte_enviat", "")
                if subjecte_enviat:
                    desar_sent_subject(str(dades['any']), str(dades['trimestre']), subjecte_enviat)
            except Exception:
                pass
            if dades.get('email_gestor'):
                try:
                    desar_config({"correu_gestor": dades['email_gestor'].strip()})
                except Exception:
                    pass
            return jsonify({"success": True, "message": resultat["missatge"]}), 200
        else:
            return jsonify({"error": resultat["error"]}), 400
            
    except Exception as e:
        return jsonify({"error": str(e)}), 500    
    
  # =====================================================================
# --- COMPROVACIÓ MDN (rebuts del gestor) ---
# =====================================================================

@app.route('/api/comprovar-confirmacions', methods=['POST'])
def api_comprovar_confirmacions():
    """
    Escaneja la bústia en cerca de correus MDN enviats pel client de correu
    del gestor (Outlook/Thunderbird) i marca automàticament el xec 'c'.
    """
    try:
        resultat = buscar_mdn()
        return jsonify(resultat), 200
    except Exception as e:
        return jsonify({"error": str(e), "marcats": [], "total": 0}), 500

# --- ESTAT TRIMESTRAL (delegat a estat_service) ---
# =====================================================================

@app.route('/api/estat', methods=['GET'])
def carregar_estat():
    any_sel = request.args.get('any', str(__import__('datetime').datetime.now().year))
    return jsonify(obtenir_estat_any(any_sel))

@app.route('/api/estat', methods=['POST'])
def guardar_estat():
    req = request.json or {}
    any_sel = req.get('any')
    tri = req.get('trimestre')
    tipus = req.get('tipus')
    valor = req.get('valor')

    if not any_sel or not tri or not tipus:
        return jsonify({"success": False, "error": "Falten dades"}), 400

    if tipus not in ('p', 'e', 'c'):
        return jsonify({"success": False, "error": "Tipus no vàlid"}), 400

    try:
        establir_flag(any_sel, tri, tipus, valor)
        return jsonify({"success": True})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

@app.route('/api/estat/confirmar-lot', methods=['POST'])
def confirmar_lot_gestor():
    req = request.json or {}
    any_sel = req.get('any')
    tri = req.get('trimestre')
    if not any_sel or not tri:
        return jsonify({"error": "Falten dades"}), 400
    establir_flag(any_sel, tri, 'c', True)
    return jsonify({"success": True})

@app.route('/api/estat/confirmar-missatge', methods=['POST'])
def confirmar_missatge_api():
    req = request.json or {}
    any_sel = req.get('any')
    tri = req.get('trimestre')
    msg_id = req.get('missatge_id')
    valor = req.get('valor', True)
    if not all([any_sel, tri, msg_id]):
        return jsonify({"error": "Falten dades"}), 400
    confirmar_missatge(any_sel, tri, msg_id, bool(valor))
    return jsonify({"success": True})

# =====================================================================
# --- RUTES DE CONFIGURACIÓ (navegador + pilot automàtic) ---
# =====================================================================

@app.route('/api/configuracio', methods=['GET'])
def api_obtenir_configuracio():
    try:
        cfg = llegir_config()
        dies_exec = calcular_propers_dies_execucio(cfg.get("dies_abans_trimestre", 4))
        return jsonify({**cfg, "propers_dies": dies_exec}), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/configuracio', methods=['POST'])
def api_desar_configuracio():
    dades = request.get_json()
    try:
        desar_config(dades)
        reprogramar()  # aplica els canvis al scheduler en calent
        return jsonify({"success": True}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

# =====================================================================
# --- RUTES PER GESTIONAR QUIN COMPTE DE CORREU S'INSPECCIONA ---
# =====================================================================
#
# El login OAuth (Gmail i Outlook) és BLOQUEJANT: obre el navegador i espera
# que l'usuari acabi. Si ho féssim dins la petició HTTP, el botó es quedaria
# penjat fins que l'usuari acabés (o per sempre si tanca el navegador).
#
# Per això el fem en un FIL EN SEGON PLA amb timeout, i el frontend consulta
# l'estat amb /api/compte/connexio-estat. Així el botó mai es queda penjat i
# es pot cancel·lar o canviar de proveïdor en qualsevol moment.
# =====================================================================

import threading as _threading
import time as _time

_connexio = {
    "estat": "idle",      # idle | en_progres | ok | error
    "email": None,
    "error": None,
    "proveidor": None,
    "iniciada": 0.0,
    "token": 0,           # identificador per descartar logins antics/cancel·lats
}
_connexio_lock = _threading.Lock()


def _fil_connectar(token_intent, proveidor):
    """S'executa en segon pla: fa el login bloquejant i desa el resultat."""
    try:
        email = connectar_compte()
        with _connexio_lock:
            # Si entremig s'ha cancel·lat o s'ha iniciat un altre intent, ignorem.
            if _connexio["token"] != token_intent:
                return
            if email:
                actualitzar_compte_actiu(email)
                _connexio.update(estat="ok", email=email, error=None)
            else:
                _connexio.update(estat="error", email=None,
                                 error="No s'ha pogut obtenir el compte.")
    except Exception as e:
        with _connexio_lock:
            if _connexio["token"] != token_intent:
                return
            _connexio.update(estat="error", email=None, error=str(e))


@app.route('/api/compte', methods=['GET'])
def api_obtenir_compte():
    try:
        email = obtenir_email_connectat()
        proveidor = obtenir_proveidor()
        return jsonify({"connectat": email is not None, "email": email, "proveidor": proveidor}), 200
    except Exception as e:
        return jsonify({"connectat": False, "email": None, "proveidor": obtenir_proveidor(), "error": str(e)}), 500


@app.route('/api/compte/connectar', methods=['POST'])
def api_connectar_compte():
    """Engega el login en segon pla i retorna immediatament."""
    with _connexio_lock:
        _connexio["token"] += 1  # invalida qualsevol intent anterior
        token_intent = _connexio["token"]
        _connexio.update(
            estat="en_progres", email=None, error=None,
            proveidor=obtenir_proveidor(), iniciada=_time.time(),
        )
    fil = _threading.Thread(target=_fil_connectar, args=(token_intent, obtenir_proveidor()), daemon=True)
    fil.start()
    return jsonify({"success": True, "estat": "en_progres"}), 200


@app.route('/api/compte/cancelar', methods=['POST'])
def api_cancelar_connexio():
    """Cancel·la un login en curs sense desconnectar el compte ja guardat."""
    with _connexio_lock:
        _connexio["token"] += 1
        _connexio.update(estat="idle", email=None, error=None, iniciada=0.0)
    return jsonify({"success": True}), 200


@app.route('/api/compte/connexio-estat', methods=['GET'])
def api_connexio_estat():
    """El frontend consulta aquí periòdicament per saber com va el login."""
    with _connexio_lock:
        estat = dict(_connexio)
    # Caducitat de seguretat: si fa massa estona "en_progres", el marquem error.
    if estat["estat"] == "en_progres" and estat["iniciada"]:
        if _time.time() - estat["iniciada"] > 200:
            with _connexio_lock:
                if _connexio["estat"] == "en_progres":
                    _connexio.update(
                        estat="error",
                        error="Temps d'espera esgotat. No s'ha completat el login al navegador.",
                    )
                estat = dict(_connexio)
    return jsonify({
        "estat": estat["estat"],
        "email": estat["email"],
        "error": estat["error"],
        "proveidor": estat["proveidor"],
    }), 200


@app.route('/api/compte/desconnectar', methods=['POST'])
def api_desconnectar_compte():
    """Desconnecta el compte i cancel·la qualsevol login en curs (treu del bucle)."""
    try:
        # Invalidem qualsevol login en progrés perquè el seu fil quedi ignorat.
        with _connexio_lock:
            _connexio["token"] += 1
            _connexio.update(estat="idle", email=None, error=None, iniciada=0.0)
        email = obtenir_email_connectat()
        desconnectar_compte()
        actualitzar_compte_actiu(None)
        return jsonify({"success": True}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/compte/proveidor', methods=['POST'])
def api_canviar_proveidor():
    """Canvia entre Gmail i Outlook. Desconnecta el compte actual i cancel·la logins en curs."""
    dades = request.get_json()
    nou_proveidor = dades.get("proveidor", "gmail")
    try:
        # Cancel·lem qualsevol login en curs abans de canviar.
        with _connexio_lock:
            _connexio["token"] += 1
            _connexio.update(estat="idle", email=None, error=None, iniciada=0.0)
        email_abans = obtenir_email_connectat()
        desconnectar_compte()
        desar_proveidor(nou_proveidor)
        actualitzar_compte_actiu(None)
        return jsonify({"success": True, "proveidor": nou_proveidor}), 200
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
  

if __name__ == '__main__':
    import os, sys, threading, webbrowser
    from waitress import serve

    if not os.environ.get('SMARTINVOICE_BASE_DIR'):
        os.environ['SMARTINVOICE_BASE_DIR'] = os.path.dirname(os.path.abspath(__file__))

    PORT = int(os.getenv("PORT", 5000))
    URL = f"http://127.0.0.1:{PORT}"

    def obrir_navegador():
        import time
        time.sleep(1.2)
        webbrowser.open(URL)

    threading.Thread(target=obrir_navegador, daemon=True).start()

    print(f"[*] Synthétix SmartInvoice arrencant a {URL}")
    serve(app, host='127.0.0.1', port=PORT, threads=4)

