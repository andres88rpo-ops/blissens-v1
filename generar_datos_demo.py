"""
Genera datos FICTICIOS para la demo del MVP de Blissens.

Por qué existe este archivo:
- Los Excel reales de la clínica tienen datos personales y de salud.
- La ficha del reto prohíbe mostrar datos reales en público.
- Este script crea dos Excel con las MISMAS columnas que exporta el software
  de la clínica, pero con pacientes inventados. Así la demo funciona igual
  sin exponer a nadie.

Uso:
    python generar_datos_demo.py

Crea:
    datos_demo/Agenda citas y estados (demo).xlsx
    datos_demo/Agenda y citas (demo).xlsx
"""

import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

# Semilla fija: cada vez que corras el script obtienes los mismos datos.
SEMILLA = 2026
random.seed(SEMILLA)
fake = Faker("es_CO")
Faker.seed(SEMILLA)

CARPETA_SALIDA = Path(__file__).parent / "datos_demo"

# Rango de fechas de la demo: historia + algunas semanas hacia adelante,
# para que existan citas futuras y huecos que llenar.
FECHA_INICIO = date(2026, 8, 1)
FECHA_FIN = date(2026, 12, 12)
FECHA_CORTE_DEMO = date(2026, 11, 20)  # "hoy" para la demo

PROFESIONALES = [("Sara", "Lopez"), ("Juan Manuel", "Olarte")]
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
         "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]

# Servicios con su duración típica en minutos (inspirado en los comentarios reales).
SERVICIOS = [
    ("Revision", 30), ("Limpieza", 30), ("Limpieza 6 meses", 30),
    ("Control ortodoncia", 30), ("Control alineadores", 30), ("Urgencia", 30),
    ("Resina", 60), ("Preparacion corona", 60), ("Valoracion implantes", 60),
    ("Diseño de sonrisa", 90), ("Cirugia cordales", 60), ("Blanqueamiento", 60),
]

# Distribución de estados parecida a la real (ago–nov 2026).
ESTADOS_PASADOS = [
    ("Atendido", 44), ("Cambio de fecha", 30), ("Anulado", 11),
    ("No asiste", 6), ("Anulado por pcte. via Whatsapp", 5),
    ("Confirmado por teléfono", 2), ("Notif. automática vía WhatsApp", 1),
    ("Confirmado por pcte. vía WhatsApp", 1),
]
ESTADOS_FUTUROS = [
    ("Notif. automática vía WhatsApp", 40), ("Confirmado por pcte. vía WhatsApp", 30),
    ("No confirmado", 20), ("Confirmado por teléfono", 10),
]

# Horario de la clínica: L-V 8:00-17:00 (almuerzo 12-13), sábado 8:00-12:00.
INICIOS_POSIBLES_LV = [time(h, m) for h in range(8, 17) for m in (0, 30) if h != 12]
INICIOS_POSIBLES_SAB = [time(h, m) for h in range(8, 12) for m in (0, 30)]


def elegir(opciones_con_peso):
    """Elige un valor según su peso. Ej: [("A", 70), ("B", 30)]."""
    valores = [v for v, _ in opciones_con_peso]
    pesos = [p for _, p in opciones_con_peso]
    return random.choices(valores, weights=pesos, k=1)[0]


def crear_pacientes(cantidad=250):
    """Crea pacientes ficticios. Algunos son internacionales o deportistas."""
    pacientes = []
    for i in range(1, cantidad + 1):
        segmento = elegir([("General", 82), ("Internacional", 10), ("Deportista", 8)])
        if segmento == "Internacional":
            # Número extranjero ficticio (EE. UU. o España).
            celular = random.choice(["1", "34"]) + str(fake.random_number(digits=9, fix_len=True))
        else:
            celular = "573" + str(fake.random_number(digits=9, fix_len=True))
        pacientes.append({
            "# Paciente": 2000 + i,
            "Nombre Paciente": fake.first_name(),
            "Apellidos Paciente": fake.last_name(),
            "Celular": celular,
            "E-Mail": f"paciente{2000 + i}@ejemplo.com",
            "Tipo Paciente": segmento if segmento != "General" else "-",
            "wa_falla": random.random() < 0.15,  # 15 % con WhatsApp que falla
            "es_nuevo": random.random() < 0.22,
        })
    return pacientes


def dias_habiles(inicio, fin):
    d = inicio
    while d <= fin:
        if d.weekday() < 6:  # lunes a sábado
            yield d
        d += timedelta(days=1)


