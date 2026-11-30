'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { Icon } from '@/components/dp/Icon'
import { Avatar, delay, ErrorBox, Skeleton, Status } from '@/components/dp/ui'
import { fmtAgo, fmtMonthYear, modalityLabel } from '@/lib/format'
import { useApi } from '@/lib/session'
import type { PatientDetail } from '@/lib/types'

const SEX: Record<string, string> = { F: 'Femenino', M: 'Masculino', O: 'Otro' }

/** Encabezado real de la ficha. Las pestañas llegan en la entrega 4. */
export default function PatientPage() {
  const { id } = useParams<{ id: string }>()
  const patient = useApi<PatientDetail>(`/api/clinical/patients/${id}/`)
  const p = patient.data

  return (
    <div className="stack" style={{ gap: 16 }}>
      <Link className="link rise" href="/pacientes" style={{ alignSelf: 'flex-start', display: 'inline-flex', gap: 4, alignItems: 'center' }}>
        <Icon name="back" size={16} />Pacientes
      </Link>
      {patient.error ? <ErrorBox error={patient.error} onRetry={() => patient.mutate()} /> : (
        <section className="card rise" style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 16 }}>
          {p ? <Avatar id={p.id} name={p.nombre} size={64} /> : <Skeleton height={64} width={64} />}
          <div style={{ flex: 1, minWidth: 200 }}>
            {p ? (
              <>
                <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
                  <h1 style={{ fontSize: 26 }}>{p.nombre}</h1>
                  <Status value={p.estado} />
                </div>
                <p className="sub">
                  {[p.edad !== null ? `${p.edad} años` : null, SEX[p.sexo] ?? null, `${modalityLabel(p.modalidad)}${p.fecha_inicio_dialisis ? ` desde ${fmtMonthYear(p.fecha_inicio_dialisis)}` : ''}`, `Último registro ${fmtAgo(p.ultimo_registro)}`].filter(Boolean).join(' · ')}
                </p>
              </>
            ) : <><Skeleton height={28} width="50%" /><div style={{ height: 8 }} /><Skeleton width="70%" /></>}
          </div>
        </section>
      )}
      <section className="card rise" style={{ ...delay(0.06), alignItems: 'center', textAlign: 'center', padding: '36px 18px' }}>
        <h2>Ficha completa en la próxima entrega</h2>
        <p className="sub" style={{ maxWidth: 560 }}>
          Resumen, análisis de 7/14/30 días, parámetros de alerta, notas clínicas y mensajes, con las acciones
          «Enviar indicación» y «Adelantar consulta».
        </p>
      </section>
    </div>
  )
}
