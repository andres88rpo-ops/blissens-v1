"""
Mensajes con la voz de marca de Blissens y enlaces para enviarlos.

Las plantillas salen de "10 voz de marca.md": cercanas, claras, sin culpa,
hablando del resultado ("tu futura sonrisa"). Español para pacientes locales
e inglés para internacionales.
"""

import json
import re
import smtplib
from datetime import datetime
from email.message import EmailMessage
from urllib.parse import quote
from urllib.request import Request, urlopen

import pandas as pd

FIRMA = "Equipo Blissens · Tu futura sonrisa"
DIRECCION = "C.C. El Tesoro, Torre Médica 2, consultorio 1156"

PLANTILLAS = {
    "confirmacion": (
        "Hola, {nombre}. Te esperamos el {fecha} a las {hora} con {profesional} "
        "en Blissens, " + DIRECCION + ". ¿Nos confirmas tu asistencia? "
        "Responde 1 para confirmar o 2 si necesitas otra fecha.\n" + FIRMA
    ),
    "cancelo": (
        "Hola, {nombre}. Gracias por avisarnos. Para que tu {servicio} siga avanzando "
        "queremos ayudarte a encontrar una nueva fecha. ¿Te queda mejor en la mañana "
        "o en la tarde?\n" + FIRMA
    ),
    "reprogramacion": (
        "Hola, {nombre}. Quedamos pendientes de tu nueva cita para {servicio}. "
        "¿Te agendamos esta semana? ¿Mañana o tarde?\n" + FIRMA
    ),
    "plan_a_medias": (
        "Hola, {nombre}. Dicen que la decisión más difícil es volver a empezar, "
        "y aquí estamos para acompañarte. Retomar tu {servicio} ahora te acerca a "
        "tu futura sonrisa. ¿Agendamos en la mañana o en la tarde?\n" + FIRMA
    ),
    "nuevo_sin_tratamiento": (
        "Hola, {nombre}. Fue un gusto conocerte en Blissens. Tu plan ya está listo "
        "para que empecemos a construir tu futura sonrisa. ¿Te gustaría agendar "
        "la primera sesión? ¿Mañana o tarde?\n" + FIRMA
    ),
    "oferta_cupo": (
        "Hola, {nombre}. Se nos liberó un espacio el {fecha} a las {hora}. "
        "¿Te gustaría tomarlo para tu {servicio}? Responde 1 y te lo reservamos.\n" + FIRMA
    ),
    "internacional": (
        "Hi {nombre}, this is Blissens in Medellín. We'd love to help you continue "
        "your {servicio}. Tell us your travel dates and we'll organize your "
        "appointments so you can enjoy the city while we take care of your smile.\n"
        "Blissens Team · Your future smile"
    ),
    "deportista": (
        "Hola, {nombre}. Sabemos que tu calendario manda. ¿Cuándo es tu próxima "
        "competencia? Planeamos tu {servicio} para que no interfiera con tu "
        "preparación.\n" + FIRMA
    ),
}


def normalizar_celular(valor):
    """Deja solo dígitos y agrega el indicativo de Colombia si falta.

    Ejemplos:
        "573001234567" -> "573001234567"
        "3001234567"   -> "573001234567"
        "-" o vacío    -> None
    """
    if valor is None:
        return None
    texto = re.sub(r"\D", "", str(valor).split(".")[0])
    if len(texto) == 10 and texto.startswith("3"):
        texto = "57" + texto
    return texto if len(texto) >= 11 else None


def obtener_plantillas():
    """Devuelve las plantillas combinando las personalizadas en SQLite con las por defecto."""
    plantillas = dict(PLANTILLAS)
    try:
        from init_db import get_connection, init_db
        init_db()
        conn = get_connection()
        filas = conn.execute("SELECT clave, texto FROM plantillas_mensajes").fetchall()
        conn.close()
        for fila in filas:
            if fila["clave"] in plantillas and fila["texto"]:
                plantillas[fila["clave"]] = fila["texto"]
    except Exception:
        pass
    return plantillas


