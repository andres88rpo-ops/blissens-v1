"""
Panel de agenda y recuperación de pacientes · Blissens Odontología
MVP del equipo JavaPues (Hackatón EstudIA).

Ejecutar:
    streamlit run app.py
"""

import io
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import mensajes
import motor
from init_db import init_db

# Inicializar la base SQLite al arrancar la aplicación
init_db()

CARPETA = Path(__file__).parent
DEMO_ESTADOS = CARPETA / "datos_demo" / "Agenda citas y estados (demo).xlsx"
DEMO_AGENDA = CARPETA / "datos_demo" / "Agenda y citas (demo).xlsx"
CORTE_DEMO = date(2026, 11, 20)

ROLES = ["Administrador", "Recepción", "Especialista", "Paciente"]
PINS_ROL = {
    "Administrador": os.getenv("BLISSENS_PIN_ADMIN", "2026"),
    "Recepción": os.getenv("BLISSENS_PIN_RECEPCION", "1234"),
    "Especialista": os.getenv("BLISSENS_PIN_ESPECIALISTA", "5678"),
}
SERVICIOS_CLIENTE = {
    "Valoración odontológica": {"duracion": 30, "especialistas": ["Sara López", "Juan Manuel Olarte"]},
    "Limpieza dental": {"duracion": 60, "especialistas": ["Sara López"]},
    "Control de ortodoncia": {"duracion": 30, "especialistas": ["Juan Manuel Olarte"]},
    "Blanqueamiento": {"duracion": 60, "especialistas": ["Sara López"]},
    "Diseño de sonrisa": {"duracion": 60, "especialistas": ["Juan Manuel Olarte", "Sara López"]},
    "Urgencia odontológica": {"duracion": 30, "especialistas": ["Sara López", "Juan Manuel Olarte"]},
}

