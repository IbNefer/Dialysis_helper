# API de DP-Hogar — referencia rápida

El contrato completo (esquemas, campos, enums) está en [`openapi.yaml`](openapi.yaml) y en
`http://localhost:8000/api/docs/` con el backend levantado. Este documento resume **qué hace cada
ruta, quién puede usarla y qué errores devuelve**.

## Convenciones

- **Autenticación:** JWT. `Authorization: Bearer <access>`. El access dura 15 min; el refresh,
  7 días y rota en cada uso (el anterior queda en lista negra).
- **Paginación:** las listas responden `{count, next, previous, results}` con 20 elementos por
  página (`?page=2`). Excepción: `/api/accounts/roles/` devuelve una lista simple.
- **Fechas:** ISO 8601. Los filtros `desde` / `hasta` aceptan `AAAA-MM-DD` (día completo, zona
  `America/Santo_Domingo`) o fecha y hora.
- **Errores con código estable:** `{"code": "...", "detail": "mensaje para mostrar"}`.
  Los errores de validación siguen el formato de DRF: `{"campo": ["mensaje"]}`.
- **Límites de intentos:** login 10/min, segundo factor (`token/verify/`, `mfa/setup/`) 10/min
  e invitaciones públicas 20/min por IP (HTTP 429).

| Código | HTTP | Cuándo |
|---|---|---|
| `invitation_invalid` | 404 | El código no existe o fue revocado |
| `invitation_expired` | 410 | El código venció |
| `invitation_used` | 409 | El código ya activó una cuenta |
| `email_taken` | 409 | Ya hay una cuenta con ese correo |
| `invitation_not_pending` | 409 | Se intenta revocar una invitación usada/vencida |
| `consent_required` | 403 | Paciente o cuidador registra datos sin consentimiento vigente |
| `mfa_code_invalid` | 400 | Código de 6 dígitos incorrecto o ya usado |
| `mfa_challenge_invalid` | 401 | El reto del segundo factor venció, ya se usó o no existe |
| `mfa_too_many_attempts` | 401 | Se superaron los intentos del reto (`MFA_MAX_ATTEMPTS`, 5) |
| `mfa_already_configured` | 409 | Se pide el alta del segundo factor y ya está configurado |
| `mfa_setup_required` | 400 | Se envía un código sin haber pedido antes `mfa/setup/` |
| `session_missing` / `session_expired` | 401 | La web renueva sin cookie de sesión o con una inválida |

## Roles y alcance

| Rol | Ve pacientes | Registra datos clínicos | Configura (prescripción, rangos) | Atiende alertas | Invita |
|---|---|---|---|---|---|
| `administrador` | Todos | No | Sí | Sí | Doctores, pacientes, cuidadores |
| `doctor` | Los suyos | No | Sí (sus pacientes) | Sí | Pacientes y cuidadores de sus pacientes |
| `paciente` | Él mismo | Sí (con consentimiento) | No | No (solo marcar leída) | No |
| `cuidador` | A quienes cuida (vínculo activo) | Sí (con consentimiento) | No | No (solo marcar leída) | No |

Un paciente al que el usuario no tiene acceso responde **404** (no se revela que existe).

