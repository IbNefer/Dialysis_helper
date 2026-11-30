'use client'

import { useState } from 'react'
import { ArrowRight, Droplets, Gauge, HeartPulse, Scale, Smartphone } from 'lucide-react'
import { ErrorCard, Loading, MetricCard, PageHeading } from '@/components/kit'
import { PatientDetail } from '@/components/views/PatientDetail'
import { fmtDateTime, fmtMl } from '@/lib/format'
import { useApi, useSession } from '@/lib/session'
import type { ConsentStatus, Dashboard, Paginated, PatientListItem } from '@/lib/types'

/** Inicio web para pacientes y cuidadores: consulta de solo lectura. Los registros se hacen en la app. */
export function PatientHome() {
  const { role } = useSession()
  const patients = useApi<Paginated<PatientListItem>>('/api/clinical/patients/')
  const [selected, setSelected] = useState<string | null>(null)

  if (patients.error) return <ErrorCard error={patients.error} onRetry={() => patients.mutate()} />
  if (!patients.data) return <Loading />
  const list = patients.data.results
  const patientId = selected ?? (list.length === 1 ? list[0].id : null)

  if (!list.length) {
    return <ErrorCard error={new Error('Tu cuenta todavía no está vinculada a ningún paciente.')} title="Sin pacientes" />
  }

  if (patientId && selected) return <PatientDetail patientId={patientId} onBack={() => setSelected(null)} />

  return (
    <>
      <PageHeading
        eyebrow={role === 'cuidador' ? 'PERSONAS A TU CUIDADO' : 'MI TRATAMIENTO'}
        title="Resumen del día"
        description="Consulta de tus registros. Para registrar intercambios, signos y síntomas usa la app móvil."
      />
      {list.map((p) => <PatientSummary key={p.id} patientId={p.id} onOpen={() => setSelected(p.id)} />)}
    </>
  )
}

function PatientSummary({ patientId, onOpen }: { patientId: string; onOpen: () => void }) {
  const dashboard = useApi<Dashboard>(`/api/clinical/patients/${patientId}/dashboard/`)
  const consent = useApi<ConsentStatus>(`/api/accounts/consents/current/?paciente=${patientId}`)
  const d = dashboard.data

  if (dashboard.error) return <ErrorCard error={dashboard.error} onRetry={() => dashboard.mutate()} />
  if (!d) return <Loading />

  return (
    <section className="patient-summary">
      {consent.data && !consent.data.aceptado && (
        <div className="consent-banner" role="alert">
          <div>
            <strong>Falta aceptar el consentimiento informado (versión {consent.data.version_vigente})</strong>
            <span>Sin él no se pueden guardar registros. Ábrelo en la app móvil para leerlo completo y aceptarlo.</span>
          </div>
        </div>
      )}
      <div className="section-heading endpoint-heading">
        <div><span className="section-kicker">PACIENTE</span><h2>{d.paciente.nombre}</h2></div>
        <button className="text-action" onClick={onOpen}>Ver historial completo <ArrowRight size={12} /></button>
      </div>
      <div className="metrics-grid">
        <MetricCard label="Intercambios de hoy" icon={<Gauge size={16} />} tone="amber" value={`${d.intercambios.realizados}/${d.intercambios.total || '—'}`} foot={<span>{d.pendiente ?? 'Todo al día'}</span>} />
        <MetricCard label="Peso" icon={<Scale size={16} />} tone="blue" value={d.peso.hoy_kg ?? '—'} unit="kg" foot={<span>Ayer: {d.peso.ayer_kg ?? '—'} kg</span>} />
        <MetricCard label="Presión" icon={<HeartPulse size={16} />} tone="lilac" value={d.presion ? `${d.presion.sistolica}/${d.presion.diastolica}` : '—'} unit="mmHg" foot={<span>{d.presion ? fmtDateTime(d.presion.fecha_hora) : 'Sin registros'}</span>} />
        <MetricCard label="Balance de hoy" icon={<Droplets size={16} />} tone="mint" value={fmtMl(d.balance_ml, true)} foot={<span>Líquidos {d.liquidos.ingeridos_ml}/{d.liquidos.limite_ml} ml</span>} />
      </div>
      <div className="connection-card app-hint">
        <span className="connection-icon"><Smartphone size={20} /></span>
        <div><h2>Los registros se hacen desde la app</h2><p>En la app móvil DP-Hogar puedes anotar cada intercambio, tu peso, presión, líquidos y síntomas. Aquí ves el resumen.</p></div>
      </div>
    </section>
  )
}
