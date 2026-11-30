# DP-Hogar · Panel clínico (web)

Panel de DP-Hogar para doctores y administración. Pacientes y cuidadores usan la app móvil: si
entran aquí ven el aviso "Usa la app DP-Hogar". Consume la API de `Dialysis_helper/backend`.

Referencia visual: `Dialysis_helper/docs/referencia/DP-Hogar_Panel_Clinico_claro(4).html`.

## Correr en local (PowerShell, con npm)

```powershell
cd front-Dialysis_helper
npm install
npm run dev        # http://localhost:3000
```

La web llama a `/api/...` en su mismo origen y Next lo reenvía al backend (rewrite en
`next.config.mjs`). Por defecto el backend es `http://localhost:8000`; para otro, define
`BACKEND_URL` antes de arrancar (`$env:BACKEND_URL = "http://localhost:8001"`). El backend debe
tener el origen de la web en `CSRF_TRUSTED_ORIGINS` (por defecto `http://localhost:3000`).

Comprobar: `npm run typecheck` y `npm run build`.

## Sesión y seguridad

- Login en dos pasos: correo y contraseña → código de 6 dígitos de una app de autenticación
  (la primera vez se muestra el QR). Con `seed_demo` y `MFA_DEMO_CODE=123456` (solo con
  `DJANGO_DEBUG=True`) se usa ese código.
- El access token vive solo en memoria; el refresh va en la cookie HttpOnly `dph_refresh`, que
  JavaScript no puede leer. Recargar la página no cierra la sesión.
- Cierre por inactividad a los 15 minutos, con aviso de 60 segundos antes.
- Nunca hay datos de salud en la URL, en `localStorage` ni en la consola.

## Estructura

```
app/
  layout.tsx            Fuente, fondo con brillos y proveedores
  globals.css           Sistema visual del prototipo (tokens, vidrio, animaciones, responsive)
  login/page.tsx        Correo y contraseña → QR (primera vez) → código de 6 dígitos
  (panel)/layout.tsx    Solo doctor y administrador con sesión
  (panel)/panel         Indicadores, registros por día, dona de estado, pacientes en atención
  (panel)/pacientes     Tabla con filtros, búsqueda (tecla /) e invitar paciente; [id] = ficha
  (panel)/alertas · reportes · contenido · ajustes   (próximas entregas)
components/dp/
  Icon.tsx  ui.tsx  charts.tsx  Shell.tsx  Pending.tsx
lib/
  api.ts      fetch al mismo origen, renovación con la cookie y CSRF, ApiError con `code`
  session.tsx Sesión, useApi (SWR) y useIdle (inactividad)
  types.ts    Tipos de la API
  format.ts   Fechas y números es-DO (coma decimal), etiquetas y colores
```

## Sistema de diseño

Usa los tokens de `:root` en `app/globals.css`, las clases del prototipo y las piezas de
`components/dp/`. No agregues librerías de UI ni de gráficos. Cortes en 1100 y 720 px; sin
scroll horizontal salvo dentro de las tablas. Lo que calcula el servidor (estado, cumplimiento,
promedios) no se recalcula en el cliente, y nunca se muestran datos clínicos inventados: las
secciones sin backend muestran "Disponible en la próxima entrega".
