'use client'

import { useState } from 'react'
import { ChevronRight, Filter, Search, UserPlus } from 'lucide-react'
import { Card, PageHeading, Pagination, Remote, StatusChip } from '@/components/kit'
import { avatarTone, fmtRelative, initials } from '@/lib/format'
import { useApi, useSession } from '@/lib/session'
import type { Paginated, PatientListItem } from '@/lib/types'

export function PatientsView({ onOpenPatient, onInvite }: {
  onOpenPatient: (id: string) => void
  onInvite: () => void
}) {
  const { role } = useSession()
  const [query, setQuery] = useState('')
  const [onlyAlerts, setOnlyAlerts] = useState(false)
  const [page, setPage] = useState(1)

  const params = new URLSearchParams({ page: String(page) })
  if (query.trim()) params.set('q', query.trim())
  if (onlyAlerts) params.set('con_alertas', 'true')
  const patients = useApi<Paginated<PatientListItem>>(`/api/clinical/patients/?${params}`, { keepPreviousData: true })

  return (
    <>
      <PageHeading
        eyebrow="MÓDULO DE PACIENTES"
        title="Pacientes"
        description={role === 'administrador' ? 'Todos los pacientes registrados en la plataforma.' : 'Pacientes asignados a tu seguimiento.'}
        actions={<button className="primary-button" onClick={onInvite}><UserPlus size={14} /> Invitar paciente</button>}
      />
      <Card kicker="LISTADO" title="Seguimiento domiciliario">
        <div className="table-toolbar">
          <label className="search-box">
            <Search size={13} />
            <input
              placeholder="Buscar por nombre o correo"
              value={query}
              onChange={(event) => { setQuery(event.target.value); setPage(1) }}
              aria-label="Buscar pacientes"
            />
          </label>
          <button className={`filter-button ${onlyAlerts ? 'filter-active' : ''}`} onClick={() => { setOnlyAlerts(!onlyAlerts); setPage(1) }} aria-pressed={onlyAlerts}>
            <Filter size={12} /> Con alertas
          </button>
        </div>
        <div className="session-list">
          <div className="patient-row table-head" aria-hidden="true">
            <span /><span>Paciente</span><span>Edad</span><span>Último intercambio</span><span>Consentimiento</span><span>Alertas</span><span />
          </div>
          <Remote query={patients} empty={(d) => d.results.length === 0} emptyText={query ? 'Ningún paciente coincide con la búsqueda.' : 'Aún no hay pacientes. Invita al primero.'}>
            {(data) => data.results.map((p) => (
              <button key={p.id} className="patient-row" onClick={() => onOpenPatient(p.id)}>
                <span className={`avatar ${avatarTone(p.id)}`}>{initials(p.nombre)}</span>
                <span className="patient-info"><strong>{p.nombre}</strong><small>{p.correo}{!p.activo && ' · Inactivo'}</small></span>
                <span className="session-time">{p.edad ?? '—'}{p.edad !== null && ' años'}</span>
                <span className="session-time">{fmtRelative(p.ultimo_intercambio)}</span>
                <span>{p.consentimiento_vigente ? <StatusChip tone="status-mint">Vigente</StatusChip> : <StatusChip tone="status-peach">Pendiente</StatusChip>}</span>
                <span>
                  {p.alertas_urgentes > 0
                    ? <StatusChip tone="status-red">{p.alertas_urgentes} urgentes</StatusChip>
                    : p.alertas_pendientes > 0
                      ? <StatusChip tone="status-peach">{p.alertas_pendientes} abiertas</StatusChip>
                      : <StatusChip tone="status-blue">Sin alertas</StatusChip>}
                </span>
                <ChevronRight className="row-chevron" size={14} />
              </button>
            ))}
          </Remote>
        </div>
        {patients.data && <Pagination page={page} count={patients.data.count} onPage={setPage} label="pacientes" />}
      </Card>
    </>
  )
}
