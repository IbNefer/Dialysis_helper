'use client'

import { useState } from 'react'
import { CalendarDays } from 'lucide-react'
import { Card, PageHeading, Pagination, Remote, StatusChip } from '@/components/kit'
import { concentrationLabels, effluentClass, effluentLabels, fmtMl, fmtTime, fmtDate, todayISO } from '@/lib/format'
import { useApi } from '@/lib/session'
import type { Effluent, Exchange, Paginated } from '@/lib/types'

/** Sesiones de diálisis (intercambios) de todos los pacientes visibles, por día. */
export function ExchangesView({ onOpenPatient }: { onOpenPatient: (id: string) => void }) {
  const [day, setDay] = useState(todayISO())
  const [aspect, setAspect] = useState<Effluent | ''>('')
  const [page, setPage] = useState(1)
  const params = new URLSearchParams({ page: String(page) })
  if (day) { params.set('desde', day); params.set('hasta', day) }
  if (aspect) params.set('aspecto', aspect)
  const query = useApi<Paginated<Exchange>>(`/api/clinical/exchanges/?${params}`, { keepPreviousData: true })

  return (
    <>
      <PageHeading
        eyebrow="MÓDULO DE SESIONES"
        title="Sesiones de diálisis"
        description="Intercambios registrados por pacientes y cuidadores desde la app."
        actions={
          <label className="date-button">
            <CalendarDays size={15} />
            <input type="date" className="bare-input" value={day} max={todayISO()} onChange={(e) => { setDay(e.target.value); setPage(1) }} aria-label="Día" />
          </label>
        }
      />
      <Card kicker={day ? fmtDate(day).toUpperCase() : 'TODAS LAS FECHAS'} title="Intercambios"
        action={
          <select className="compact-select" aria-label="Aspecto del efluente" value={aspect} onChange={(e) => { setAspect(e.target.value as Effluent | ''); setPage(1) }}>
            <option value="">Todos los efluentes</option>
            {Object.entries(effluentLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        }>
        <div className="table-scroll">
          <Remote query={query} empty={(d) => d.results.length === 0} emptyText="No hay intercambios registrados para este día.">
            {(data) => (
              <table className="data-table">
                <thead><tr><th>Hora</th><th>Paciente</th><th>Solución</th><th>Infundido</th><th>Drenado</th><th>Balance</th><th>Efluente</th></tr></thead>
                <tbody>
                  {data.results.map((e) => (
                    <tr key={e.id}>
                      <td>{fmtTime(e.fecha_hora)}{!day && <small>{fmtDate(e.fecha_hora)}</small>}</td>
                      <td><button className="link-button" onClick={() => onOpenPatient(e.paciente)}>{e.paciente_nombre}</button><small>Registró {e.registrado_por_nombre}</small></td>
                      <td>{concentrationLabels[e.concentracion]}</td>
                      <td>{fmtMl(e.volumen_infundido_ml)}</td>
                      <td>{fmtMl(e.volumen_drenado_ml)}</td>
                      <td className={e.balance_ml < 0 ? 'negative-value' : 'positive-value'}>{fmtMl(e.balance_ml, true)}</td>
                      <td><StatusChip tone={effluentClass[e.aspecto_efluente]}>{effluentLabels[e.aspecto_efluente]}</StatusChip></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Remote>
        </div>
        {query.data && <Pagination page={page} count={query.data.count} onPage={setPage} label="intercambios" />}
      </Card>
    </>
  )
}
