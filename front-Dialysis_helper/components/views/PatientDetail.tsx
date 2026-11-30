'use client'

import { useEffect, useState } from 'react'
import { ArrowLeft, ArrowRight, Download, Droplets, Gauge, HeartPulse, PencilLine, Printer, Scale, ShieldCheck, UserPlus } from 'lucide-react'
import { TrendChart } from '@/components/charts/TrendChart'
import { Card, ConfirmDialog, ErrorCard, Field, Loading, MetricCard, Modal, Pagination, Remote, StatusChip, Tabs } from '@/components/kit'
import { AlertTable } from '@/components/views/AlertsView'
import { InviteModal } from '@/components/views/InvitationsView'
import { ApiError } from '@/lib/dialysis-api'
import {
  concentrationLabels, downloadCsv, effluentClass, effluentLabels, fmtDate, fmtDateTime, fmtMl, initials, todayISO,
} from '@/lib/format'
import { getErrorMessage, useApi, useSession } from '@/lib/session'
import type {
  Alert, ConsentRecord, Dashboard, DoctorListItem, Exchange, FluidIntake, HistoryPoint, Paginated, PatientDetail as Patient,
  Prescription, Symptom, ThresholdKey, Thresholds, VitalSign,
} from '@/lib/types'

type Tab = 'intercambios' | 'signos' | 'liquidos' | 'sintomas' | 'alertas' | 'prescripcion' | 'rangos' | 'cuidadores' | 'consentimiento'

