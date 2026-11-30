'use client'

import Link from 'next/link'
import { useState, type ReactNode } from 'react'
import { CapsuleBars, Donut } from '@/components/dp/charts'
import { Icon } from '@/components/dp/Icon'
import { Avatar, Chips, CountUp, delay, Empty, ErrorBox, Skeleton, Status } from '@/components/dp/ui'
import { greeting, shortName } from '@/lib/format'
import { useApi, useSession } from '@/lib/session'
import type { Alert, Paginated, PatientListItem, RecordsByDay, Summary } from '@/lib/types'

type Period = '1' | '7' | '30'

export default function DashboardPage() {
  const { user } = useSession()
  const [period, setPeriod] = useState<Period>('7')
  const summary = useApi<Summary>(`/api/clinical/summary/?periodo=${period}`, { keepPreviousData: true, refreshInterval: 60000 })
  const days = useApi<RecordsByDay>('/api/clinical/summary/records-by-day/?dias=9', { refreshInterval: 60000 })
  const patients = useApi<Paginated<PatientListItem>>(`/api/clinical/patients/?dias=${period}`, { keepPreviousData: true })
  const alerts = useApi<Paginated<Alert>>('/api/clinical/alerts/?estado=pendiente&orden=severidad')
  const s = summary.data

  return (
    <div className="stack">
      <div className="hrow rise">
        <div>
          <h1>{greeting()}, {shortName(user?.nombre)}</h1>
          <p className="sub">Esto es lo que pasó con tus pacientes. Las alertas siguen los parámetros que definiste.</p>
        </div>
        <Chips<Period> label="Período" value={period} onChange={setPeriod} options={[['1', 'Hoy'], ['7', '7 días'], ['30', '30 días']]} />
      </div>

      {summary.error ? <ErrorBox error={summary.error} onRetry={() => summary.mutate()} /> : <Kpis s={s} period={period} />}

      <div className="dash-grid">
        <section className="card lift span2 row2 rise" style={delay(0.2)}>
          <div className="hrow">
            <div><h2>Registros recibidos</h2><p className="sub">Sesiones, signos, líquidos y síntomas de todos tus pacientes</p></div>
            <span className="pill ghost">Últimos 9 días</span>
          </div>
          {days.error ? <ErrorBox error={days.error} onRetry={() => days.mutate()} />
            : !days.data ? <Skeleton height={250} />
            : days.data.every((d) => d.registros === 0) ? <Empty title="Sin registros en estos días">Los pacientes registran desde la app DP-Hogar.</Empty>
            : <CapsuleBars days={days.data} />}
        </section>

        <section className="card lift rise" style={delay(0.25)}>
          <Link className="corner" href="/alertas" aria-label="Ir a alertas"><Icon name="arrow" size={15} /></Link>
          <span className="eyebrow">Por atender</span>
          <div><span className="kpi"><span className="val">{s ? <CountUp value={s.alertas_por_atender.total} /> : '—'}</span></span> <b>alertas</b></div>
          <p className="sub">{s ? `${s.alertas_por_atender.urgent} urgente${s.alertas_por_atender.urgent === 1 ? '' : 's'}, ${s.alertas_por_atender.attention} de atención` : ' '}</p>
        </section>

        <section className="card lift rise" style={delay(0.3)}>
          <span className="eyebrow">Mensajes</span>
          <div><span className="kpi"><span className="val">—</span></span> <b>sin leer</b></div>
          <p className="sub">Disponible en la próxima entrega.</p>
        </section>

        <section className="card lift span2 rise" style={delay(0.35)}>
          <div className="hrow"><div><h2>Estado de pacientes</h2><p className="sub">Según alertas abiertas y cumplimiento</p></div></div>
          {s ? (
            <div className="donut-wrap">
              <Donut counts={s.estado_pacientes} />
              <div className="legend">
                <span><i style={{ background: 'var(--g1)' }} />Estable · <b>{s.estado_pacientes.estable}</b></span>
                <span><i style={{ background: '#FBBF24' }} />Atención · <b>{s.estado_pacientes.atencion}</b></span>
                <span><i style={{ background: 'var(--urg)' }} />Urgente · <b>{s.estado_pacientes.urgente}</b></span>
              </div>
            </div>
          ) : !summary.error && <Skeleton height={170} />}
        </section>

        <section className="card lift span4 rise" style={delay(0.4)}>
          <div className="hrow"><h2>Pacientes que requieren atención</h2><Link className="link" href="/pacientes">Ver todos</Link></div>
          <NeedAttention patients={patients} alerts={alerts.data?.results ?? []} />
        </section>
      </div>
    </div>
  )
}