def guardar_plantilla_db(clave, texto):
    """Guarda o actualiza una plantilla personalizada en SQLite."""
    if clave not in PLANTILLAS:
        return False, "Plantilla desconocida."
    texto_limpio = str(texto or "").strip()
    if not texto_limpio:
        return False, "El texto de la plantilla no puede estar vacío."
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO plantillas_mensajes (clave, texto, actualizado_en) VALUES (?,?,?)",
            (clave, texto_limpio, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        conn.commit()
        return True, f"Plantilla '{clave}' guardada correctamente."
    finally:
        conn.close()


def restaurar_plantillas_db():
    """Elimina las personalizaciones en SQLite para volver a los textos originales."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute("DELETE FROM plantillas_mensajes")
        conn.commit()
    finally:
        conn.close()


def escribir(plantilla, **datos):
    """Rellena una plantilla. Si falta un dato, deja un texto genérico."""
    valores = {
        "nombre": "",
        "servicio": "tratamiento",
        "fecha": "",
        "hora": "",
        "profesional": "tu especialista",
    }
    valores.update({k: v for k, v in datos.items() if v})
    plantillas = obtener_plantillas()
    return plantillas[plantilla].format(**valores)


def enlace_whatsapp(celular, texto):
    """Crea un enlace wa.me que abre WhatsApp con el mensaje ya escrito."""
    numero = normalizar_celular(celular)
    if not numero:
        return None
    return f"https://wa.me/{numero}?text={quote(texto)}"


def enlace_correo(correo, texto, asunto="Blissens · Tu futura sonrisa"):
    """Crea un enlace mailto para el canal alterno."""
    if not correo or "@" not in str(correo):
        return None
    return f"mailto:{correo}?subject={quote(asunto)}&body={quote(texto)}"


def enviar_correo_smtp(destinatario, asunto, cuerpo, smtp_host, smtp_port, usuario, password):
    """Envía un correo electrónico usando SMTP con STARTTLS."""
    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = usuario
    msg["To"] = destinatario
    msg.set_content(cuerpo)

    with smtplib.SMTP(smtp_host, int(smtp_port), timeout=15) as server:
        server.starttls()
        server.login(usuario, password)
        server.send_message(msg)


def enviar_webhook_whatsapp(webhook_url, numero, nombre, texto, campana):
    """Envía un payload JSON a un webhook externo de WhatsApp (ej. n8n, Make, Meta proxy)."""
    payload = json.dumps({
        "numero": numero,
        "nombre": nombre,
        "mensaje": texto,
        "campana": campana,
    }).encode("utf-8")
    req = Request(webhook_url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(req, timeout=15) as resp:
        return resp.status


def registrar_envio_db(paciente_id, nombre, campana, canal, destino, asunto, mensaje, estado, detalle=""):
    """Guarda un registro de envío automático en la tabla SQLite `log_mensajes`."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO log_mensajes (
                   fecha_envio, paciente_id, nombre, campana, canal,
                   destino, asunto, mensaje, estado, detalle
               ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                int(paciente_id) if paciente_id is not None else None,
                str(nombre),
                str(campana),
                str(canal),
                str(destino or ""),
                str(asunto or ""),
                str(mensaje),
                str(estado),
                str(detalle or ""),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def leer_log_envios_db(limite=100):
    """Lee los últimos registros de `log_mensajes` desde SQLite."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        df = pd.read_sql_query(
            f"SELECT id, fecha_envio, nombre, campana, canal, destino, estado, detalle "
            f"FROM log_mensajes ORDER BY id DESC LIMIT {int(limite)}",
            conn,
        )
        return df
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def leer_log_paciente_db(paciente_id, limite=50):
    """Lee el historial de mensajes enviados a un paciente específico."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        df = pd.read_sql_query(
            "SELECT fecha_envio, campana, canal, destino, estado, detalle, mensaje "
            "FROM log_mensajes WHERE paciente_id = ? ORDER BY id DESC LIMIT ?",
            conn,
            params=(int(paciente_id), int(limite)),
        )
        return df
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()


def analitica_campanas_db():
    """Devuelve métricas agregadas de `log_mensajes` por canal, campaña y estado."""
    from init_db import get_connection, init_db
    init_db()
    conn = get_connection()
    try:
        df = pd.read_sql_query("SELECT campana, canal, estado FROM log_mensajes", conn)
        if df.empty:
            return {"total": 0, "por_canal": pd.DataFrame(), "por_campana": pd.DataFrame()}
        por_canal = (
            df.groupby(["canal", "estado"])
            .size()
            .reset_index(name="cantidad")
            .sort_values("cantidad", ascending=False)
        )
        por_campana = (
            df.groupby(["campana", "canal"])
            .size()
            .unstack(fill_value=0)
            .reset_index()
        )
        return {"total": len(df), "por_canal": por_canal, "por_campana": por_campana}
    except Exception:
        return {"total": 0, "por_canal": pd.DataFrame(), "por_campana": pd.DataFrame()}
    finally:
        conn.close()


def ya_enviado_hoy_db(paciente_id, campana, canal):
    """Indica si ya existe un registro enviado/en cola hoy para ese paciente, campaña y canal."""
    from init_db import get_connection, init_db
    init_db()
    hoy = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT 1 FROM log_mensajes "
            "WHERE paciente_id = ? AND campana = ? AND canal = ? "
            "AND fecha_envio LIKE ? AND estado != 'Omitido' LIMIT 1",
            (int(paciente_id), str(campana), str(canal), f"{hoy}%"),
        ).fetchone()
        return row is not None
    except Exception:
        return False
    finally:
        conn.close()


