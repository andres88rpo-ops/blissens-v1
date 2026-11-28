"""
Motor de análisis del MVP de Blissens (equipo JavaPues).

Sigue el diagrama de flujo del equipo:
  Capa 1 · Entrada:   leer y limpiar los Excel exportados del software.
  Capa 2 · Análisis:  semáforo de riesgo, pacientes por recuperar,
                      espacios disponibles y priorización de alto valor.
  Capa 3 · Acciones:  mensaje listo por WhatsApp (o correo como canal alterno).
  Capa 4 · Dashboard: indicadores y rank de citas cumplidas (ver app.py).

Todas las reglas están en constantes al inicio para poder ajustarlas
cuando la clínica responda las preguntas pendientes.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import pandas as pd

import mensajes

# ---------------------------------------------------------------------------
# Reglas del negocio (ajustables)
# ---------------------------------------------------------------------------

# Cómo clasificamos cada estado del software.
ESTADOS_ATENDIDA = {"Atendido", "Atendiéndose", "En sala de espera"}
ESTADOS_PERDIDA = {
    "Anulado", "No asiste", "Anulado por pcte. via Whatsapp",
    "Anulado por pcte. via email", "Anulado vía validación",
    "Anulado por sesiones en conflicto",
}
ESTADOS_REPROGRAMADA = {"Cambio de fecha"}
ESTADOS_CONFIRMADA = {
    "Confirmado por teléfono", "Confirmado por pcte. vía WhatsApp",
    "Confirmado por email", "Confirmado whatsapp", "Confirmado por Whatsapp",
    "Confirmado",
}

DIAS_SIN_VOLVER = 60          # sin cita hace más de esto = por recuperar
DIAS_ALERTA_CONFIRMACION = 3  # cita próxima sin confirmar dentro de estos días

# Horario de atención por día de la semana (0 = lunes ... 5 = sábado).
HORARIO = {
    0: [(time(8), time(12)), (time(13), time(17))],
    1: [(time(8), time(12)), (time(13), time(17))],
    2: [(time(8), time(12)), (time(13), time(17))],
    3: [(time(8), time(12)), (time(13), time(17))],
    4: [(time(8), time(12)), (time(13), time(17))],
    5: [(time(8), time(12))],
}
HUECO_MINIMO_MIN = 30

DIAS_SEMANA = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]


# ---------------------------------------------------------------------------
# Capa 1 · Lectura y limpieza
# ---------------------------------------------------------------------------

def _categoria(estado):
    if estado in ESTADOS_ATENDIDA:
        return "atendida"
    if estado in ESTADOS_PERDIDA:
        return "perdida"
    if estado in ESTADOS_REPROGRAMADA:
        return "reprogramada"
    return "pendiente"


def _si(valor):
    return str(valor).strip().lower() in ("sí", "si", "true", "1")


def guardar_agenda_db(agenda_df):
    """Guarda el DataFrame `agenda_df` en la tabla SQLite `agenda`.
    Se usa `INSERT OR REPLACE` para actualizar si la cita ya existe.
    """
    if agenda_df is None or agenda_df.empty:
        return
    from init_db import get_connection
    conn = get_connection()
    try:
        cur = conn.cursor()
        for _, row in agenda_df.iterrows():
            cur.execute(
                "INSERT OR REPLACE INTO agenda (cita_id, paciente_id, inicio, fin, duracion_min, servicio, sillon, celular, email, tipo_paciente, estado_agenda) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    int(row["cita_id"]),
                    int(row["paciente_id"]),
                    row["inicio"].isoformat() if pd.notna(row["inicio"]) else None,
                    row["fin"].isoformat() if pd.notna(row["fin"]) else None,
                    int(row["duracion_min"]) if pd.notna(row["duracion_min"]) else None,
                    row["servicio"],
                    row["sillon"],
                    row["celular"],
                    row["email"],
                    row["tipo_paciente"],
                    row["estado_agenda"],
                ),
            )
        conn.commit()
    finally:
        conn.close()


def guardar_estados_db(salida):
    """Persistir el DataFrame `salida` en la tabla SQLite `estados`."""
    if salida is None or salida.empty:
        return
    from init_db import get_connection
    conn = get_connection()
    try:
        cur = conn.cursor()
        for _, row in salida.iterrows():
            cur.execute(
                """INSERT OR REPLACE INTO estados (
                       cita_id, paciente_id, tratamiento_id, fecha,
                       estado, tipo, antiguedad, profesional, nombre,
                       wa_fallido, categoria, confirmada
                   ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    int(row["cita_id"]),
                    int(row["paciente_id"]),
                    str(row["tratamiento_id"]) if pd.notna(row["tratamiento_id"]) else None,
                    row["fecha"].isoformat(),
                    row["estado"],
                    row["tipo"],
                    row["antiguedad"],
                    row["profesional"],
                    row["nombre"],
                    int(row["wa_fallido"]),
                    row["categoria"],
                    int(row["confirmada"]),
                ),
            )
        conn.commit()
    finally:
        conn.close()


def cargar_estados(archivo, persistir=True):
    """Lee 'Agenda citas y estados' (historial con estados) y lo normaliza."""
    df = pd.read_excel(archivo)
    salida = pd.DataFrame({
        "cita_id": df["# Cita"].astype("int64"),
        "paciente_id": df["# Paciente"].astype("int64"),
        "tratamiento_id": df["# Tratamiento"],
        "fecha": pd.to_datetime(df["Fecha Cita"]).dt.normalize(),
        "estado": df["Estado actual cita"].astype(str).str.strip(),
        "tipo": df.get("Tratamiento o Diagnóstico", "Tratamiento"),
        "antiguedad": df.get("Antigüedad paciente", "No Aplica"),
        "profesional": (df["Nombre Profesional Tratante"].astype(str).str.strip() + " "
                        + df["Apellidos Profesional Tratante"].astype(str).str.strip()),
        "nombre": (df["Nombre Paciente"].astype(str).str.strip() + " "
                   + df["Apellidos Paciente"].astype(str).str.strip()).str.title(),
        "wa_fallido": df["Notif. WhatsApp fallida"].map(_si)
        if "Notif. WhatsApp fallida" in df else False,
    })
    salida["categoria"] = salida["estado"].map(_categoria)
    salida["confirmada"] = salida["estado"].isin(ESTADOS_CONFIRMADA)
    if persistir:
        guardar_estados_db(salida)
    return salida


def cargar_agenda(archivo, persistir=True):
    """Lee 'Agenda y citas' (detalle con horas, servicio y contacto) y lo normaliza.
    Además guarda la tabla en SQLite mediante `guardar_agenda_db`.
    """
    df = pd.read_excel(archivo)
    fecha = pd.to_datetime(df["Fecha Cita"]).dt.normalize()
    inicio = pd.to_datetime(fecha.dt.strftime("%Y-%m-%d") + " " + df["Hora Inicio Cita"].astype(str))
    fin = pd.to_datetime(fecha.dt.strftime("%Y-%m-%d") + " " + df["Hora Fin Cita"].astype(str))
    salida = pd.DataFrame({
        "cita_id": df["# Cita"].astype("int64"),
        "paciente_id": df["# Paciente"].astype("int64"),
        "inicio": inicio,
        "fin": fin,
        "duracion_min": ((fin - inicio).dt.total_seconds() / 60).astype(int),
        "servicio": df["Comentario Cita"].fillna("").astype(str).str.strip().str.capitalize(),
        "sillon": df.get("Sillón (Recurso)", "Sillon 1"),
        "celular": df.get("Celular"),
        "email": df.get("E-Mail"),
        "tipo_paciente": df.get("Tipo Paciente", "-"),
        "estado_agenda": df["Estado Cita"].astype(str).str.strip(),
    })
    if persistir:
        guardar_agenda_db(salida)
    return salida


def cargar_agenda_desde_db():
    """Carga la tabla `agenda` desde SQLite y devuelve un DataFrame con el mismo esquema que `cargar_agenda`.
    Si la tabla está vacía o no existe, devuelve un DataFrame vacío.
    """
    try:
        from init_db import get_connection
        conn = get_connection()
        df = pd.read_sql_query('SELECT * FROM agenda', conn)
        conn.close()
        if df.empty:
            return pd.DataFrame()
        df['inicio'] = pd.to_datetime(df['inicio'])
        df['fin'] = pd.to_datetime(df['fin'])
        return df
    except Exception:
        return pd.DataFrame()


