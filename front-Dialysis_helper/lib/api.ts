// Cliente HTTP del panel. La web llama a /api/... en su mismo origen y Next lo reenvía al
// backend (rewrite en next.config.mjs). El access vive solo en memoria; el refresh está en la
// cookie HttpOnly `dph_refresh` y se renueva con el token CSRF.

export type ApiOptions = {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  /** No intentar renovar la sesión si responde 401. */
  noRefresh?: boolean
}

/** Error de la API con el código estable del backend (p. ej. `mfa_code_invalid`). */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
    readonly fields: Record<string, string> = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

let accessToken: string | null = null
let refreshing: Promise<string | null> | null = null
let onSessionLost: (() => void) | null = null

export function setAccessToken(token: string | null) {
  accessToken = token
}

export function setSessionLostHandler(handler: (() => void) | null) {
  onSessionLost = handler
}

function csrfToken(): string {
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : ''
}

function firstText(value: unknown): string | null {
  if (typeof value === 'string') return value
  if (Array.isArray(value)) return value.map(firstText).find(Boolean) ?? null
  if (value && typeof value === 'object') return Object.values(value).map(firstText).find(Boolean) ?? null
  return null
}

function toError(payload: unknown, status: number): ApiError {
  const body = payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : {}
  const fields: Record<string, string> = {}
  for (const [key, value] of Object.entries(body)) {
    if (!['detail', 'code'].includes(key)) {
      const text = firstText(value)
      if (text) fields[key] = text
    }
  }
  const message =
    (typeof body.detail === 'string' && body.detail) ||
    firstText(body.non_field_errors) ||
    firstText(body) ||
    (status === 429
      ? 'Demasiados intentos. Espera un minuto e inténtalo de nuevo.'
      : status >= 500
        ? 'El servidor tuvo un problema. Inténtalo de nuevo en unos minutos.'
        : `La solicitud no se pudo completar (HTTP ${status}).`)
  return new ApiError(message, status, typeof body.code === 'string' ? body.code : undefined, fields)
}

async function send(path: string, options: ApiOptions, token: string | null): Promise<Response> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken()
  try {
    return await fetch(path, {
      method,
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError('No hay conexión con el servidor. Revisa tu red o que el backend esté activo.', 0)
  }
}

async function parse<T>(response: Response): Promise<T> {
  const text = await response.text()
  let payload: unknown = null
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
  }
  if (!response.ok) throw toError(payload, response.status)
  return payload as T
}

/** Pide un access nuevo con la cookie. Una sola petición aunque varias lleguen a la vez. */
export function refreshAccess(): Promise<string | null> {
  if (!refreshing) {
    refreshing = (async () => {
      try {
        const data = await parse<{ access: string }>(
          await send('/api/accounts/token/refresh/', { method: 'POST' }, null),
        )
        accessToken = data.access
        return data.access
      } catch {
        accessToken = null
        return null
      } finally {
        refreshing = null
      }
    })()
  }
  return refreshing
}

export async function api<T>(path: string, options: ApiOptions = {}): Promise<T> {
  let response = await send(path, options, accessToken)
  if (response.status === 401 && !options.noRefresh) {
    const token = await refreshAccess()
    if (!token) {
      onSessionLost?.()
      throw new ApiError('Tu sesión terminó. Inicia sesión otra vez.', 401, 'session_expired')
    }
    response = await send(path, options, token)
  }
  return parse<T>(response)
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Ocurrió un error inesperado.'
}
