import type { Concentration, Effluent, RoleCode, Severity } from './types'

const LOCALE = 'es-DO'

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  return new Date(value).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' })
}

export function fmtDate(value: string | null | undefined): string {
  if (!value) return '—'
  // Las fechas "AAAA-MM-DD" se interpretan como día local, no UTC.
  const date = /^\d{4}-\d{2}-\d{2}$/.test(value) ? new Date(`${value}T00:00:00`) : new Date(value)
  return date.toLocaleDateString(LOCALE, { day: 'numeric', month: 'short', year: 'numeric' })
}

export function fmtTime(value: string | null | undefined): string {
  if (!value) return '—'
  return new Date(value).toLocaleTimeString(LOCALE, { hour: 'numeric', minute: '2-digit' })
}

export function fmtRelative(value: string | null | undefined): string {
  if (!value) return 'Sin registros'
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60000)
  if (minutes < 1) return 'Ahora'
  if (minutes < 60) return `Hace ${minutes} min`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `Hace ${hours} h`
  const days = Math.round(hours / 24)
  return days === 1 ? 'Ayer' : `Hace ${days} días`
}

export function fmtMl(value: number | null | undefined, signed = false): string {
  if (value === null || value === undefined) return '—'
  const text = `${Math.abs(value).toLocaleString(LOCALE)} ml`
  if (!signed) return `${value < 0 ? '−' : ''}${text}`
  return `${value > 0 ? '+' : value < 0 ? '−' : ''}${text}`
}

export function initials(name: string | null | undefined): string {
  if (!name) return 'U'
  const parts = name.replace(/^(Dra?\.)\s+/i, '').trim().split(/\s+/)
  return `${parts[0]?.[0] ?? ''}${parts.length > 1 ? parts[parts.length - 1][0] : ''}`.toUpperCase() || 'U'
}

const AVATAR_TONES = ['avatar-blue', 'avatar-mint', 'avatar-lavender', 'avatar-peach']
export function avatarTone(seed: string): string {
  let hash = 0
  for (const char of seed) hash = (hash * 31 + char.charCodeAt(0)) >>> 0
  return AVATAR_TONES[hash % AVATAR_TONES.length]
}

export const roleLabels: Record<RoleCode, string> = {
  administrador: 'Administrador',
  doctor: 'Doctor',
  paciente: 'Paciente',
  cuidador: 'Cuidador',
}

export const severityLabels: Record<Severity, string> = {
  info: 'Informativa',
  attention: 'Atención',
  urgent: 'Urgente',
}

export const severityClass: Record<Severity, string> = {
  info: 'status-blue',
  attention: 'status-peach',
  urgent: 'status-red',
}

export const effluentLabels: Record<Effluent, string> = {
  claro: 'Claro',
  turbio: 'Turbio',
  sanguinolento: 'Con sangre',
  fibrina: 'Con fibrina',
}

export const effluentClass: Record<Effluent, string> = {
  claro: 'status-mint',
  turbio: 'status-red',
  sanguinolento: 'status-peach',
  fibrina: 'status-lavender',
}

export const concentrationLabels: Record<Concentration, string> = {
  '1.5': 'Glucosa 1.5 %',
  '2.5': 'Glucosa 2.5 %',
  '4.25': 'Glucosa 4.25 %',
  icodextrina: 'Icodextrina',
}

export const invitationStatusClass: Record<string, string> = {
  pendiente: 'status-blue',
  usada: 'status-mint',
  vencida: 'status-peach',
  revocada: 'status-lavender',
}

export function todayISO(): string {
  const now = new Date()
  const offset = now.getTimezoneOffset() * 60000
  return new Date(now.getTime() - offset).toISOString().slice(0, 10)
}

export const alertStatusLabels: Record<string, string> = {
  nueva: 'Nueva',
  leida: 'Leída',
  atendida: 'Atendida',
}

export const alertStatusClass: Record<string, string> = {
  nueva: 'status-blue',
  leida: 'status-lavender',
  atendida: 'status-mint',
}

export const invitationStatusLabels: Record<string, string> = {
  pendiente: 'Pendiente',
  usada: 'Usada',
  vencida: 'Vencida',
  revocada: 'Revocada',
}

/** Descarga filas como CSV (separador `;` y BOM para que Excel en español lo abra bien). */
export function downloadCsv(filename: string, head: string[], rows: (string | number | null | undefined)[][]): void {
  const cell = (value: string | number | null | undefined) => {
    const text = value === null || value === undefined ? '' : String(value)
    return /[";\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text
  }
  const csv = [head, ...rows].map((row) => row.map(cell).join(';')).join('\r\n')
  const url = URL.createObjectURL(new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
