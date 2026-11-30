'use client'

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import useSWR, { useSWRConfig, type SWRConfiguration } from 'swr'
import { api, refreshAccess, setAccessToken, setSessionLostHandler } from './api'
import type { LoginResponse, MfaSetup, User, WebSession } from './types'

type Status = 'loading' | 'anon' | 'in'

type SessionValue = {
  status: Status
  user: User | null
  /** Paso 1: correo y contraseña. Devuelve el reto MFA o, si es paciente/cuidador, sus tokens. */
  login: (correo: string, password: string) => Promise<LoginResponse>
  setup: (desafio: string) => Promise<MfaSetup>
  verify: (desafio: string, codigo: string) => Promise<void>
  logout: () => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)

/** Minutos sin actividad antes de cerrar la sesión (se podrá cambiar en Ajustes: 10/15/30). */
export const IDLE_MINUTES = 15
/** Segundos de aviso antes del cierre. */
export const IDLE_WARNING_SECONDS = 60

export function SessionProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>('loading')
  const [user, setUser] = useState<User | null>(null)
  const { mutate } = useSWRConfig()

  const clear = useCallback(() => {
    setAccessToken(null)
    setUser(null)
    setStatus('anon')
    // Borra de la memoria todos los datos clínicos consultados.
    mutate(() => true, undefined, { revalidate: false })
  }, [mutate])

  // Al cargar la página: si la cookie de sesión sigue válida, se recupera sin pedir login.
  useEffect(() => {
    let cancelled = false
    setSessionLostHandler(clear)
    ;(async () => {
      // Sin cookie CSRF nunca hubo sesión web en este navegador: no hace falta preguntar.
      if (!/(?:^|;\s*)csrftoken=/.test(document.cookie)) return setStatus('anon')
      const token = await refreshAccess()
      if (cancelled) return
      if (!token) return setStatus('anon')
      try {
        const me = await api<User>('/api/accounts/me/')
        if (cancelled) return
        setUser(me)
        setStatus('in')
      } catch {
        if (!cancelled) setStatus('anon')
      }
    })()
    return () => {
      cancelled = true
      setSessionLostHandler(null)
    }
  }, [clear])

  const login = useCallback(
    (correo: string, password: string) =>
      api<LoginResponse>('/api/accounts/token/', { method: 'POST', body: { correo, password }, noRefresh: true }),
    [],
  )

  const setup = useCallback(
    (desafio: string) => api<MfaSetup>('/api/accounts/mfa/setup/', { method: 'POST', body: { desafio }, noRefresh: true }),
    [],
  )

  const verify = useCallback(async (desafio: string, codigo: string) => {
    const session = await api<WebSession>('/api/accounts/token/verify/', {
      method: 'POST',
      body: { desafio, codigo },
      noRefresh: true,
    })
    setAccessToken(session.access)
    setUser(session.user)
    setStatus('in')
  }, [])

  const logout = useCallback(async () => {
    try {
      await api('/api/accounts/logout/', { method: 'POST', noRefresh: true })
    } catch {
      // El cierre local ocurre igual.
    }
    clear()
  }, [clear])

  const value = useMemo(() => ({ status, user, login, setup, verify, logout }), [status, user, login, setup, verify, logout])
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession debe usarse dentro de <SessionProvider>.')
  return value
}

/** Consulta autenticada con SWR. No consulta sin sesión o si `path` es null. */
export function useApi<T>(path: string | null, config?: SWRConfiguration<T>) {
  const { status } = useSession()
  return useSWR<T>(status === 'in' && path ? path : null, (key: string) => api<T>(key), {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
    ...config,
  })
}

/**
 * Cierre por inactividad: a los `minutes - 60 s` sin actividad avisa; al llegar a `minutes`
 * llama a `onTimeout`. Mientras el aviso está abierto, mover el ratón no lo cancela: hay que
 * pulsar "Seguir conectada".
 */
export function useIdle(enabled: boolean, onTimeout: () => void, minutes = IDLE_MINUTES) {
  const last = useRef(Date.now())
  const warningRef = useRef(false)
  const timeoutRef = useRef(onTimeout)
  timeoutRef.current = onTimeout
  const [secondsLeft, setSecondsLeft] = useState<number | null>(null)

  useEffect(() => {
    if (!enabled) return
    last.current = Date.now()
    const activity = () => {
      if (!warningRef.current) last.current = Date.now()
    }
    const events = ['pointerdown', 'keydown', 'mousemove', 'scroll', 'touchstart'] as const
    events.forEach((e) => window.addEventListener(e, activity, { passive: true }))
    const timer = window.setInterval(() => {
      const left = Math.ceil((last.current + minutes * 60000 - Date.now()) / 1000)
      if (left <= 0) {
        warningRef.current = false
        setSecondsLeft(null)
        timeoutRef.current()
      } else if (left <= IDLE_WARNING_SECONDS) {
        warningRef.current = true
        setSecondsLeft(left)
      }
    }, 1000)
    return () => {
      window.clearInterval(timer)
      events.forEach((e) => window.removeEventListener(e, activity))
    }
  }, [enabled, minutes])

  const stay = useCallback(() => {
    warningRef.current = false
    last.current = Date.now()
    setSecondsLeft(null)
  }, [])

  return { secondsLeft, stay }
}
