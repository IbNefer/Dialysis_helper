# Análisis del proyecto DP-Hogar (Dialysis_helper)

Fecha: 30 de noviembre de 2026 · Rama: `feature/SIS-completar-api-y-web`

## 1. Contexto

DP-Hogar es una plataforma de monitoreo y apoyo al cuidado domiciliario de pacientes en
**diálisis peritoneal**. Tiene tres clientes:

| Cliente | Usuarios | Tecnología | Estado |
|---|---|---|---|
| Backend | — | Django 5.2 + DRF + JWT + PostgreSQL 16 | Completado en esta rama |
| Web | Doctores y administración | Next.js 16 + React 19 (`front-Dialysis_helper/`) | Completado en esta rama |
| Móvil | Pacientes y cuidadores | Expo / React Native (rama `feature/MOV-RF-001-003-…`) | Pantallas con backend simulado |

## 2. Estado encontrado

**Backend** (rama `feat/frontend-login-perfil`):
- Modelos `Role`, `User`, `Doctor`, `Patient`, `PatientCaregiver`, `Invitation`, `Consent`.
- Solo 6 rutas: health, token, refresh, logout, me y roles. `docs/openapi.yaml` describía solo
  `/api/health/` (la CI fallaría por contrato desactualizado).
- `Invitation` y `Consent` existían en la base pero sin ninguna ruta.
- No había ningún modelo clínico (intercambios, signos, alertas…).
- El código de `accounts` no pasaba `ruff` (orden de `Meta`, `fields = "__all__"`,
  imports a mitad de archivo), así que la CI de lint también fallaría.

**Web:**
- Una sola página (`app/page.tsx`) con login, perfil y una portada de estado de la API.
- Las secciones *Pacientes* y *Secciones* mostraban "Falta el endpoint".
- `globals.css` ya traía estilos de un diseño de panel más completo (métricas, banner, filas de
  sesión, equipo) que no se usaban.

**Móvil:** define en sus servicios los contratos que espera (invitaciones, consentimiento,
resumen del día, alertas con severidad `info / attention / urgent`) marcados como
"PENDIENTE EN EL BACKEND".

## 3. Brechas que se cerraron

| Necesidad | Antes | Ahora |
|---|---|---|
| Activar cuenta por invitación (MOV-RF-001) | Modelo sin rutas | `invitations/validate/` y `activate/` con los códigos de error que espera la app |
| Consentimiento informado (MOV-RF-002) | Modelo sin rutas | Consultar, aceptar, retirar; bloquea registros sin consentimiento |
| Registro de intercambios, signos, líquidos, síntomas | No existía | App `clinical` con CRUD por paciente |
| Prescripción y rangos por paciente | No existía | `prescription/` y `thresholds/` |
| Alertas automáticas | No existía | Motor de reglas + bandeja con leer/atender |
| Panel del doctor | Sin datos | `summary/`, `exchanges/`, `patients/` con agregados |
| Resumen del día (Inicio móvil, M7) | Simulado | `patients/{id}/dashboard/` y `me/dashboard/` |
| Administración | Solo Django admin | `users/` y `doctors/` |
| Datos de prueba | No había | `python manage.py seed_demo` (sintéticos) |
| Contrato OpenAPI | 1 ruta | 40 rutas, validado sin avisos |
| Directorio de doctores | `doctors/` respondía 500 (anotación con el mismo nombre que el `related_name`) | Corregido; cuenta pacientes activos; con pruebas |
| Consentimiento en la ficha | Sin filtro por paciente | `consents/?paciente=` e historial en la web |
| Pruebas | 2 | 43 (`pytest`) |

## 4. Modelo de datos

```
Role 1─* User 1─1 Doctor 1─* Patient *─1 User
                         Patient 1─* PatientCaregiver *─1 User (cuidador)
                         Patient 1─* Consent
User 1─* Invitation (creada_por) ─? Patient (para cuidadores)

Patient 1─* DialysisExchange   (intercambios)
Patient 1─* VitalSign          (signos_vitales)
Patient 1─* FluidIntake        (liquidos)
Patient 1─* Symptom            (sintomas)
Patient 1─1 Prescription       (prescripcion)
Patient 1─1 ClinicalThresholds (rangos)
Patient 1─* Alert              (alertas) ─ origen_tipo/origen_id → registro que la generó
```

Todos los identificadores son UUID. Los registros guardan `registrado_por`, `fecha_hora`
(cuándo ocurrió) y `creado_en` (cuándo se cargó).

## 5. Decisiones de diseño

1. **Patient sigue en `accounts`**; las vistas de pacientes viven en `clinical` porque son
   vistas clínicas (agregan alertas e intercambios). Así `accounts` no depende de `clinical`.
2. **Rutas anidadas por paciente** (`/patients/{id}/exchanges/`): el permiso se resuelve una vez
   con `accessible_patients(user)`. Un paciente ajeno responde 404, no 403.
3. **Errores con `code`** para que la app móvil traduzca mensajes sin depender del texto.
4. **Códigos de invitación hasheados** (SHA-256) y mostrados una sola vez.
5. **Ventana de corrección de 24 h** solo para quien hizo el registro: trazabilidad clínica.
6. **Umbrales configurables por paciente** con valores por defecto marcados como ejemplo.
7. **Sesión web: access en memoria, refresh en cookie HttpOnly** (cambia la decisión previa de
   "tokens solo en memoria", que hacía que recargar la página cerrara la sesión). El refresh viaja
   en la cookie `dph_refresh` (HttpOnly, `Secure` en producción, `SameSite=Lax`, ruta limitada a
   `/api/accounts/`), así que JavaScript no puede leerlo. `token/refresh/` y `logout/` exigen el
   token CSRF (cookie `csrftoken` + cabecera `X-CSRFToken`). La web llama a `/api/...` en su
   mismo origen y Next lo reenvía al backend (rewrite), así la cookie funciona sin CORS. Recargar
   ya no cierra la sesión; el cierre por inactividad sí. La app móvil no cambia: sigue
   recibiendo y enviando el refresh en el cuerpo.
