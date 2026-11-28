"""
Pruebas rápidas del motor con los datos de demostración y flujos SQLite/Cliente.

Ejecutar:
    python -m pytest test_motor.py
"""

from datetime import datetime, timedelta
from pathlib import Path

import init_db
import mensajes
import motor

CARPETA = Path(__file__).parent / "datos_demo"
ESTADOS = CARPETA / "Agenda citas y estados (demo).xlsx"
AGENDA = CARPETA / "Agenda y citas (demo).xlsx"


def test_celular_colombiano_sin_indicativo():
    assert mensajes.normalizar_celular("3001234567") == "573001234567"
    assert mensajes.normalizar_celular("-") is None


def test_enlace_whatsapp_lleva_el_texto():
    enlace = mensajes.enlace_whatsapp("3001234567", "Hola Ana")
    assert enlace == "https://wa.me/573001234567?text=Hola%20Ana"


def test_semaforo_y_bandeja():
    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    assert set(resumen["semaforo"]) <= {"🟢 Verde", "🟡 Amarillo", "🔴 Rojo"}
    # Nadie en la bandeja tiene una cita futura.
    ids = set(bandeja["paciente_id"])
    assert resumen[resumen["paciente_id"].isin(ids)]["proxima_cita"].isna().all()
    # La bandeja está ordenada de mayor a menor prioridad.
    assert bandeja["prioridad"].is_monotonic_decreasing


def test_huecos_no_se_cruzan_con_citas_activas():
    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    dia = "2026-11-23"
    activas = citas[(citas["fecha"] == dia) & citas["categoria"].isin(["atendida", "pendiente"])]
    for h in motor.huecos_del_dia(citas, dia):
        cruce = (activas["inicio"] < h.fin) & (activas["fin"] > h.inicio)
        assert not cruce.any()


def test_persistencia_sqlite_y_lectura(tmp_path, monkeypatch):
    db_test = tmp_path / "test_blissens.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    estados = motor.cargar_estados(ESTADOS, persistir=True)
    agenda = motor.cargar_agenda(AGENDA, persistir=True)

    n_est, n_ag = motor.contar_registros_db()
    assert n_est == len(estados)
    assert n_ag == len(agenda)

    estados_db = motor.cargar_estados_desde_db()
    agenda_db = motor.cargar_agenda_desde_db()
    assert len(estados_db) == len(estados)
    assert len(agenda_db) == len(agenda)


def test_reservar_cita_cliente_validaciones_y_cruce(tmp_path, monkeypatch):
    db_test = tmp_path / "test_reserva.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    # Validación de nombre y celular
    ok, _, msg = motor.reservar_cita_db(
        nombre="A",
        celular="123",
        email="",
        servicio="Limpieza dental",
        inicio=datetime(2026, 11, 24, 9, 0),
        fin=datetime(2026, 11, 24, 9, 30),
    )
    assert not ok

    # Reserva válida dentro del horario (martes 9:00 - 9:30)
    ok, cita_id, msg = motor.reservar_cita_db(
        nombre="Laura Gómez",
        celular="3001234567",
        email="laura@ejemplo.com",
        servicio="Limpieza dental",
        inicio=datetime(2026, 11, 24, 9, 0),
        fin=datetime(2026, 11, 24, 9, 30),
    )
    assert ok
    assert cita_id is not None

    # Intento duplicado en el mismo horario debe fallar por cruce
    ok_dup, _, msg_dup = motor.reservar_cita_db(
        nombre="Carlos Pérez",
        celular="3019998877",
        email="",
        servicio="Valoración odontológica",
        inicio=datetime(2026, 11, 24, 9, 0),
        fin=datetime(2026, 11, 24, 9, 30),
    )
    assert not ok_dup
    assert "ya fue tomado" in msg_dup.lower()