def cargar_estados_desde_db():
    """Carga la tabla `estados` desde SQLite y devuelve un DataFrame con el mismo esquema que `cargar_estados`.
    Si la tabla está vacía o no existe, devuelve un DataFrame vacío.
    """
    try:
        from init_db import get_connection
        conn = get_connection()
        df = pd.read_sql_query('SELECT * FROM estados', conn)
        conn.close()
        if df.empty:
            return pd.DataFrame()
        df['fecha'] = pd.to_datetime(df['fecha'])
        df['wa_fallido'] = df['wa_fallido'].astype(bool)
        df['confirmada'] = df['confirmada'].astype(bool)
        return df
    except Exception:
        return pd.DataFrame()


def unir(estados, agenda=None):
    """Une el historial con el detalle de agenda usando el número de cita."""
    if agenda is None or agenda.empty:
        citas = estados.copy()
        for col in ("inicio", "fin", "duracion_min", "servicio", "sillon"):
            citas[col] = None
        return citas
    detalle = agenda.drop(columns=["paciente_id", "celular", "email", "tipo_paciente", "estado_agenda"])
    return estados.merge(detalle, on="cita_id", how="left")


def contactos(agenda):
    """Último celular, correo y tipo conocido de cada paciente."""
    if agenda is None or agenda.empty:
        return pd.DataFrame(columns=["paciente_id", "celular", "email", "tipo_paciente"])
    ordenada = agenda.sort_values("inicio")
    return (ordenada.groupby("paciente_id")[["celular", "email", "tipo_paciente"]]
            .last().reset_index())


# ---------------------------------------------------------------------------
# Capa 2 · Análisis
# ---------------------------------------------------------------------------

def segmento(tipo_paciente, celular):
    """Clasifica al paciente: Internacional, Deportista, Posible internacional o General.

    Lo ideal es que la clínica marque el campo 'Tipo Paciente' en su software.
    Mientras tanto, un celular sin indicativo 57 sugiere un paciente del exterior.
    """
    tipo = str(tipo_paciente or "").lower()
    if "internac" in tipo:
        return "Internacional"
    if "deport" in tipo:
        return "Deportista"
    numero = mensajes.normalizar_celular(celular)
    if numero and not numero.startswith("57"):
        return "Posible internacional"
    return "General"


def resumen_pacientes(citas, agenda, corte):
    """Una fila por paciente con todo lo necesario para decidir qué hacer."""
    corte = pd.Timestamp(corte).normalize()
    filas = []
    for pid, grupo in citas.sort_values("fecha").groupby("paciente_id"):
        pasadas = grupo[grupo["fecha"] <= corte]
        futuras = grupo[(grupo["fecha"] > corte) & (grupo["categoria"] == "pendiente")]
        atendidas = pasadas[pasadas["categoria"] == "atendida"]
        ultima = pasadas.iloc[-1] if len(pasadas) else None
        proxima = futuras.iloc[0] if len(futuras) else None
        ultima_atendida = atendidas["fecha"].max() if len(atendidas) else pd.NaT
        referencia = ultima["fecha"] if ultima is not None else grupo["fecha"].min()
        servicios = grupo["servicio"].dropna()
        servicios = servicios[servicios != ""]

        filas.append({
            "paciente_id": pid,
            "nombre": grupo["nombre"].iloc[-1],
            "n_citas": len(pasadas),
            "n_atendidas": len(atendidas),
            "n_perdidas": int((pasadas["categoria"] == "perdida").sum()),
            "n_cambios": int((pasadas["categoria"] == "reprogramada").sum()),
            "ultima_fecha": ultima["fecha"] if ultima is not None else pd.NaT,
            "ultimo_estado": ultima["estado"] if ultima is not None else "",
            "ultima_categoria": ultima["categoria"] if ultima is not None else "",
            "ultima_atendida": ultima_atendida,
            "dias_desde_ultima": (corte - referencia).days,
            "dias_sin_atencion": (corte - ultima_atendida).days if pd.notna(ultima_atendida) else None,
            "proxima_cita": proxima["inicio"] if proxima is not None and pd.notna(proxima["inicio"])
            else (proxima["fecha"] if proxima is not None else pd.NaT),
            "proxima_confirmada": bool(proxima["confirmada"]) if proxima is not None else False,
            "es_nuevo": bool((grupo["antiguedad"] == "Nuevo").any()),
            "inicio_tratamiento": bool((atendidas["tipo"] == "Tratamiento").any()),
            "wa_fallido": bool(grupo["wa_fallido"].any()),
            "servicio": servicios.iloc[-1] if len(servicios) else "",
            "profesional": grupo["profesional"].iloc[-1],
        })
    resumen = pd.DataFrame(filas)
    resumen = resumen.merge(contactos(agenda), on="paciente_id", how="left")
    resumen["segmento"] = [segmento(t, c) for t, c in zip(resumen["tipo_paciente"], resumen["celular"])]
    resumen["alto_valor"] = resumen["segmento"] != "General"
    return _semaforo(resumen, corte)


def _semaforo(resumen, corte):
    """Asigna puntos de riesgo con su explicación y un color."""
    corte = pd.Timestamp(corte)
    puntos_lista, motivos_lista = [], []
    for _, p in resumen.iterrows():
        puntos, motivos = 0, []
        sin_proxima = pd.isna(p["proxima_cita"])
        if sin_proxima and p["ultima_categoria"] == "perdida":
            puntos += 3
            motivos.append("Su última cita se canceló o no asistió y no tiene nueva cita")
        if sin_proxima and p["ultima_categoria"] == "reprogramada":
            puntos += 2
            motivos.append("Se le cambió la fecha y no tiene nueva cita")
        if p["n_perdidas"] >= 2:
            puntos += 2
            motivos.append(f"{p['n_perdidas']} citas perdidas")
        if p["n_cambios"] >= 3:
            puntos += 2
            motivos.append(f"{p['n_cambios']} cambios de fecha")
        elif p["n_cambios"] >= 1:
            puntos += 1
            motivos.append(f"{p['n_cambios']} cambio(s) de fecha")
        if p["wa_fallido"]:
            puntos += 1
            motivos.append("WhatsApp automático fallido: usar canal alterno")
        if p["es_nuevo"] and not p["inicio_tratamiento"] and sin_proxima:
            puntos += 1
            motivos.append("Paciente nuevo que no ha iniciado tratamiento")
        if sin_proxima and p["dias_sin_atencion"] is not None and p["dias_sin_atencion"] > DIAS_SIN_VOLVER:
            puntos += 2
            motivos.append(f"No viene hace {int(p['dias_sin_atencion'])} días")
        if (not sin_proxima and not p["proxima_confirmada"]
                and (pd.Timestamp(p["proxima_cita"]) - corte).days <= DIAS_ALERTA_CONFIRMACION):
            puntos += 1
            motivos.append("Cita próxima sin confirmar")
        puntos_lista.append(puntos)
        motivos_lista.append("; ".join(motivos) if motivos else "Sin alertas")

    resumen["puntos_riesgo"] = puntos_lista
    resumen["motivos"] = motivos_lista
    resumen["semaforo"] = pd.cut(resumen["puntos_riesgo"], bins=[-1, 1, 3, 100],
                                 labels=["🟢 Verde", "🟡 Amarillo", "🔴 Rojo"]).astype(str)
    return resumen


def _etapa_seguimiento(dias):
    """Protocolo de seguimiento a los 3, 7 y 15 días."""
    if dias < 3:
        return "Esperar (contactar el día 3)"
    if dias < 7:
        return "Contacto 1 (día 3)"
    if dias < 15:
        return "Contacto 2 (día 7)"
    if dias <= 30:
        return "Contacto 3 (día 15)"
    return "Campaña de reactivación"


def _plantilla_para(p, motivo_clave):
    if p["segmento"] in ("Internacional", "Posible internacional"):
        return "internacional"
    if p["segmento"] == "Deportista" and motivo_clave != "nuevo_sin_tratamiento":
        return "deportista"
    return motivo_clave