export function PatientDetail({ patientId, onBack }: { patientId: string; onBack: () => void }) {
  const { role } = useSession()
  const base = `/api/clinical/patients/${patientId}`
  const patient = useApi<Patient>(`${base}/`)
  const dashboard = useApi<Dashboard>(`${base}/dashboard/`)
  const [days, setDays] = useState(14)
  const history = useApi<HistoryPoint[]>(`${base}/history/?dias=${days}`)
  const [tab, setTab] = useState<Tab>('intercambios')
  const [editing, setEditing] = useState(false)
  const canEdit = role === 'doctor' || role === 'administrador'
  const backLabel = canEdit ? 'Volver a pacientes' : 'Volver al resumen'

  if (patient.error) return <><BackButton onBack={onBack} label={backLabel} /><ErrorCard error={patient.error} onRetry={() => patient.mutate()} /></>
  if (!patient.data) return <><BackButton onBack={onBack} label={backLabel} /><Loading label="Cargando la ficha del paciente…" /></>

  const p = patient.data
  const d = dashboard.data
  const weightDelta = d?.peso.hoy_kg && d.peso.ayer_kg ? Number(d.peso.hoy_kg) - Number(d.peso.ayer_kg) : null

  function exportHistory() {
    if (!history.data) return
    const slug = p.nombre.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-')
    downloadCsv(
      `historial-${slug}-${days}d.csv`,
      ['Fecha', 'Peso (kg)', 'Sistólica', 'Diastólica', 'Balance (ml)', 'Intercambios', 'Líquidos (ml)'],
      history.data.map((h) => [h.fecha, h.peso_kg, h.sistolica, h.diastolica, h.balance_ml, h.intercambios, h.liquidos_ml]),
    )
  }

  return (
    <>
      <div className="patient-actions">
        <BackButton onBack={onBack} label={backLabel} />
        <button className="secondary-button" onClick={exportHistory} disabled={!history.data?.length} title={`Serie diaria de los últimos ${days} días`}>
          <Download size={13} /> Exportar CSV
        </button>
        <button className="secondary-button" onClick={() => window.print()}><Printer size={13} /> Imprimir</button>
        {canEdit && <button className="primary-button" onClick={() => setEditing(true)}><PencilLine size={13} /> Editar ficha</button>}
      </div>
      {!p.activo && <div className="notice notice-error" role="status"><span>Paciente inactivo: no cuenta en el resumen ni en la adherencia del día.</span></div>}
      <section className="profile-card patient-header-card">
        <div className="profile-header">
          <div className="avatar profile-avatar">{initials(p.nombre)}</div>
          <div>
            <h2>{p.nombre}</h2>
            <p>{p.correo}{p.telefono && ` · ${p.telefono}`}{p.edad !== null && ` · ${p.edad} años`}</p>
          </div>
          {p.consentimiento
            ? <span className="verified-pill"><ShieldCheck size={14} /> Consentimiento {p.consentimiento.version} · {fmtDate(p.consentimiento.aceptado_en)}</span>
            : <span className="verified-pill pill-warning"><ShieldCheck size={14} /> Consentimiento pendiente</span>}
        </div>
        <div className="profile-details compact-details">
          <div><span>Doctor a cargo</span><strong>{p.doctor?.nombre ?? 'Sin asignar'}</strong></div>
          <div><span>Centro</span><strong>{p.doctor?.centro || '—'}</strong></div>
          <div><span>Fecha de nacimiento</span><strong>{fmtDate(p.fecha_nacimiento)}</strong></div>
          <div><span>Pendiente hoy</span><strong>{d?.pendiente ?? 'Nada pendiente'}</strong></div>
        </div>
      </section>

      <div className="metrics-grid">
        <MetricCard label="Peso de hoy" icon={<Scale size={16} />} tone="blue" value={d?.peso.hoy_kg ?? '—'} unit="kg"
          foot={weightDelta === null ? <span>Sin comparación con ayer</span> : <span className={`trend ${weightDelta > 0 ? 'trend-down' : 'trend-up'}`}>{weightDelta > 0 ? '+' : ''}{weightDelta.toFixed(1)} kg vs. ayer</span>} />
        <MetricCard label="Presión arterial" icon={<HeartPulse size={16} />} tone="lilac"
          value={d?.presion ? `${d.presion.sistolica}/${d.presion.diastolica}` : '—'} unit="mmHg"
          foot={<span>{d?.presion ? fmtDateTime(d.presion.fecha_hora) : 'Sin registros'}</span>} />
        <MetricCard label="Balance de hoy" icon={<Droplets size={16} />} tone="mint" value={d ? fmtMl(d.balance_ml, true) : '—'}
          foot={<span>Líquidos: {d ? `${d.liquidos.ingeridos_ml} de ${d.liquidos.limite_ml} ml` : '—'}</span>} />
        <MetricCard label="Intercambios" icon={<Gauge size={16} />} tone="amber"
          value={d ? `${d.intercambios.realizados}/${d.intercambios.total || '—'}` : '—'}
          foot={<span>{d?.intercambios.horario.join(' · ') || 'Sin prescripción'}</span>} />
      </div>

      <Card kicker="EVOLUCIÓN" title="Peso y balance" className="chart-card"
        action={<div className="segmented">{[7, 14, 30].map((n) => <button key={n} className={days === n ? 'segment-active' : ''} onClick={() => setDays(n)}>{n} días</button>)}</div>}>
        <Remote query={history}>{(points) => <TrendChart points={points} />}</Remote>
      </Card>

      <Tabs<Tab>
        active={tab}
        onChange={setTab}
        tabs={[
          { id: 'intercambios', label: 'Intercambios' },
          { id: 'signos', label: 'Signos vitales' },
          { id: 'liquidos', label: 'Líquidos' },
          { id: 'sintomas', label: 'Síntomas' },
          { id: 'alertas', label: 'Alertas', count: p.alertas_pendientes },
          { id: 'prescripcion', label: 'Prescripción' },
          { id: 'rangos', label: 'Rangos de alerta' },
          { id: 'cuidadores', label: 'Cuidadores', count: p.cuidadores.filter((c) => c.activo).length },
          { id: 'consentimiento', label: 'Consentimiento' },
        ]}
      />

      {tab === 'intercambios' && (
        <RecordTable<Exchange> path={`${base}/exchanges/`} label="intercambios"
          head={['Fecha', 'Solución', 'Infundido', 'Drenado', 'Balance', 'Efluente', 'Registró']}
          row={(e) => [fmtDateTime(e.fecha_hora), concentrationLabels[e.concentracion], fmtMl(e.volumen_infundido_ml), fmtMl(e.volumen_drenado_ml),
            <span key="b" className={e.balance_ml < 0 ? 'negative-value' : 'positive-value'}>{fmtMl(e.balance_ml, true)}</span>,
            <StatusChip key="a" tone={effluentClass[e.aspecto_efluente]}>{effluentLabels[e.aspecto_efluente]}</StatusChip>, e.registrado_por_nombre]} />
      )}
      {tab === 'signos' && (
        <RecordTable<VitalSign> path={`${base}/vitals/`} label="registros"
          head={['Fecha', 'Peso', 'Presión', 'Pulso', 'Temp.', 'Glucosa', 'Registró']}
          row={(v) => [fmtDateTime(v.fecha_hora), v.peso_kg ? `${v.peso_kg} kg` : '—',
            v.presion_sistolica ? `${v.presion_sistolica}/${v.presion_diastolica}` : '—', v.frecuencia_cardiaca ?? '—',
            v.temperatura_c ? `${v.temperatura_c} °C` : '—', v.glucosa_mg_dl ? `${v.glucosa_mg_dl} mg/dL` : '—', v.registrado_por_nombre]} />
      )}
      {tab === 'liquidos' && (
        <RecordTable<FluidIntake> path={`${base}/fluids/`} label="registros"
          head={['Fecha', 'Tipo', 'Cantidad', 'Descripción', 'Registró']}
          row={(f) => [fmtDateTime(f.fecha_hora), f.tipo, fmtMl(f.cantidad_ml), f.descripcion || '—', f.registrado_por_nombre]} />
      )}
      {tab === 'sintomas' && (
        <RecordTable<Symptom> path={`${base}/symptoms/`} label="síntomas"
          head={['Fecha', 'Síntoma', 'Intensidad', 'Notas', 'Registró']}
          row={(s) => [fmtDateTime(s.fecha_hora), s.tipo_display, `${s.intensidad}/10`, s.notas || '—', s.registrado_por_nombre]} />
      )}
      {tab === 'alertas' && <PatientAlerts patientId={patientId} onChange={() => { patient.mutate(); dashboard.mutate() }} />}
      {tab === 'prescripcion' && <PrescriptionForm path={`${base}/prescription/`} canEdit={canEdit} onSaved={() => dashboard.mutate()} />}
      {tab === 'rangos' && <ThresholdsForm path={`${base}/thresholds/`} canEdit={canEdit} />}
      {tab === 'cuidadores' && <Caregivers patient={p} base={base} canEdit={canEdit} onChange={() => patient.mutate()} />}
      {tab === 'consentimiento' && <ConsentHistory patient={p} />}
      {editing && (
        <EditPatientModal
          patient={p}
          path={`${base}/`}
          onClose={() => setEditing(false)}
          onSaved={(next) => { patient.mutate(next, { revalidate: false }); dashboard.mutate() }}
        />
      )}
    </>
  )
}

