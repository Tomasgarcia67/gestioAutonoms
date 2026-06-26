"""
Servei de base de dades (CRUD).

A partir d'ara la connexió i la creació de l'esquema viuen a
src.config.database (taules `proveidors` i `factures`, llegint la ruta
del fitxer .env). Aquest mòdul només exposa les operacions que la resta
de l'app necessita, ja adaptades al schema nou.

NOTA: el schema actual de `factures` encara no té cap columna per
guardar l'ID del missatge de Gmail (gmail_message_id). Mentre no
l'afegim, aquesta taula es pot fer servir per registrar factures, però
no servirà per detectar duplicats / "ja descarregat" a nivell de BD.
"""

import sqlite3
from src.config.database import get_connection, inicialitzar_bd

# Reexportem amb el nom que ja feia servir app.py
def inicialitzar_db():
    inicialitzar_bd()


# --- PROVEÏDORS ---

def obtenir_proveidors():
    """Retorna la llista de proveïdors (tots, ja que el schema nou no té usuari_id)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM proveidors ORDER BY nom COLLATE NOCASE")
    files = cursor.fetchall()
    llista = [dict(fila) for fila in files]
    conn.close()
    return llista


def afegir_proveidor(nom, email_remitent, metode_deteccio="PDF_ADJUNT"):
    """Guarda un nou proveïdor. email_remitent ha de ser únic."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            INSERT INTO proveidors (nom, email_remitent, metode_deteccio)
            VALUES (?, ?, ?)
            """,
            (nom, email_remitent, metode_deteccio),
        )
        conn.commit()
        nou_id = cursor.lastrowid
        return nou_id
    except sqlite3.IntegrityError:
        raise ValueError(f"Ja existeix un proveïdor amb el correu/domini '{email_remitent}'.")
    finally:
        conn.close()


def eliminar_proveidor(id_proveidor):
    """Esborra un proveïdor pel seu id."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM proveidors WHERE id = ?", (id_proveidor,))
    conn.commit()
    conn.close()
    return True


# --- FACTURES ---
# Llestes per quan connectem parser_service.py / download_service.py.
# Encara no es criden des de app.py.

def afegir_factura(proveidor_id, data_factura, assumpte_correu=None,
                    ruta_fitxer_local=None, url_descarrega=None, estat="PENDENT"):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO factures (proveidor_id, data_factura, assumpte_correu, ruta_fitxer_local, url_descarrega, estat)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (proveidor_id, data_factura, assumpte_correu, ruta_fitxer_local, url_descarrega, estat),
    )
    conn.commit()
    nou_id = cursor.lastrowid
    conn.close()
    return nou_id


def obtenir_factures(estat=None):
    """Retorna factures, opcionalment filtrades per estat (PENDENT, DESCARREGADA, ENVIADA...)."""
    conn = get_connection()
    cursor = conn.cursor()
    if estat:
        cursor.execute("SELECT * FROM factures WHERE estat = ? ORDER BY data_factura DESC", (estat,))
    else:
        cursor.execute("SELECT * FROM factures ORDER BY data_factura DESC")
    files = cursor.fetchall()
    llista = [dict(fila) for fila in files]
    conn.close()
    return llista


def actualitzar_estat_factura(id_factura, nou_estat, ruta_fitxer_local=None):
    conn = get_connection()
    cursor = conn.cursor()
    if ruta_fitxer_local is not None:
        cursor.execute(
            "UPDATE factures SET estat = ?, ruta_fitxer_local = ? WHERE id = ?",
            (nou_estat, ruta_fitxer_local, id_factura),
        )
    else:
        cursor.execute("UPDATE factures SET estat = ? WHERE id = ?", (nou_estat, id_factura))
    conn.commit()
    conn.close()
    return True