8. **Prescripción inexistente → 204**, no 404, para que el cliente no lo trate como error.
9. **La web no acepta el consentimiento**: el texto vive en la app móvil y debe leerse completo.
10. **Segundo factor TOTP obligatorio para doctores y administradores** (pyotp + segno para el QR).
    Pacientes y cuidadores entran solo con contraseña (app móvil). El código de demostración
    `MFA_DEMO_CODE` solo funciona con `DJANGO_DEBUG=True`; hay prueba que lo verifica.
11. **Parámetros de alerta versionados (`AlertParams`)**: cada guardado crea una versión nueva y
    cada alerta guarda la versión aplicada. `ClinicalThresholds` quedó obsoleto (sus datos pasaron
    a la v1.0 en la migración 0003) y `thresholds/` es una fachada para la app móvil.
12. **Estado y cumplimiento se calculan en el servidor** (anotaciones SQL), para filtrar y ordenar
    en la base. El cumplimiento es una **definición de prueba** en una sola función.

## 6. Contrato móvil ↔ backend

La app móvil propuso rutas en inglés y campos camelCase. El backend sigue la convención del
proyecto (español, snake_case, JWT). Al reemplazar el backend simulado hay que mapear:

| App (propuesto) | Backend real |
|---|---|
| `POST /api/auth/login/ {email,password}` → `{token,user}` | `POST /api/accounts/token/ {correo,password}` → `{access,refresh}` + `GET /api/accounts/me/` |
| `GET /api/auth/me/` | `GET /api/accounts/me/` |
| `POST /api/auth/logout/` | `POST /api/accounts/logout/ {refresh}` |
| `POST /api/invitations/validate/ {code}` | `POST /api/accounts/invitations/validate/ {codigo}` |
| `POST /api/invitations/activate/ {code, firstName, lastName, phone, password}` | `POST /api/accounts/invitations/activate/ {codigo, nombre, telefono, password}` (nombre completo en un campo) |
| `GET /api/consents/current/` | `GET /api/accounts/consents/current/` |
| `POST /api/consents/ {version, acceptedAt}` | `POST /api/accounts/consents/ {version}` (la hora la pone el servidor) |
| `PatientDashboard` (camelCase) | `GET /api/clinical/me/dashboard/` (snake_case; ver `docs/API.md`) |
| Códigos `invitation_invalid/expired/used`, `email_taken` | Idénticos, en `response.code` |

## 7. Riesgos y pendientes

| Tema | Riesgo | Recomendación |
|---|---|---|
| Umbrales clínicos | Los valores por defecto no están validados por personal médico | Revisión con nefrología antes de piloto; documentar el origen de cada valor |
| Notificaciones | Las alertas urgentes solo se ven al abrir el panel | Push (Expo) y correo al doctor para severidad `urgent` |
| MFA | Hecho (TOTP). El secreto se guarda en claro en la base | Cifrarlo en reposo (clave fuera de la base) antes de producción |
| Auditoría | No hay registro de quién consultó qué ficha | Bitácora de accesos (requisito habitual en datos de salud) |
| Recuperación de contraseña | No existe flujo | Enlace por correo con token de un solo uso |
| Carpeta de la web | README dice `web/` pero el código está en `front-Dialysis_helper/` | Mover a `Dialysis_helper/web/` en un PR propio |
| CI de la web | No hay workflow para el frontend | Workflow con `pnpm typecheck` y `pnpm build` (`ignoreBuildErrors` ya se quitó y el build pasa) |
| CI sin ejecutarse | `.github/` está en `Dialysis_helper/.github/`, pero la raíz del repositorio es la carpeta superior: GitHub no ve el workflow del backend | Mover `.github/` a la raíz y ajustar `paths` y `working-directory` a `Dialysis_helper/backend` |
| Dos lockfiles | `package-lock.json` y `pnpm-lock.yaml` conviven | Quedarse con `pnpm-lock.yaml` (el proyecto declara `packageManager: pnpm`) |
| Analítica de Vercel | `@vercel/analytics` se carga en producción en un panel con datos de salud | Quitarla o confirmar que no envía rutas ni datos clínicos |
| `ClinicalThresholds` | Tabla obsoleta que se conserva tras migrar a `AlertParams` | Borrarla en una migración propia cuando la app móvil use `alert-params/` |
| Cumplimiento | Definición de prueba (`compliance_expression`) | Validarla con el equipo clínico |
| Registro desde la web | Pacientes/cuidadores solo consultan en web | Intencional; los formularios están en la app |
| Producción | `Dockerfile` usa `runserver` | Imagen con gunicorn, `DEBUG=False`, `SECURE_*`, backend de correo real |

## 8. Cómo verificar

```bash
make up && make seed            # backend + datos sintéticos
make test                       # 40 pruebas
make lint                       # ruff
cd ../front-Dialysis_helper && pnpm install && pnpm dev   # web en :3000
```

Cuentas sintéticas (clave `DemoDP-2026!`): `doctora@demo.dphogar.local`,
`admin@demo.dphogar.local`, `paciente1@demo.dphogar.local`, `cuidador@demo.dphogar.local`.