def bandeja_recuperacion(resumen):
    """Pacientes sin próxima cita que vale la pena contactar, ordenados por prioridad."""
    filas = []
    for _, p in resumen[resumen["proxima_cita"].isna()].iterrows():
        if p["ultima_categoria"] == "perdida":
            motivo, clave = "Canceló o no asistió y no reagendó", "cancelo"
        elif p["ultima_categoria"] == "reprogramada":
            motivo, clave = "Se cambió la fecha y quedó sin nueva cita", "reprogramacion"
        elif p["es_nuevo"] and not p["inicio_tratamiento"]:
            motivo, clave = "Vino a diagnóstico y no inició tratamiento", "nuevo_sin_tratamiento"
        elif p["dias_sin_atencion"] is not None and p["dias_sin_atencion"] > DIAS_SIN_VOLVER:
            motivo, clave = f"No vuelve hace {int(p['dias_sin_atencion'])} días", "plan_a_medias"
        else:
            continue

        dias = int(p["dias_desde_ultima"])
        # Prioridad: riesgo + alto valor + qué tan reciente es (lo reciente se recupera más fácil).
        prioridad = p["puntos_riesgo"] + (3 if p["alto_valor"] else 0) + (2 if dias <= 30 else 1 if dias <= 90 else 0)
        plantilla = _plantilla_para(p, clave)
        texto = mensajes.escribir(plantilla, nombre=p["nombre"].split(" ")[0],
                                  servicio=(p["servicio"] or "tratamiento").lower())
        filas.append({
            "prioridad": prioridad,
            "semaforo": p["semaforo"],
            "paciente_id": p["paciente_id"],
            "nombre": p["nombre"],
            "segmento": p["segmento"],
            "motivo": motivo,
            "ultimo_servicio": p["servicio"],
            "ultima_fecha": p["ultima_fecha"],
            "dias": dias,
            "etapa": _etapa_seguimiento(dias),
            "canal": "Alterno (llamada/correo)" if p["wa_fallido"] else "WhatsApp",
            "mensaje": texto,
            "whatsapp": mensajes.enlace_whatsapp(p["celular"], texto),
            "correo": mensajes.enlace_correo(p["email"], texto),
            "detalle_riesgo": p["motivos"],
        })
    bandeja = pd.DataFrame(filas)
    if bandeja.empty:
        return bandeja
    return bandeja.sort_values(["prioridad", "dias"], ascending=[False, True]).reset_index(drop=True)