function Kpi({ label, value, suffix = '', foot, delta, tone, href, hero = false, index }: {
  label: string
  value: number | null | undefined
  suffix?: string
  foot: ReactNode
  delta: ReactNode
  tone: 'up' | 'down' | 'neutral'
  href?: string
  hero?: boolean
  index: number
}) {
  return (
    <section className={`card lift kpi rise ${hero ? 'hero' : ''}`} style={delay(index * 0.06)}>
      {href && <Link className="corner" href={href} aria-label={`Abrir ${label}`}><Icon name="arrow" size={15} /></Link>}
      <span className="label">{label}</span>
      <span className="val">{value === null || value === undefined ? '—' : <><CountUp value={value} />{suffix}</>}</span>
      <div className="foot"><span>{foot}</span><span className={`delta ${tone}`}>{delta}</span></div>
    </section>
  )
}

function Kpis({ s, period }: { s: Summary | undefined; period: Period }) {
  const periodText = period === '1' ? 'hoy' : `${period} días`
  const diff = s && s.cumplimiento_promedio_pct !== null && s.cumplimiento_anterior_pct !== null
    ? s.cumplimiento_promedio_pct - s.cumplimiento_anterior_pct
    : null
  return (
    <div className="kpis">
      <Kpi index={0} hero href="/pacientes" label="Pacientes activos" value={s?.pacientes_activos}
        foot={s ? `${s.pacientes_con_plan} con plan vigente` : ' '} delta="Vinculados a ti" tone="up" />
      <Kpi index={1} href="/alertas" label="Alertas urgentes" value={s?.alertas_urgentes_abiertas} foot="Sin atender"
        delta={s?.alertas_urgentes_abiertas ? `${s.alertas_urgentes_abiertas} abiertas` : 'Ninguna'}
        tone={s?.alertas_urgentes_abiertas ? 'down' : 'up'} />
      <Kpi index={2} href="/pacientes" label="Sin registros +48 h" value={s?.sin_registros_48h} foot="Pacientes por contactar"
        delta={s?.sin_registros_48h ? 'Revisar' : 'Al día'} tone={s?.sin_registros_48h ? 'neutral' : 'up'} />
      <Kpi index={3} label="Cumplimiento promedio" value={s?.cumplimiento_promedio_pct} suffix=" %"
        foot={`Registros esperados vs. recibidos · ${periodText}`}
        delta={diff === null ? 'Sin período previo' : `${diff >= 0 ? '+' : '−'}${Math.abs(diff)} %`}
        tone={diff === null ? 'neutral' : diff >= 0 ? 'up' : 'down'} />
    </div>
  )
}

function NeedAttention({ patients, alerts }: {
  patients: { data?: Paginated<PatientListItem>; error?: unknown; mutate: () => unknown }
  alerts: Alert[]
}) {
  if (patients.error) return <ErrorBox error={patients.error} onRetry={() => patients.mutate()} />
  if (!patients.data) return <div className="three"><Skeleton height={64} /><Skeleton height={64} /><Skeleton height={64} /></div>
  const list = patients.data.results.filter((p) => p.estado !== 'estable')
  if (!list.length) return <Empty title="Todos tus pacientes están estables">No hay alertas abiertas ni cumplimiento bajo en el período.</Empty>
  return (
    <div className="three">
      {list.map((p) => {
        const alert = alerts.find((a) => a.paciente === p.id)
        const reason = alert?.mensaje ?? (p.cumplimiento_pct !== null && p.cumplimiento_pct < 60
          ? `Cumplimiento bajo (${p.cumplimiento_pct} %)`
          : `${p.alertas_pendientes} alerta${p.alertas_pendientes === 1 ? '' : 's'} abierta${p.alertas_pendientes === 1 ? '' : 's'}`)
        return (
          <Link key={p.id} className="item" href={`/pacientes/${p.id}`}>
            <Avatar id={p.id} name={p.nombre} size={40} />
            <span className="item-text"><b>{p.nombre}</b><span className="sub">{reason}</span></span>
            <Status value={p.estado} />
          </Link>
        )
      })}
    </div>
  )
}
