# Prompt para Claude Code

Copia el bloque de "Prompt principal" en Claude Code abierto en la raíz del repositorio
(la carpeta que contiene `Dialysis_helper/` y `front-Dialysis_helper/`). Después pega, de uno en
uno, los prompts de tarea que quieras ejecutar. Cada tarea es un PR pequeño.

---

## Prompt principal (contexto, pégalo primero)

```text
Trabajas en DP-Hogar (Dialysis_helper), plataforma de seguimiento domiciliario de pacientes en
diálisis peritoneal. Proyecto de tesis; todos los datos son de prueba.

Estructura:
- Dialysis_helper/backend: Django 5.2 + DRF + SimpleJWT + PostgreSQL (Docker). Apps:
  apps/core (health), apps/accounts (usuarios, roles, invitaciones, consentimiento),
  apps/clinical (pacientes, intercambios, signos, líquidos, síntomas, prescripción, rangos,
  alertas, resumen, historial).
- front-Dialysis_helper: Next.js 16 + React 19 + SWR. Panel para doctores y administración.
- Rama feature/MOV-RF-001-003-…: app móvil Expo con backend simulado.

Antes de cambiar nada lee, en este orden:
1. Dialysis_helper/README.md (cómo trabajamos)
2. Dialysis_helper/docs/ANALISIS.md (decisiones y pendientes)
3. Dialysis_helper/docs/API.md (rutas, permisos, códigos de error)
4. front-Dialysis_helper/README.md (estructura y sistema de diseño)
5. front-Dialysis_helper/app/globals.css y app/modules.css

Reglas que no se negocian:
- Backend:
  * Español en modelos, campos y mensajes; snake_case; UUID como id.
  * Permisos por rol con apps/accounts/permissions.py y el alcance con
    accessible_patients(user). Un paciente ajeno responde 404.
  * Errores que el cliente debe distinguir: apps/core/exceptions.CodedError
    ({"code", "detail"}).
  * Reglas de negocio en services.py, no en las vistas.
  * Cada cambio de modelo lleva migración nueva; nunca edites una migración subida.
  * Cada endpoint nuevo lleva pruebas en backend/tests (pytest) y @extend_schema sin avisos.
  * Al terminar: ruff check, ruff format --check, makemigrations --check, pytest y
    `python manage.py spectacular --file ../docs/openapi.yaml --validate --fail-on-warn`.
    Actualiza docs/API.md si cambia el contrato.
  * Los umbrales clínicos por defecto son de ejemplo: no los presentes como criterio médico.
- Web (sigue EXACTAMENTE el diseño actual):
  * No agregues librerías de UI ni de gráficos. Usa components/kit.tsx y las clases existentes:
    page-heading, sessions-card + section-heading, metrics-grid + metric-card,
    session-status + status-blue|mint|peach|lavender|red, primary-button, secondary-button,
    text-action, date-button, data-table dentro de table-scroll, tabs, segmented, form-grid +
    field, login-modal (+ wide-modal), notice, empty-state.
  * Paleta: acción #2474cf/#347fba, texto #19334e→#8393a4, bordes #e8eef4, fondo #f5f8fc.
    No inventes colores; si necesitas uno, derívalo de los tokens de :root.
  * Escala tipográfica pequeña: títulos 14–29 px, cuerpo 10–11 px, etiquetas 8–9 px en
    mayúsculas con letter-spacing (clase eyebrow / section-kicker).
  * Iconos lucide-react de 12–18 px. Radios 7 px (controles), 10–13 px (tarjetas).
  * Responsive en 1150 / 800 / 560 px, sin scroll horizontal salvo en tablas.
  * Estilos nuevos van en app/modules.css, nunca inline salvo anchos dinámicos.
  * Llamadas a la API solo con useApi / useSession().api (lib/session.tsx); tipos en lib/types.ts;
    formatos en lib/format.ts. Los tokens viven solo en memoria.
  * Cada consulta muestra carga, error con reintento y estado vacío (componente Remote).
  * Nunca muestres datos clínicos inventados.
  * Al terminar: npx tsc --noEmit sin errores y revisa la pantalla en 1280 px y 375 px.
- Git: rama feature/<requerimiento>-<tema>, commits en español en presente, PR pequeño con la
  plantilla. No subas .env ni datos reales.

Para probar en local: `make up && make seed` en Dialysis_helper/ y `pnpm dev` en
front-Dialysis_helper/. Cuentas sintéticas con clave DemoDP-2026!:
doctora@, admin@, paciente1@, cuidador@demo.dphogar.local.

Cuando te pida una tarea: primero propón un plan corto (archivos y endpoints), luego
implementa, corre todas las verificaciones y resume qué cambió y qué quedó pendiente.
```