## Sistema

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/api/health/` | Público | `{"status": "ok"}` |
| GET | `/api/schema/` · `/api/docs/` | Público | OpenAPI y Swagger UI |

## Módulo 1 · Acceso y perfiles (`/api/accounts/`)

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| POST | `token/` | Público | `{correo, password}`. Paciente y cuidador → `{access, refresh}`. Doctor y admin → `{mfa_requerido, mfa_configurado, desafio, expira_en}` (sin tokens) |
| POST | `mfa/setup/` | Público (con `desafio`) | Alta del segundo factor: `{secreto, uri, qr_svg}`. Solo si aún no lo tiene |
| POST | `token/verify/` | Público (con `desafio`) | `{desafio, codigo}` → `{access, user}` + cookie `dph_refresh` (HttpOnly) y `csrftoken` |
| POST | `token/refresh/` | Público | App: `{refresh}` → `{access, refresh}`. Web: cookie + cabecera `X-CSRFToken` → `{access}` (rota la cookie) |
| POST | `logout/` | Público | App: `{refresh}`. Web: cookie + `X-CSRFToken`. → 205 e invalida el refresh |
| GET / PATCH | `me/` | Sesión | Perfil propio. Editables: `nombre`, `telefono` |
| POST | `me/password/` | Sesión | `{password_actual, password_nueva}` → 204 |
| GET | `roles/` | Sesión | Roles activos |
| GET / POST | `invitations/` | Doctor, admin | Lista (el doctor ve solo las suyas) / crea. La respuesta de creación incluye `codigo` **una sola vez** |
| GET | `invitations/{id}/` | Doctor, admin | Detalle |
| POST | `invitations/{id}/revoke/` | Doctor, admin | Revoca una pendiente |
| POST | `invitations/validate/` | Público | `{codigo}` → vista previa (quién invita, correo, rol, vencimiento) |
| POST | `invitations/activate/` | Público | `{codigo, nombre, password, telefono?, fecha_nacimiento?}` → 201 `{access, refresh, user}` |
| GET | `consents/current/?paciente=` | Sesión | Estado del consentimiento vigente (el paciente puede omitir `paciente`) |
| GET / POST | `consents/` | Sesión / paciente, cuidador | Historial (`?paciente=` para uno solo) / aceptar `{version, paciente?}`. Si ya aceptó, 200 con el existente |
| POST | `consents/withdraw/` | Paciente, cuidador | Retira el consentimiento → 204 |
| GET / PATCH | `users/`, `users/{id}/` | Admin | Lista (`?rol=`, `?q=`) y activar/desactivar o cambiar rol |
| POST | `users/{id}/reset-mfa/` | Admin | Quita el segundo factor y cierra sus sesiones → 204 |
| GET | `doctors/` | Doctor, admin | Doctores activos con cantidad de pacientes |

Notas de invitaciones:
- El código tiene el formato `DPH-ABCD-2345` (sin 0/O ni 1/I/L). Se guarda solo el hash SHA-256
  de los 8 caracteres; se acepta con o sin `DPH-` y sin guiones.
- Vence a las `INVITATION_TTL_HOURS` horas (72 por defecto). Se envía por correo (en desarrollo, a la
  consola del backend).
- Al activar: paciente → se crea su ficha con el doctor que invitó; cuidador → se vincula al
  paciente indicado; doctor → se crea su perfil.

## Módulo 2 · Seguimiento clínico (`/api/clinical/`)

### Pacientes

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `patients/` | Sesión | Lista con `estado` (urgente, atencion, estable), `cumplimiento_pct`, `ultimo_registro`, `modalidad`, `cuidador`, alertas abiertas y consentimiento. Filtros `q`, `activo`, `con_alertas`, `estado`, `sin_registros`, `dias` (período del cumplimiento, 7) |
| GET / PATCH | `patients/{id}/` | Sesión / doctor, admin | Ficha con doctor, cuidadores y consentimiento. Editables: `fecha_nacimiento`, `sexo`, `fecha_inicio_dialisis`, `activo`, `doctor_id` (solo admin) |
| GET | `patients/{id}/dashboard/` | Sesión | Resumen del día (intercambios, peso, presión, balance, líquidos, pendiente, alertas) |
| GET | `patients/{id}/history/?dias=30` | Sesión | Serie diaria (1–90 días): peso, presión media, balance, intercambios, líquidos |
| GET / PUT / PATCH | `patients/{id}/prescription/` | Sesión / doctor, admin | Pauta de diálisis. **204** si no hay |
| GET / PUT / PATCH | `patients/{id}/alert-params/` | Sesión / doctor, admin | `{vigente, version, efectivos, por_defecto}`. Guardar crea una **versión nueva** (1.0, 1.1, …) a partir de la vigente |
| GET | `patients/{id}/alert-params/versions/` | Sesión | Historial de versiones |
| GET / PUT / PATCH | `patients/{id}/thresholds/` | Sesión / doctor, admin | Compatibilidad con la app móvil: mismos rangos con los nombres antiguos. Guardar también crea una versión |
| POST | `patients/{id}/caregivers/{vinculo}/deactivate/` | Doctor, admin | Quita un cuidador → 204 |
| GET | `me/dashboard/` | Paciente | Atajo al resumen propio |

### Registros (paciente y cuidador)

Mismas reglas para los cuatro recursos:
`GET/POST patients/{id}/<recurso>/` y `GET/PATCH/DELETE patients/{id}/<recurso>/{registro}/`.

| Recurso | Campos principales |
|---|---|
| `exchanges` | `fecha_hora`, `concentracion` (`1.5`, `2.5`, `4.25`, `icodextrina`), `volumen_infundido_ml`, `volumen_drenado_ml`, `aspecto_efluente` (`claro`, `turbio`, `sanguinolento`, `fibrina`), `notas`. Calcula `balance_ml = drenado − infundido` |
| `vitals` | `peso_kg`, `presion_sistolica` + `presion_diastolica` (juntas), `frecuencia_cardiaca`, `temperatura_c`, `glucosa_mg_dl`. Al menos una medición |
| `fluids` | `tipo` (`agua`, `bebida`, `alimento`, `otro`), `cantidad_ml`, `descripcion` |
| `symptoms` | `tipo` (`dolor_abdominal`, `fiebre`, `nauseas`, `edema`, `disnea`, `mareo`, `calambres`, `orificio_salida`, `otro`), `intensidad` 1–10, `notas` |

- Crear: solo paciente o cuidador, con consentimiento vigente (`consent_required`).
- Corregir o borrar: solo quien registró y dentro de `CLINICAL_EDIT_WINDOW_HOURS` (24 h).
- `fecha_hora` no puede estar en el futuro (5 min de tolerancia).
- Cada registro se evalúa con las reglas de alertas al crearse o corregirse.

### Vistas del panel

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `summary/?periodo=1\|7\|30` | Doctor, admin | Indicadores del período: estado de pacientes, cumplimiento promedio y del período anterior, sin registros 48 h, alertas abiertas y por atender |
| GET | `summary/records-by-day/?dias=9` | Doctor, admin | Registros recibidos por día (todos los tipos) |
| GET | `exchanges/` | Sesión | Intercambios de todos los pacientes visibles. Filtros `desde`, `hasta`, `paciente`, `aspecto` |
| GET | `alerts/` | Sesión | Filtros `estado` (`pendiente` = no atendidas, por defecto; `nueva`, `revisada`, `atendida`, `todas`), `severidad`, `paciente`, `desde`, `hasta`, `orden=severidad` |
| PATCH | `alerts/{id}/` | Doctor, admin | `{estado: nueva\|revisada\|atendida, accion?}`. `nueva` reabre; la acción tomada se conserva |
| POST | `alerts/{id}/read/` | Sesión | Lectura del paciente o cuidador (`leida_por_paciente`). **No** cambia el estado del equipo |
| POST | `alerts/{id}/attend/` | Doctor, admin | `{nota?}` → atendida (equivale a PATCH con `estado: atendida`) |

Cada alerta trae `regla`, `version_regla` (`base` = valores por defecto) y `regla_display`
("Valor fuera de rango · regla v1.2"), `repeticiones` y `accion_tomada`.

### Estado del paciente y cumplimiento

- **Estado:** `urgente` si tiene una alerta urgente sin atender; `atencion` si tiene alertas de
  atención abiertas o cumplimiento < 60 %; si no, `estable`. Se calcula en el servidor.
- **Cumplimiento (definición de prueba, `compliance_expression` en `clinical/services.py`):**
  (intercambios recibidos hasta lo prescrito + días con signos) ÷ ((intercambios del plan + 1) ×
  días). DPA cuenta 1 sesión por noche. Pendiente de validar con el equipo clínico.

## Auditoría (`/api/audit/`)

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `logs/` | Admin | Quién leyó o cambió una ficha: `usuario`, `accion`, `ruta`, `paciente`, `ip`, fecha. Filtros `usuario`, `paciente`, `accion`, `desde`, `hasta` |

Se registra sola cada lectura o cambio exitoso bajo `/api/clinical/patients/{id}/…` y cada cambio
de una alerta. No guarda contenido clínico ni parámetros de la URL.

## Reglas de alertas (valores de EJEMPLO)

Los umbrales por defecto están en `CLINICAL_DEFAULT_RANGES` (`config/settings.py`) y **no son
criterios clínicos**. El doctor los ajusta por paciente en `alert-params/`. Las alertas
"fuera de rango" repetidas por la misma regla se agrupan: máximo 3 al día (`ALERT_REPEAT_LIMIT_PER_DAY`); después solo sube `repeticiones`. Las urgentes no se agrupan.
Interruptores en `alertas_activas`: `rango` (signos, balance, ganancia de peso) y `urgente`
(síntomas). El aspecto del efluente siempre alerta.

| Origen | Condición | Severidad |
|---|---|---|
| Intercambio | Efluente turbio | Urgente |
| Intercambio | Efluente con sangre | Atención |
| Intercambio | Efluente con fibrina | Informativa |
| Intercambio | `balance_ml` < `balance_min_ml` (−200) | Atención |
| Signos | Peso fuera de rango | Atención |
| Signos | Presión fuera de rango (≥180/110 → urgente) | Atención / Urgente |
| Signos | Temperatura > 37.5 °C | Urgente |
| Signos | Glucosa fuera de rango | Atención |
| Síntoma | Dolor abdominal, fiebre o disnea con intensidad ≥ 7 | Urgente |
| Síntoma | Los anteriores con menos intensidad, u otro con ≥ 7 | Atención |
| Signos | Ganancia de peso mayor a `ganancia_peso_48h_kg` (1,5 kg) en 48 h | Atención |
| Líquidos | Solo si `liquidos_activo` (apagado por defecto). Total del día ≥ límite (propio, de la prescripción o 1000 ml). Una vez por día | Informativa |
