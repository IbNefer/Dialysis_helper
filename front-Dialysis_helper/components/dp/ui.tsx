'use client'

// Piezas del sistema visual del panel (clases de app/globals.css).

import { createContext, useCallback, useContext, useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { errorMessage } from '@/lib/api'
import { avatarColor, initials, severityLabel, severityPill, statusLabel, statusTone } from '@/lib/format'
import type { PatientStatus, Severity } from '@/lib/types'
import { Icon } from './Icon'

export function reducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

/** Retraso escalonado de la animación `rise`. */
export function delay(seconds: number): CSSProperties {
  return { animationDelay: `${seconds}s` }
}

export function Status({ value }: { value: PatientStatus }) {
  return <span className={`st ${statusTone[value]}`}><i />{statusLabel[value]}</span>
}

export function SeverityPill({ value }: { value: Severity }) {
  return (
    <span className={`pill ${severityPill[value]}`}>
      {value === 'urgent' && <Icon name="warn" size={13} />}
      {severityLabel[value]}
    </span>
  )
}

export function Avatar({ id, name, size = 36 }: { id: string; name: string; size?: number }) {
  return (
    <span className="ava" style={{ width: size, height: size, background: avatarColor(id), fontSize: size > 50 ? 20 : 13 }}>
      {initials(name)}
    </span>
  )
}

/** Contador que sube de 0 al valor (salvo con movimiento reducido). */
export function CountUp({ value }: { value: number }) {
  const [shown, setShown] = useState(0)
  useEffect(() => {
    if (reducedMotion()) {
      setShown(value)
      return
    }
    const start = performance.now()
    let frame = 0
    const step = (now: number) => {
      const k = Math.min(1, (now - start) / 900)
      setShown(Math.round(value * (1 - Math.pow(1 - k, 3))))
      if (k < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [value])
  return <>{shown}</>
}

export function Empty({ title, children }: { title?: string; children?: ReactNode }) {
  return (
    <div className="empty">
      {title && <b>{title}</b>}
      {children}
    </div>
  )
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div className="error-box" role="alert">
      <span>{errorMessage(error)}</span>
      {onRetry && <button className="btn sm" onClick={onRetry}>Reintentar</button>}
    </div>
  )
}

export function Skeleton({ height = 14, width = '100%' }: { height?: number; width?: number | string }) {
  return <span className="skel" style={{ display: 'block', height, width }} aria-hidden="true" />
}

export function Modal({ title, children, onClose, labelledBy = 'modal-title' }: {
  title: ReactNode
  children: ReactNode
  onClose: () => void
  labelledBy?: string
}) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    const first = ref.current?.querySelector<HTMLElement>('input, textarea, select, button.primary')
    ;(first ?? ref.current)?.focus()
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-bg" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <div ref={ref} className="modal" role="dialog" aria-modal="true" aria-labelledby={labelledBy} tabIndex={-1}>
        <h2 id={labelledBy}>{title}</h2>
        {children}
      </div>
    </div>
  )
}

export function Chips<T extends string>({ options, value, onChange, label }: {
  options: [T, string][]
  value: T
  onChange: (value: T) => void
  label: string
}) {
  return (
    <div className="chips" role="group" aria-label={label}>
      {options.map(([id, text]) => (
        <button key={id} className="chip" aria-pressed={value === id} onClick={() => onChange(id)}>{text}</button>
      ))}
    </div>
  )
}

/* --- Avisos breves (toast) --- */

const ToastContext = createContext<(message: string) => void>(() => undefined)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState('')
  const timer = useRef<number | undefined>(undefined)
  const show = useCallback((text: string) => {
    setMessage(text)
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setMessage(''), 2800)
  }, [])
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div className="toast" role="status" aria-live="polite" hidden={!message}>
        <Icon name="check" size={18} /><span>{message}</span>
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  return useContext(ToastContext)
}