@dataclass
class Hueco:
    inicio: datetime
    fin: datetime
    liberado_por_cancelacion: bool

    @property
    def minutos(self):
        return int((self.fin - self.inicio).total_seconds() // 60)


def profesionales_disponibles(citas):
    """Devuelve la lista ordenada de profesionales presentes en `citas`."""
    if citas is None or citas.empty or "profesional" not in citas:
        return ["Sara López", "Juan M. Olarte"]
    profs = sorted(
        {str(p).strip() for p in citas["profesional"].dropna() if str(p).strip() and str(p).strip() != "Por asignar"}
    )
    return profs or ["Sara López", "Juan M. Olarte"]


def sillones_disponibles(citas):
    """Devuelve la lista ordenada de sillones presentes en `citas`."""
    if citas is None or citas.empty or "sillon" not in citas:
        return ["Sillon 1", "Sillon 2"]
    sillones = sorted({str(s).strip() for s in citas["sillon"].dropna() if str(s).strip()})
    if "Sillon 1" not in sillones:
        sillones.insert(0, "Sillon 1")
    return sillones


def huecos_del_dia(citas, dia, profesional=None, sillon=None):
    """Espacios libres de un día según el horario de atención, opcionalmente filtrados por profesional o sillón."""
    dia = pd.Timestamp(dia).normalize()
    franjas = HORARIO.get(dia.weekday(), [])
    del_dia = citas[(citas["fecha"] == dia) & citas["inicio"].notna()]
    if profesional and profesional != "Todos":
        del_dia = del_dia[del_dia["profesional"].astype(str).str.strip() == str(profesional).strip()]
    if sillon and sillon != "Todos":
        del_dia = del_dia[del_dia["sillon"].astype(str).str.strip() == str(sillon).strip()]
    ocupadas = del_dia[del_dia["categoria"].isin(["atendida", "pendiente"])].sort_values("inicio")
    perdidas = del_dia[del_dia["categoria"].isin(["perdida", "reprogramada"])]

    huecos = []
    for ini_franja, fin_franja in franjas:
        cursor = datetime.combine(dia.date(), ini_franja)
        limite = datetime.combine(dia.date(), fin_franja)
        for _, c in ocupadas.iterrows():
            if c["fin"] <= cursor or c["inicio"] >= limite:
                continue
            if c["inicio"] > cursor:
                huecos.append((cursor, min(c["inicio"].to_pydatetime(), limite)))
            cursor = max(cursor, c["fin"].to_pydatetime())
        if cursor < limite:
            huecos.append((cursor, limite))

    salida = []
    for ini, fin in huecos:
        if (fin - ini).total_seconds() / 60 < HUECO_MINIMO_MIN:
            continue
        liberado = bool(((perdidas["inicio"] < fin) & (perdidas["fin"] > ini)).any())
        salida.append(Hueco(ini, fin, liberado))
    return salida


def contar_registros_db():
    """Devuelve (n_estados, n_agenda) con la cantidad de filas guardadas en SQLite."""
    from init_db import get_connection
    conn = get_connection()
    try:
        cur = conn.cursor()
        n_estados = cur.execute("SELECT COUNT(*) FROM estados").fetchone()[0]
        n_agenda = cur.execute("SELECT COUNT(*) FROM agenda").fetchone()[0]
        return int(n_estados), int(n_agenda)
    except Exception:
        return 0, 0
    finally:
        conn.close()


def reservar_cita_db(nombre, celular, email, servicio, inicio, fin, profesional="Por asignar", sillon="Sillon 1", citas_existentes=None):
    """Valida y reserva una nueva cita en SQLite (`estados` y `agenda`).

    Devuelve `(ok: bool, cita_id: int | None, mensaje: str)`.
    """
    nombre_limpio = str(nombre or "").strip()
    if len(nombre_limpio) < 3:
        return False, None, "Ingresa tu nombre completo (mínimo 3 caracteres)."

    celular_norm = mensajes.normalizar_celular(celular)
    if not celular_norm:
        return False, None, "Ingresa un número de celular válido (ej. 3001234567)."

    servicio_limpio = str(servicio or "").strip()
    if not servicio_limpio:
        return False, None, "Selecciona o escribe el servicio que deseas agendar."

    if not isinstance(inicio, datetime):
        inicio = pd.Timestamp(inicio).to_pydatetime()
    if not isinstance(fin, datetime):
        fin = pd.Timestamp(fin).to_pydatetime()

    if fin <= inicio:
        return False, None, "La hora de fin debe ser posterior a la hora de inicio."

    duracion = int((fin - inicio).total_seconds() // 60)
    if duracion < HUECO_MINIMO_MIN:
        return False, None, f"La duración mínima de una cita es de {HUECO_MINIMO_MIN} minutos."

    franjas = HORARIO.get(inicio.weekday(), [])
    en_horario = any(inicio.time() >= f_ini and fin.time() <= f_fin for f_ini, f_fin in franjas)
    if not en_horario:
        return False, None, "El horario seleccionado está fuera del horario de atención de la clínica."

    # Verificar bloqueos del especialista
    bloqueos = listar_bloqueos_db(especialista=profesional if profesional != "Por asignar" else None)
    if not bloqueos.empty:
        fecha_str = inicio.strftime("%Y-%m-%d")
        bl_dia = bloqueos[bloqueos["fecha"] == fecha_str]
        for _, b in bl_dia.iterrows():
            b_ini = datetime.strptime(f"{fecha_str} {b['hora_inicio']}", "%Y-%m-%d %H:%M")
            b_fin = datetime.strptime(f"{fecha_str} {b['hora_fin']}", "%Y-%m-%d %H:%M")
            if b_ini < fin and b_fin > inicio:
                return False, None, f"El especialista bloqueó ese horario ({b['hora_inicio']}–{b['hora_fin']})."

    # Verificar cruces con citas activas
    if citas_existentes is None:
        e_db = cargar_estados_desde_db()
        a_db = cargar_agenda_desde_db()
        if not e_db.empty:
            citas_existentes = unir(e_db, a_db if not a_db.empty else None)

    if citas_existentes is not None and not citas_existentes.empty:
        dia_ts = pd.Timestamp(inicio.date()).normalize()
        activas = citas_existentes[
            (citas_existentes["fecha"] == dia_ts)
            & citas_existentes["categoria"].isin(["atendida", "pendiente"])
            & citas_existentes["inicio"].notna()
        ]
        if sillon and "sillon" in activas:
            activas_sillon = activas[activas["sillon"].fillna("Sillon 1").astype(str).str.strip() == str(sillon).strip()]
            if not activas_sillon.empty or activas["sillon"].notna().any():
                activas = activas_sillon
        cruce = (activas["inicio"] < pd.Timestamp(fin)) & (activas["fin"] > pd.Timestamp(inicio))
        if cruce.any():
            return False, None, "Ese espacio ya fue tomado por otra cita. Elige otro horario."

    from init_db import get_connection
    conn = get_connection()
    try:
        cur = conn.cursor()
        max_e = cur.execute("SELECT COALESCE(MAX(cita_id), 0) FROM estados").fetchone()[0]
        max_a = cur.execute("SELECT COALESCE(MAX(cita_id), 0) FROM agenda").fetchone()[0]
        nuevo_cita_id = int(max(max_e, max_a, 100000) + 1)

        max_p_e = cur.execute("SELECT COALESCE(MAX(paciente_id), 0) FROM estados").fetchone()[0]
        max_p_a = cur.execute("SELECT COALESCE(MAX(paciente_id), 0) FROM agenda").fetchone()[0]
        nuevo_paciente_id = int(max(max_p_e, max_p_a, 10000) + 1)

        fecha_norm = pd.Timestamp(inicio.date()).normalize().isoformat()
        cur.execute(
            """INSERT INTO estados (
                   cita_id, paciente_id, tratamiento_id, fecha,
                   estado, tipo, antiguedad, profesional, nombre,
                   wa_fallido, categoria, confirmada
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                nuevo_cita_id,
                nuevo_paciente_id,
                None,
                fecha_norm,
                "Confirmado",
                "Tratamiento",
                "Nuevo",
                profesional,
                nombre_limpio.title(),
                0,
                "pendiente",
                1,
            ),
        )
        cur.execute(
            """INSERT INTO agenda (
                   cita_id, paciente_id, inicio, fin, duracion_min,
                   servicio, sillon, celular, email, tipo_paciente, estado_agenda
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                nuevo_cita_id,
                nuevo_paciente_id,
                inicio.isoformat(),
                fin.isoformat(),
                duracion,
                servicio_limpio.capitalize(),
                str(sillon or "Sillon 1").strip(),
                str(celular).strip(),
                str(email or "").strip(),
                "General",
                "Confirmado",
            ),
        )
        conn.commit()
        return True, nuevo_cita_id, f"¡Cita #{nuevo_cita_id} reservada para {nombre_limpio.title()}!"
    except Exception as exc:
        return False, None, f"Error al guardar la reserva en SQLite: {exc}"
    finally:
        conn.close()


def actualizar_estado_cita_db(cita_id, nuevo_estado):
    """Actualiza el estado de una cita en SQLite (`estados` y `agenda`).

    Si la cita venía de Demo y aún no estaba en SQLite, devuelve False.
    """
    nuevo_estado = str(nuevo_estado or "").strip()
    if not nuevo_estado:
        return False, "Selecciona un estado válido."

    from init_db import get_connection
    conn = get_connection()
    try:
        cur = conn.cursor()
        existe = cur.execute("SELECT 1 FROM estados WHERE cita_id = ?", (int(cita_id),)).fetchone()
        if not existe:
            return False, "Esta cita aún no está guardada en blissens.db. Carga o guarda los datos en SQLite primero."

        cat = _categoria(nuevo_estado)
        conf = int(nuevo_estado in ESTADOS_CONFIRMADA)
        cur.execute(
            "UPDATE estados SET estado = ?, categoria = ?, confirmada = ? WHERE cita_id = ?",
            (nuevo_estado, cat, conf, int(cita_id)),
        )
        cur.execute(
            "UPDATE agenda SET estado_agenda = ? WHERE cita_id = ?",
            (nuevo_estado, int(cita_id)),
        )
        conn.commit()
        return True, f"Cita #{int(cita_id)} actualizada a '{nuevo_estado}'."
    except Exception as exc:
        return False, f"No se pudo actualizar la cita: {exc}"
    finally:
        conn.close()


def buscar_pacientes(resumen, termino):
    """Filtra `resumen` por coincidencia parcial en nombre o celular."""
    if resumen is None or resumen.empty:
        return pd.DataFrame()
    q = str(termino or "").strip().lower()
    if not q:
        return resumen.sort_values("nombre").reset_index(drop=True)
    mask_nombre = resumen["nombre"].astype(str).str.lower().str.contains(q, regex=False)
    mask_cel = resumen["celular"].fillna("").astype(str).str.lower().str.contains(q, regex=False)
    return resumen[mask_nombre | mask_cel].sort_values("nombre").reset_index(drop=True)


def historial_paciente(citas, paciente_id):
    """Devuelve todas las citas de un paciente ordenadas de más reciente a más antigua."""
    if citas is None or citas.empty:
        return pd.DataFrame()
    hist = citas[citas["paciente_id"] == int(paciente_id)].copy()
    return hist.sort_values(["fecha", "inicio"], ascending=[False, False]).reset_index(drop=True)


def citas_por_celular(citas, agenda, celular):
    """Busca las citas de un paciente usando su número de celular normalizado."""
    numero = mensajes.normalizar_celular(celular)
    if not numero or agenda is None or agenda.empty or citas is None or citas.empty:
        return pd.DataFrame()
    agenda_match = agenda[agenda["celular"].map(mensajes.normalizar_celular) == numero]
    if agenda_match.empty:
        return pd.DataFrame()
    pids = set(agenda_match["paciente_id"].astype("int64"))
    encontradas = citas[citas["paciente_id"].isin(pids)].copy()
    return encontradas.sort_values(["fecha", "inicio"], ascending=[False, False]).reset_index(drop=True)


def calendario_semanal(citas, fecha_ref, profesional=None, sillon=None):
    """Genera una grilla horaria semanal (Lunes a Sábado, bloques de 30 min)."""
    ref = pd.Timestamp(fecha_ref).normalize()
    lunes = ref - timedelta(days=ref.weekday())
    dias = [lunes + timedelta(days=i) for i in range(6)]

    # Horas de 08:00 a 16:30 en bloques de 30 minutos
    slots_hora = []
    cur = datetime.combine(date.today(), time(8, 0))
    fin_dia = datetime.combine(date.today(), time(17, 0))
    while cur < fin_dia:
        slots_hora.append(cur.time())
        cur += timedelta(minutes=30)

    del_periodo = citas[
        (citas["fecha"] >= dias[0])
        & (citas["fecha"] <= dias[-1])
        & citas["inicio"].notna()
        & citas["categoria"].isin(["atendida", "pendiente"])
    ].copy()
    if profesional and profesional != "Todos":
        del_periodo = del_periodo[del_periodo["profesional"].astype(str).str.strip() == str(profesional).strip()]
    if sillon and sillon != "Todos" and "sillon" in del_periodo:
        del_periodo = del_periodo[del_periodo["sillon"].fillna("Sillon 1").astype(str).str.strip() == str(sillon).strip()]

    filas = []
    for h in slots_hora:
        fila = {"Hora": h.strftime("%H:%M")}
        for d in dias:
            col_nombre = f"{DIAS_SEMANA[d.weekday()][:3]} {d:%d/%m}"
            franjas_d = HORARIO.get(d.weekday(), [])
            en_horario = any(f_ini <= h < f_fin for f_ini, f_fin in franjas_d)
            if not en_horario:
                fila[col_nombre] = "—"
                continue
            slot_ini = datetime.combine(d.date(), h)
            slot_fin = slot_ini + timedelta(minutes=30)
            cruce = del_periodo[
                (del_periodo["fecha"] == d)
                & (del_periodo["inicio"] < pd.Timestamp(slot_fin))
                & (del_periodo["fin"] > pd.Timestamp(slot_ini))
            ]
            if cruce.empty:
                fila[col_nombre] = "🟢 Libre"
            else:
                etiquetas = []
                for _, c in cruce.iterrows():
                    icono = "✅" if c["categoria"] == "atendida" else ("📌" if c["confirmada"] else "⏳")
                    primer_nombre = str(c["nombre"]).split(" ")[0]
                    etiquetas.append(f"{icono} {primer_nombre}")
                fila[col_nombre] = " | ".join(etiquetas)
        filas.append(fila)
    return pd.DataFrame(filas)


def responder_pregunta_agenda(pregunta, citas, resumen, bandeja, corte):
    """Responde preguntas y ejecuta acciones reales sobre la agenda (agendar, ocupar hueco, confirmar/cancelar)."""
    import re

    q_orig = str(pregunta or "").strip()
    q = q_orig.lower()
    corte_ts = pd.Timestamp(corte).normalize()
    k = indicadores(citas, resumen, bandeja, citas["fecha"].min().date(), corte)

    # --- ACCIÓN 1: Confirmar o cancelar cita por número (#123456) ---
    m_estado = re.search(r"\b(confirma|confirmar|cancela|cancelar|anula|anular)\b.*?(\d{3,})", q)
    if m_estado:
        verbo = m_estado.group(1)
        cid = int(m_estado.group(2))
        nuevo_est = "Confirmado" if verbo.startswith("confirm") else "Anulado"
        ok, msg = actualizar_estado_cita_db(cid, nuevo_est)
        return f"✅ {msg}" if ok else f"⚠️ {msg}"

    # --- ACCIÓN 2: Ocupar el primer hueco libre con el paciente de mayor prioridad ---
    if any(w in q for w in ("ocupa", "llena", "asigna")) and any(w in q for w in ("hueco", "espacio", "cupo")):
        dia_obj = corte_ts + timedelta(days=1) if "mañana" in q else corte_ts
        m_fecha = re.search(r"(\d{4}-\d{2}-\d{2})", q)
        if m_fecha:
            dia_obj = pd.Timestamp(m_fecha.group(1)).normalize()
        while dia_obj.weekday() >= 5:
            dia_obj += timedelta(days=1)

        huecos = huecos_del_dia(citas, dia_obj.date())
        if not huecos:
            return f"⚠️ No encontré espacios libres para el {DIAS_SEMANA[dia_obj.weekday()]} {dia_obj:%d/%m/%Y}."
        if bandeja is None or bandeja.empty:
            return "⚠️ No hay pacientes pendientes en la lista de recuperación para asignar."

        hueco = huecos[0]
        ini = hueco.inicio
        fin = min(hueco.fin, ini + timedelta(minutes=30))
        candidato = bandeja.iloc[0]
        cel_row = resumen.loc[resumen["paciente_id"] == candidato["paciente_id"], "celular"]
        cel = cel_row.iloc[0] if not cel_row.empty and pd.notna(cel_row.iloc[0]) else "3000000000"
        if not mensajes.normalizar_celular(cel):
            cel = "3000000000"

        profs = profesionales_disponibles(citas)
        ok, cid, msg = reservar_cita_db(
            nombre=candidato["nombre"],
            celular=cel,
            email="",
            servicio=(candidato["ultimo_servicio"] or "Control odontológico"),
            inicio=ini,
            fin=fin,
            profesional=profs[0] if profs else "Por asignar",
            citas_existentes=citas,
        )
        if ok:
            return (
                f"✅ **Hueco ocupado automáticamente:**\n"
                f"- **Cita #{cid}** · {ini:%d/%m/%Y %H:%M}–{fin:%H:%M}\n"
                f"- **Paciente:** {candidato['nombre']} (prioridad {int(candidato['prioridad'])}, {candidato['semaforo']})\n"
                f"- Guardada en `blissens.db`."
            )
        return f"⚠️ No se pudo ocupar el hueco: {msg}"

    # --- ACCIÓN 3: Agendar cita por comando natural ("Agenda a Nombre cel 300... mañana a las 09:00") ---
    if any(w in q for w in ("agenda", "agendar", "reserva", "reservar")) and re.search(r"\b3\d{9}\b", q):
        m_cel = re.search(r"\b(3\d{9})\b", q)
        celular = m_cel.group(1)

        m_nom = re.search(r"(?:agenda(?:r)?|reserva(?:r)?)\s+(?:a\s+)?([A-Za-zÁÉÍÓÚáéíóúÑñ ]{3,40}?)(?=\s+(?:cel|tel|3\d{9}|para|el|hoy|mañana|a las|\d{1,2}:))", q_orig, re.IGNORECASE)
        nombre = m_nom.group(1).strip().title() if m_nom else "Paciente Nuevo"

        dia_obj = corte_ts + timedelta(days=1) if "mañana" in q else corte_ts
        m_fecha = re.search(r"(\d{4}-\d{2}-\d{2})", q)
        if m_fecha:
            dia_obj = pd.Timestamp(m_fecha.group(1)).normalize()

        q_sin_nums = re.sub(r"\d{4}-\d{2}-\d{2}", " ", q)
        q_sin_nums = re.sub(r"\b3\d{9}\b", " ", q_sin_nums)
        m_hora = re.search(r"(?:a\s+las\s+)?\b(\d{1,2})(?::(\d{2}))\s*(am|pm)?\b|\b(\d{1,2})\s*(am|pm)\b", q_sin_nums)
        hora_h, hora_m = 9, 0
        if m_hora:
            if m_hora.group(1):
                hora_h = int(m_hora.group(1))
                hora_m = int(m_hora.group(2) or 0)
                ampm = m_hora.group(3)
            else:
                hora_h = int(m_hora.group(4))
                hora_m = 0
                ampm = m_hora.group(5)
            if ampm == "pm" and hora_h < 12:
                hora_h += 12
            elif ampm == "am" and hora_h == 12:
                hora_h = 0

        ini = datetime(dia_obj.year, dia_obj.month, dia_obj.day, hora_h, hora_m)
        fin = ini + timedelta(minutes=30)

        m_srv = re.search(r"\bpara\s+([A-Za-zÁÉÍÓÚáéíóúÑñ ]{3,35}?)(?=\s+(?:el|hoy|mañana|a las|\d{1,2}:|$))", q_orig, re.IGNORECASE)
        servicio = m_srv.group(1).strip().capitalize() if m_srv else "Valoración odontológica"

        profs = profesionales_disponibles(citas)
        ok, cid, msg = reservar_cita_db(
            nombre=nombre,
            celular=celular,
            email="",
            servicio=servicio,
            inicio=ini,
            fin=fin,
            profesional=profs[0] if profs else "Por asignar",
            citas_existentes=citas,
        )
        if ok:
            return f"✅ {msg} ({ini:%d/%m/%Y %H:%M}–{fin:%H:%M}, {servicio})."
        return f"⚠️ {msg}"

    if any(w in q for w in ("hueco", "libre", "espacio", "disponib", "mañana", "hoy")):
        dia_obj = corte_ts + timedelta(days=1) if "mañana" in q else corte_ts
        while dia_obj.weekday() >= 5:
            dia_obj += timedelta(days=1)
        huecos = huecos_del_dia(citas, dia_obj.date())
        if not huecos:
            return f"No hay espacios libres para el {DIAS_SEMANA[dia_obj.weekday()]} {dia_obj:%d/%m/%Y}."
        listado = ", ".join(f"{h.inicio:%H:%M}–{h.fin:%H:%M} ({h.minutos} min)" for h in huecos)
        return (
            f"Para el **{DIAS_SEMANA[dia_obj.weekday()]} {dia_obj:%d/%m/%Y}** hay **{len(huecos)} espacio(s) libre(s)**:\n"
            f"- {listado}"
        )

    if any(w in q for w in ("rojo", "riesgo", "crític", "critic", "semáforo", "semaforo")):
        rojos = resumen[resumen["semaforo"] == "🔴 Rojo"].sort_values("puntos_riesgo", ascending=False)
        amarillos = int((resumen["semaforo"] == "🟡 Amarillo").sum())
        top = rojos.head(5)
        nombres = "\n".join(
            f"- **{r['nombre']}** ({int(r['puntos_riesgo'])} pts): {r['motivos']}"
            for _, r in top.iterrows()
        )
        return (
            f"Hay **{len(rojos)} paciente(s) en 🔴 Rojo** y **{amarillos} en 🟡 Amarillo**.\n\n"
            f"Top 5 con mayor riesgo:\n{nombres}"
        )

    if any(w in q for w in ("recuper", "dinero", "ingreso", "plata", "bandeja", "perd")):
        est = ingreso_recuperable(bandeja)
        n_rec = 0 if bandeja is None else len(bandeja)
        alto_val = 0 if bandeja is None or bandeja.empty else int((bandeja["segmento"] != "General").sum())
        return (
            f"Tienes **{n_rec} paciente(s) por recuperar** ({alto_val} de alto valor).\n"
            f"El ingreso recuperable estimado es **${est:,.0f} COP** (con tasa base del 20%).".replace(",", ".")
        )

    if any(w in q for w in ("doctor", "profesional", "rank", "cumplimiento", "sara", "juan")):
        rank = rank_cumplidas(citas, "profesional")
        if rank.empty:
            return "No hay suficientes datos para calcular el ranking por profesional."
        lineas = "\n".join(
            f"- **{r['profesional']}**: {r['cumplimiento']:.0%} ({int(r['atendidas'])} atendidas / {int(r['perdidas'])} perdidas)"
            for _, r in rank.head(5).iterrows()
        )
        return f"Ranking de cumplimiento por profesional:\n{lineas}"

    return (
        f"**Resumen actual de Blissens (corte {corte_ts:%d/%m/%Y}):**\n"
        f"- Pacientes analizados: **{k['pacientes']}**\n"
        f"- Cumplimiento histórico: **{k['cumplimiento']:.0%}**\n"
        f"- Pacientes en 🔴 Rojo: **{k['rojos']}** · 🟡 Amarillo: **{k['amarillos']}**\n"
        f"- Pacientes por recuperar: **{k['por_recuperar']}** ({k['alto_valor_por_recuperar']} de alto valor)\n\n"
        "Puedes preguntarme por *huecos disponibles*, *pacientes en rojo*, *ingreso recuperable* o *ranking de profesionales*."
    )


# ---------------------------------------------------------------------------
# Fusión: Multi-sede, Seguimiento, Especialista, Oficina y Seguridad (5 intentos)
# ---------------------------------------------------------------------------

ESTADOS_SEGUIMIENTO = [
    "Por contactar",
    "Contactado",
    "Sin respuesta",
    "Quiere reagendar",
    "Reagendado",
    "No desea continuar",
    "Resuelto",
]
MAX_INTENTOS_LOGIN = 5


def asignar_sedes_demo(citas):
    """Asigna sede ('El Poblado' / 'Laureles') de forma determinística si el DataFrame no la trae."""
    if citas is None or citas.empty:
        return citas
    salida = citas.copy()
    if "sede" not in salida.columns:
        salida["sede"] = salida["paciente_id"].apply(
            lambda pid: "El Poblado" if int(pid) % 2 == 0 else "Laureles"
        )
    return salida


def filtrar_por_sede(citas, sede):
    """Filtra el DataFrame `citas` por sede si se eligió una sede específica."""
    con_sede = asignar_sedes_demo(citas)
    if con_sede is None or con_sede.empty or not sede or sede == "Todas":
        return con_sede
    return con_sede[con_sede["sede"] == sede].copy()


def listar_sedes_db():
    """Devuelve las sedes activas configuradas en SQLite."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        return pd.read_sql_query("SELECT id, nombre, direccion, consultorios, whatsapp, activa FROM sedes ORDER BY nombre", conn)
    finally:
        conn.close()


def crear_sede_db(nombre, direccion, consultorios=4, whatsapp=""):
    """Crea o actualiza una sede en SQLite."""
    nombre_limpio = str(nombre or "").strip()
    if len(nombre_limpio) < 2:
        return False, "Ingresa un nombre válido para la sede."
    sede_id = nombre_limpio.lower().replace(" ", "_")
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO sedes (id, nombre, direccion, consultorios, whatsapp, activa) VALUES (?,?,?,?,?,1)",
            (sede_id, nombre_limpio, str(direccion or "").strip(), int(consultorios), str(whatsapp or "").strip()),
        )
        conn.commit()
        return True, f"Sede '{nombre_limpio}' guardada correctamente."
    finally:
        conn.close()


def listar_tratamientos_db():
    """Devuelve el catálogo de tratamientos con precio, costo y ganancia neta."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        df = pd.read_sql_query(
            "SELECT id, nombre, precio, costo, (precio - costo) AS ganancia, duracion_min, activo FROM tratamientos ORDER BY nombre",
            conn,
        )
        return df
    finally:
        conn.close()


def guardar_tratamiento_db(nombre, precio, costo, duracion_min=30):
    """Crea o actualiza un tratamiento con su precio y costo."""
    nombre_limpio = str(nombre or "").strip()
    if not nombre_limpio:
        return False, "Ingresa el nombre del tratamiento."
    if int(precio) < 0 or int(costo) < 0:
        return False, "Precio y costo deben ser valores positivos."
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO tratamientos (nombre, precio, costo, duracion_min, activo) VALUES (?,?,?,?,1)",
            (nombre_limpio, int(precio), int(costo), int(duracion_min)),
        )
        conn.commit()
        return True, f"Tratamiento '{nombre_limpio}' guardado."
    finally:
        conn.close()