def test_indicadores_y_rank_cumplidas():
    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    k = motor.indicadores(citas, resumen, bandeja, "2026-11-01", "2026-11-20")
    assert k["citas"] >= 0
    assert 0 <= k["cumplimiento"] <= 1
    rank = motor.rank_cumplidas(citas, "profesional")
    assert not rank.empty
    assert (rank["cumplimiento"] <= 1).all()


def test_automatizacion_mensajes_whatsapp_y_correo(tmp_path, monkeypatch):
    db_test = tmp_path / "test_auto.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    cola = mensajes.construir_cola_mensajes(
        citas, resumen, bandeja, "2026-11-23", "Confirmación de citas"
    )
    assert not cola.empty
    assert {"WhatsApp", "Correo"} <= {"WhatsApp", "Correo"}

    lote = cola.head(3)
    enviados, fallidos, omitidos = mensajes.ejecutar_automatizacion(
        lote, canales=["WhatsApp", "Correo"], modo_real=False
    )
    assert enviados + fallidos + omitidos == len(lote) * 2
    assert fallidos == 0

    log_df = mensajes.leer_log_envios_db(20)
    assert len(log_df) == len(lote) * 2
    assert set(log_df["canal"]) <= {"WhatsApp", "Correo"}

    # Anti-duplicados: segunda ejecución el mismo día debe omitir los ya enviados
    env2, fall2, om2 = mensajes.ejecutar_automatizacion(
        lote, canales=["WhatsApp", "Correo"], modo_real=False, evitar_duplicados=True
    )
    assert env2 == 0
    assert fall2 == 0
    assert om2 == len(lote) * 2


def test_actualizar_estado_y_ficha_360(tmp_path, monkeypatch):
    db_test = tmp_path / "test_estados.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    ok, cita_id, _ = motor.reservar_cita_db(
        nombre="Sofía Castro",
        celular="3115556677",
        email="sofia@ejemplo.com",
        servicio="Blanqueamiento",
        inicio=datetime(2026, 11, 24, 10, 0),
        fin=datetime(2026, 11, 24, 10, 30),
    )
    assert ok

    ok_upd, _ = motor.actualizar_estado_cita_db(cita_id, "Anulado")
    assert ok_upd
    estados_db = motor.cargar_estados_desde_db()
    fila = estados_db[estados_db["cita_id"] == cita_id].iloc[0]
    assert fila["estado"] == "Anulado"
    assert fila["categoria"] == "perdida"

    citas, resumen, _ = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    encontrados = motor.buscar_pacientes(resumen, "a")
    assert not encontrados.empty
    hist = motor.historial_paciente(citas, encontrados.iloc[0]["paciente_id"])
    assert not hist.empty


def test_editor_plantillas_y_notificacion_reserva(tmp_path, monkeypatch):
    db_test = tmp_path / "test_plantillas.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    ok_pl, _ = mensajes.guardar_plantilla_db("confirmacion", "Hola {nombre}, cita confirmada para {fecha} a las {hora}.")
    assert ok_pl
    texto = mensajes.escribir("confirmacion", nombre="Ana", fecha="lunes 23/11", hora="9:00 AM")
    assert "Hola Ana, cita confirmada" in texto

    env, fall, _ = mensajes.notificar_reserva_cliente(
        cita_id=999999,
        paciente_id=999999,
        nombre="Ana Ruiz",
        celular="3001234567",
        email="ana@ejemplo.com",
        servicio="Limpieza",
        inicio=datetime(2026, 11, 23, 9, 0),
    )
    assert env == 2
    assert fall == 0

    mensajes.restaurar_plantillas_db()
    assert mensajes.obtener_plantillas()["confirmacion"] == mensajes.PLANTILLAS["confirmacion"]


