'use client'

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { fmtAgo, fmtHour, initials } from '@/lib/format'
import { IDLE_MINUTES, useApi, useIdle, useSession } from '@/lib/session'
import type { Alert, Paginated } from '@/lib/types'
import { Icon, type IconName } from './Icon'
import { Avatar, Modal, SeverityPill, useToast } from './ui'

/* --- Búsqueda global (barra superior → lista de pacientes). Nunca va en la URL. --- */

const SearchContext = createContext<{ q: string; setQ: (q: string) => void }>({ q: '', setQ: () => undefined })
export const useSearch = () => useContext(SearchContext)

const NAV: { href: string; icon: IconName; label: string }[] = [
  { href: '/panel', icon: 'grid', label: 'Panel' },
  { href: '/pacientes', icon: 'users', label: 'Pacientes' },
  { href: '/alertas', icon: 'bell', label: 'Alertas' },
  { href: '/reportes', icon: 'file', label: 'Reportes' },
  { href: '/contenido', icon: 'book', label: 'Contenido educativo' },
]

const CRUMBS: [string, string][] = [
  ['/panel', 'Panel'],
  ['/pacientes/', 'Ficha del paciente'],
  ['/pacientes', 'Pacientes'],
  ['/alertas', 'Alertas e incidencias'],
  ['/reportes', 'Reportes'],
  ['/contenido', 'Contenido educativo'],
  ['/ajustes', 'Ajustes'],
]

export const NEW_ALERTS_PATH = '/api/clinical/alerts/?estado=nueva&orden=severidad'

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname()
  const router = useRouter()
  const toast = useToast()
  const { user, logout } = useSession()
  const [q, setQ] = useState('')
  const newAlerts = useApi<Paginated<Alert>>(NEW_ALERTS_PATH, { refreshInterval: 60000 })
  const openCount = newAlerts.data?.count ?? 0

  const signOut = useCallback(async (message?: string) => {
    await logout()
    router.replace(message ? `/login?motivo=${message}` : '/login')
  }, [logout, router])

  const idle = useIdle(true, () => signOut('inactividad'))

  const crumb = CRUMBS.find(([prefix]) => pathname.startsWith(prefix))?.[1] ?? 'Panel'

  return (
    <SearchContext.Provider value={{ q, setQ }}>
      <div className="app">
        <nav className="rail" aria-label="Menú principal">
          <div className="logo" aria-hidden="true"><Icon name="drop" size={22} /></div>
          {NAV.map((item) => {
            const current = pathname === item.href || pathname.startsWith(`${item.href}/`)
            return (
              <Link key={item.href} href={item.href} className="rbtn" aria-label={item.label} aria-current={current ? 'page' : undefined}>
                <Icon name={item.icon} />
                {item.href === '/alertas' && openCount > 0 && <span className="b">{openCount > 9 ? '9+' : openCount}</span>}
                <span className="tip">{item.label}</span>
              </Link>
            )
          })}
          <span className="sep" />
          <Link href="/ajustes" className="rbtn" aria-label="Ajustes" aria-current={pathname.startsWith('/ajustes') ? 'page' : undefined}>
            <Icon name="gear" /><span className="tip">Ajustes y seguridad</span>
          </Link>
          <button className="rbtn" aria-label="Cerrar sesión" onClick={() => signOut()}>
            <Icon name="out" /><span className="tip">Cerrar sesión</span>
          </button>
        </nav>

        <div className="main">
          <header className="top">
            <div className="brand">
              <span className="dot"><Icon name="drop" size={16} /></span>
              <span><b>DP-Hogar</b><small>Panel clínico</small></span>
            </div>
            <span className="crumb">{crumb}</span>
            <SearchBox />
            <button className="pillbtn" onClick={() => toast('Las notas clínicas llegan en la próxima entrega')}>
              <Icon name="plus" size={16} />Nota clínica
            </button>
            <Clock />
            <Bell alerts={newAlerts.data?.results ?? []} count={openCount} />
            <span className="me" title={user?.nombre} aria-label={user?.nombre}>{initials(user?.nombre)}</span>
          </header>
          <div id="view">{children}</div>
        </div>
      </div>

      {idle.secondsLeft !== null && (
        <Modal title="¿Sigues ahí?" onClose={idle.stay}>
          <p className="sub">
            Por seguridad, tu sesión se cerrará en <b style={{ color: 'var(--text)' }}>{idle.secondsLeft}</b> segundos por
            inactividad ({IDLE_MINUTES} minutos sin actividad).
          </p>
          <div className="modal-actions">
            <button className="btn" onClick={() => signOut()}>Cerrar sesión</button>
            <button className="btn primary" onClick={idle.stay}>Seguir conectada</button>
          </div>
        </Modal>
      )}
    </SearchContext.Provider>
  )
}

function SearchBox() {
  const { q, setQ } = useSearch()
  const router = useRouter()
  const pathname = usePathname()
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const tag = (document.activeElement?.tagName ?? '').toUpperCase()
      if (event.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) {
        event.preventDefault()
        input.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  return (
    <label className="search">
      <Icon name="search" size={18} />
      <input
        ref={input}
        placeholder="Buscar paciente…"
        aria-label="Buscar paciente"
        value={q}
        onChange={(event) => {
          setQ(event.target.value)
          if (pathname !== '/pacientes') router.push('/pacientes')
        }}
      />
      <kbd>/</kbd>
    </label>
  )
}

function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30000)
    return () => window.clearInterval(timer)
  }, [])
  return (
    <span className="clock">
      <b>{fmtHour(now)}</b>
      {now.toLocaleDateString('es-DO', { day: 'numeric', month: 'short' })}
    </span>
  )
}

function Bell({ alerts, count }: { alerts: Alert[]; count: number }) {
  const [open, setOpen] = useState(false)
  const wrap = useRef<HTMLDivElement>(null)
  const router = useRouter()

  useEffect(() => {
    if (!open) return
    const onDown = (event: MouseEvent) => { if (!wrap.current?.contains(event.target as Node)) setOpen(false) }
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', onDown)
    window.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); window.removeEventListener('keydown', onKey) }
  }, [open])

  return (
    <div className="bell-wrap" ref={wrap}>
      <button className="iconbtn" aria-label={`Notificaciones${count ? `, ${count} nuevas` : ''}`} aria-expanded={open} onClick={() => setOpen(!open)}>
        <Icon name="bell" size={19} />
        {count > 0 && <span className="n">{count}</span>}
      </button>
      {open && (
        <div className="drop" role="menu">
          <div className="hrow" style={{ padding: '4px 6px' }}>
            <h3>Notificaciones</h3>
            <Link className="link" href="/ajustes" onClick={() => setOpen(false)}>Preferencias</Link>
          </div>
          {alerts.length ? alerts.map((alert) => (
            <button key={alert.id} className="item" role="menuitem" onClick={() => { setOpen(false); router.push(`/pacientes/${alert.paciente}`) }}>
              <Avatar id={alert.paciente} name={alert.paciente_nombre} size={32} />
              <span className="item-text">
                <b style={{ fontSize: 13 }}>{alert.paciente_nombre}</b>
                <span className="sub">{alert.mensaje} · {fmtAgo(alert.creada_en)}</span>
              </span>
              <SeverityPill value={alert.severidad} />
            </button>
          )) : <div className="empty">Todo al día.</div>}
        </div>
      )}
    </div>
  )
}