def obtener_seguimientos_db():
    """Devuelve un DataFrame con el estado de seguimiento de cada paciente."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT paciente_id, estado, nota, actualizado_en, usuario FROM seguimientos",
            conn,
        )
    finally:
        conn.close()


def guardar_seguimiento_db(paciente_id, estado, nota="", usuario="Recepción"):
    """Guarda el estado y nota de seguimiento de un paciente."""
    if estado not in ESTADOS_SEGUIMIENTO:
        return False, "Estado de seguimiento inválido."
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO seguimientos (paciente_id, estado, nota, actualizado_en, usuario) VALUES (?,?,?,?,?)",
            (
                int(paciente_id),
                estado,
                str(nota or "").strip(),
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                str(usuario),
            ),
        )
        conn.commit()
        return True, f"Seguimiento actualizado a '{estado}'."
    finally:
        conn.close()


def guardar_nota_clinica_db(paciente_id, cita_id, especialista, nota_clinica):
    """Guarda una nota clínica privada (solo visible para Especialista y Administrador)."""
    texto = str(nota_clinica or "").strip()
    if not texto:
        return False, "La nota clínica no puede estar vacía."
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO notas_clinicas (paciente_id, cita_id, especialista, nota_clinica, fecha) VALUES (?,?,?,?,?)",
            (
                int(paciente_id),
                int(cita_id) if cita_id is not None else None,
                str(especialista),
                texto,
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        conn.commit()
        return True, "Nota clínica guardada de forma privada."
    finally:
        conn.close()


def leer_notas_clinicas_db(paciente_id):
    """Lee las notas clínicas privadas de un paciente."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        return pd.read_sql_query(
            "SELECT fecha, especialista, cita_id, nota_clinica FROM notas_clinicas WHERE paciente_id = ? ORDER BY id DESC",
            conn,
            params=(int(paciente_id),),
        )
    finally:
        conn.close()