---

## Prompts de tarea

### 1. Conectar la app móvil a la API real

```text
En la rama feature/MOV-RF-001-003-auth-invitacion-consentimiento, crea las implementaciones HTTP
de AuthService, InvitationService, ConsentService y PatientDataService en mobile/src/services
usando API_URL. Sigue la tabla "Contrato móvil ↔ backend" de docs/ANALISIS.md: JWT con access y
refresh en almacenamiento seguro, renovación al recibir 401, mapeo de snake_case a los tipos
camelCase existentes y de response.code a ServiceErrorCode. Mantén el backend simulado como
opción para pruebas (variable EXPO_PUBLIC_USE_MOCK). No cambies el diseño de las pantallas.
Agrega pruebas de los mapeos y de los errores.
```

### 2. Registro de datos en la app móvil

```text
Conecta las pantallas de registro de la app (DialysisSessionScreen, VitalsScreen,
FluidsMealsScreen, SymptomsScreen) a POST /api/clinical/patients/{id}/exchanges|vitals|fluids|
symptoms/. Usa los rangos efectivos de GET /thresholds/ en lugar de demoVitalRanges. Si la API
responde consent_required, lleva a la pantalla de consentimiento. Respeta los componentes y
tokens glass actuales y la accesibilidad con fuente grande.
```

### 3. Notificaciones de alertas urgentes

```text
Cuando se cree una alerta con severidad "urgent", avisa al doctor del paciente por correo
(send_mail con el backend configurado) y deja preparado el envío push con Expo (modelo
DeviceToken por usuario y endpoint POST /api/accounts/devices/). Hazlo con una señal o un
servicio llamado desde apps/clinical/services._alert, sin bloquear la petición si el envío
falla. Pruebas con mail.outbox. Documenta en docs/API.md.
```

### 4. Bitácora de accesos

```text
Agrega una bitácora de auditoría: modelo AccessLog (usuario, acción, paciente, ruta, ip, fecha)
que registre lecturas y escrituras sobre datos clínicos de un paciente. Endpoint
GET /api/accounts/audit/ solo para administradores, filtrable por usuario, paciente y fechas.
En la web, agrega la sección "Auditoría" (solo admin) con una data-table igual a la de
Usuarios.
```

### 5. Recuperar contraseña

```text
Implementa la recuperación de contraseña: POST /api/accounts/password-reset/ {correo} (responde
siempre 204) y POST /api/accounts/password-reset/confirm/ {token, password_nueva}. Token de un
solo uso que vence en 1 hora (usa default_token_generator). En la web agrega "¿Olvidaste tu
contraseña?" dentro del login-modal existente, con el mismo estilo de formulario.
```

### 6. Calidad de la web

```text
Mueve front-Dialysis_helper a Dialysis_helper/web (actualiza README y rutas), quita
typescript.ignoreBuildErrors de next.config.mjs, agrega .github/workflows/web.yml con
pnpm install, tsc --noEmit y next build, y elimina los archivos generados (.next,
tsconfig.tsbuildinfo) del control de versiones.
```

### 7. Preparar producción

```text
Prepara el backend para producción sin romper desarrollo: Dockerfile multi-etapa con gunicorn,
settings con DEBUG=False seguros (SECURE_*, CSRF_TRUSTED_ORIGINS, logging), backend de correo
por variables de entorno y un docker-compose.prod.yml. Documenta las variables nuevas en
.env.example y en el README.
```

### 8. Revisión de rangos clínicos (no es código)

```text
Genera un documento docs/RANGOS_CLINICOS.md que liste cada umbral de CLINICAL_DEFAULT_RANGES y
cada regla de apps/clinical/services.py, con una columna vacía "Valor validado por nefrología"
y otra "Fuente", para que el equipo de salud los revise antes de cualquier piloto.
```
