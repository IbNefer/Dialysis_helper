'use client'

import { useState } from 'react'
import { useSWRConfig } from 'swr'
import { ArrowRight, Check, Eye } from 'lucide-react'
import { Card, Field, Modal, PageHeading, Pagination, Remote, StatusChip } from '@/components/kit'
import { alertStatusClass, alertStatusLabels, fmtDateTime, fmtRelative, severityClass, severityLabels } from '@/lib/format'
import { getErrorMessage, useApi, useSession } from '@/lib/session'
import type { Alert, Paginated, Severity } from '@/lib/types'

type AlertQuery = { data?: Paginated<Alert>; error?: unknown; isLoading: boolean; mutate: () => unknown }

export function AlertTable({ query, showPatient = true, onOpenPatient, onChange }: {
  query: AlertQuery
  showPatient?: boolean
  onOpenPatient?: (id: string) => void
  onChange: () => void
}) {
  const { api, role } = useSession()
  const { mutate } = useSWRConfig()
  const [attending, setAttending] = useState<Alert | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const isTeam = role === 'doctor' || role === 'administrador'

  async function markRead(alert: Alert) {
    try {
      await api(`/api/clinical/alerts/${alert.id}/read/`, { method: 'POST' })
      onChange()
      mutate('/api/clinical/summary/')
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  async function attend(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!attending) return
    setBusy(true)
    setError('')
    try {
      await api(`/api/clinical/alerts/${attending.id}/attend/`, { method: 'POST', body: { nota: note } })
      setAttending(null)
      setNote('')
      onChange()
      mutate('/api/clinical/summary/')
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      {error && !attending && <p className="form-error card-pad" role="alert">{error}</p>}
      <div className="table-scroll">
        <Remote query={query} empty={(d) => d.results.length === 0} emptyText="No hay alertas con estos filtros.">
          {(data) => (
            <table className="data-table">
              <thead><tr><th>Severidad</th>{showPatient && <th>Paciente</th>}<th>Alerta</th><th>Generada</th><th>Estado</th><th /></tr></thead>
              <tbody>
                {data.results.map((alert) => (
                  <tr key={alert.id} className={alert.estado === 'nueva' ? 'row-unread' : ''}>
                    <td><StatusChip tone={severityClass[alert.severidad]}>{severityLabels[alert.severidad]}</StatusChip></td>
                    {showPatient && (
                      <td>
                        {onOpenPatient
                          ? <button className="link-button" onClick={() => onOpenPatient(alert.paciente)}>{alert.paciente_nombre}</button>
                          : alert.paciente_nombre}
                      </td>
                    )}
                    <td className="cell-wide">
                      {alert.mensaje}
                      {alert.atendida_en && <small>Atendida por {alert.atendida_por_nombre} · {fmtDateTime(alert.atendida_en)}{alert.nota_atencion && ` · “${alert.nota_atencion}”`}</small>}
                    </td>
                    <td title={fmtDateTime(alert.creada_en)}>{fmtRelative(alert.creada_en)}</td>
                    <td><StatusChip tone={alertStatusClass[alert.estado]}>{alertStatusLabels[alert.estado] ?? alert.estado}</StatusChip></td>
                    <td className="cell-actions">
                      {alert.estado === 'nueva' && <button className="text-action" onClick={() => markRead(alert)}><Eye size={12} /> Leída</button>}
                      {isTeam && alert.estado !== 'atendida' && <button className="text-action" onClick={() => { setError(''); setAttending(alert) }}><Check size={12} /> Atender</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Remote>
      </div>
      {attending && (
        <Modal title="Atender alerta" eyebrow={severityLabels[attending.severidad].toUpperCase()} onClose={() => setAttending(null)}>
          <p className="modal-lead"><strong>{attending.paciente_nombre}:</strong> {attending.mensaje}</p>
          <form className="form-grid" onSubmit={attend}>
            <Field label="Nota de seguimiento (opcional)" wide>
              <textarea rows={4} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Qué se hizo: llamada, cambio de indicación, cita…" />
            </Field>
            {error && <p className="form-error field-wide" role="alert">{error}</p>}
            <div className="form-actions">
              <button type="button" className="secondary-button" onClick={() => setAttending(null)}>Cancelar</button>
              <button className="primary-button" disabled={busy}>{busy ? 'Guardando…' : 'Marcar como atendida'} <ArrowRight size={14} /></button>
            </div>
          </form>
        </Modal>
      )}
    </>
  )
}

export function AlertsView({ onOpenPatient }: { onOpenPatient?: (id: string) => void }) {
  const [estado, setEstado] = useState<'pendiente' | 'atendida' | 'todas'>('pendiente')
  const [severidad, setSeveridad] = useState<Severity | ''>('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ estado, page: String(page) })
  if (severidad) params.set('severidad', severidad)
  const query = useApi<Paginated<Alert>>(`/api/clinical/alerts/?${params}`, { keepPreviousData: true, refreshInterval: 60000 })

  return (
    <>
      <PageHeading eyebrow="SEGUIMIENTO CLÍNICO" title="Alertas" description="Se generan solas cuando un registro sale de los rangos del paciente." />
      <Card kicker="BANDEJA" title="Alertas clínicas"
        action={
          <div className="filters">
            <div className="segmented">
              {(['pendiente', 'atendida', 'todas'] as const).map((e) => (
                <button key={e} className={estado === e ? 'segment-active' : ''} onClick={() => { setEstado(e); setPage(1) }}>
                  {e === 'pendiente' ? 'Pendientes' : e === 'atendida' ? 'Atendidas' : 'Todas'}
                </button>
              ))}
            </div>
            <select className="compact-select" aria-label="Severidad" value={severidad} onChange={(e) => { setSeveridad(e.target.value as Severity | ''); setPage(1) }}>
              <option value="">Todas las severidades</option>
              <option value="urgent">Urgentes</option>
              <option value="attention">Atención</option>
              <option value="info">Informativas</option>
            </select>
          </div>
        }>
        <AlertTable query={query} onOpenPatient={onOpenPatient} onChange={() => query.mutate()} />
        {query.data && <Pagination page={page} count={query.data.count} onPage={setPage} label="alertas" />}
      </Card>
    </>
  )
}
