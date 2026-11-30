'use client'

// Piezas reutilizables construidas sobre las clases de app/globals.css (mismo sistema visual).

import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ChevronLeft, ChevronRight, LoaderCircle, RefreshCw, X } from 'lucide-react'
import { getErrorMessage } from '@/lib/session'

/** Ejecuta `onEscape` al pulsar Escape mientras el componente esté montado. */
export function useEscape(onEscape: () => void) {
  const handler = useRef(onEscape)
  handler.current = onEscape
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') handler.current() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
}

/** Aviso descartable (misma pieza que usa el shell). */
export function Notice({ message, onClose, tone = 'info' }: { message: string; onClose: () => void; tone?: 'info' | 'error' }) {
  if (!message) return null
  return (
    <div className={`notice ${tone === 'error' ? 'notice-error' : ''}`} role={tone === 'error' ? 'alert' : 'status'}>
      <span>{message}</span>
      <button aria-label="Cerrar aviso" onClick={onClose}><X size={15} /></button>
    </div>
  )
}

/** Confirmación de una acción sensible. Reemplaza a window.confirm con el estilo del panel. */
export function ConfirmDialog({ title, message, confirmLabel, danger = false, onConfirm, onClose }: {
  title: string
  message: ReactNode
  confirmLabel: string
  danger?: boolean
  onConfirm: () => Promise<unknown>
  onClose: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function confirm() {
    setBusy(true)
    setError('')
    try {
      await onConfirm()
      onClose()
    } catch (err) {
      setError(getErrorMessage(err))
      setBusy(false)
    }
  }

  return (
    <Modal title={title} eyebrow="CONFIRMAR ACCIÓN" onClose={busy ? () => undefined : onClose}>
      <p className="modal-lead">{message}</p>
      {error && <p className="form-error" role="alert">{error}</p>}
      <div className="form-actions confirm-actions">
        <button type="button" className="secondary-button" onClick={onClose} disabled={busy}>Cancelar</button>
        <button type="button" className={`primary-button ${danger ? 'danger-button' : ''}`} onClick={confirm} disabled={busy}>
          {busy ? 'Procesando…' : confirmLabel}
        </button>
      </div>
    </Modal>
  )
}

export function PageHeading({ eyebrow, title, description, actions }: {
  eyebrow: string
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="page-heading">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {actions && <div className="heading-actions">{actions}</div>}
    </div>
  )
}

export function Card({ kicker, title, action, children, className = '' }: {
  kicker?: string
  title?: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={`sessions-card ${className}`}>
      {(kicker || title || action) && (
        <div className="section-heading">
          <div>
            {kicker && <span className="section-kicker">{kicker}</span>}
            {title && <h2>{title}</h2>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  )
}

export function StatusChip({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`session-status ${tone}`}><i />{children}</span>
}

export function Loading({ label = 'Consultando el servidor…' }: { label?: string }) {
  return <div className="profile-loading" role="status"><LoaderCircle className="spin" size={18} /> {label}</div>
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty-state">{children}</div>
}

export function ErrorCard({ error, onRetry, title = 'No se pudo cargar la información' }: {
  error: unknown
  onRetry?: () => void
  title?: string
}) {
  return (
    <div className="connection-card error-card" role="alert">
      <strong>{title}</strong>
      <p>{getErrorMessage(error)}</p>
      {onRetry && <button className="secondary-button" onClick={onRetry}><RefreshCw size={14} /> Reintentar</button>}
    </div>
  )
}

/** Estado estándar de una consulta: cargando, error o contenido. */
export function Remote<T>({ query, children, empty, emptyText = 'No hay registros todavía.' }: {
  query: { data?: T; error?: unknown; isLoading: boolean; mutate: () => unknown }
  children: (data: T) => ReactNode
  empty?: (data: T) => boolean
  emptyText?: ReactNode
}) {
  if (query.error) return <div className="card-pad"><ErrorCard error={query.error} onRetry={() => query.mutate()} /></div>
  if (query.isLoading || query.data === undefined) return <Loading />
  if (empty?.(query.data)) return <EmptyState>{emptyText}</EmptyState>
  return <>{children(query.data)}</>
}

export function Pagination({ page, count, pageSize = 20, onPage, label }: {
  page: number
  count: number
  pageSize?: number
  onPage: (page: number) => void
  label: string
}) {
  const pages = Math.max(1, Math.ceil(count / pageSize))
  return (
    <div className="table-footer">
      <span><strong>{count}</strong> {label}</span>
      <div className="pagination">
        <button aria-label="Página anterior" disabled={page <= 1} onClick={() => onPage(page - 1)}><ChevronLeft size={12} /></button>
        <span aria-current="page">{page}</span>
        <button aria-label="Página siguiente" disabled={page >= pages} onClick={() => onPage(page + 1)}><ChevronRight size={12} /></button>
      </div>
    </div>
  )
}

export function Modal({ title, eyebrow, onClose, children, wide = false }: {
  title: string
  eyebrow?: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  useEscape(onClose)
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    // Lleva el foco al diálogo para que el teclado y los lectores de pantalla lo anuncien.
    const first = ref.current?.querySelector<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea, button.primary-button')
    ;(first ?? ref.current)?.focus()
  }, [])

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section ref={ref} tabIndex={-1} className={`login-modal ${wide ? 'wide-modal' : ''}`} role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <button className="modal-close" aria-label="Cerrar" onClick={onClose}><X size={18} /></button>
        {eyebrow && <span className="eyebrow">{eyebrow}</span>}
        <h2 id="modal-title">{title}</h2>
        {children}
      </section>
    </div>
  )
}

export function Field({ label, error, children, wide = false }: {
  label: string
  error?: string
  children: ReactNode
  wide?: boolean
}) {
  return (
    <label className={`field ${wide ? 'field-wide' : ''}`}>
      {label}
      {children}
      {error && <small className="form-error">{error}</small>}
    </label>
  )
}

export function Tabs<T extends string>({ tabs, active, onChange }: {
  tabs: { id: T; label: string; count?: number }[]
  active: T
  onChange: (id: T) => void
}) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          role="tab"
          aria-selected={active === tab.id}
          className={`tab ${active === tab.id ? 'tab-active' : ''}`}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
          {tab.count ? <span className="nav-count">{tab.count}</span> : null}
        </button>
      ))}
    </div>
  )
}

export function MetricCard({ label, icon, tone, value, unit, foot }: {
  label: string
  icon: ReactNode
  tone: 'blue' | 'mint' | 'lilac' | 'amber'
  value: ReactNode
  unit?: string
  foot?: ReactNode
}) {
  return (
    <article className="metric-card">
      <div className="metric-top"><span>{label}</span><span className={`metric-icon metric-${tone}`}>{icon}</span></div>
      <div className="metric-value">{value}{unit && <span> {unit}</span>}</div>
      {foot && <div className="metric-foot">{foot}</div>}
    </article>
  )
}