function BackButton({ onBack, label }: { onBack: () => void; label: string }) {
  return <button className="date-button back-button" onClick={onBack}><ArrowLeft size={14} /> {label}</button>
}

function EditPatientModal({ patient, path, onClose, onSaved }: {
  patient: Patient
  path: string
  onClose: () => void
  onSaved: (patient: Patient) => void
}) {
  const { api, role } = useSession()
  const isAdmin = role === 'administrador'
  const doctors = useApi<Paginated<DoctorListItem>>(isAdmin ? '/api/accounts/doctors/' : null)
  const [form, setForm] = useState({
    fecha_nacimiento: patient.fecha_nacimiento ?? '',
    activo: patient.activo,
    doctor_id: patient.doctor?.id ?? '',
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setFields({})
    try {
      const body: Record<string, unknown> = { fecha_nacimiento: form.fecha_nacimiento || null, activo: form.activo }
      if (isAdmin) body.doctor_id = form.doctor_id || null
      onSaved(await api<Patient>(path, { method: 'PATCH', body }))
      onClose()
    } catch (err) {
      setError(getErrorMessage(err))
      if (err instanceof ApiError && err.fields) setFields(err.fields)
      setBusy(false)
    }
  }

  return (
    <Modal title="Editar ficha" eyebrow={patient.nombre.toUpperCase()} onClose={onClose} wide>
      <p className="modal-lead">El nombre, el correo y el teléfono los actualiza el propio paciente desde su perfil.</p>
      <form className="form-grid" onSubmit={submit}>
        <Field label="Fecha de nacimiento" error={fields.fecha_nacimiento}>
          <input type="date" value={form.fecha_nacimiento} max={todayISO()} onChange={(e) => setForm({ ...form, fecha_nacimiento: e.target.value })} />
        </Field>
        <Field label="Estado del seguimiento" error={fields.activo}>
          <span className="field-check">
            <input type="checkbox" checked={form.activo} onChange={(e) => setForm({ ...form, activo: e.target.checked })} />
            {form.activo ? 'Activo' : 'Inactivo (alta, traslado o pausa)'}
          </span>
        </Field>
        {isAdmin && (
          <Field label="Doctor a cargo" error={fields.doctor_id} wide>
            <select value={form.doctor_id} onChange={(e) => setForm({ ...form, doctor_id: e.target.value })} disabled={!doctors.data}>
              <option value="">Sin asignar</option>
              {doctors.data?.results.map((doc) => (
                <option key={doc.id} value={doc.id}>{doc.nombre}{doc.centro ? ` · ${doc.centro}` : ''} ({doc.pacientes} pacientes)</option>
              ))}
            </select>
          </Field>
        )}
        {error && <p className="form-error field-wide" role="alert">{error}</p>}
        <div className="form-actions">
          <button type="button" className="secondary-button" onClick={onClose}>Cancelar</button>
          <button className="primary-button" disabled={busy}>{busy ? 'Guardando…' : 'Guardar cambios'} <ArrowRight size={14} /></button>
        </div>
      </form>
    </Modal>
  )
}

function ConsentHistory({ patient }: { patient: Patient }) {
  const query = useApi<Paginated<ConsentRecord>>(`/api/accounts/consents/?paciente=${patient.id}`)
  const current = patient.consentimiento
  return (
    <Card kicker="CONSENTIMIENTO INFORMADO" title="Historial de aceptaciones">
      <div className={`consent-current ${current ? '' : 'consent-missing'}`}>
        <ShieldCheck size={18} />
        <div>
          <strong>{current ? `Vigente · versión ${current.version}` : 'Sin consentimiento vigente'}</strong>
          {current
            ? `Aceptado por ${current.aceptado_por} el ${fmtDateTime(current.aceptado_en)}.`
            : 'El paciente o su cuidador deben aceptarlo en la app móvil antes de registrar datos.'}
        </div>
      </div>
      <div className="table-scroll">
        <Remote query={query} empty={(d) => d.results.length === 0} emptyText="No hay aceptaciones registradas.">
          {(data) => (
            <table className="data-table">
              <thead><tr><th>Versión</th><th>Aceptado por</th><th>Fecha</th><th>Estado</th></tr></thead>
              <tbody>
                {data.results.map((c) => (
                  <tr key={c.id}>
                    <td>{c.version}</td>
                    <td>{c.aceptado_por_nombre}</td>
                    <td>{fmtDateTime(c.aceptado_en)}</td>
                    <td>
                      {c.retirado_en
                        ? <StatusChip tone="status-lavender">Retirado {fmtDate(c.retirado_en)}</StatusChip>
                        : <StatusChip tone="status-mint">Vigente</StatusChip>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Remote>
      </div>
    </Card>
  )
}

function RecordTable<T extends { id: string }>({ path, head, row, label }: {
  path: string
  head: string[]
  row: (item: T) => React.ReactNode[]
  label: string
}) {
  const [page, setPage] = useState(1)
  const query = useApi<Paginated<T>>(`${path}?page=${page}`, { keepPreviousData: true })
  return (
    <Card>
      <div className="table-scroll">
        <Remote query={query} empty={(d) => d.results.length === 0} emptyText={`Aún no hay ${label}. Se registran desde la app móvil.`}>
          {(data) => (
            <table className="data-table">
              <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>{data.results.map((item) => <tr key={item.id}>{row(item).map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody>
            </table>
          )}
        </Remote>
      </div>
      {query.data && <Pagination page={page} count={query.data.count} onPage={setPage} label={label} />}
    </Card>
  )
}

function PatientAlerts({ patientId, onChange }: { patientId: string; onChange: () => void }) {
  const [estado, setEstado] = useState<'pendiente' | 'todas'>('pendiente')
  const query = useApi<Paginated<Alert>>(`/api/clinical/alerts/?paciente=${patientId}&estado=${estado}`)
  return (
    <Card action={<div className="segmented">{(['pendiente', 'todas'] as const).map((e) => <button key={e} className={estado === e ? 'segment-active' : ''} onClick={() => setEstado(e)}>{e === 'pendiente' ? 'Pendientes' : 'Todas'}</button>)}</div>}>
      <AlertTable query={query} showPatient={false} onChange={() => { query.mutate(); onChange() }} />
    </Card>
  )
}

const EMPTY_PRESCRIPTION = { modalidad: 'DPCA', intercambios_por_dia: 4, horarios: '08:00, 12:00, 16:00, 20:00', volumen_ml: 2000, concentracion: '1.5', limite_liquidos_ml: 1000, notas: '' }

function PrescriptionForm({ path, canEdit, onSaved }: { path: string; canEdit: boolean; onSaved: () => void }) {
  const { api } = useSession()
  const query = useApi<Prescription | null>(path)
  const [form, setForm] = useState(EMPTY_PRESCRIPTION)
  const [state, setState] = useState<{ busy: boolean; message: string; error: boolean }>({ busy: false, message: '', error: false })

  useEffect(() => {
    if (query.data) setForm({ ...query.data, horarios: query.data.horarios.join(', ') })
  }, [query.data])

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setState({ busy: true, message: '', error: false })
    try {
      const body = { ...form, horarios: form.horarios.split(',').map((h) => h.trim()).filter(Boolean) }
      await query.mutate(await api<Prescription>(path, { method: 'PUT', body }), { revalidate: false })
      setState({ busy: false, message: 'Prescripción guardada.', error: false })
      onSaved()
    } catch (err) {
      setState({ busy: false, message: getErrorMessage(err), error: true })
    }
  }

  if (query.error) return <ErrorCard error={query.error} onRetry={() => query.mutate()} />
  if (query.isLoading) return <Loading />

  return (
    <Card kicker="PAUTA DE DIÁLISIS" title={query.data ? 'Prescripción vigente' : 'Sin prescripción definida'}
      action={query.data && <span className="api-route-chip">Actualizada {fmtDateTime(query.data.actualizada_en)} por {query.data.actualizada_por_nombre}</span>}>
      <form className="form-grid card-pad" onSubmit={save}>
        <Field label="Modalidad">
          <select disabled={!canEdit} value={form.modalidad} onChange={(e) => setForm({ ...form, modalidad: e.target.value })}>
            <option value="DPCA">DPCA (manual)</option><option value="DPA">DPA (cicladora)</option>
          </select>
        </Field>
        <Field label="Intercambios por día">
          <input type="number" min={1} max={8} disabled={!canEdit} value={form.intercambios_por_dia} onChange={(e) => setForm({ ...form, intercambios_por_dia: Number(e.target.value) })} />
        </Field>
        <Field label="Horarios (HH:MM separados por coma)" wide>
          <input disabled={!canEdit} value={form.horarios} onChange={(e) => setForm({ ...form, horarios: e.target.value })} placeholder="08:00, 12:00, 16:00, 20:00" />
        </Field>
        <Field label="Volumen por intercambio (ml)">
          <input type="number" min={100} max={5000} step={50} disabled={!canEdit} value={form.volumen_ml} onChange={(e) => setForm({ ...form, volumen_ml: Number(e.target.value) })} />
        </Field>
        <Field label="Solución">
          <select disabled={!canEdit} value={form.concentracion} onChange={(e) => setForm({ ...form, concentracion: e.target.value })}>
            {Object.entries(concentrationLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Límite diario de líquidos (ml)">
          <input type="number" min={100} max={5000} step={50} disabled={!canEdit} value={form.limite_liquidos_ml} onChange={(e) => setForm({ ...form, limite_liquidos_ml: Number(e.target.value) })} />
        </Field>
        <Field label="Indicaciones" wide>
          <textarea disabled={!canEdit} rows={3} value={form.notas} onChange={(e) => setForm({ ...form, notas: e.target.value })} />
        </Field>
        {state.message && <p className={`field-wide ${state.error ? 'form-error' : 'form-success'}`} role="status">{state.message}</p>}
        {canEdit && <div className="form-actions"><button className="primary-button" disabled={state.busy}>{state.busy ? 'Guardando…' : 'Guardar prescripción'} <ArrowRight size={14} /></button></div>}
      </form>
    </Card>
  )
}

const RANGE_FIELDS: { key: ThresholdKey; label: string; unit: string }[] = [
  { key: 'peso_min_kg', label: 'Peso mínimo', unit: 'kg' },
  { key: 'peso_max_kg', label: 'Peso máximo', unit: 'kg' },
  { key: 'sistolica_min', label: 'Sistólica mínima', unit: 'mmHg' },
  { key: 'sistolica_max', label: 'Sistólica máxima', unit: 'mmHg' },
  { key: 'diastolica_min', label: 'Diastólica mínima', unit: 'mmHg' },
  { key: 'diastolica_max', label: 'Diastólica máxima', unit: 'mmHg' },
  { key: 'temperatura_max_c', label: 'Temperatura máxima', unit: '°C' },
  { key: 'balance_min_ml', label: 'Balance mínimo por intercambio', unit: 'ml' },
  { key: 'glucosa_min', label: 'Glucosa mínima', unit: 'mg/dL' },
  { key: 'glucosa_max', label: 'Glucosa máxima', unit: 'mg/dL' },
]

function ThresholdsForm({ path, canEdit }: { path: string; canEdit: boolean }) {
  const { api } = useSession()
  const query = useApi<Thresholds>(path)
  const [values, setValues] = useState<Record<string, string>>({})
  const [state, setState] = useState({ busy: false, message: '', error: false })
  const [fields, setFields] = useState<Record<string, string>>({})

  useEffect(() => {
    if (!query.data) return
    const next: Record<string, string> = {}
    for (const { key } of RANGE_FIELDS) next[key] = query.data[key] === null ? '' : String(query.data[key])
    setValues(next)
  }, [query.data])

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setState({ busy: true, message: '', error: false })
    setFields({})
    try {
      const body = Object.fromEntries(RANGE_FIELDS.map(({ key }) => [key, values[key] === '' ? null : values[key]]))
      await query.mutate(await api<Thresholds>(path, { method: 'PUT', body }), { revalidate: false })
      setState({ busy: false, message: 'Rangos guardados. Se aplican a los próximos registros.', error: false })
    } catch (err) {
      setState({ busy: false, message: getErrorMessage(err), error: true })
      if (err instanceof ApiError && err.fields) setFields(err.fields)
    }
  }

  if (query.error) return <ErrorCard error={query.error} onRetry={() => query.mutate()} />
  if (!query.data) return <Loading />

  return (
    <Card kicker="ALERTAS AUTOMÁTICAS" title="Rangos personalizados">
      <p className="card-note">Deja un campo vacío para usar el valor por defecto del sistema (entre paréntesis). Los valores por defecto son de ejemplo, no criterios clínicos.</p>
      <form className="form-grid card-pad" onSubmit={save}>
        {RANGE_FIELDS.map(({ key, label, unit }) => (
          <Field key={key} label={`${label} (${unit})`} error={fields[key]}>
            <input type="number" step="any" disabled={!canEdit} value={values[key] ?? ''} placeholder={`(${query.data!.efectivos[key] ?? '—'})`}
              onChange={(e) => setValues({ ...values, [key]: e.target.value })} />
          </Field>
        ))}
        {state.message && <p className={`field-wide ${state.error ? 'form-error' : 'form-success'}`} role="status">{state.message}</p>}
        {canEdit && <div className="form-actions"><button className="primary-button" disabled={state.busy}>{state.busy ? 'Guardando…' : 'Guardar rangos'} <ArrowRight size={14} /></button></div>}
      </form>
    </Card>
  )
}

function Caregivers({ patient, base, canEdit, onChange }: { patient: Patient; base: string; canEdit: boolean; onChange: () => void }) {
  const { api } = useSession()
  const [inviting, setInviting] = useState(false)
  const [removing, setRemoving] = useState<{ id: string; nombre: string } | null>(null)

  return (
    <Card kicker="RED DE APOYO" title="Cuidadores"
      action={canEdit && <button className="secondary-button" onClick={() => setInviting(true)}><UserPlus size={13} /> Invitar cuidador</button>}>
      {patient.cuidadores.length === 0 ? <div className="empty-state">Este paciente no tiene cuidadores registrados.</div> : (
        <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th>Nombre</th><th>Relación</th><th>Teléfono</th><th>Desde</th><th>Estado</th><th /></tr></thead>
            <tbody>
              {patient.cuidadores.map((c) => (
                <tr key={c.id}>
                  <td><strong>{c.nombre}</strong><small>{c.correo}</small></td>
                  <td>{c.relacion}</td>
                  <td>{c.telefono || '—'}</td>
                  <td>{fmtDate(c.fecha_inicio)}</td>
                  <td><StatusChip tone={c.activo ? 'status-mint' : 'status-lavender'}>{c.activo ? 'Activo' : 'Inactivo'}</StatusChip></td>
                  <td className="cell-actions">{canEdit && c.activo && <button className="text-action danger-action" onClick={() => setRemoving(c)}>Quitar</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {inviting && <InviteModal presetRole="cuidador" patientId={patient.id} onClose={() => setInviting(false)} />}
      {removing && (
        <ConfirmDialog
          title="Quitar cuidador"
          message={<>¿Quitar a <strong>{removing.nombre}</strong> como cuidador de {patient.nombre}? Dejará de ver sus datos y de registrar por él.</>}
          confirmLabel="Quitar cuidador"
          danger
          onConfirm={async () => { await api(`${base}/caregivers/${removing.id}/deactivate/`, { method: 'POST' }); onChange() }}
          onClose={() => setRemoving(null)}
        />
      )}
    </Card>
  )
}