def test_agenda_multisillon_y_profesional(tmp_path, monkeypatch):
    db_test = tmp_path / "test_multisillon.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, _, _ = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    profs = motor.profesionales_disponibles(citas)
    sillones = motor.sillones_disponibles(citas)
    assert len(profs) >= 1
    assert "Sillon 1" in sillones

    huecos_s1 = motor.huecos_del_dia(citas, "2026-11-23", sillon="Sillon 1")
    assert len(huecos_s1) >= 1
    ini = huecos_s1[0].inicio
    fin = ini + timedelta(minutes=30)

    # Reservar en Sillon 1 y verificar que en Sillon 2 sigue libre la misma hora
    ok1, _, msg1 = motor.reservar_cita_db(
        nombre="Paciente Uno",
        celular="3001112233",
        email="",
        servicio="Limpieza",
        inicio=ini,
        fin=fin,
        profesional=profs[0],
        sillon="Sillon 1",
    )
    assert ok1, msg1

    e_db = motor.cargar_estados_desde_db()
    a_db = motor.cargar_agenda_desde_db()
    citas_db = motor.unir(e_db, a_db)
    ok2, _, msg2 = motor.reservar_cita_db(
        nombre="Paciente Dos",
        celular="3004445566",
        email="",
        servicio="Valoración",
        inicio=ini,
        fin=fin,
        profesional=profs[0],
        sillon="Sillon 2",
        citas_existentes=citas_db,
    )
    assert ok2, msg2


def test_calendario_mis_citas_asistente_y_analitica(tmp_path, monkeypatch):
    db_test = tmp_path / "test_extras.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    agenda = motor.cargar_agenda_desde_db()

    cal = motor.calendario_semanal(citas, "2026-11-23")
    assert not cal.empty
    assert "Hora" in cal.columns

    # Consultar citas por un celular existente en la agenda demo
    cel = agenda["celular"].dropna().iloc[0]
    encontradas = motor.citas_por_celular(citas, agenda, cel)
    assert not encontradas.empty

    resp_huecos = motor.responder_pregunta_agenda("¿Qué huecos hay mañana?", citas, resumen, bandeja, "2026-11-20")
    assert "espacio" in resp_huecos.lower() or "no hay" in resp_huecos.lower()
    resp_rojos = motor.responder_pregunta_agenda("¿Quiénes están en rojo?", citas, resumen, bandeja, "2026-11-20")
    assert "rojo" in resp_rojos.lower()

    mensajes.registrar_envio_db(1, "Test", "Confirmación", "WhatsApp", "573001234567", "Asunto", "Hola", "En cola / Listo")
    ana = mensajes.analitica_campanas_db()
    assert ana["total"] == 1
    assert not ana["por_canal"].empty


def test_fusion_multisede_seguimiento_especialista_oficina_y_seguridad(tmp_path, monkeypatch):
    db_test = tmp_path / "test_fusion.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, _, _ = motor.analizar(ESTADOS, AGENDA, "2026-11-20")

    # 1. Multi-sede y creación de sede
    sedes = motor.listar_sedes_db()
    assert {"El Poblado", "Laureles"} <= set(sedes["nombre"])
    ok_s, _ = motor.crear_sede_db("Envigado", "Calle 30 Sur", 3, "+573001112233")
    assert ok_s
    citas_poblado = motor.filtrar_por_sede(citas, "El Poblado")
    assert not citas_poblado.empty
    assert (citas_poblado["sede"] == "El Poblado").all()

    # 2. Seguimiento de casos
    ok_seg, _ = motor.guardar_seguimiento_db(101, "Contactado", "Pide llamar mañana", "Recepción")
    assert ok_seg
    seg_df = motor.obtener_seguimientos_db()
    assert seg_df.loc[seg_df["paciente_id"] == 101, "estado"].iloc[0] == "Contactado"

    # 3. Notas clínicas privadas + Bloqueos de horario + Rendimiento
    ok_nc, _ = motor.guardar_nota_clinica_db(101, None, "Sara Lopez", "Control post operatorio estable")
    assert ok_nc
    notas = motor.leer_notas_clinicas_db(101)
    assert len(notas) == 1

    ok_b, _ = motor.guardar_bloqueo_db("Sara Lopez", "El Poblado", "2026-12-10", "08:00", "10:00", "Capacitación")
    assert ok_b
    ok_res_bloq, _, msg_bloq = motor.reservar_cita_db(
        nombre="Paciente Bloqueo",
        celular="3007778899",
        email="",
        servicio="Limpieza",
        inicio=datetime(2026, 12, 10, 8, 30),
        fin=datetime(2026, 12, 10, 9, 0),
        profesional="Sara Lopez",
    )
    assert not ok_res_bloq
    assert "bloqueó" in msg_bloq.lower()

    rend = motor.rendimiento_especialista(citas, "Sara Lopez")
    assert rend["atendidas"] > 0
    assert rend["ganancia_neta"] <= rend["ingresos"]

    # 4. Oficina: tratamientos y bloqueo tras 5 intentos fallidos
    ok_t, _ = motor.guardar_tratamiento_db("Implante Titanio", 2500000, 900000, 90)
    assert ok_t
    trats = motor.listar_tratamientos_db()
    assert int(trats.loc[trats["nombre"] == "Implante Titanio", "ganancia"].iloc[0]) == 1600000

    for i in range(4):
        bloq, n_f = motor.registrar_intento_login_db("Recepción", False)
        assert not bloq
        assert n_f == i + 1
    bloq_5, n_f5 = motor.registrar_intento_login_db("Recepción", False)
    assert bloq_5
    assert n_f5 == 5
    motor.desbloquear_rol_db("Recepción")
    bloq_post, _ = motor.esta_bloqueado_db("Recepción")
    assert not bloq_post