def construir_cola_mensajes(citas, resumen, bandeja, dia, campana):
    """Prepara la cola de mensajes personalizados para WhatsApp y Correo según la campaña."""
    dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    filas = []

    if campana == "Confirmación de citas":
        dia_ts = pd.Timestamp(dia).normalize()
        del_dia = citas[
            (citas["fecha"] == dia_ts)
            & (citas["categoria"] == "pendiente")
            & (~citas["confirmada"])
        ].merge(
            resumen[["paciente_id", "celular", "email"]],
            on="paciente_id",
            how="left",
        )
        for _, c in del_dia.sort_values("inicio").iterrows():
            hora_txt = f"{c['inicio']:%I:%M %p}".lstrip("0") if pd.notna(c["inicio"]) else ""
            texto = escribir(
                "confirmacion",
                nombre=str(c["nombre"]).split(" ")[0],
                fecha=f"{dias_semana[dia_ts.weekday()].lower()} {dia_ts:%d/%m}",
                hora=hora_txt,
                profesional=c["profesional"],
            )
            asunto = f"Confirmación de cita · {dia_ts:%d/%m} {hora_txt}".strip()
            filas.append({
                "paciente_id": int(c["paciente_id"]),
                "nombre": c["nombre"],
                "campana": campana,
                "celular": c["celular"] if pd.notna(c["celular"]) else "",
                "email": c["email"] if pd.notna(c["email"]) else "",
                "asunto": asunto,
                "mensaje": texto,
                "whatsapp": enlace_whatsapp(c["celular"], texto),
                "correo": enlace_correo(c["email"], texto, asunto=asunto),
            })

    elif campana == "Recuperación de pacientes":
        if bandeja is not None and not bandeja.empty:
            merged = bandeja.merge(
                resumen[["paciente_id", "celular", "email"]],
                on="paciente_id",
                how="left",
            )
            for _, p in merged.iterrows():
                asunto = f"Blissens · Retomemos tu {str(p['ultimo_servicio'] or 'sonrisa').lower()}"
                filas.append({
                    "paciente_id": int(p["paciente_id"]),
                    "nombre": p["nombre"],
                    "campana": f"{campana} ({p['etapa']})",
                    "celular": p["celular"] if pd.notna(p["celular"]) else "",
                    "email": p["email"] if pd.notna(p["email"]) else "",
                    "asunto": asunto,
                    "mensaje": p["mensaje"],
                    "whatsapp": p["whatsapp"],
                    "correo": p["correo"],
                })

    elif campana == "Citas próximas (72h)":
        desde_ts = pd.Timestamp(dia).normalize()
        hasta_ts = desde_ts + pd.Timedelta(days=3)
        proximas = citas[
            (citas["fecha"] >= desde_ts)
            & (citas["fecha"] <= hasta_ts)
            & (citas["categoria"] == "pendiente")
        ].merge(
            resumen[["paciente_id", "celular", "email"]],
            on="paciente_id",
            how="left",
        )
        for _, c in proximas.sort_values(["fecha", "inicio"]).iterrows():
            fecha_c = pd.Timestamp(c["fecha"])
            hora_txt = f"{c['inicio']:%I:%M %p}".lstrip("0") if pd.notna(c["inicio"]) else ""
            texto = escribir(
                "confirmacion",
                nombre=str(c["nombre"]).split(" ")[0],
                fecha=f"{dias_semana[fecha_c.weekday()].lower()} {fecha_c:%d/%m}",
                hora=hora_txt,
                profesional=c["profesional"],
            )
            asunto = f"Recordatorio de cita Blissens · {fecha_c:%d/%m}"
            filas.append({
                "paciente_id": int(c["paciente_id"]),
                "nombre": c["nombre"],
                "campana": campana,
                "celular": c["celular"] if pd.notna(c["celular"]) else "",
                "email": c["email"] if pd.notna(c["email"]) else "",
                "asunto": asunto,
                "mensaje": texto,
                "whatsapp": enlace_whatsapp(c["celular"], texto),
                "correo": enlace_correo(c["email"], texto, asunto=asunto),
            })

    return pd.DataFrame(filas)