def listar_bloqueos_db(especialista=None):
    """Lista los bloqueos de horario registrados por especialistas."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        if especialista:
            return pd.read_sql_query(
                "SELECT id, especialista, sede, fecha, hora_inicio, hora_fin, motivo FROM bloqueos_horario WHERE especialista = ? ORDER BY fecha DESC, hora_inicio",
                conn,
                params=(str(especialista),),
            )
        return pd.read_sql_query(
            "SELECT id, especialista, sede, fecha, hora_inicio, hora_fin, motivo FROM bloqueos_horario ORDER BY fecha DESC, hora_inicio",
            conn,
        )
    finally:
        conn.close()


def guardar_bloqueo_db(especialista, sede, fecha, hora_inicio, hora_fin, motivo="", citas_existentes=None):
    """Registra un bloqueo de horario validando que no choque con citas activas."""
    fecha_str = pd.Timestamp(fecha).strftime("%Y-%m-%d")
    ini_dt = datetime.strptime(f"{fecha_str} {hora_inicio}", "%Y-%m-%d %H:%M")
    fin_dt = datetime.strptime(f"{fecha_str} {hora_fin}", "%Y-%m-%d %H:%M")
    if fin_dt <= ini_dt:
        return False, "La hora de fin del bloqueo debe ser posterior a la de inicio."

    if citas_existentes is not None and not citas_existentes.empty:
        dia_ts = pd.Timestamp(fecha).normalize()
        activas = citas_existentes[
            (citas_existentes["fecha"] == dia_ts)
            & (citas_existentes["profesional"].astype(str).str.strip() == str(especialista).strip())
            & citas_existentes["categoria"].isin(["atendida", "pendiente"])
            & citas_existentes["inicio"].notna()
        ]
        cruce = (activas["inicio"] < pd.Timestamp(fin_dt)) & (activas["fin"] > pd.Timestamp(ini_dt))
        if cruce.any():
            return False, "No puedes bloquear esa franja porque ya tienes una cita agendada ahí."

    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO bloqueos_horario (especialista, sede, fecha, hora_inicio, hora_fin, motivo) VALUES (?,?,?,?,?,?)",
            (str(especialista), str(sede), fecha_str, str(hora_inicio), str(hora_fin), str(motivo or "").strip()),
        )
        conn.commit()
        return True, f"Bloqueo guardado ({fecha_str} {hora_inicio}–{hora_fin})."
    finally:
        conn.close()


def eliminar_bloqueo_db(bloqueo_id):
    """Elimina un bloqueo de horario por ID."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute("DELETE FROM bloqueos_horario WHERE id = ?", (int(bloqueo_id),))
        conn.commit()
    finally:
        conn.close()