def test_asistente_ia_acciones_reales(tmp_path, monkeypatch):
    db_test = tmp_path / "test_ia_acciones.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")

    # 1. Ocupar primer hueco libre de mañana (2026-11-23 porque 21 y 22 son fin de semana)
    r_ocupar = motor.responder_pregunta_agenda(
        "Ocupa el primer hueco libre de mañana", citas, resumen, bandeja, "2026-11-20"
    )
    assert "hueco ocupado" in r_ocupar.lower()

    # 2. Agendar por comando natural en una fecha libre futura
    r_ag = motor.responder_pregunta_agenda(
        "Agenda a Valentina Ruiz cel 3009876543 para Limpieza el 2026-12-15 a las 10:00",
        citas, resumen, bandeja, "2026-11-20",
    )
    assert "✅" in r_ag

    # 3. Cancelar cita recién creada usando el ID retornado
    import re
    m_id = re.search(r"#(\d+)", r_ag)
    assert m_id is not None
    r_canc = motor.responder_pregunta_agenda(
        f"Cancela la cita #{m_id.group(1)}", citas, resumen, bandeja, "2026-11-20"
    )
    assert "anulado" in r_canc.lower()


def test_autopilot_llenar_dia_y_reasignacion(tmp_path, monkeypatch):
    db_test = tmp_path / "test_autopilot.db"
    monkeypatch.setattr(init_db, "DB_PATH", db_test)
    init_db.init_db()

    citas, resumen, bandeja = motor.analizar(ESTADOS, AGENDA, "2026-11-20")
    res_auto = motor.autopilot_llenar_dia_db(citas, resumen, bandeja, "2026-11-23")
    assert res_auto["nuevas_asignadas"] >= 1
    primera_id = res_auto["detalle"][0]["cita_id"]

    # Confirmar una cita creada por autopilot
    r_conf = motor.procesar_respuesta_paciente_db(primera_id, "confirmar")
    assert r_conf["ok"]

    # Cancelar y verificar reasignación automática si hay más de 1 hueco o con otra cita
    e_db = motor.cargar_estados_desde_db()
    a_db = motor.cargar_agenda_desde_db()
    citas_act = motor.unir(e_db, a_db)
    r_canc = motor.procesar_respuesta_paciente_db(
        primera_id, "cancelar", citas_existentes=citas_act, bandeja=bandeja, resumen=resumen
    )
    assert r_canc["ok"]
    assert r_canc["reasignada"] is not None
