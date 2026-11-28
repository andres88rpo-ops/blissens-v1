# MVP · Panel de agenda y recuperación de pacientes — Blissens Odontología

Equipo **JavaPues** · Hackatón EstudIA (Programación con Python) · Versión 0 (2026-11-21)

Panel web que lee las exportaciones de Excel del software de la clínica y le dice a la auxiliar, cada día:
**qué citas confirmar, qué pacientes están en riesgo, a quién recuperar y con quién llenar los espacios libres**,
con el mensaje de WhatsApp ya escrito en la voz de la marca.

## Cómo sigue el diagrama de flujo del equipo

| Capa del diagrama | Dónde está en el código |
|---|---|
| 1 · Excel → lectura y limpieza | `motor.py` → `cargar_estados`, `cargar_agenda`, `unir` |
| 2 · Motor de análisis y segmentación | `motor.py` → `resumen_pacientes` (semáforo), `bandeja_recuperacion`, `huecos_del_dia`, `segmento` |
| 3 · Acciones (lista de espera, campañas) | `motor.py` → `candidatos_para_hueco`; `mensajes.py` (plantillas y enlaces wa.me / correo) |
| 4 · Dashboard con KPIs y alertas | `app.py` (Streamlit) → `indicadores`, `rank_cumplidas` |

## Pantallas

1. **📅 Agenda del día**: citas con el semáforo de cada paciente y botón "Enviar confirmación" en las que no están confirmadas.
2. **🚦 Semáforo**: verde / amarillo / rojo por paciente, con el *por qué* de cada color.
3. **🔁 Pacientes por recuperar**: bandeja priorizada con motivo, etapa del seguimiento (día 3, 7, 15 o reactivación), canal y mensaje listo. Se descarga en CSV.
4. **🕳️ Espacios libres**: huecos del día (y si los liberó una cancelación), con 3 candidatos de la lista de espera por hueco.
5. **📊 Indicadores**: % atendidas, canceladas y reprogramadas, ocupación efectiva y **rank de citas cumplidas** por profesional, día, franja o servicio.

## Cómo correrlo

**Windows (PowerShell), en esta carpeta:**
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python generar_datos_demo.py
streamlit run app.py
```

**Ubuntu / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python generar_datos_demo.py
streamlit run app.py
```

Se abre en el navegador (http://localhost:8501). Pruebas: `python -m pytest test_motor.py`.

## Datos

- **Demo (por defecto):** `generar_datos_demo.py` crea pacientes **ficticios** con las mismas columnas que exporta el software. Es lo único que se debe mostrar en público.
- **Reales:** en la barra lateral, "Subir exportaciones del software" → `Agenda citas y estados.xlsx` (obligatorio) y `Agenda y citas.xlsx` (opcional; trae horas, servicio y celular).
- ⚠️ Los Excel reales tienen datos personales y de salud. Se procesan solo en el computador; `.gitignore` impide subirlos a GitHub.

## Reglas (ajustables al inicio de `motor.py`)

- **Estados:** atendida, perdida (anulada o no asistió), reprogramada (cambio de fecha) y pendiente.
- **Semáforo (puntos):**
  - +3 última cita perdida y sin nueva cita
  - +2 reprogramada sin nueva cita
  - +2 dos o más perdidas
  - +2 tres o más cambios de fecha (+1 si son 1–2)
  - +2 más de 60 días sin venir
  - +1 WhatsApp fallido
  - +1 nuevo sin iniciar tratamiento
  - +1 cita en 3 días sin confirmar
  - Colores: verde 0–1, amarillo 2–3, rojo 4 o más.
- **Prioridad de recuperación:** puntos de riesgo + 3 si es alto valor + 2 si la pérdida es reciente (≤ 30 días).
- **Alto valor:** se lee del campo "Tipo Paciente" (Internacional / Deportista). Si no está marcado, un celular sin indicativo 57 se señala como "Posible internacional".
- **Horario:** L–V 8:00–12:00 y 13:00–17:00; sábado 8:00–12:00; un sillón.

## Limitaciones conocidas (v0)

- La exportación real no trae citas futuras: sin ellas, todo paciente aparece "sin próxima cita". Hay que pedir a la clínica que exporte también lo agendado hacia adelante.
- "Agenda y citas" real solo trae octubre: los espacios libres solo se calculan para los días que tengan horas.
- El valor por cita ($300.000) es un supuesto; el arancel tiene precios de relleno.
- Los mensajes se envían a mano (la auxiliar revisa y da clic). El envío automático (API de WhatsApp), el SMS y el chatbot quedan para fases siguientes.
- No hay campo de segmento en los datos reales: la clínica debería marcar "Tipo Paciente".

## Próximos pasos sugeridos

1. Validar las reglas del semáforo y la prioridad con la clínica.
2. Pedir una exportación que incluya citas futuras y el campo "Tipo Paciente" marcado.
3. Registrar el motivo de cancelación (estados personalizados en el software).
4. Fase 2: envío automático por API de WhatsApp.
