'use client'

import { Activity, AlertTriangle, ArrowRight, ChevronRight, Droplets, HeartPulse, Plus, Users } from 'lucide-react'
import { Card, MetricCard, Remote, StatusChip } from '@/components/kit'
import { avatarTone, fmtRelative, initials, severityClass, severityLabels } from '@/lib/format'
import { useApi, useSession } from '@/lib/session'
import type { Alert, Paginated, PatientListItem, Summary } from '@/lib/types'

export function DoctorDashboard({ onOpenPatient, onNavigate }: {
  onOpenPatient: (id: string) => void
  onNavigate: (section: 'Pacientes' | 'Alertas' | 'Invitaciones') => void
}) {
  const { user } = useSession()
  const summary = useApi<Summary>('/api/clinical/summary/', { refreshInterval: 60000 })
  const alerts = useApi<Paginated<Alert>>('/api/clinical/alerts/?estado=pendiente', { refreshInterval: 60000 })
  const atRisk = useApi<Paginated<PatientListItem>>('/api/clinical/patients/?con_alertas=true')
  const s = summary.data
  const adherence = s?.adherencia_hoy_pct ?? null
  const firstName = user?.nombre?.split(' ').slice(0, 2).join(' ') || 'equipo'

  return (
    <>
      <section className="welcome-banner">
        <div className="welcome-copy">
          <span className="banner-chip"><span className="online-dot" /> SEGUIMIENTO DOMICILIARIO</span>
          <h2>Hola, {firstName}</h2>
          <p>
            {s ? `${s.alertas_pendientes.total} alertas pendientes y ${s.pacientes_sin_registro_hoy} pacientes sin registros hoy.` : 'Cargando el resumen del día…'}
          </p>
          <button onClick={() => onNavigate('Alertas')}>Revisar alertas <ArrowRight size={14} /></button>
        </div>
        <div className="banner-art" aria-hidden="true">
          <span className="art-ring ring-two" /><span className="art-ring ring-one" />
          <span className="orb orb-one" /><span className="orb orb-two" />
          <span className="art-heart"><HeartPulse size={34} /></span>
          <span className="art-cross">+</span>
          <span className="art-caption"><span className="online-dot" /> Datos en vivo</span>
        </div>
        <span className="banner-side-label">DP-HOGAR</span>
      </section>

      <div className="metrics-grid">
        <MetricCard label="Pacientes activos" icon={<Users size={16} />} tone="blue" value={s?.pacientes_activos ?? '—'}
          foot={<span>{s ? `${s.pacientes_sin_registro_hoy} sin registro hoy` : ' '}</span>} />
        <MetricCard label="Intercambios hoy" icon={<Droplets size={16} />} tone="mint" value={s?.intercambios_hoy ?? '—'}
          unit={s ? `de ${s.intercambios_esperados_hoy}` : undefined}
          foot={<span className="trend trend-up">{adherence === null ? 'Sin prescripciones' : `${adherence} % de adherencia`}</span>} />
        <MetricCard label="Alertas urgentes" icon={<AlertTriangle size={16} />} tone="amber" value={s?.alertas_pendientes.urgent ?? '—'}
          foot={<span>{s ? `${s.alertas_pendientes.attention} de atención` : ' '}</span>} />
        <MetricCard label="Alertas pendientes" icon={<Activity size={16} />} tone="lilac" value={s?.alertas_pendientes.total ?? '—'}
          foot={<span>{s ? `${s.alertas_pendientes.info} informativas` : ' '}</span>} />
      </div>

      <section className="lower-grid">
        <Card kicker="REQUIEREN REVISIÓN" title="Alertas recientes"
          action={<button className="text-action" onClick={() => onNavigate('Alertas')}>Ver todas <ChevronRight size={12} /></button>}>
          <div className="session-list">
            <Remote query={alerts} empty={(d) => d.results.length === 0} emptyText="No hay alertas pendientes. ¡Buen trabajo!">
              {(data) => data.results.slice(0, 6).map((alert) => (
                <button key={alert.id} className="session-row alert-row" onClick={() => onOpenPatient(alert.paciente)}>
                  <span className={`avatar ${avatarTone(alert.paciente)}`}>{initials(alert.paciente_nombre)}</span>
                  <span className="patient-info"><strong>{alert.paciente_nombre}</strong><small>{alert.mensaje}</small></span>
                  <span className="session-time">{fmtRelative(alert.creada_en)}</span>
                  <StatusChip tone={severityClass[alert.severidad]}>{severityLabels[alert.severidad]}</StatusChip>
                  <ChevronRight className="row-chevron" size={14} />
                </button>
              ))}
            </Remote>
          </div>
        </Card>

        <div className="right-column">
          <article className="shift-card">
            <div className="shift-heading"><span className="section-kicker">ADHERENCIA DE HOY</span></div>
            <h3>{adherence === null ? 'Sin datos' : `${adherence} %`}</h3>
            <p>Intercambios registrados frente a los prescritos para hoy.</p>
            <div className="shift-progress-label"><span>Progreso</span><strong>{s ? `${s.intercambios_hoy}/${s.intercambios_esperados_hoy}` : '—'}</strong></div>
            <div className="station-progress shift-progress"><span style={{ width: `${Math.min(100, adherence ?? 0)}%` }} /></div>
            <div className="shift-meta"><span><span className="online-dot" /> Actualiza cada minuto</span></div>
          </article>

          <article className="team-card">
            <div className="section-heading team-heading">
              <div><span className="section-kicker">PACIENTES</span><h2>Con alertas abiertas</h2></div>
              <button aria-label="Invitar paciente" onClick={() => onNavigate('Invitaciones')}><Plus size={14} /></button>
            </div>
            <Remote query={atRisk} empty={(d) => d.results.length === 0} emptyText="Ningún paciente tiene alertas abiertas.">
              {(data) => data.results.slice(0, 5).map((p) => (
                <button key={p.id} className="team-member team-member-button" onClick={() => onOpenPatient(p.id)}>
                  <span className={`avatar ${avatarTone(p.id)}`}>{initials(p.nombre)}</span>
                  <span><strong>{p.nombre}</strong><small>{p.alertas_pendientes} alertas · {fmtRelative(p.ultimo_intercambio)}</small></span>
                  {p.alertas_urgentes > 0 && <span className="team-online urgent-dot" />}
                </button>
              ))}
            </Remote>
            <button className="team-link" onClick={() => onNavigate('Pacientes')}>Ver todos los pacientes <ArrowRight size={12} /></button>
          </article>
        </div>
      </section>
    </>
  )
}
