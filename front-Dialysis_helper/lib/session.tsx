'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import useSWR, { useSWRConfig, type SWRConfiguration } from 'swr'
import { apiRequest, login, type ApiOptions, type AuthTokens, type UserProfile } from './dialysis-api'
import type { RoleCode } from './types'

type SessionValue = {
  tokens: AuthTokens | null
  user: UserProfile | undefined
  role: RoleCode | null
  userLoading: boolean
  userError: unknown
  /** Llama a la API con el token vigente y lo renueva si hace falta. */
  api: <T>(path: string, options?: ApiOptions) => Promise<T>
  signIn: (correo: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  reloadUser: () => Promise<unknown>
}

const SessionContext = createContext<SessionValue | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  // Los tokens viven solo en memoria: se pierden al recargar la página (decisión de seguridad).
  const [tokens, setTokensState] = useState<AuthTokens | null>(null)
  const tokensRef = useRef<AuthTokens | null>(null)
  const { mutate } = useSWRConfig()

  const setTokens = useCallback((next: AuthTokens | null) => {
    tokensRef.current = next
    setTokensState(next)
  }, [])

  const api = useCallback(<T,>(path: string, options: ApiOptions = {}) => {
    const current = tokensRef.current
    if (!current) return Promise.reject(new Error('Inicia sesión para continuar.'))
    return apiRequest<T>(path, options, current, setTokens)
  }, [setTokens])

  const me = useSWR<UserProfile>(tokens ? '/api/accounts/me/' : null, (path: string) => api<UserProfile>(path), {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  })

  const signIn = useCallback(async (correo: string, password: string) => {
    setTokens(await login(correo, password))
  }, [setTokens])

  const signOut = useCallback(async () => {
    const current = tokensRef.current
    if (current) {
      try {
        await apiRequest('/api/accounts/logout/', { method: 'POST', body: { refresh: current.refresh } }, current, setTokens)
      } catch {
        // El cierre local ocurre igual: los tokens se descartan de la memoria.
      }
    }
    setTokens(null)
    await mutate(() => true, undefined, { revalidate: false })
  }, [mutate, setTokens])

  const rol = me.data?.rol
  const role = (rol && typeof rol === 'object' ? rol.codigo : typeof rol === 'string' ? rol : null) as RoleCode | null

  const value = useMemo<SessionValue>(() => ({
    tokens,
    user: me.data,
    role,
    userLoading: me.isLoading,
    userError: me.error,
    api,
    signIn,
    signOut,
    reloadUser: () => me.mutate(),
  }), [tokens, me, role, api, signIn, signOut])

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession debe usarse dentro de <SessionProvider>.')
  return value
}

/** SWR autenticado: la clave es la ruta; no consulta si no hay sesión o si `path` es null. */
export function useApi<T>(path: string | null, config?: SWRConfiguration<T>) {
  const { tokens, api } = useSession()
  return useSWR<T>(tokens && path ? path : null, (key: string) => api<T>(key), {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
    ...config,
  })
}

/** Minutos sin actividad tras los que se cierra la sesión (datos clínicos en pantalla). */
export const IDLE_MINUTES = 15

/** Llama a `onIdle` si no hay actividad del usuario durante `minutes` mientras `enabled`. */
export function useIdleTimeout(enabled: boolean, onIdle: () => void, minutes = IDLE_MINUTES) {
  const handler = useRef(onIdle)
  handler.current = onIdle
  useEffect(() => {
    if (!enabled) return
    let timer = window.setTimeout(() => handler.current(), minutes * 60000)
    let last = Date.now()
    const reset = () => {
      // Evita reprogramar el temporizador en cada movimiento del ratón.
      if (Date.now() - last < 5000) return
      last = Date.now()
      window.clearTimeout(timer)
      timer = window.setTimeout(() => handler.current(), minutes * 60000)
    }
    const events = ['mousemove', 'keydown', 'pointerdown', 'scroll', 'touchstart'] as const
    events.forEach((name) => window.addEventListener(name, reset, { passive: true }))
    return () => {
      window.clearTimeout(timer)
      events.forEach((name) => window.removeEventListener(name, reset))
    }
  }, [enabled, minutes])
}

export function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Ocurrió un error inesperado.'
}
