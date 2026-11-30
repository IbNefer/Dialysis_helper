# Dialysis_helper · Panel web

Panel de DP-Hogar para doctores y administración (y consulta de solo lectura para pacientes y
cuidadores). Consume la API de `Dialysis_helper/backend`.

## Requisitos

- Node.js 20 o superior y `pnpm` (o `npm`).
- El backend corriendo (`make up` en `Dialysis_helper/`) y, para tener datos, `make seed`.

## Correr

```bash
pnpm install
pnpm dev          # http://localhost:3000
```

La URL de la API se toma de `NEXT_PUBLIC_API_URL` (por defecto `http://localhost:8000`). Si usas
otro puerto u origen, agrégalo a `CORS_ALLOWED_ORIGINS` del backend.

Comprobar tipos: `pnpm typecheck`. Compilar para producción: `pnpm build` (falla si hay errores de tipos).

## Pantallas por rol

| Sección | Doctor / admin | Paciente / cuidador |
|---|---|---|
| Resumen | Banner, métricas del día, alertas recientes, adherencia, pacientes con alertas | Resumen del día de cada paciente y aviso de consentimiento |
| Pacientes | Lista con búsqueda y filtro → ficha con métricas, gráfico de peso/balance y pestañas (intercambios, signos, líquidos, síntomas, alertas, prescripción, rangos, cuidadores, consentimiento). Acciones: editar ficha (nacimiento, activo; el admin reasigna doctor), exportar CSV, imprimir | Ficha de solo lectura |
| Sesiones | Intercambios de todos los pacientes por día y aspecto del efluente | — |
| Alertas | Bandeja con filtros; marcar leída y atender con nota | Ver y marcar leídas |
| Invitaciones | Crear (muestra el código una vez), listar, revocar | — |
| Usuarios | Solo admin. Cuentas: buscar, filtrar por rol, activar/desactivar. Doctores: directorio con pacientes activos | — |
| Mi perfil | Datos, edición, cambio de contraseña y cerrar sesión | Igual |

Sin sesión se ve la portada de estado de la API con los grupos de endpoints.

## Estructura

```
app/
  page.tsx          Shell: barra lateral, barra superior, login y enrutado por sección
  layout.tsx
  globals.css       Sistema visual original (tokens, sidebar, tarjetas, métricas, modales)
  modules.css       Estilos de los módulos nuevos, con la misma paleta y escala
components/
  kit.tsx           PageHeading, Card, MetricCard, StatusChip, Tabs, Modal, Field, Pagination, Remote…
  charts/TrendChart.tsx   Gráfico SVG de peso y balance (sin dependencias)
  views/            Una vista por sección (DoctorDashboard, PatientsView, PatientDetail, …)
lib/
  dialysis-api.ts   fetch + renovación automática del token + ApiError con `code`
  session.tsx       Contexto de sesión (tokens en memoria) y hook useApi (SWR)
  types.ts          Tipos de la API
  format.ts         Fechas, ml, iniciales, etiquetas y colores por estado
```

## Sistema de diseño (respétalo al agregar pantallas)

- **Clases existentes primero:** `page-heading`, `sessions-card` + `section-heading`,
  `metrics-grid` + `metric-card`, `session-status` + `status-*`, `primary-button`,
  `secondary-button`, `text-action`, `date-button`, `login-modal`, `notice`, `empty-state`.
- **Colores:** azul `#2474cf`/`#347fba` (acción), texto `#19334e`–`#8393a4`, bordes `#e8eef4`,
  fondo `#f5f8fc`. Estados: `status-blue`, `status-mint` (bien), `status-peach` (atención),
  `status-lavender` (neutro), `status-red` (urgente).
- **Tipografía pequeña y densa:** títulos 14–29 px, cuerpo 10–11 px, etiquetas 8–9 px en
  mayúsculas con `letter-spacing`.
- **Radios:** 7 px botones/inputs, 10–13 px tarjetas, 15 px modales.
- **Iconos:** `lucide-react`, 12–18 px.
- **Responsive:** cortes en 1150, 800 y 560 px; nada de scroll horizontal salvo en tablas
  (`table-scroll`).
- **Datos:** nunca mostrar datos clínicos inventados; si no hay datos, `empty-state`.
- Textos en español, tono cercano y concreto.

## Seguridad de la sesión

- Tokens solo en memoria: recargar la página cierra la sesión.
- La sesión se cierra sola tras 15 minutos sin actividad (`IDLE_MINUTES` en `lib/session.tsx`).
- Las acciones sensibles (revocar invitación, quitar cuidador, desactivar cuenta) piden confirmación
  con `ConfirmDialog` de `components/kit.tsx`; no uses `window.confirm`.