def generar():
    pacientes = crear_pacientes()
    filas_agenda = []
    id_cita = 9000
    id_tratamiento = 3000
    tratamiento_de = {}

    for dia in dias_habiles(FECHA_INICIO, FECHA_FIN):
        es_sabado = dia.weekday() == 5
        inicios = INICIOS_POSIBLES_SAB if es_sabado else INICIOS_POSIBLES_LV
        # Jueves y viernes más llenos, como en los datos reales.
        carga = {0: 0.45, 1: 0.7, 2: 0.5, 3: 0.9, 4: 0.9, 5: 0.35}[dia.weekday()]
        ocupado_hasta = datetime.combine(dia, time(0, 0))

        for inicio in inicios:
            inicio_dt = datetime.combine(dia, inicio)
            if inicio_dt < ocupado_hasta or random.random() > carga:
                continue
            servicio, duracion = random.choice(SERVICIOS)
            fin_dt = inicio_dt + timedelta(minutes=duracion)
            limite = time(12, 0) if (es_sabado or inicio < time(12, 0)) else time(17, 0)
            if fin_dt.time() > limite:
                continue
            ocupado_hasta = fin_dt

            paciente = random.choice(pacientes)
            nombre_prof, apellido_prof = random.choice(PROFESIONALES)
            if paciente["# Paciente"] not in tratamiento_de:
                id_tratamiento += 1
                tratamiento_de[paciente["# Paciente"]] = id_tratamiento

            if dia <= FECHA_CORTE_DEMO:
                estado = elegir(ESTADOS_PASADOS)
            else:
                estado = elegir(ESTADOS_FUTUROS)

            id_cita += 1
            creada = datetime.combine(dia, time(10, 0)) - timedelta(days=random.randint(1, 20))
            filas_agenda.append({
                "# Cita": id_cita,
                "Estado Cita": estado,
                "Fecha Cita": dia.isoformat(),
                "Mes Cita": MESES[dia.month - 1],
                "Año Cita": dia.year,
                "Hora Inicio Cita": inicio_dt.strftime("%H:%M:%S"),
                "Hora Fin Cita": fin_dt.strftime("%H:%M:%S"),
                "Comentario Cita": servicio,
                "Sillón (Recurso)": "Sillon 1",
                "# Tratamiento": tratamiento_de[paciente["# Paciente"]],
                "Nombre Profesional Cita": nombre_prof,
                "Apellidos Profesional Cita": apellido_prof,
                "Especialidad Profesional": "RO",
                "# Paciente": paciente["# Paciente"],
                "Nombre Paciente": paciente["Nombre Paciente"],
                "Apellidos Paciente": paciente["Apellidos Paciente"],
                "E-Mail": paciente["E-Mail"],
                "Celular": paciente["Celular"],
                "Tipo Paciente": paciente["Tipo Paciente"],
                "Nombre Sucursal": "Blissens",
                "Fecha de creación de cita": creada.strftime("%Y-%m-%d %H:%M:%S"),
                "_wa_falla": paciente["wa_falla"],
                "_es_nuevo": paciente["es_nuevo"],
                "_tipo": "Diagnóstico" if servicio in ("Revision", "Valoracion implantes") else "Tratamiento",
            })

    agenda = pd.DataFrame(filas_agenda)

    # --- Archivo 1: "Agenda citas y estados" (historial con banderas Sí/No) ---
    si_no = lambda cond: "Sí" if cond else "No"
    primera_cita = agenda.groupby("# Paciente")["# Cita"].transform("min")
    estados = pd.DataFrame({
        "Nombre Sucursal": "Blissens",
        "# Paciente": agenda["# Paciente"],
        "Nombre Paciente": agenda["Nombre Paciente"],
        "Apellidos Paciente": agenda["Apellidos Paciente"],
        "Antigüedad paciente": [
            ("Nuevo" if nuevo else "Antiguo") if cita == primera else "No Aplica"
            for nuevo, cita, primera in zip(agenda["_es_nuevo"], agenda["# Cita"], primera_cita)
        ],
        "# Tratamiento": agenda["# Tratamiento"],
        "Especialidad": "RO",
        "Tratamiento o Diagnóstico": agenda["_tipo"],
        "Nombre Profesional Tratante": agenda["Nombre Profesional Cita"],
        "Apellidos Profesional Tratante": agenda["Apellidos Profesional Cita"],
        "# Cita": agenda["# Cita"],
        "Fecha Cita": agenda["Fecha Cita"],
        "Mes Cita": agenda["Mes Cita"],
        "Año Cita": agenda["Año Cita"],
        "Estado actual cita": agenda["Estado Cita"],
        "Anulado": agenda["Estado Cita"].map(lambda e: si_no(e.startswith("Anulado"))),
        "Atendido": agenda["Estado Cita"].map(lambda e: si_no(e == "Atendido")),
        "No asiste": agenda["Estado Cita"].map(lambda e: si_no(e == "No asiste")),
        "Cambio de fecha": agenda["Estado Cita"].map(lambda e: si_no(e == "Cambio de fecha")),
        "Notif. WhatsApp fallida": agenda["_wa_falla"].map(si_no),
    })

    agenda = agenda.drop(columns=["_wa_falla", "_es_nuevo", "_tipo"])

    CARPETA_SALIDA.mkdir(exist_ok=True)
    estados.to_excel(CARPETA_SALIDA / "Agenda citas y estados (demo).xlsx", index=False)
    agenda.to_excel(CARPETA_SALIDA / "Agenda y citas (demo).xlsx", index=False)
    print(f"Listo: {len(agenda)} citas de {agenda['# Paciente'].nunique()} pacientes ficticios.")
    print(f"Fecha de corte sugerida para la demo: {FECHA_CORTE_DEMO}")


if __name__ == "__main__":
    generar()