def rendimiento_especialista(citas, especialista, valor_cita=300_000):
    """Calcula métricas de rendimiento y ganancia estimada para un especialista (o todos)."""
    sub = citas if not especialista or especialista == "Todos" else citas[citas["profesional"] == especialista]
    if sub.empty:
        return {"atendidas": 0, "perdidas": 0, "cumplimiento": 0.0, "ingresos": 0, "ganancia_neta": 0}
    atendidas = int((sub["categoria"] == "atendida").sum())
    perdidas = int((sub["categoria"] == "perdida").sum())
    cumplimiento = atendidas / (atendidas + perdidas) if (atendidas + perdidas) else 0.0

    trat_df = listar_tratamientos_db()
    margen_promedio = 0.65
    if not trat_df.empty and trat_df["precio"].sum() > 0:
        margen_promedio = float(trat_df["ganancia"].sum() / trat_df["precio"].sum())
    ingresos = int(atendidas * valor_cita)
    ganancia_neta = int(ingresos * margen_promedio)
    return {
        "atendidas": atendidas,
        "perdidas": perdidas,
        "cumplimiento": cumplimiento,
        "ingresos": ingresos,
        "ganancia_neta": ganancia_neta,
    }


def esta_bloqueado_db(rol):
    """Indica si un rol está bloqueado por superar 5 intentos fallidos."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        row = conn.execute("SELECT bloqueado, fallos FROM intentos_login WHERE rol = ?", (str(rol),)).fetchone()
        if not row:
            return False, 0
        return bool(row["bloqueado"]), int(row["fallos"])
    finally:
        conn.close()


def registrar_intento_login_db(rol, exito):
    """Registra intento de login; bloquea al 5.º fallo consecutivo."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        if exito:
            conn.execute("INSERT OR REPLACE INTO intentos_login (rol, fallos, bloqueado) VALUES (?, 0, 0)", (str(rol),))
            conn.commit()
            return False, 0
        row = conn.execute("SELECT fallos, bloqueado FROM intentos_login WHERE rol = ?", (str(rol),)).fetchone()
        fallos = (int(row["fallos"]) if row else 0) + 1
        bloqueado = 1 if fallos >= MAX_INTENTOS_LOGIN else 0
        conn.execute(
            "INSERT OR REPLACE INTO intentos_login (rol, fallos, bloqueado) VALUES (?, ?, ?)",
            (str(rol), fallos, bloqueado),
        )
        conn.commit()
        return bool(bloqueado), fallos
    finally:
        conn.close()


def desbloquear_rol_db(rol):
    """Desbloquea un rol desde Oficina (Administrador)."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute("INSERT OR REPLACE INTO intentos_login (rol, fallos, bloqueado) VALUES (?, 0, 0)", (str(rol),))
        conn.commit()
        return True, f"Acceso de '{rol}' desbloqueado."
    finally:
        conn.close()


def listar_estado_accesos_db():
    """Devuelve el estado de intentos y bloqueos de los roles protegidos."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        return pd.read_sql_query("SELECT rol, fallos, bloqueado FROM intentos_login ORDER BY rol", conn)
    finally:
        conn.close()


def autopilot_llenar_dia_db(citas, resumen, bandeja, fecha_obj):
    """Piloto automático: llena los huecos libres de `fecha_obj` con pacientes prioritarios,
    registra sus invitaciones en `log_mensajes` y devuelve el resumen del día.
    """
    dia_ts = pd.Timestamp(fecha_obj).normalize()
    while dia_ts.weekday() >= 5:
        dia_ts += timedelta(days=1)

    huecos = huecos_del_dia(citas, dia_ts.date())
    if not huecos or bandeja is None or bandeja.empty:
        return {"fecha": dia_ts.strftime("%Y-%m-%d"), "nuevas_asignadas": 0, "detalle": []}

    ya_en_dia = set(citas[citas["fecha"] == dia_ts]["paciente_id"].astype("int64"))
    profs = profesionales_disponibles(citas)
    creadas = []
    idx_cand = 0

    for h in huecos:
        cursor = h.inicio
        while cursor + timedelta(minutes=30) <= h.fin and idx_cand < len(bandeja):
            cand = bandeja.iloc[idx_cand]
            idx_cand += 1
            if int(cand["paciente_id"]) in ya_en_dia:
                continue

            cel_s = resumen.loc[resumen["paciente_id"] == cand["paciente_id"], "celular"]
            cel = cel_s.iloc[0] if not cel_s.empty and pd.notna(cel_s.iloc[0]) else "3000000000"
            if not mensajes.normalizar_celular(cel):
                cel = "3000000000"

            fin_slot = cursor + timedelta(minutes=30)
            ok, cid, _ = reservar_cita_db(
                nombre=cand["nombre"],
                celular=cel,
                email="",
                servicio=(cand["ultimo_servicio"] or "Control odontológico"),
                inicio=cursor,
                fin=fin_slot,
                profesional=profs[0] if profs else "Por asignar",
                citas_existentes=citas,
            )
            if ok:
                actualizar_estado_cita_db(cid, "No confirmado")
                ya_en_dia.add(int(cand["paciente_id"]))
                mensajes.registrar_envio_db(
                    cand["paciente_id"],
                    cand["nombre"],
                    "Piloto Automático IA",
                    "WhatsApp",
                    mensajes.normalizar_celular(cel) or cel,
                    f"Cita asignada {cursor:%d/%m %H:%M}",
                    f"Hola {str(cand['nombre']).split(' ')[0]}, te asignamos espacio el {cursor:%d/%m %H:%M}. Confirma o cancela en tu portal.",
                    "Enviado automático",
                    f"Cita #{cid}",
                )
                creadas.append({
                    "cita_id": int(cid),
                    "paciente": cand["nombre"],
                    "hora": f"{cursor:%H:%M}–{fin_slot:%H:%M}",
                    "semaforo": cand["semaforo"],
                    "estado": "No confirmado",
                })
            cursor = fin_slot

    return {
        "fecha": dia_ts.strftime("%Y-%m-%d"),
        "nuevas_asignadas": len(creadas),
        "detalle": creadas,
    }


