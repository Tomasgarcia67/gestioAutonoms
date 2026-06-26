import sqlite3
import os
from dotenv import load_dotenv

# Carreguem les variables del fitxer .env
load_dotenv()

DB_PATH = os.getenv("DATABASE_PATH", "storage/db/factures.db")

def get_connection():
    """Retorna una connexió activa a la base de dades SQLite."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def inicialitzar_bd():
    """Crea les taules de la base de dades si encara no existeixen."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)

    conn = get_connection()
    cursor = conn.cursor()

    # 1. Creem la taula de Proveïdors
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS proveidors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nom TEXT NOT NULL,
        email_remitent TEXT UNIQUE NOT NULL,
        metode_deteccio TEXT DEFAULT 'PDF_ADJUNT',
        creat_el TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # 2. Creem la taula de Factures
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS factures (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        proveidor_id INTEGER,
        data_factura TEXT NOT NULL,
        assumpte_correu TEXT,
        ruta_fitxer_local TEXT,
        url_descarrega TEXT,
        estat TEXT DEFAULT 'PENDENT',
        FOREIGN KEY (proveidor_id) REFERENCES proveidors(id)
    )
    """)

    conn.commit()
    conn.close()
    print(f"[*] Base de dades inicialitzada correctament a: {DB_PATH}")

if __name__ == "__main__":
    inicialitzar_bd()