st.set_page_config(page_title="Blissens · Panel de agenda", page_icon="🦷", layout="wide")

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.8rem !important;
        padding-left: 1.8rem !important;
        padding-right: 4.6rem !important;
        max-width: 100% !important;
    }
    .blissens-table-wrap {
        width: 100%;
        border: 1px solid #E9DDF0;
        border-radius: 12px;
        overflow: hidden;
        background: #FFFFFF;
        box-shadow: 0 4px 16px rgba(139, 92, 246, 0.06);
    }
    .blissens-table {
        width: 100%;
        border-collapse: collapse;
        table-layout: auto;
        font-size: clamp(0.78rem, 0.9vw, 0.9rem);
        color: #2B2238;
    }
    .blissens-table th {
        text-align: left;
        padding: 0.55rem 0.5rem;
        background: #F3EBF9;
        color: #5B21B6;
        font-weight: 600;
        border-bottom: 1px solid #E4D4F4;
        white-space: normal;
    }
    .blissens-table td {
        padding: 0.5rem 0.5rem;
        border-bottom: 1px solid #F3EEF7;
        vertical-align: middle;
        overflow-wrap: break-word;
        word-break: normal;
    }
    .blissens-table td:first-child, .blissens-table th:first-child {
        white-space: nowrap;
    }
    .blissens-table tr:last-child td {
        border-bottom: none;
    }
    .blissens-table tr:hover td {
        background: rgba(244, 114, 182, 0.09);
    }
    .blissens-link-btn {
        display: inline-block;
        padding: 0.24rem 0.55rem;
        border-radius: 999px;
        background: rgba(244, 114, 182, 0.14);
        color: #9D174D !important;
        text-decoration: none !important;
        font-weight: 500;
        white-space: nowrap;
        text-align: center;
        border: 1px solid rgba(219, 39, 119, 0.28);
    }
    .blissens-link-btn:hover {
        background: rgba(147, 197, 253, 0.28);
        color: #1E40AF !important;
        border-color: rgba(59, 130, 246, 0.45);
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# --- Estilo de marca: fondo pastel claro + degradado lila-rosa-azul ---
st.markdown(
    '<h1 style="font-size:2.4rem;font-weight:600;letter-spacing:.14em;margin-bottom:0;'
    'background:linear-gradient(135deg,#8B5CF6 0%,#EC4899 50%,#3B82F6 100%);'
    '-webkit-background-clip:text;background-clip:text;color:transparent;">BLISSENS</h1>'
    '<p style="color:#6D597A;letter-spacing:.08em;margin-top:0;">'
    'Panel de agenda y recuperación de pacientes · Tu futura sonrisa</p>',
    unsafe_allow_html=True,
)


def siguiente_dia_habil(d):
    """Siguiente día de lunes a viernes (para abrir el panel en un día con agenda)."""
    d = d + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# Nombres bonitos para las columnas de las tablas.
NOMBRES = {
    "hora": "Hora", "nombre": "Paciente", "servicio": "Servicio", "profesional": "Profesional",
    "estado": "Estado", "semaforo": "Semáforo", "segmento": "Segmento", "confirmar": "Confirmar",
    "puntos_riesgo": "Puntos", "motivos": "Por qué", "ultimo_estado": "Último estado",
    "ultima_fecha": "Última cita", "proxima_cita": "Próxima cita", "n_atendidas": "Atendidas",
    "n_perdidas": "Perdidas", "n_cambios": "Cambios de fecha", "prioridad": "Prioridad",
    "motivo": "Motivo", "ultimo_servicio": "Último servicio", "dias": "Días", "etapa": "Etapa",
    "canal": "Canal", "whatsapp": "WhatsApp", "correo": "Correo", "mensaje": "Mensaje sugerido",
    "atendidas": "Atendidas", "perdidas": "Perdidas", "cumplimiento": "Cumplimiento",
    "dia_semana": "Día", "franja": "Franja",
}


def bonita(df):
    return df.rename(columns=NOMBRES)


def _render_tabla_responsiva(df, link_cols=None):
    """Renderiza una tabla HTML responsiva al 100% del ancho sin barra horizontal."""
    import html

    link_cols = link_cols or {}
    ths = "".join(f"<th>{html.escape(str(col))}</th>" for col in df.columns)
    filas_html = []
    for _, row in df.iterrows():
        tds = []
        for col in df.columns:
            val = row[col]
            if col in link_cols and val and str(val).startswith(("http://", "https://", "mailto:")):
                url = html.escape(str(val), quote=True)
                etiqueta = html.escape(link_cols[col])
                tds.append(f'<td><a class="blissens-link-btn" href="{url}" target="_blank">{etiqueta}</a></td>')
            else:
                txt = "" if pd.isna(val) else str(val)
                tds.append(f"<td>{html.escape(txt)}</td>")
        filas_html.append(f"<tr>{''.join(tds)}</tr>")

    tabla_html = (
        '<div class="blissens-table-wrap">'
        f'<table class="blissens-table"><thead><tr>{ths}</tr></thead>'
        f'<tbody>{"".join(filas_html)}</tbody></table>'
        "</div>"
    )
    st.markdown(tabla_html, unsafe_allow_html=True)


def _a_excel_bytes(hojas):
    """Convierte un diccionario `{nombre_hoja: DataFrame}` en bytes `.xlsx` listos para descargar."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for nombre_hoja, df in hojas.items():
            df_export = df.copy()
            for col in df_export.columns:
                if pd.api.types.is_datetime64_any_dtype(df_export[col]):
                    df_export[col] = df_export[col].dt.strftime("%Y-%m-%d %H:%M").fillna("")
            df_export.to_excel(writer, sheet_name=nombre_hoja[:31], index=False)
    buffer.seek(0)
    return buffer.getvalue()


if "rol" not in st.session_state:
    st.session_state.rol = None
if "rol_autenticado" not in st.session_state:
    st.session_state.rol_autenticado = None

# ---------------------------------------------------------------------------
# Pantalla de bienvenida estilo tarjeta (barra lateral solo con marca)
# ---------------------------------------------------------------------------
if st.session_state.rol is None:
    with st.sidebar:
        st.markdown(
            """
            <div style="display:flex;flex-direction:column;align-items:center;text-align:center;padding:1.2rem 0.4rem;">
              <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="110" height="110"
                   style="filter:drop-shadow(0 4px 14px rgba(217,107,166,0.28));">
                <defs>
                  <linearGradient id="blissensRingW" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stop-color="#C4B5FD"/>
                    <stop offset="50%" stop-color="#F472B6"/>
                    <stop offset="100%" stop-color="#93C5FD"/>
                  </linearGradient>
                  <linearGradient id="blissensLettersW" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stop-color="#7C3AED"/>
                    <stop offset="50%" stop-color="#DB2777"/>
                    <stop offset="100%" stop-color="#2563EB"/>
                  </linearGradient>
                </defs>
                <circle cx="100" cy="100" r="94" fill="#FFF9FC" stroke="url(#blissensRingW)" stroke-width="5"/>
                <circle cx="100" cy="100" r="83" fill="none" stroke="url(#blissensRingW)" stroke-width="1.5" stroke-opacity="0.55"/>
                <text x="86" y="102" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="78" font-weight="400" fill="url(#blissensLettersW)">B</text>
                <text x="112" y="144" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="78" font-weight="400" fill="url(#blissensLettersW)">S</text>
              </svg>
              <div style="margin-top:0.7rem;font-size:1.1rem;font-weight:700;letter-spacing:0.22em;
                          background:linear-gradient(135deg,#8B5CF6 0%,#EC4899 50%,#3B82F6 100%);
                          -webkit-background-clip:text;background-clip:text;color:transparent;">
                BLISSENS
              </div>
              <div style="font-size:0.75rem;color:#6D597A;letter-spacing:0.08em;margin-bottom:1.6rem;">
                ODONTOLOGÍA · MEDELLÍN
              </div>
              <div style="font-size:1.35rem;font-weight:700;color:#2B2238;line-height:1.25;margin-bottom:0.65rem;">
                Cada cita,<br>una sonrisa.
              </div>
              <div style="font-size:0.86rem;color:#5B4B6B;line-height:1.45;margin-bottom:1.8rem;">
                Gestión de citas, recordatorios, historia clínica y seguimiento de pacientes en un solo lugar.
              </div>
              <div style="font-size:0.72rem;color:#8B5CF6;letter-spacing:0.04em;">
                MVP · Hackatón EstudIA · Equipo JavaPues
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        """
        <div style="font-size:0.78rem;font-weight:700;letter-spacing:0.14em;color:#8B5CF6;margin-bottom:0.2rem;">
          BIENVENIDO
        </div>
        <h2 style="margin-top:0;margin-bottom:1.2rem;color:#2B2238;">¿Cómo quieres entrar?</h2>
        """,
        unsafe_allow_html=True,
    )

    with st.container(border=True):
        st.markdown("#### 💼 Trabajo en el consultorio")
        st.write("Recepción, especialistas y administradores. Entra con tu perfil y PIN.")
        roles_equipo = [r for r in ROLES if r != "Paciente"]
        c_r1, c_r2, c_r3 = st.columns([1.3, 1.2, 1.3], vertical_alignment="bottom")
        nuevo_rol = c_r1.selectbox("Perfil", roles_equipo, key="login_rol_select")
        pin_ingresado = c_r2.text_input("PIN de acceso", type="password", key="login_pin_input")
        if c_r3.button("Ingresar al consultorio →", type="primary", use_container_width=True, key="btn_welcome_eq"):
            bloqueado, _ = motor.esta_bloqueado_db(nuevo_rol)
            if bloqueado:
                st.error(f"Cuenta '{nuevo_rol}' bloqueada tras {motor.MAX_INTENTOS_LOGIN} intentos fallidos. Un Administrador debe desbloquearla en Oficina.")
            elif pin_ingresado != PINS_ROL[nuevo_rol]:
                bloq_ahora, n_fallos = motor.registrar_intento_login_db(nuevo_rol, False)
                if bloq_ahora:
                    st.error(f"Cuenta '{nuevo_rol}' bloqueada al 5.º intento fallido.")
                else:
                    st.error(f"PIN incorrecto ({n_fallos}/{motor.MAX_INTENTOS_LOGIN} intentos).")
            else:
                motor.registrar_intento_login_db(nuevo_rol, True)
                st.session_state.rol = nuevo_rol
                st.session_state.rol_autenticado = nuevo_rol
                st.toast(f"Bienvenido ({nuevo_rol})", icon="✅")
                st.rerun()
        st.caption("PIN demo · Recepción: `1234` · Especialista: `5678` · Administrador: `2026`")

    with st.container(border=True):
        c_p1, c_p2 = st.columns([2.5, 1.3], vertical_alignment="center")
        with c_p1:
            st.markdown("#### 🩺 Soy paciente")
            st.write("Consulta tu cita, confírmala, cancela o agenda una cita de valoración en línea.")
            st.caption("Acceso directo con tu número de celular · Sin PIN.")
        with c_p2:
            if st.button("Entrar como paciente →", type="primary", use_container_width=True, key="btn_welcome_pac"):
                st.session_state.rol = "Paciente"
                st.session_state.rol_autenticado = "Paciente"
                st.toast("Bienvenido al Portal del Paciente", icon="🩺")
                st.rerun()
    st.stop()


# ---------------------------------------------------------------------------
# Barra lateral: logo de marca y menús expandibles (solo con sesión activa)
# ---------------------------------------------------------------------------
cargar_desde_base = False
guardar_en_base = False
origen = "Datos de demostración (ficticios)"
archivo_estados, archivo_agenda = DEMO_ESTADOS, DEMO_AGENDA
valor_cita = 300_000
tasa = 0.2

with st.sidebar:
    st.markdown(
        """
        <div style="display:flex;flex-direction:column;align-items:center;padding:0.25rem 0 0.85rem 0;">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200" width="96" height="96"
               style="filter:drop-shadow(0 4px 12px rgba(217,107,166,0.28));">
            <defs>
              <linearGradient id="blissensRing" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#C4B5FD"/>
                <stop offset="50%" stop-color="#F472B6"/>
                <stop offset="100%" stop-color="#93C5FD"/>
              </linearGradient>
              <linearGradient id="blissensLetters" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#7C3AED"/>
                <stop offset="50%" stop-color="#DB2777"/>
                <stop offset="100%" stop-color="#2563EB"/>
              </linearGradient>
            </defs>
            <circle cx="100" cy="100" r="94" fill="#FFF9FC" stroke="url(#blissensRing)" stroke-width="5"/>
            <circle cx="100" cy="100" r="83" fill="none" stroke="url(#blissensRing)" stroke-width="1.5" stroke-opacity="0.55"/>
            <text x="86" y="102" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="78" font-weight="400" fill="url(#blissensLetters)">B</text>
            <text x="112" y="144" text-anchor="middle" font-family="Georgia, 'Times New Roman', serif" font-size="78" font-weight="400" fill="url(#blissensLetters)">S</text>
          </svg>
          <div style="margin-top:0.45rem;font-size:0.95rem;font-weight:700;letter-spacing:0.2em;
                      background:linear-gradient(135deg,#8B5CF6 0%,#EC4899 50%,#3B82F6 100%);
                      -webkit-background-clip:text;background-clip:text;color:transparent;">
            BLISSENS
          </div>
          <div style="font-size:0.72rem;color:#6D597A;letter-spacing:0.06em;">
            @blissens.odontologia · Medellín
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.session_state.rol != "Paciente":
        with st.expander("📂 Datos", expanded=True):
            st.caption("Elige el origen de los datos de agenda.")
            origen = st.radio(
                "Origen",
                [
                    "Datos de demostración (ficticios)",
                    "Subir exportaciones del software",
                    "Cargar datos guardados en base",
                ],
            )
            if origen.startswith("Subir"):
                st.warning(
                    "Los datos reales se procesan solo en este computador. "
                    "No compartas capturas con nombres o teléfonos de pacientes."
                )
                archivo_estados = st.file_uploader(
                    "Agenda citas y estados (.xlsx)", type="xlsx"
                )
                archivo_agenda = st.file_uploader(
                    "Agenda y citas (.xlsx) — opcional", type="xlsx"
                )
                guardar_en_base = st.checkbox(
                    "Guardar datos cargados en la base SQLite", value=True
                )
            elif origen == "Cargar datos guardados en base":
                archivo_estados, archivo_agenda = None, None
                cargar_desde_base = True
            else:
                archivo_estados, archivo_agenda = DEMO_ESTADOS, DEMO_AGENDA
                if not DEMO_ESTADOS.exists():
                    st.error(
                        "Faltan los datos de demo. Corre primero: python generar_datos_demo.py"
                    )

            n_est_db, n_ag_db = motor.contar_registros_db()
            st.caption(f"Base SQLite (`blissens.db`): {n_est_db} estados · {n_ag_db} citas")

        with st.expander("⚙️ Parámetros"):
            valor_cita = st.number_input(
                "Valor promedio por cita (COP)", value=300_000, step=50_000,
                help="Supuesto por validar con la clínica."
            )
            tasa = st.slider("Tasa de recuperación esperada", 0.05, 0.5, 0.2, 0.05)

    with st.expander("🛠️ Configuración", expanded=True):
        rol_elegido = st.selectbox(
            "Rol activo",
            ROLES,
            index=ROLES.index(st.session_state.rol),
        )
        if rol_elegido != st.session_state.rol:
            st.session_state.rol = rol_elegido
            if rol_elegido == "Paciente":
                st.session_state.rol_autenticado = "Paciente"
                st.toast("Vista cambiada a: Paciente", icon="🔄")
            else:
                st.session_state.rol_autenticado = None
            st.rerun()
        if st.button("🔓 Cerrar sesión", use_container_width=True):
            st.session_state.rol = None
            st.session_state.rol_autenticado = None
            st.toast("Sesión cerrada correctamente.", icon="🔓")
            st.rerun()

    if archivo_estados is None and not cargar_desde_base:
        st.info("Sube el archivo 'Agenda citas y estados' para empezar.")
        st.stop()

if st.session_state.rol in PINS_ROL and st.session_state.rol_autenticado != st.session_state.rol:
    st.subheader(f"🔐 Verificación requerida para {st.session_state.rol}")
    bloqueado, _ = motor.esta_bloqueado_db(st.session_state.rol)
    if bloqueado:
        st.error(f"El acceso para '{st.session_state.rol}' está bloqueado tras {motor.MAX_INTENTOS_LOGIN} intentos fallidos. Pide al Administrador desbloquearlo en Oficina.")
    else:
        col_p1, col_p2 = st.columns([2, 1])
        pin_cambio = col_p1.text_input("Ingresa el PIN del perfil", type="password", key="pin_cambio_rol")
        if col_p2.button("Validar acceso", type="primary", use_container_width=True):
            if pin_cambio == PINS_ROL[st.session_state.rol]:
                motor.registrar_intento_login_db(st.session_state.rol, True)
                st.session_state.rol_autenticado = st.session_state.rol
                st.toast(f"Acceso concedido ({st.session_state.rol})", icon="✅")
                st.rerun()
            else:
                bloq_ahora, n_fallos = motor.registrar_intento_login_db(st.session_state.rol, False)
                if bloq_ahora:
                    st.error(f"Acceso bloqueado al 5.º intento fallido.")
                else:
                    st.error(f"PIN incorrecto ({n_fallos}/{motor.MAX_INTENTOS_LOGIN} intentos).")
    st.caption("PIN de demostración · Recepción: `1234` · Especialista: `5678` · Administrador: `2026`")
    st.stop()


# ---------------------------------------------------------------------------
# Carga de datos (con validación y persistencia SQLite)
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner="Analizando la agenda…")
def cargar(estados, agenda, desde_base, persistir_excel):
    """Carga datos de agenda y estados desde SQLite o archivos Excel."""
    if desde_base:
        e = motor.cargar_estados_desde_db()
        a = motor.cargar_agenda_desde_db()
        if e.empty:
            return pd.DataFrame(), None
        return motor.unir(e, a if not a.empty else None), (a if not a.empty else None)

    e = motor.cargar_estados(estados, persistir=persistir_excel)
    a = motor.cargar_agenda(agenda, persistir=persistir_excel) if agenda is not None else None
    return motor.unir(e, a), a


try:
    persistir = bool(guardar_en_base) if origen.startswith("Subir") else False
    citas, agenda = cargar(archivo_estados, archivo_agenda, cargar_desde_base, persistir)
except KeyError as exc:
    st.error(
        f"El archivo Excel no tiene la columna esperada: {exc}. "
        "Verifica que corresponda a la exportación del software."
    )
    st.stop()
except Exception as exc:
    st.error(f"No se pudieron cargar los datos: {exc}")
    st.stop()

if citas.empty:
    st.warning(
        "No hay datos guardados en la base SQLite (`blissens.db`). "
        "Selecciona 'Datos de demostración' o sube tus archivos con la opción de guardar activada."
    )
    st.stop()

if origen.startswith("Subir") and guardar_en_base and not st.session_state.get("_toast_db_ok"):
    st.toast("Datos guardados en blissens.db", icon="💾")
    st.session_state["_toast_db_ok"] = True
elif not origen.startswith("Subir"):
    st.session_state["_toast_db_ok"] = False

fecha_max = citas["fecha"].max().date()
corte_defecto = CORTE_DEMO if origen.startswith("Datos") else fecha_max

sedes_df = motor.listar_sedes_db()
nombres_sedes = list(sedes_df["nombre"]) if not sedes_df.empty else ["El Poblado", "Laureles"]
especialistas_lista = motor.profesionales_disponibles(citas)

with st.sidebar:
    with st.expander("🏥 Sede y perfil", expanded=False):
        sede_activa = st.selectbox("Sede", ["Todas"] + nombres_sedes, key="sede_activa_sb")
        especialista_activo = None
        if st.session_state.rol == "Especialista":
            especialista_activo = st.selectbox("Especialista activo", especialistas_lista, key="esp_activo_sb")
    with st.expander("📅 Fecha de corte", expanded=False):
        corte = st.date_input("Fecha de corte (\"hoy\")", value=corte_defecto)

citas = motor.filtrar_por_sede(citas, sede_activa)
if st.session_state.rol == "Especialista" and especialista_activo:
    citas_rol = citas[citas["profesional"] == especialista_activo].copy()
else:
    citas_rol = citas

resumen = motor.resumen_pacientes(citas_rol, agenda, corte)
bandeja = motor.bandeja_recuperacion(resumen)

# ===========================================================================
# VISTA PACIENTE (Disponibilidad, reserva y consulta de citas)
# ===========================================================================
if st.session_state.rol == "Paciente":
    st.subheader("🗓️ Portal del Paciente · Blissens Odontología")

    with st.expander("📍 Ubicación, equipo médico y contacto de Blissens", expanded=True):
        c_u1, c_u2 = st.columns([2, 1])
        c_u1.markdown(
            "**Blissens Odontología · Tu futura sonrisa**\n\n"
            "👩‍⚕️👨‍⚕️ **Equipo médico:** Drs. Sara López y Juan M. Olarte\n\n"
            "📍 **Dirección:** Carrera 25 # 1A Sur 45, C.C. El Tesoro, Torre Médica 2, Consultorio 1156 · Medellín, Antioquia"
        )
        c_u2.link_button("🗺️ Ver en Google Maps", "https://maps.google.com/?q=CC+El+Tesoro+Torre+Medica+2+Medellin", use_container_width=True)
        c_u2.link_button("📸 Instagram @blissens.odontologia", "https://www.instagram.com/blissens.odontologia/", use_container_width=True)
        c_u2.link_button("🎧 Podcast B Talks (Spotify)", "https://open.spotify.com/show/2zGI75V8Vhor9gle", use_container_width=True)

    tab_agendar, tab_mis_citas = st.tabs(["🗓️ Agendar nueva cita", "📋 Mis citas"])

    with tab_agendar:
        st.write(
            "Elige la fecha, el servicio que necesitas y tu especialista preferido para ver los horarios disponibles."
        )

        col_f, col_srv, col_pr = st.columns([1.1, 1.4, 1.4])
        dia_cliente = col_f.date_input(
            "Fecha deseada",
            value=siguiente_dia_habil(corte),
            min_value=corte,
            key="dia_cliente",
        )
        servicio_cli = col_srv.selectbox(
            "Servicio *",
            list(SERVICIOS_CLIENTE.keys()),
            key="srv_cliente",
        )
        info_srv = SERVICIOS_CLIENTE[servicio_cli]
        duracion_deseada = info_srv["duracion"]
        especialistas_srv = info_srv["especialistas"]
        prof_sel = col_pr.selectbox(
            "Especialista",
            ["Cualquier especialista disponible"] + especialistas_srv,
            key="prof_cliente",
        )

        huecos = motor.huecos_del_dia(
            citas,
            dia_cliente,
            profesional=prof_sel if prof_sel != "Cualquier especialista disponible" else None,
            sillon="Sillon 1",
        )
        opciones_slots = []
        for h in huecos:
            cursor = h.inicio
            while cursor + timedelta(minutes=duracion_deseada) <= h.fin:
                fin_slot = cursor + timedelta(minutes=duracion_deseada)
                opciones_slots.append((cursor, fin_slot, h.liberado_por_cancelacion))
                cursor += timedelta(minutes=30)

        if not opciones_slots:
            st.warning(
                "No hay espacios disponibles para ese día y servicio. "
                "Por favor intenta con otra fecha (lunes a sábado) o cambia de especialista."
            )
        else:
            st.success(f"Encontramos {len(opciones_slots)} horario(s) disponible(s) para el {dia_cliente:%d/%m/%Y}.")
            tabla_slots = pd.DataFrame([
                {
                    "Inicio": f"{ini:%H:%M}",
                    "Fin": f"{fin:%H:%M}",
                    "Estado": "Cupo liberado recientemente" if lib else "Disponible",
                }
                for ini, fin, lib in opciones_slots
            ])
            st.dataframe(tabla_slots, hide_index=True, use_container_width=True)

            with st.form("form_reserva_cliente"):
                st.markdown("### Completa tu reserva")
                slot_idx = st.selectbox(
                    "Horario",
                    range(len(opciones_slots)),
                    format_func=lambda idx: f"{opciones_slots[idx][0]:%H:%M} – {opciones_slots[idx][1]:%H:%M}",
                )
                c1, c2 = st.columns(2)
                nombre_cli = c1.text_input("Nombre completo *", placeholder="Ej. Laura Gómez")
                celular_cli = c2.text_input("Celular (WhatsApp) *", placeholder="Ej. 3001234567")
                email_cli = st.text_input("Correo electrónico (opcional)", placeholder="laura@correo.com")

                enviado = st.form_submit_button("✅ Confirmar reserva", type="primary")
                if enviado:
                    ini_sel, fin_sel, _ = opciones_slots[slot_idx]
                    prof_final = prof_sel if prof_sel != "Cualquier especialista disponible" else especialistas_srv[0]
                    ok, cita_id, msg = motor.reservar_cita_db(
                        nombre=nombre_cli,
                        celular=celular_cli,
                        email=email_cli,
                        servicio=servicio_cli,
                        inicio=ini_sel,
                        fin=fin_sel,
                        profesional=prof_final,
                        sillon="Sillon 1",
                        citas_existentes=citas,
                    )
                    if ok:
                        mensajes.notificar_reserva_cliente(
                            cita_id=cita_id,
                            paciente_id=cita_id,
                            nombre=nombre_cli,
                            celular=celular_cli,
                            email=email_cli,
                            servicio=servicio_cli,
                            inicio=ini_sel,
                        )
                        st.success(
                            f"{msg} (Con {prof_final} · Confirmación registrada en cola interna de Blissens; "
                            "no se envían mensajes externos en modo prueba)."
                        )
                        st.toast(msg, icon="✅")
                        st.cache_data.clear()
                        if not cargar_desde_base:
                            st.info(
                                "La cita fue guardada en `blissens.db`. "
                                "Cambia el origen a 'Cargar datos guardados en base' para verla reflejada en la agenda."
                            )
                    else:
                        st.error(msg)
                        st.toast(msg, icon="⚠️")

    with tab_mis_citas:
        st.markdown("### Consulta, confirma o cancela tus citas")
        cel_consulta = st.text_input("Ingresa tu número de celular", placeholder="Ej. 3001234567", key="cel_mis_citas")
        if cel_consulta.strip():
            mis_citas = motor.citas_por_celular(citas, agenda, cel_consulta)
            if mis_citas.empty:
                st.info("No encontramos citas asociadas a ese número de celular.")
            else:
                st.dataframe(
                    bonita(mis_citas[["fecha", "estado", "servicio", "profesional"]]),
                    hide_index=True,
                    use_container_width=True,
                )
                pendientes_cli = mis_citas[mis_citas["categoria"] == "pendiente"]
                if not pendientes_cli.empty:
                    opciones_mc = [
                        (
                            int(r["cita_id"]),
                            f"#{int(r['cita_id'])} · {r['fecha']:%d/%m/%Y} · {r['servicio'] or 'Cita'} ({r['estado']})",
                        )
                        for _, r in pendientes_cli.iterrows()
                    ]
                    sel_mc = st.selectbox("Gestionar cita pendiente", opciones_mc, format_func=lambda x: x[1])
                    col_mc1, col_mc2 = st.columns(2)
                    if col_mc1.button("✅ Confirmar asistencia", use_container_width=True):
                        ok_c, msg_c = motor.actualizar_estado_cita_db(sel_mc[0], "Confirmado")
                        if ok_c:
                            st.toast(msg_c, icon="✅")
                            st.cache_data.clear()
                            st.rerun()
                        else:
                            st.warning(msg_c)
                    if col_mc2.button("❌ Cancelar cita", use_container_width=True):
                        res_x = motor.procesar_respuesta_paciente_db(
                            sel_mc[0],
                            "cancelar",
                            citas_existentes=citas,
                            bandeja=bandeja,
                            resumen=resumen,
                        )
                        if res_x["ok"]:
                            msg_reas = res_x["mensaje"]
                            if res_x.get("reasignada"):
                                msg_reas += f" · Reasignada automáticamente a {res_x['reasignada']['paciente']}"
                            st.toast(msg_reas, icon="❌")
                            st.cache_data.clear()
                            st.rerun()
                        else:
                            st.warning(res_x["mensaje"])
    st.stop()


# ===========================================================================
# VISTAS DE RECEPCIÓN Y ADMINISTRADOR
# ===========================================================================
enlace_wa = st.column_config.LinkColumn("WhatsApp", display_text="Abrir 💬")
enlace_mail = st.column_config.LinkColumn("Correo", display_text="Abrir ✉️")


def render_agenda_dia():
    col_d, col_auto = st.columns([2, 2])
    dia = col_d.date_input("Día", value=siguiente_dia_habil(corte), key="dia_hoy")
    col_auto.markdown("<div style='height: 28px'></div>", unsafe_allow_html=True)
    if col_auto.button(
        "⚡ Organizar agenda del día (Piloto Automático)",
        key="btn_organizar_dia_top",
        type="primary",
        use_container_width=True,
    ):
        res_auto = motor.autopilot_llenar_dia_db(
            citas, bandeja, resumen, fecha_obj=pd.Timestamp(dia).date()
        )
        st.session_state["ultimo_autopilot_dia"] = res_auto["mensaje"]
        st.toast("⚡ Agenda del día organizada", icon="🤖")
        st.cache_data.clear()
        st.rerun()
    if st.session_state.get("ultimo_autopilot_dia"):
        st.success(st.session_state.pop("ultimo_autopilot_dia"))
    vista = motor.citas_del_dia(citas_rol, resumen, dia)
    if vista.empty:
        st.info("No hay citas registradas para este día.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Citas", len(vista))
        c2.metric("Sin confirmar", int(vista["confirmar"].notna().sum()))
        c3.metric("Pacientes en rojo", int((vista["semaforo"] == "🔴 Rojo").sum()))
        vista["confirmar"] = vista["confirmar"].fillna("")
        _render_tabla_responsiva(
            bonita(vista),
            link_cols={"Confirmar": "Confirmar 💬"},
        )
        st.caption(
            "El botón aparece solo en citas pendientes sin confirmar. "
            "Abre WhatsApp con el mensaje listo; recepción lo revisa y lo envía."
        )

        with st.expander("✏️ Actualizar estado de una cita en SQLite"):
            citas_dia_raw = citas_rol[citas_rol["fecha"] == pd.Timestamp(dia).normalize()].sort_values("inicio")
            if not citas_dia_raw.empty:
                opciones_citas = [
                    (
                        int(r["cita_id"]),
                        f"#{int(r['cita_id'])} · {r['inicio']:%H:%M} · {r['nombre']} ({r['estado']})"
                        if pd.notna(r["inicio"])
                        else f"#{int(r['cita_id'])} · {r['nombre']} ({r['estado']})",
                    )
                    for _, r in citas_dia_raw.iterrows()
                ]
                col_c, col_e, col_b = st.columns([2.5, 1.5, 1])
                cita_sel = col_c.selectbox(
                    "Cita",
                    opciones_citas,
                    format_func=lambda x: x[1],
                    key="sel_cita_estado",
                )
                nuevo_est = col_e.selectbox(
                    "Nuevo estado",
                    ["Confirmado", "Atendido", "Anulado", "No asiste", "Cambio de fecha"],
                    key="sel_nuevo_estado",
                )
                if col_b.button("💾 Guardar estado", use_container_width=True):
                    ok_est, msg_est = motor.actualizar_estado_cita_db(cita_sel[0], nuevo_est)
                    if ok_est:
                        st.toast(msg_est, icon="💾")
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        st.warning(msg_est)


def render_semaforo():
    c1, c2, c3 = st.columns(3)
    c1.metric("🔴 Rojo", int((resumen["semaforo"] == "🔴 Rojo").sum()))
    c2.metric("🟡 Amarillo", int((resumen["semaforo"] == "🟡 Amarillo").sum()))
    c3.metric("🟢 Verde", int((resumen["semaforo"] == "🟢 Verde").sum()))
    colores = st.multiselect(
        "Mostrar",
        ["🔴 Rojo", "🟡 Amarillo", "🟢 Verde"],
        default=["🔴 Rojo", "🟡 Amarillo"],
    )
    tabla = resumen[resumen["semaforo"].isin(colores)].sort_values("puntos_riesgo", ascending=False)
    st.dataframe(
        bonita(
            tabla[
                [
                    "semaforo", "puntos_riesgo", "nombre", "segmento", "motivos",
                    "ultimo_estado", "ultima_fecha", "proxima_cita",
                    "n_atendidas", "n_perdidas", "n_cambios",
                ]
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    with st.expander("¿Cómo se calcula el semáforo?"):
        st.markdown("""
- **+3** última cita cancelada o sin asistir y sin nueva cita
- **+2** se le cambió la fecha y quedó sin nueva cita
- **+2** dos o más citas perdidas · **+2** tres o más cambios de fecha (**+1** si son 1–2)
- **+2** no viene hace más de 60 días y no tiene cita
- **+1** WhatsApp automático fallido · **+1** paciente nuevo sin iniciar tratamiento
- **+1** cita próxima (3 días) sin confirmar

**Verde** 0–1 puntos · **Amarillo** 2–3 · **Rojo** 4 o más. Las reglas se ajustan en `motor.py`.
""")


def render_recuperar():
    if bandeja.empty:
        st.success("No hay pacientes pendientes por recuperar.")
    else:
        c1, c2, c3 = st.columns(3)
        c1.metric("Por recuperar", len(bandeja))
        c2.metric("Alto valor", int((bandeja["segmento"] != "General").sum()))
        c3.metric(
            "Ingreso recuperable estimado",
            f"${motor.ingreso_recuperable(bandeja, valor_cita, tasa):,.0f}".replace(",", "."),
        )
        f1, f2, f3 = st.columns(3)
        etapas = f1.multiselect("Etapa de seguimiento", sorted(bandeja["etapa"].unique()))
        segmentos = f2.multiselect("Segmento", sorted(bandeja["segmento"].unique()))
        motivos = f3.multiselect(
            "Motivo",
            sorted(bandeja["motivo"].str.replace(r" hace \d+ días", "", regex=True).unique()),
        )
        vista = bandeja.copy()
        seg_db = motor.obtener_seguimientos_db()
        if not seg_db.empty:
            vista = vista.merge(seg_db[["paciente_id", "estado", "nota"]], on="paciente_id", how="left")
            vista["estado_gestion"] = vista["estado"].fillna("Por contactar")
        else:
            vista["estado_gestion"] = "Por contactar"

        if etapas:
            vista = vista[vista["etapa"].isin(etapas)]
        if segmentos:
            vista = vista[vista["segmento"].isin(segmentos)]
        if motivos:
            vista = vista[vista["motivo"].str.replace(r" hace \d+ días", "", regex=True).isin(motivos)]
        st.dataframe(
            bonita(
                vista[
                    [
                        "prioridad", "semaforo", "nombre", "segmento", "motivo",
                        "ultimo_servicio", "dias", "etapa", "estado_gestion", "canal",
                        "whatsapp", "correo", "mensaje",
                    ]
                ].rename(columns={"estado_gestion": "Gestión"})
            ),
            hide_index=True,
            width="stretch",
            column_config={
                "WhatsApp": enlace_wa,
                "Correo": enlace_mail,
                "Días": st.column_config.NumberColumn(help="Días desde la última cita"),
            },
        )
        st.download_button(
            "Descargar lista (CSV)",
            vista.drop(columns=["whatsapp", "correo"]).to_csv(index=False),
            "pacientes_por_recuperar.csv",
            "text/csv",
        )

        with st.expander("📝 Registrar gestión de seguimiento"):
            opciones_seg = [
                (int(r["paciente_id"]), f"{r['nombre']} · {r['estado_gestion']} ({r['motivo']})")
                for _, r in vista.head(100).iterrows()
            ]
            if opciones_seg:
                c_s1, c_s2 = st.columns([2, 1.5])
                pac_seg = c_s1.selectbox("Paciente", opciones_seg, format_func=lambda x: x[1], key="sel_pac_seg")
                est_seg = c_s2.selectbox("Estado de gestión", motor.ESTADOS_SEGUIMIENTO, key="sel_est_seg")
                nota_seg = st.text_input("Nota de seguimiento", placeholder="Ej. Se escribió por WhatsApp, pide llamar en la tarde", key="txt_nota_seg")
                if st.button("💾 Guardar gestión", use_container_width=True):
                    ok_seg, msg_seg = motor.guardar_seguimiento_db(pac_seg[0], est_seg, nota_seg, usuario=st.session_state.rol)
                    if ok_seg:
                        st.toast(msg_seg, icon="📝")
                        st.rerun()
                    else:
                        st.error(msg_seg)

        st.caption(
            "Prioridad = puntos de riesgo + 3 si es alto valor + 2 si la pérdida es reciente (≤ 30 días). "
            "Protocolo: contacto el día 3, el 7 y el 15; después pasa a campaña de reactivación."
        )


def render_huecos():
    if agenda is None:
        st.info("Para ver espacios libres sube también el archivo 'Agenda y citas' (trae las horas).")
    else:
        c_h1, c_h2, c_h3 = st.columns(3)
        dia_h = c_h1.date_input("Día a revisar", value=siguiente_dia_habil(corte), key="dia_huecos")
        prof_h = c_h2.selectbox("Profesional", ["Todos"] + motor.profesionales_disponibles(citas), key="prof_huecos")
        sillon_h = c_h3.selectbox("Sillón", ["Todos"] + motor.sillones_disponibles(citas), key="sillon_huecos")
        huecos = motor.huecos_del_dia(
            citas,
            dia_h,
            profesional=prof_h if prof_h != "Todos" else None,
            sillon=sillon_h if sillon_h != "Todos" else None,
        )
        if not huecos:
            st.success("Agenda llena para ese día (o día sin atención).")
        ofrecidos = set()
        for i, h in enumerate(huecos):
            etiqueta = " · liberado por cancelación" if h.liberado_por_cancelacion else ""
            with st.expander(f"🕳️ {h.inicio:%H:%M} – {h.fin:%H:%M} ({h.minutos} min){etiqueta}", expanded=i == 0):
                cand = motor.candidatos_para_hueco(bandeja, resumen, h, excluir=ofrecidos)
                if cand.empty:
                    st.write("Sin candidatos con WhatsApp disponible.")
                else:
                    ofrecidos.update(cand["paciente_id"])
                    st.dataframe(
                        bonita(cand.drop(columns=["paciente_id"])),
                        hide_index=True,
                        width="stretch",
                        column_config={"WhatsApp": enlace_wa},
                    )
        st.caption(
            "Horario usado: L–V 8:00–12:00 y 13:00–17:00; sábado 8:00–12:00 (ajustable en motor.py). "
            "Candidatos = pacientes por recuperar con mayor prioridad; alto valor primero."
        )


def render_indicadores():
    c_desde, c_hasta = st.columns(2)
    desde = c_desde.date_input("Desde", value=max(citas["fecha"].min().date(), corte - timedelta(days=30)))
    hasta = c_hasta.date_input("Hasta", value=corte)
    if desde > hasta:
        st.warning("La fecha 'Desde' no puede ser posterior a la fecha 'Hasta'.")
    else:
        k = motor.indicadores(citas, resumen, bandeja, desde, hasta)
        m = st.columns(5)
        m[0].metric("Citas del periodo", k["citas"])
        m[1].metric("Atendidas", f"{k['pct_atendidas']:.0%}")
        m[2].metric("Canceladas / no asistió", f"{k['pct_perdidas']:.0%}")
        m[3].metric("Cambios de fecha", f"{k['pct_reprogramadas']:.0%}")
        m[4].metric(
            "Ocupación efectiva",
            "—" if k["ocupacion"] is None else f"{k['ocupacion']:.0%}",
            help="Minutos atendidos sobre minutos del horario de atención.",
        )

        st.subheader("Rank de citas cumplidas")
        st.caption("Cumplimiento = atendidas / (atendidas + canceladas o no asistió). Todo el historial cargado.")
        por = st.radio(
            "Ver por",
            ["profesional", "dia_semana", "franja", "servicio"],
            horizontal=True,
            format_func=lambda x: {
                "profesional": "Profesional",
                "dia_semana": "Día de la semana",
                "franja": "Mañana / tarde",
                "servicio": "Servicio",
            }[x],
        )
        rank = motor.rank_cumplidas(citas, por)
        if not rank.empty:
            st.bar_chart(rank.set_index(por)["cumplimiento"], color="#F472B6", horizontal=True)
            st.dataframe(
                bonita(rank),
                hide_index=True,
                width="stretch",
                column_config={
                    "Cumplimiento": st.column_config.ProgressColumn(
                        "Cumplimiento", format="percent", min_value=0, max_value=1
                    )
                },
            )


def render_resumen_kpi():
    st.subheader("📋 Resumen ejecutivo de KPI y Semáforo")
    k_total = motor.indicadores(citas, resumen, bandeja, citas["fecha"].min().date(), corte)

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Pacientes totales", k_total["pacientes"])
    r2.metric("Cumplimiento histórico", f"{k_total['cumplimiento']:.0%}")
    r3.metric("Riesgo 🔴 + 🟡", k_total["rojos"] + k_total["amarillos"])
    r4.metric(
        "Potencial recuperable",
        f"${motor.ingreso_recuperable(bandeja, valor_cita, tasa):,.0f}".replace(",", "."),
    )

    col_izq, col_der = st.columns(2)
    with col_izq:
        st.markdown("#### Semáforo por segmento")
        tabla_seg = (
            resumen.groupby(["segmento", "semaforo"])
            .size()
            .unstack(fill_value=0)
            .reset_index()
        )
        st.dataframe(bonita(tabla_seg), hide_index=True, use_container_width=True)

    with col_der:
        st.markdown("#### Top profesionales por cumplimiento")
        rank_prof = motor.rank_cumplidas(citas, "profesional")
        if rank_prof.empty:
            st.info("Sin suficientes datos para calcular el ranking por profesional.")
        else:
            st.dataframe(
                bonita(rank_prof.head(10)),
                hide_index=True,
                use_container_width=True,
                column_config={
                    "Cumplimiento": st.column_config.ProgressColumn(
                        "Cumplimiento", format="percent", min_value=0, max_value=1
                    )
                },
            )

    resumen_kpi_df = pd.DataFrame([
        {"Métrica": "Pacientes totales", "Valor": k_total["pacientes"]},
        {"Métrica": "Cumplimiento histórico", "Valor": f"{k_total['cumplimiento']:.0%}"},
        {"Métrica": "Pacientes en rojo", "Valor": k_total["rojos"]},
        {"Métrica": "Pacientes en amarillo", "Valor": k_total["amarillos"]},
        {"Métrica": "Potencial recuperable (COP)", "Valor": motor.ingreso_recuperable(bandeja, valor_cita, tasa)},
    ])
    excel_kpi = _a_excel_bytes({
        "Resumen_KPI": resumen_kpi_df,
        "Semaforo_Segmento": bonita(tabla_seg),
        "Top_Profesionales": bonita(rank_prof) if not rank_prof.empty else pd.DataFrame(),
        "Detalle_Semaforo": bonita(resumen[["semaforo", "puntos_riesgo", "nombre", "segmento", "motivos", "n_atendidas", "n_perdidas"]]),
    })
    c_exp1, c_exp2 = st.columns(2)
    c_exp1.download_button(
        "📥 Exportar reporte ejecutivo (.xlsx)",
        data=excel_kpi,
        file_name=f"reporte_blissens_{corte:%Y%m%d}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        use_container_width=True,
    )
    c_exp2.download_button(
        "📥 Exportar semáforo (.csv)",
        data=bonita(resumen[["semaforo", "puntos_riesgo", "nombre", "segmento", "motivos", "n_atendidas", "n_perdidas"]]).to_csv(index=False),
        file_name=f"semaforo_blissens_{corte:%Y%m%d}.csv",
        mime="text/csv",
        use_container_width=True,
    )


def render_ficha_360():
    st.subheader("🔎 Ficha 360° del paciente")
    termino = st.text_input(
        "Buscar paciente por nombre o celular",
        placeholder="Ej. Laura o 300123...",
        key="buscador_360",
    )
    encontrados = motor.buscar_pacientes(resumen, termino)
    if encontrados.empty:
        st.info("No se encontraron pacientes que coincidan con la búsqueda.")
        return

    opciones_p = [
        (int(r["paciente_id"]), f"{r['nombre']} · {r['semaforo']} · {r['celular'] or 'Sin celular'}")
        for _, r in encontrados.head(50).iterrows()
    ]
    sel_p = st.selectbox("Selecciona un paciente", opciones_p, format_func=lambda x: x[1], key="sel_p_360")
    pid = sel_p[0]
    info = encontrados[encontrados["paciente_id"] == pid].iloc[0]

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Semáforo", info["semaforo"])
    m2.metric("Puntos riesgo", int(info["puntos_riesgo"]))
    m3.metric("Segmento", info["segmento"])
    m4.metric("Atendidas", int(info["n_atendidas"]))
    m5.metric("Perdidas", int(info["n_perdidas"]))

    st.caption(f"Motivos de riesgo: {info['motivos']} · Último servicio: {info['servicio'] or '—'} · Celular: {info['celular'] or '—'} · Correo: {info['email'] or '—'}")
    if st.session_state.rol == "Recepción":
        st.info("🔒 Vista operativa (Recepción): la información clínica privada solo es visible para Especialista y Administrador.")

    col_h1, col_h2 = st.columns(2)
    with col_h1:
        st.markdown("#### 📅 Historial de citas")
        hist = motor.historial_paciente(citas_rol, pid)
        if hist.empty:
            st.info("Sin citas registradas.")
        else:
            st.dataframe(
                bonita(hist[["fecha", "estado", "servicio", "profesional"]]),
                hide_index=True,
                use_container_width=True,
            )

    with col_h2:
        st.markdown("#### 💬 Mensajes enviados (`log_mensajes`)")
        logs_p = mensajes.leer_log_paciente_db(pid)
        if logs_p.empty:
            st.info("Aún no se han enviado mensajes automáticos a este paciente.")
        else:
            st.dataframe(logs_p[["fecha_envio", "campana", "canal", "estado"]], hide_index=True, use_container_width=True)

    if st.session_state.rol in ("Especialista", "Administrador"):
        st.markdown("#### 🩺 Notas clínicas privadas (solo Especialista / Administrador)")
        notas_cli = motor.leer_notas_clinicas_db(pid)
        if notas_cli.empty:
            st.caption("Sin notas clínicas registradas para este paciente.")
        else:
            st.dataframe(notas_cli, hide_index=True, use_container_width=True)
        with st.form(f"form_nota_clinica_{pid}", clear_on_submit=True):
            txt_clinica = st.text_area("Agregar evolución / nota clínica", placeholder="Diagnóstico, procedimiento realizado, recomendaciones...", height=80)
            if st.form_submit_button("💾 Guardar nota clínica"):
                esp_autor = especialista_activo or "Administrador"
                ok_nc, msg_nc = motor.guardar_nota_clinica_db(pid, None, esp_autor, txt_clinica)
                if ok_nc:
                    st.toast(msg_nc, icon="🩺")
                    st.rerun()
                else:
                    st.error(msg_nc)

    perfil_df = pd.DataFrame([{
        "paciente_id": int(info["paciente_id"]),
        "nombre": info["nombre"],
        "semaforo": info["semaforo"],
        "puntos_riesgo": int(info["puntos_riesgo"]),
        "segmento": info["segmento"],
        "celular": info["celular"] or "",
        "email": info["email"] or "",
        "atendidas": int(info["n_atendidas"]),
        "perdidas": int(info["n_perdidas"]),
        "motivos": info["motivos"],
    }])
    excel_paciente = _a_excel_bytes({
        "Perfil": perfil_df,
        "Historial_Citas": bonita(hist[["fecha", "estado", "servicio", "profesional"]]) if not hist.empty else pd.DataFrame(),
        "Mensajes_Enviados": logs_p if not logs_p.empty else pd.DataFrame(),
    })
    nombre_archivo = str(info["nombre"]).lower().replace(" ", "_")
    st.download_button(
        "📥 Exportar perfil del paciente (.xlsx)",
        data=excel_paciente,
        file_name=f"ficha_{nombre_archivo}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def render_automatizacion():
    st.subheader("🤖 Automatización de mensajes (WhatsApp y Correo)")
    st.write(
        "Genera y ejecuta envíos masivos o programados para confirmar citas y recuperar pacientes. "
        "Cada ejecución queda registrada en `blissens.db` (`log_mensajes`)."
    )

    c_camp, c_dia, c_can = st.columns([2, 1, 2])
    campana = c_camp.selectbox(
        "Campaña automática",
        ["Confirmación de citas", "Recuperación de pacientes", "Citas próximas (72h)"],
    )
    dia_auto = c_dia.date_input("Fecha base", value=siguiente_dia_habil(corte), key="dia_auto")
    canales = c_can.multiselect(
        "Canales a automatizar",
        ["WhatsApp", "Correo"],
        default=["WhatsApp", "Correo"],
    )

    cola = mensajes.construir_cola_mensajes(citas, resumen, bandeja, dia_auto, campana)
    if cola.empty:
        st.info("No hay destinatarios pendientes para esta campaña y fecha.")
    else:
        m1, m2, m3 = st.columns(3)
        m1.metric("Destinatarios en cola", len(cola))
        m2.metric("Con WhatsApp válido", int(cola["whatsapp"].notna().sum()))
        m3.metric("Con Correo válido", int(cola["correo"].notna().sum()))

        max_envios = st.slider("Lote máximo a procesar", 1, max(1, len(cola)), min(10, len(cola)))
        lote = cola.head(max_envios)

        st.dataframe(
            bonita(lote[["nombre", "campana", "celular", "email", "asunto", "whatsapp", "correo", "mensaje"]]),
            hide_index=True,
            use_container_width=True,
            column_config={"WhatsApp": enlace_wa, "Correo": enlace_mail},
        )

        with st.expander("⚙️ Configuración de envío automático real (SMTP Correo / Webhook WhatsApp)"):
            st.caption(
                "Si activas el envío real e ingresas credenciales SMTP, los correos se enviarán automáticamente. "
                "Si lo dejas desactivado, se ejecuta en modo cola/simulación guardando el historial y los enlaces listos."
            )
            modo_real = st.checkbox("Activar envío real (SMTP / Webhook)", value=False)
            col_s1, col_s2 = st.columns(2)
            smtp_host = col_s1.text_input("Servidor SMTP", value="smtp.gmail.com")
            smtp_port = col_s2.number_input("Puerto SMTP", value=587, step=1)
            smtp_user = col_s1.text_input("Correo remitente", placeholder="citas@blissens.com")
            smtp_pass = col_s2.text_input("Contraseña de aplicación", type="password")
            webhook_wa = st.text_input(
                "Webhook URL para WhatsApp API (opcional: n8n / Make / Meta)",
                placeholder="https://tu-webhook.com/whatsapp",
            )

        with st.expander("📝 Editor de plantillas (WhatsApp y Correo)"):
            plantillas_actuales = mensajes.obtener_plantillas()
            clave_pl = st.selectbox("Plantilla a editar", list(plantillas_actuales.keys()), key="sel_plantilla_edit")
            st.caption("Variables disponibles según plantilla: `{nombre}`, `{servicio}`, `{fecha}`, `{hora}`, `{profesional}`")
            texto_pl = st.text_area("Texto de la plantilla", value=plantillas_actuales[clave_pl], height=120, key=f"txt_pl_{clave_pl}")
            col_g1, col_g2 = st.columns(2)
            if col_g1.button("💾 Guardar plantilla", use_container_width=True):
                ok_pl, msg_pl = mensajes.guardar_plantilla_db(clave_pl, texto_pl)
                if ok_pl:
                    st.toast(msg_pl, icon="📝")
                    st.rerun()
                else:
                    st.error(msg_pl)
            if col_g2.button("↩️ Restaurar originales", use_container_width=True):
                mensajes.restaurar_plantillas_db()
                st.toast("Plantillas restauradas a los textos originales.", icon="↩️")
                st.rerun()

        evitar_dup = st.checkbox("Evitar reenviar a quienes ya recibieron hoy", value=True)

        if not canales:
            st.warning("Selecciona al menos un canal (WhatsApp o Correo) para ejecutar.")
        elif st.button("🚀 Ejecutar automatización ahora", type="primary"):
            smtp_cfg = {
                "host": smtp_host,
                "port": smtp_port,
                "usuario": smtp_user,
                "password": smtp_pass,
            }
            enviados, fallidos, omitidos = mensajes.ejecutar_automatizacion(
                lote,
                canales=canales,
                modo_real=modo_real,
                smtp_cfg=smtp_cfg,
                webhook_wa=webhook_wa,
                evitar_duplicados=evitar_dup,
            )
            st.success(
                f"Proceso completado: {enviados} procesado(s), {omitidos} omitido(s) por falta de contacto, {fallidos} error(es)."
            )
            st.toast(f"Automatización ejecutada ({enviados} registros)", icon="🤖")

    st.markdown("### 📜 Historial de envíos registrados (`log_mensajes`)")
    log_df = mensajes.leer_log_envios_db(50)
    if log_df.empty:
        st.caption("Aún no se han ejecutado envíos automáticos.")
    else:
        st.dataframe(log_df, hide_index=True, use_container_width=True)

    st.markdown("### 📊 Analítica de campañas (WhatsApp vs Correo)")
    ana = mensajes.analitica_campanas_db()
    if ana["total"] == 0:
        st.caption("Ejecuta al menos una campaña para ver métricas comparativas entre WhatsApp y Correo.")
    else:
        a1, a2 = st.columns(2)
        with a1:
            st.markdown("#### Por canal y estado")
            st.dataframe(ana["por_canal"], hide_index=True, use_container_width=True)
        with a2:
            st.markdown("#### Por campaña")
            st.dataframe(ana["por_campana"], hide_index=True, use_container_width=True)


def render_calendario_semanal():
    st.subheader("🗓️ Calendario visual semanal (Lunes a Sábado)")
    c_s1, c_s2, c_s3 = st.columns(3)
    dia_sem = c_s1.date_input("Semana de", value=siguiente_dia_habil(corte), key="dia_semana_cal")
    prof_sem = c_s2.selectbox("Profesional", ["Todos"] + motor.profesionales_disponibles(citas), key="prof_sem")
    sillon_sem = c_s3.selectbox("Sillón", ["Todos"] + motor.sillones_disponibles(citas), key="sillon_sem")
    cal_df = motor.calendario_semanal(
        citas_rol,
        dia_sem,
        profesional=prof_sem if prof_sem != "Todos" else None,
        sillon=sillon_sem if sillon_sem != "Todos" else None,
    )
    st.caption("Leyenda: ✅ Atendida · 📌 Confirmada · ⏳ Sin confirmar · 🟢 Libre · — Fuera de horario")
    st.dataframe(cal_df, hide_index=True, use_container_width=True, height=620)


def render_asistente_flotante():
    """Asistente IA en botón flotante fijo a la derecha (solo Recepción y Administrador)."""
    if st.session_state.rol not in ("Recepción", "Administrador"):
        return

    st.markdown(
        """
        <style>
        .st-key-ia_flotante {
            position: fixed !important;
            right: 22px !important;
            top: 50% !important;
            transform: translateY(-50%) !important;
            z-index: 9999 !important;
            width: auto !important;
        }
        .st-key-ia_flotante button {
            width: 56px !important;
            height: 56px !important;
            border-radius: 50% !important;
            padding: 0 !important;
            font-size: 1.45rem !important;
            cursor: grab !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            background: linear-gradient(135deg, #F9A8D4 0%, #DDD6FE 50%, #BAE6FD 100%) !important;
            color: #2B2238 !important;
            border: 2px solid #FFFFFF !important;
            box-shadow: 0 8px 24px rgba(217, 107, 166, 0.35) !important;
        }
        .st-key-ia_flotante button:active {
            cursor: grabbing !important;
        }
        .st-key-ia_flotante button svg {
            display: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container(key="ia_flotante"):
        with st.popover("🤖", help="Asistente IA de Blissens"):
            st.markdown("#### ✨ Asistente IA de Blissens")
            st.caption("Solo disponible para Recepción y Administrador.")
            if "chat_blissens" not in st.session_state:
                st.session_state.chat_blissens = [
                    {
                        "role": "assistant",
                        "content": "¡Hola! Pregúntame por los huecos de mañana, pacientes en rojo, ingreso recuperable o profesionales.",
                    }
                ]

            b1, b2 = st.columns(2)
            b3, b4 = st.columns(2)
            b5 = st.container()
            pregunta_rapida = None
            if b1.button("🕳️ Huecos mañana", key="ia_f_huecos", use_container_width=True):
                pregunta_rapida = "¿Qué huecos hay mañana?"
            if b2.button("🔴 Pacientes en rojo", key="ia_f_rojo", use_container_width=True):
                pregunta_rapida = "¿Quiénes están en rojo?"
            if b3.button("💰 Recuperable", key="ia_f_dinero", use_container_width=True):
                pregunta_rapida = "¿Cuánto ingreso podemos recuperar?"
            if b4.button("🏆 Profesionales", key="ia_f_prof", use_container_width=True):
                pregunta_rapida = "¿Cómo va el ranking de profesionales?"
            if b5.button("⚡ Ocupar 1er hueco libre de mañana", key="ia_f_ocupar", use_container_width=True):
                pregunta_rapida = "Ocupa el primer hueco libre de mañana"
            if st.button("🤖 Piloto Automático (llenar día completo)", key="ia_f_autopilot", use_container_width=True):
                res_auto = motor.autopilot_llenar_dia_db(citas_rol, resumen, bandeja, siguiente_dia_habil(corte))
                st.cache_data.clear()
                resumen_txt = (
                    f"🤖 **Piloto Automático ejecutado ({res_auto['fecha']}):**\n"
                    f"- Huecos llenados automáticamente: **{res_auto['nuevas_asignadas']}**\n"
                    f"- Invitaciones enviadas a `log_mensajes` con confirmación/cancelación."
                )
                st.session_state.chat_blissens.append({"role": "user", "content": "Ejecutar Piloto Automático del día"})
                st.session_state.chat_blissens.append({"role": "assistant", "content": resumen_txt})
                st.rerun()

            for m in st.session_state.chat_blissens[-6:]:
                with st.chat_message(m["role"]):
                    st.markdown(m["content"])

            with st.form("form_ia_flotante", clear_on_submit=True):
                c_in, c_btn = st.columns([3, 1])
                pregunta_txt = c_in.text_input("Pregunta", label_visibility="collapsed", placeholder="Ej: Agenda a Ana 3001234567 mañana 9:00...")
                enviar_ia = c_btn.form_submit_button("Enviar", use_container_width=True)

            pregunta = pregunta_rapida or (pregunta_txt if enviar_ia and pregunta_txt.strip() else None)
            if pregunta:
                st.session_state.chat_blissens.append({"role": "user", "content": pregunta})
                resp = motor.responder_pregunta_agenda(pregunta, citas_rol, resumen, bandeja, corte)
                if resp.startswith("✅"):
                    st.cache_data.clear()
                st.session_state.chat_blissens.append({"role": "assistant", "content": resp})
                st.rerun()

    components.html(
        """
        <script>
        (function() {
            const doc = window.parent.document;
            const win = window.parent;
            function initDrag() {
                const box = doc.querySelector('.st-key-ia_flotante');
                if (!box || box.dataset.dragInit === '1') return;
                box.dataset.dragInit = '1';

                try {
                    const saved = JSON.parse(win.localStorage.getItem('blissens_ia_pos') || 'null');
                    if (saved && typeof saved.left === 'number' && typeof saved.top === 'number') {
                        box.style.setProperty('left', saved.left + 'px', 'important');
                        box.style.setProperty('top', saved.top + 'px', 'important');
                        box.style.setProperty('right', 'auto', 'important');
                        box.style.setProperty('transform', 'none', 'important');
                    }
                } catch (e) {}

                let dragging = false, moved = false;
                let startX = 0, startY = 0, origLeft = 0, origTop = 0;

                box.addEventListener('mousedown', function(e) {
                    if (e.button !== 0) return;
                    dragging = true;
                    moved = false;
                    const rect = box.getBoundingClientRect();
                    startX = e.clientX;
                    startY = e.clientY;
                    origLeft = rect.left;
                    origTop = rect.top;
                });

                doc.addEventListener('mousemove', function(e) {
                    if (!dragging) return;
                    const dx = e.clientX - startX;
                    const dy = e.clientY - startY;
                    if (!moved && Math.hypot(dx, dy) > 5) moved = true;
                    if (moved) {
                        const maxLeft = win.innerWidth - box.offsetWidth - 6;
                        const maxTop = win.innerHeight - box.offsetHeight - 6;
                        const newLeft = Math.max(6, Math.min(maxLeft, origLeft + dx));
                        const newTop = Math.max(6, Math.min(maxTop, origTop + dy));
                        box.style.setProperty('left', newLeft + 'px', 'important');
                        box.style.setProperty('top', newTop + 'px', 'important');
                        box.style.setProperty('right', 'auto', 'important');
                        box.style.setProperty('transform', 'none', 'important');
                    }
                });

                doc.addEventListener('mouseup', function() {
                    if (!dragging) return;
                    dragging = false;
                    if (moved) {
                        const rect = box.getBoundingClientRect();
                        try {
                            win.localStorage.setItem('blissens_ia_pos', JSON.stringify({ left: rect.left, top: rect.top }));
                        } catch (e) {}
                        const blockClick = function(ev) {
                            ev.stopPropagation();
                            ev.preventDefault();
                        };
                        box.addEventListener('click', blockClick, { capture: true, once: true });
                        setTimeout(() => box.removeEventListener('click', blockClick, { capture: true }), 50);
                    }
                });
            }
            initDrag();
            setTimeout(initDrag, 300);
        })();
        </script>
        """,
        height=0,
    )


def render_especialista_horario():
    esp = especialista_activo or especialistas_lista[0]
    st.subheader(f"⏰ Mi horario y bloqueos · {esp}")
    st.caption("Bloquea franjas u horas en las que no atenderás (se valida automáticamente contra tus citas activas).")

    with st.form("form_bloqueo_esp", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns(4)
        f_bloq = c1.date_input("Fecha", value=siguiente_dia_habil(corte), min_value=corte, key="f_bloq_esp")
        h_ini = c2.selectbox("Desde", ["08:00", "09:00", "10:00", "11:00", "13:00", "14:00", "15:00", "16:00"], key="h_ini_bloq")
        h_fin = c3.selectbox("Hasta", ["09:00", "10:00", "11:00", "12:00", "14:00", "15:00", "16:00", "17:00"], key="h_fin_bloq")
        sede_bloq = c4.selectbox("Sede", nombres_sedes, key="sede_bloq_esp")
        motivo_bloq = st.text_input("Motivo", placeholder="Ej. Capacitación, permiso médico...")
        if st.form_submit_button("🚫 Bloquear franja", type="primary"):
            ok_b, msg_b = motor.guardar_bloqueo_db(esp, sede_bloq, f_bloq, h_ini, h_fin, motivo_bloq, citas_existentes=citas_rol)
            if ok_b:
                st.toast(msg_b, icon="⏰")
                st.rerun()
            else:
                st.error(msg_b)

    st.markdown("#### Bloqueos registrados")
    bloq_df = motor.listar_bloqueos_db(esp)
    if bloq_df.empty:
        st.info("No tienes bloqueos de horario registrados.")
    else:
        st.dataframe(bloq_df, hide_index=True, use_container_width=True)
        id_del = st.selectbox("Eliminar bloqueo", bloq_df["id"].tolist(), key="del_bloq_sel")
        if st.button("🗑️ Quitar bloqueo seleccionado"):
            motor.eliminar_bloqueo_db(id_del)
            st.toast("Bloqueo eliminado.", icon="🗑️")
            st.rerun()


def render_especialista_rendimiento():
    esp = especialista_activo or especialistas_lista[0]
    st.subheader(f"📈 Mi rendimiento · {esp}")
    r = motor.rendimiento_especialista(citas_rol, esp, valor_cita=valor_cita)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Citas atendidas", r["atendidas"])
    c2.metric("Canceladas / no asiste", r["perdidas"])
    c3.metric("Cumplimiento", f"{r['cumplimiento']:.0%}")
    c4.metric("Ingresos estimados", f"${r['ingresos']:,.0f}".replace(",", "."))
    c5.metric("Ganancia neta est.", f"${r['ganancia_neta']:,.0f}".replace(",", "."))
    rank_esp = motor.rank_cumplidas(citas_rol, "servicio")
    if not rank_esp.empty:
        st.markdown("#### Cumplimiento por servicio")
        st.dataframe(bonita(rank_esp), hide_index=True, use_container_width=True)


def render_oficina():
    st.subheader("🏢 Oficina · Administración de sedes, tratamientos y seguridad")
    t_sed, t_trat, t_seg = st.tabs(["🏥 Sedes", "💎 Tratamientos y ganancia neta", "🔐 Seguridad y bloqueos"])

    with t_sed:
        st.dataframe(motor.listar_sedes_db(), hide_index=True, use_container_width=True)
        with st.form("form_nueva_sede", clear_on_submit=True):
            st.markdown("#### Crear o actualizar sede")
            cs1, cs2 = st.columns(2)
            n_sede = cs1.text_input("Nombre de la sede", placeholder="Ej. Envigado")
            dir_sede = cs2.text_input("Dirección", placeholder="Calle ...")
            cs3, cs4 = st.columns(2)
            cons_sede = cs3.number_input("Consultorios", min_value=1, max_value=20, value=4)
            wa_sede = cs4.text_input("WhatsApp de la sede", placeholder="+57 300 ...")
            if st.form_submit_button("💾 Guardar sede"):
                ok_s, msg_s = motor.crear_sede_db(n_sede, dir_sede, cons_sede, wa_sede)
                if ok_s:
                    st.toast(msg_s, icon="🏥")
                    st.rerun()
                else:
                    st.error(msg_s)

    with t_trat:
        trat_df = motor.listar_tratamientos_db()
        st.dataframe(trat_df, hide_index=True, use_container_width=True)
        with st.form("form_nuevo_trat", clear_on_submit=True):
            st.markdown("#### Agregar o actualizar tratamiento")
            ct1, ct2, ct3, ct4 = st.columns(4)
            n_tr = ct1.text_input("Nombre", placeholder="Ej. Diseño de sonrisa")
            p_tr = ct2.number_input("Precio (COP)", min_value=0, step=10_000, value=150_000)
            c_tr = ct3.number_input("Costo insumos (COP)", min_value=0, step=5_000, value=45_000)
            d_tr = ct4.selectbox("Duración (min)", [30, 60, 90])
            if st.form_submit_button("💾 Guardar tratamiento"):
                ok_t, msg_t = motor.guardar_tratamiento_db(n_tr, p_tr, c_tr, d_tr)
                if ok_t:
                    st.toast(msg_t, icon="💎")
                    st.rerun()
                else:
                    st.error(msg_t)

    with t_seg:
        st.caption(f"Las cuentas con PIN se bloquean automáticamente tras {motor.MAX_INTENTOS_LOGIN} intentos fallidos.")
        acc_df = motor.listar_estado_accesos_db()
        if acc_df.empty:
            st.info("Sin registros de intentos fallidos.")
        else:
            st.dataframe(acc_df, hide_index=True, use_container_width=True)
        rol_desb = st.selectbox("Rol a desbloquear / reiniciar intentos", list(PINS_ROL.keys()), key="rol_desb_of")
        if st.button("🔓 Desbloquear acceso"):
            ok_d, msg_d = motor.desbloquear_rol_db(rol_desb)
            if ok_d:
                st.toast(msg_d, icon="🔓")
                st.rerun()


# ---------------------------------------------------------------------------
# Enrutamiento por menú desplegable según el rol activo
# ---------------------------------------------------------------------------
SECCIONES_POR_ROL = {
    "Recepción": {
        "📅 Agenda del día": render_agenda_dia,
        "🗓️ Calendario semanal": render_calendario_semanal,
        "🔁 Pacientes por recuperar": render_recuperar,
        "🕳️ Espacios libres": render_huecos,
        "🔎 Ficha 360°": render_ficha_360,
        "🤖 Automatización (WhatsApp y Correo)": render_automatizacion,
    },
    "Especialista": {
        "📅 Mis citas": render_agenda_dia,
        "🗓️ Mi calendario": render_calendario_semanal,
        "⏰ Mi horario y bloqueos": render_especialista_horario,
        "🔎 Ficha 360° (Clínica)": render_ficha_360,
        "📈 Mi rendimiento": render_especialista_rendimiento,
    },
    "Administrador": {
        "📅 Agenda del día": render_agenda_dia,
        "🗓️ Calendario semanal": render_calendario_semanal,
        "🚦 Semáforo": render_semaforo,
        "🔁 Pacientes por recuperar": render_recuperar,
        "🕳️ Espacios libres": render_huecos,
        "🔎 Ficha 360°": render_ficha_360,
        "📊 Indicadores": render_indicadores,
        "📋 Resumen KPI y Semáforo": render_resumen_kpi,
        "🤖 Automatización (WhatsApp y Correo)": render_automatizacion,
        "🏢 Oficina": render_oficina,
    },
}

secciones = SECCIONES_POR_ROL[st.session_state.rol]
col_nav1, col_nav2 = st.columns([1.6, 2.4])
seccion_elegida = col_nav1.selectbox(
    "📌 Sección del panel",
    list(secciones.keys()),
    key=f"nav_{st.session_state.rol}",
)
col_nav2.markdown(
    f"<div style='padding-top:1.95rem;color:#6D597A;font-size:0.88rem;'>"
    f"Perfil activo: <strong>{st.session_state.rol}</strong> · Vista seleccionada: <strong>{seccion_elegida}</strong>"
    f"</div>",
    unsafe_allow_html=True,
)
st.divider()

secciones[seccion_elegida]()
render_asistente_flotante()