def procesar_respuesta_paciente_db(cita_id, accion, citas_existentes=None, bandeja=None, resumen=None):
    """Recibe respuesta automática del paciente (confirmar o cancelar).
    Si cancela, anula la cita, libera el hueco y reasigna automáticamente al siguiente candidato.
    """
    if accion == "confirmar":
        ok, msg = actualizar_estado_cita_db(cita_id, "Confirmado")
        return {"ok": ok, "mensaje": f"✅ {msg}", "reasignada": None}

    ok, msg = actualizar_estado_cita_db(cita_id, "Anulado")
    if not ok:
        return {"ok": False, "mensaje": f"⚠️ {msg}", "reasignada": None}

    reasignada = None
    if citas_existentes is not None and not citas_existentes.empty and bandeja is not None and not bandeja.empty:
        fila_c = citas_existentes[citas_existentes["cita_id"] == int(cita_id)]
        if not fila_c.empty and pd.notna(fila_c.iloc[0]["inicio"]):
            ini = pd.Timestamp(fila_c.iloc[0]["inicio"]).to_pydatetime()
            fin = pd.Timestamp(fila_c.iloc[0]["fin"]).to_pydatetime()
            pid_ant = int(fila_c.iloc[0]["paciente_id"])
            cands = bandeja[bandeja["paciente_id"] != pid_ant]
            if not cands.empty:
                sig = cands.iloc[0]
                cel = "3000000000"
                if resumen is not None and not resumen.empty:
                    cs = resumen.loc[resumen["paciente_id"] == sig["paciente_id"], "celular"]
                    if not cs.empty and mensajes.normalizar_celular(cs.iloc[0]):
                        cel = cs.iloc[0]
                ok_r, cid_r, _ = reservar_cita_db(
                    nombre=sig["nombre"],
                    celular=cel,
                    email="",
                    servicio=(sig["ultimo_servicio"] or "Control odontológico"),
                    inicio=ini,
                    fin=fin,
                    profesional=fila_c.iloc[0]["profesional"] or "Por asignar",
                )
                if ok_r:
                    actualizar_estado_cita_db(cid_r, "No confirmado")
                    reasignada = {"cita_id": int(cid_r), "paciente": sig["nombre"], "hora": f"{ini:%H:%M}–{fin:%H:%M}"}

    return {"ok": True, "mensaje": f"❌ {msg}", "reasignada": reasignada}


def candidatos_para_hueco(bandeja, resumen, hueco, cantidad=3, excluir=()):
    """Lista de espera: a quién ofrecerle un espacio libre (alto valor primero).

    `excluir` evita ofrecerle a la misma persona varios espacios del mismo día.
    """
    if bandeja is None or bandeja.empty:
        return pd.DataFrame()
    posibles = bandeja[bandeja["whatsapp"].notna() & (bandeja["canal"] == "WhatsApp")
                       & ~bandeja["paciente_id"].isin(list(excluir))].copy()
    posibles = posibles.sort_values(["prioridad"], ascending=False).head(cantidad)
    filas = []
    for _, p in posibles.iterrows():
        texto = mensajes.escribir(
            "oferta_cupo", nombre=p["nombre"].split(" ")[0],
            fecha=f"{DIAS_SEMANA[hueco.inicio.weekday()].lower()} {hueco.inicio:%d/%m}",
            hora=f"{hueco.inicio:%I:%M %p}".lstrip("0"),
            servicio=(p["ultimo_servicio"] or "tratamiento").lower())
        celular = resumen.loc[resumen["paciente_id"] == p["paciente_id"], "celular"].iloc[0]
        filas.append({
            "paciente_id": p["paciente_id"], "nombre": p["nombre"], "segmento": p["segmento"],
            "motivo": p["motivo"], "prioridad": p["prioridad"],
            "whatsapp": mensajes.enlace_whatsapp(celular, texto), "mensaje": texto,
        })
    return pd.DataFrame(filas)


def citas_del_dia(citas, resumen, dia):
    """Vista operativa: las citas de un día con el semáforo de cada paciente."""
    dia = pd.Timestamp(dia).normalize()
    del_dia = citas[citas["fecha"] == dia].merge(
        resumen[["paciente_id", "semaforo", "motivos", "celular", "email", "segmento"]],
        on="paciente_id", how="left")
    filas = []
    for _, c in del_dia.sort_values("inicio").iterrows():
        enlace = None
        if c["categoria"] == "pendiente" and not c["confirmada"]:
            texto = mensajes.escribir(
                "confirmacion", nombre=c["nombre"].split(" ")[0],
                fecha=f"{DIAS_SEMANA[dia.weekday()].lower()} {dia:%d/%m}",
                hora=f"{c['inicio']:%I:%M %p}".lstrip("0") if pd.notna(c["inicio"]) else "",
                profesional=c["profesional"])
            enlace = mensajes.enlace_whatsapp(c["celular"], texto)
        filas.append({
            "hora": f"{c['inicio']:%H:%M}" if pd.notna(c["inicio"]) else "",
            "nombre": c["nombre"],
            "servicio": c["servicio"],
            "profesional": c["profesional"],
            "estado": c["estado"],
            "semaforo": c["semaforo"],
            "segmento": c["segmento"],
            "confirmar": enlace,
        })
    return pd.DataFrame(filas)


# ---------------------------------------------------------------------------
# Capa 4 · Indicadores
# ---------------------------------------------------------------------------

def indicadores(citas, resumen, bandeja, desde, hasta):
    """KPIs del periodo elegido (solo citas ya ocurridas)."""
    periodo = citas[(citas["fecha"] >= pd.Timestamp(desde)) & (citas["fecha"] <= pd.Timestamp(hasta))]
    total = len(periodo)
    conteo = periodo["categoria"].value_counts()
    atendidas, perdidas = conteo.get("atendida", 0), conteo.get("perdida", 0)
    reprog = conteo.get("reprogramada", 0)

    ocupacion = None
    con_hora = periodo[periodo["inicio"].notna()]
    if not con_hora.empty:
        dias = pd.date_range(desde, hasta, freq="D")
        disponibles = sum(
            (datetime.combine(date.min, f) - datetime.combine(date.min, i)).seconds / 60
            for d in dias for i, f in HORARIO.get(d.weekday(), []))
        usados = con_hora[con_hora["categoria"] == "atendida"]["duracion_min"].sum()
        ocupacion = usados / disponibles if disponibles else None

    return {
        "citas": total,
        "pct_atendidas": atendidas / total if total else 0,
        "pct_perdidas": perdidas / total if total else 0,
        "pct_reprogramadas": reprog / total if total else 0,
        "cumplimiento": atendidas / (atendidas + perdidas) if (atendidas + perdidas) else 0,
        "ocupacion": ocupacion,
        "pacientes": len(resumen),
        "rojos": int((resumen["semaforo"] == "🔴 Rojo").sum()),
        "amarillos": int((resumen["semaforo"] == "🟡 Amarillo").sum()),
        "por_recuperar": 0 if bandeja is None else len(bandeja),
        "alto_valor_por_recuperar": 0 if bandeja is None or bandeja.empty
        else int((bandeja["segmento"] != "General").sum()),
    }


def rank_cumplidas(citas, por):
    """Rank de citas cumplidas: % de citas atendidas sobre (atendidas + perdidas).

    `por` puede ser: "profesional", "dia_semana", "franja" o "servicio".
    """
    base = citas[citas["categoria"].isin(["atendida", "perdida"])].copy()
    if base.empty:
        return pd.DataFrame()
    base["dia_semana"] = base["fecha"].dt.weekday.map(lambda d: DIAS_SEMANA[d])
    base["franja"] = base["inicio"].apply(
        lambda x: "Sin hora" if pd.isna(x) else ("Mañana" if x.hour < 12 else "Tarde"))
    if por == "servicio":
        base = base[base["servicio"].fillna("") != ""]
    tabla = (base.groupby(por)["categoria"]
             .agg(atendidas=lambda s: (s == "atendida").sum(),
                  perdidas=lambda s: (s == "perdida").sum())
             .reset_index())
    tabla["cumplimiento"] = tabla["atendidas"] / (tabla["atendidas"] + tabla["perdidas"])
    return tabla.sort_values("cumplimiento", ascending=False).reset_index(drop=True)


def ingreso_recuperable(bandeja, valor_cita=300_000, tasa=0.2):
    """Estimación simple: pacientes por recuperar × tasa de éxito × valor por cita."""
    n = 0 if bandeja is None else len(bandeja)
    return n * tasa * valor_cita


# ---------------------------------------------------------------------------
# Atajo: todo el análisis en una llamada
# ---------------------------------------------------------------------------

def analizar(archivo_estados, archivo_agenda=None, corte=None):
    estados = cargar_estados(archivo_estados)
    agenda = cargar_agenda(archivo_agenda) if archivo_agenda is not None else None
    citas = unir(estados, agenda)
    if corte is None:
        corte = citas["fecha"].max()
    resumen = resumen_pacientes(citas, agenda, corte)
    bandeja = bandeja_recuperacion(resumen)
    return citas, resumen, bandeja
