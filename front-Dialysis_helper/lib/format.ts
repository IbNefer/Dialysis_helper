import type { PatientStatus, Severity } from './types'

const LOCALE = 'es-DO'

/** Número con coma decimal (es-DO). */
export function fmtNum(value: number | string | null | undefined, decimals = 0): string {
  if (value === null || value === undefined || value === '') return '—'
  return Number(value).toLocaleString(LOCALE, { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
}

/** 7:40 p. m. */
export function fmtHour(date: Date = new Date()): string {
  const h = date.getHours()
  const m = String(date.getMinutes()).padStart(2, '0')
  return `${h % 12 || 12}:${m} ${h >= 12 ? 'p. m.' : 'a. m.'}`
}

/** 30 nov. */
export function fmtDayMonth(value: Date | string): string {
  const date = typeof value === 'string' ? parseDay(value) : value
  return date.toLocaleDateString(LOCALE, { day: 'numeric', month: 'short' })
}

/** "AAAA-MM-DD" como día local (no UTC). */
export function parseDay(value: string): Date {
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00`) : new Date(value)
}

export function fmtMonthYear(value: string | null | undefined): string {
  if (!value) return '—'
  return parseDay(value).toLocaleDateString(LOCALE, { month: 'short', year: 'numeric' })
}

/** hace 35 min · hace 2 h · hace 3 días */
export function fmtAgo(value: string | null | undefined): string {
  if (!value) return 'Sin registros'
  const minutes = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 60000))
  if (minutes < 1) return 'ahora'
  if (minutes < 60) return `hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `hace ${hours} h`
  const days = Math.round(hours / 24)
  return days === 1 ? 'ayer' : `hace ${days} días`
}

export function initials(name: string | null | undefined): string {
  if (!name) return '?'
  const parts = name.replace(/^(Dra?\.)\s+/i, '').trim().split(/\s+/)
  return `${parts[0]?.[0] ?? ''}${parts[1]?.[0] ?? ''}`.toUpperCase() || '?'
}

/** "Dra. Laura Gómez" → "Dra. Gómez"; "Laura Gómez" → "Laura". */
export function shortName(name: string | null | undefined): string {
  if (!name) return ''
  const title = name.match(/^(Dra?\.)\s+/i)?.[1]
  const parts = name.replace(/^(Dra?\.)\s+/i, '').trim().split(/\s+/)
  return title ? `${title} ${parts[parts.length - 1]}` : parts[0]
}

const AVATAR_COLORS = ['#6EE7B7', '#7DD3FC', '#A7F3D0', '#BAE6FD', '#99F6E4', '#C7D2FE', '#FDE68A', '#A5F3FC']

export function avatarColor(seed: string): string {
  let hash = 0
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return AVATAR_COLORS[hash % AVATAR_COLORS.length]
}

export function greeting(date: Date = new Date()): string {
  const h = date.getHours()
  return h < 12 ? 'Buenos días' : h < 19 ? 'Buenas tardes' : 'Buenas noches'
}

export const statusLabel: Record<PatientStatus, string> = { estable: 'Estable', atencion: 'Atención', urgente: 'Urgente' }
export const statusTone: Record<PatientStatus, 'green' | 'yellow' | 'red'> = { estable: 'green', atencion: 'yellow', urgente: 'red' }
export const severityLabel: Record<Severity, string> = { urgent: 'Urgente', attention: 'Atención', info: 'Informativa' }
export const severityPill: Record<Severity, string> = { urgent: 'urg', attention: 'att', info: 'info' }

export function modalityLabel(value: string | null | undefined): string {
  if (value === 'DPA') return 'DPA (cicladora nocturna)'
  if (value === 'DPCA') return 'DPCA'
  return 'Sin plan'
}
