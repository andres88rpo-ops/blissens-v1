"""Initialize SQLite database for Blissens app.
Creates tables `estados` and `agenda` if they do not exist.
"""
import sqlite3
from pathlib import Path

# Database file in the same folder as app.py
DB_PATH = Path(__file__).parent / "blissens.db"

def get_connection():
    """Return a SQLite connection, creating the DB file if needed."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Create tables if they don't exist."""
    conn = get_connection()
    c = conn.cursor()
    # Table for estados (history)
    c.execute('''
        CREATE TABLE IF NOT EXISTS estados (
            cita_id INTEGER PRIMARY KEY,
            paciente_id INTEGER,
            tratamiento_id TEXT,
            fecha TEXT,
            estado TEXT,
            tipo TEXT,
            antiguedad TEXT,
            profesional TEXT,
            nombre TEXT,
            wa_fallido INTEGER,
            categoria TEXT,
            confirmada INTEGER
        )
    ''')
    # Table for agenda (detail)
    c.execute('''
        CREATE TABLE IF NOT EXISTS agenda (
            cita_id INTEGER PRIMARY KEY,
            paciente_id INTEGER,
            inicio TEXT,
            fin TEXT,
            duracion_min INTEGER,
            servicio TEXT,
            sillon TEXT,
            celular TEXT,
            email TEXT,
            tipo_paciente TEXT,
            estado_agenda TEXT
        )
    ''')
    # Table for automated message logs (WhatsApp & Email)
    c.execute('''
        CREATE TABLE IF NOT EXISTS log_mensajes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fecha_envio TEXT,
            paciente_id INTEGER,
            nombre TEXT,
            campana TEXT,
            canal TEXT,
            destino TEXT,
            asunto TEXT,
            mensaje TEXT,
            estado TEXT,
            detalle TEXT
        )
    ''')
    # Table for editable message templates
    c.execute('''
        CREATE TABLE IF NOT EXISTS plantillas_mensajes (
            clave TEXT PRIMARY KEY,
            texto TEXT,
            actualizado_en TEXT
        )
    ''')
    # Table for multi-sede clinics
    c.execute('''
        CREATE TABLE IF NOT EXISTS sedes (
            id TEXT PRIMARY KEY,
            nombre TEXT UNIQUE,
            direccion TEXT,
            consultorios INTEGER,
            whatsapp TEXT,
            activa INTEGER DEFAULT 1
        )
    ''')
    # Table for treatments catalog with price & cost (net profit)
    c.execute('''
        CREATE TABLE IF NOT EXISTS tratamientos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre TEXT UNIQUE,
            precio INTEGER,
            costo INTEGER,
            duracion_min INTEGER DEFAULT 30,
            activo INTEGER DEFAULT 1
        )
    ''')
    # Table for patient follow-up case management
    c.execute('''
        CREATE TABLE IF NOT EXISTS seguimientos (
            paciente_id INTEGER PRIMARY KEY,
            estado TEXT,
            nota TEXT,
            actualizado_en TEXT,
            usuario TEXT
        )
    ''')
    # Table for private clinical notes (visible only to Especialista & Administrador)
    c.execute('''
        CREATE TABLE IF NOT EXISTS notas_clinicas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paciente_id INTEGER,
            cita_id INTEGER,
            especialista TEXT,
            nota_clinica TEXT,
            fecha TEXT
        )
    ''')
    # Table for specialist schedule blocks
    c.execute('''
        CREATE TABLE IF NOT EXISTS bloqueos_horario (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            especialista TEXT,
            sede TEXT,
            fecha TEXT,
            hora_inicio TEXT,
            hora_fin TEXT,
            motivo TEXT
        )
    ''')
    # Table for failed login attempts / account lockout
    c.execute('''
        CREATE TABLE IF NOT EXISTS intentos_login (
            rol TEXT PRIMARY KEY,
            fallos INTEGER DEFAULT 0,
            bloqueado INTEGER DEFAULT 0
        )
    ''')

    # Seed default sedes if empty
    if c.execute("SELECT COUNT(*) FROM sedes").fetchone()[0] == 0:
        c.executemany(
            "INSERT INTO sedes (id, nombre, direccion, consultorios, whatsapp, activa) VALUES (?,?,?,?,?,1)",
            [
                ("el_poblado", "El Poblado", "Carrera 25 # 1A Sur 45, C.C. El Tesoro, Torre Médica 2, Cons. 1156", 4, "+57 300 555 0101"),
                ("laureles", "Laureles", "Av. Nutibara # 74B-25, Consultorio 302, Medellín", 4, "+57 300 555 0102"),
            ],
        )

    # Seed default treatments if empty
    if c.execute("SELECT COUNT(*) FROM tratamientos").fetchone()[0] == 0:
        c.executemany(
            "INSERT INTO tratamientos (nombre, precio, costo, duracion_min, activo) VALUES (?,?,?,?,1)",
            [
                ("Valoración odontológica", 80000, 15000, 30),
                ("Limpieza dental", 150000, 45000, 60),
                ("Control de ortodoncia", 120000, 30000, 30),
                ("Blanqueamiento", 300000, 90000, 60),
                ("Diseño de sonrisa", 1200000, 540000, 60),
                ("Endodoncia (conductos)", 650000, 210000, 60),
                ("Cirugía oral", 350000, 120000, 60),
                ("Urgencia odontológica", 100000, 25000, 30),
            ],
        )
    conn.commit()
    conn.close()

if __name__ == "__main__":
    init_db()