def ejecutar_automatizacion(cola, canales, modo_real=False, smtp_cfg=None, webhook_wa=None, evitar_duplicados=True):
    """Ejecuta el envío o registro en cola de los mensajes seleccionados y guarda el log en SQLite.

    Devuelve `(enviados, fallidos, omitidos)`.
    """
    enviados, fallidos, omitidos = 0, 0, 0
    if cola is None or cola.empty:
        return enviados, fallidos, omitidos

    smtp_cfg = smtp_cfg or {}
    smtp_listo = all(
        str(smtp_cfg.get(k, "")).strip()
        for k in ("host", "port", "usuario", "password")
    )
    webhook_listo = bool(str(webhook_wa or "").strip())

    for _, fila in cola.iterrows():
        for canal in canales:
            if evitar_duplicados and ya_enviado_hoy_db(fila["paciente_id"], fila["campana"], canal):
                omitidos += 1
                continue

            if canal == "WhatsApp":
                numero = normalizar_celular(fila.get("celular"))
                if not numero:
                    omitidos += 1
                    registrar_envio_db(
                        fila["paciente_id"], fila["nombre"], fila["campana"],
                        "WhatsApp", "", fila["asunto"], fila["mensaje"],
                        "Omitido", "Sin celular válido",
                    )
                    continue
                if modo_real and webhook_listo:
                    try:
                        status = enviar_webhook_whatsapp(
                            webhook_wa.strip(), numero, fila["nombre"], fila["mensaje"], fila["campana"]
                        )
                        enviados += 1
                        registrar_envio_db(
                            fila["paciente_id"], fila["nombre"], fila["campana"],
                            "WhatsApp", numero, fila["asunto"], fila["mensaje"],
                            "Enviado (Webhook)", f"HTTP {status}",
                        )
                    except Exception as exc:
                        fallidos += 1
                        registrar_envio_db(
                            fila["paciente_id"], fila["nombre"], fila["campana"],
                            "WhatsApp", numero, fila["asunto"], fila["mensaje"],
                            "Error", str(exc),
                        )
                else:
                    enviados += 1
                    registrar_envio_db(
                        fila["paciente_id"], fila["nombre"], fila["campana"],
                        "WhatsApp", numero, fila["asunto"], fila["mensaje"],
                        "En cola / Listo", "Enlace wa.me generado (sin webhook activo)",
                    )

            elif canal == "Correo":
                correo = str(fila.get("email") or "").strip()
                if "@" not in correo:
                    omitidos += 1
                    registrar_envio_db(
                        fila["paciente_id"], fila["nombre"], fila["campana"],
                        "Correo", "", fila["asunto"], fila["mensaje"],
                        "Omitido", "Sin correo válido",
                    )
                    continue
                if modo_real and smtp_listo:
                    try:
                        enviar_correo_smtp(
                            correo,
                            fila["asunto"],
                            fila["mensaje"],
                            smtp_cfg["host"].strip(),
                            smtp_cfg["port"],
                            smtp_cfg["usuario"].strip(),
                            smtp_cfg["password"],
                        )
                        enviados += 1
                        registrar_envio_db(
                            fila["paciente_id"], fila["nombre"], fila["campana"],
                            "Correo", correo, fila["asunto"], fila["mensaje"],
                            "Enviado (SMTP)", "Entrega SMTP exitosa",
                        )
                    except Exception as exc:
                        fallidos += 1
                        registrar_envio_db(
                            fila["paciente_id"], fila["nombre"], fila["campana"],
                            "Correo", correo, fila["asunto"], fila["mensaje"],
                            "Error", str(exc),
                        )
                else:
                    enviados += 1
                    registrar_envio_db(
                        fila["paciente_id"], fila["nombre"], fila["campana"],
                        "Correo", correo, fila["asunto"], fila["mensaje"],
                        "En cola / Listo", "Simulado / enlace mailto listo (sin SMTP activo)",
                    )

    return enviados, fallidos, omitidos


def notificar_reserva_cliente(cita_id, paciente_id, nombre, celular, email, servicio, inicio):
    """Registra la confirmación automática (WhatsApp y Correo) cuando un paciente reserva en línea."""
    dias_semana = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    fecha_txt = f"{dias_semana[inicio.weekday()].lower()} {inicio:%d/%m}"
    hora_txt = f"{inicio:%I:%M %p}".lstrip("0")
    texto = escribir(
        "confirmacion",
        nombre=str(nombre).split(" ")[0],
        fecha=fecha_txt,
        hora=hora_txt,
        profesional="el equipo de Blissens",
    )
    asunto = f"Reserva confirmada #{cita_id} · {servicio} ({inicio:%d/%m %H:%M})"
    cola = pd.DataFrame([{
        "paciente_id": int(paciente_id),
        "nombre": str(nombre).title(),
        "campana": "Reserva en línea (Paciente)",
        "celular": str(celular or ""),
        "email": str(email or ""),
        "asunto": asunto,
        "mensaje": texto,
        "whatsapp": enlace_whatsapp(celular, texto),
        "correo": enlace_correo(email, texto, asunto=asunto),
    }])
    canales = ["WhatsApp"] + (["Correo"] if email and "@" in str(email) else [])
    return ejecutar_automatizacion(cola, canales=canales, modo_real=False, evitar_duplicados=False)
