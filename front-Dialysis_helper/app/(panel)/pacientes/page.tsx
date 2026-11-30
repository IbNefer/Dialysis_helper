'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useState, type FormEvent } from 'react'
import { Icon } from '@/components/dp/Icon'
import { useSearch } from '@/components/dp/Shell'
import { Avatar, Chips, delay, Empty, ErrorBox, Modal, Skeleton, Status, useToast } from '@/components/dp/ui'
import { api, ApiError, errorMessage } from '@/lib/api'
import { fmtAgo, modalityLabel } from '@/lib/format'
import { useApi } from '@/lib/session'
import type { Invitation, Paginated, PatientListItem } from '@/lib/types'

type Filter = 'all' | 'urgente' | 'atencion' | 'estable' | 'norec'
const PAGE_SIZE = 20

function useDebounced<T>(value: T, ms = 250): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), ms)
    return () => window.clearTimeout(timer)
  }, [value, ms])
  return debounced
}

export default function PatientsPage() {
  const router = useRouter()
  const { q } = useSearch()
  const query = useDebounced(q.trim())
  const [filter, setFilter] = useState<Filter>('all')
  const [page, setPage] = useState(1)
  const [inviting, setInviting] = useState(false)

  useEffect(() => setPage(1), [query, filter])

  const params = new URLSearchParams({ page: String(page) })
  if (query) params.set('q', query)
  if (filter === 'norec') params.set('sin_registros', 'true')
  else if (filter !== 'all') params.set('estado', filter)
  const list = useApi<Paginated<PatientListItem>>(`/api/clinical/patients/?${params}`, { keepPreviousData: true })
  const total = useApi<Paginated<PatientListItem>>('/api/clinical/patients/?page=1')
  const pages = list.data ? Math.max(1, Math.ceil(list.data.count / PAGE_SIZE)) : 1

  return (
    <div className="stack">
      <div className="hrow rise">
        <div>
          <h1>Pacientes</h1>
          <p className="sub">
            {total.data ? `${total.data.count} paciente${total.data.count === 1 ? '' : 's'} vinculado${total.data.count === 1 ? '' : 's'} a ti.` : 'Pacientes vinculados a ti.'} Toca una fila para abrir su ficha.
          </p>
        </div>
        <button className="btn primary" onClick={() => setInviting(true)}><Icon name="plus" size={16} />Invitar paciente</button>
      </div>

      <section className="card rise" style={delay(0.08)}>
        <Chips<Filter>
          label="Filtrar"
          value={filter}
          onChange={setFilter}
          options={[['all', 'Todos'], ['urgente', 'Urgente'], ['atencion', 'Atención'], ['estable', 'Estable'], ['norec', 'Sin registros recientes']]}
        />
        {list.error ? <ErrorBox error={list.error} onRetry={() => list.mutate()} /> : (
          <div className="tbl-wrap">
            <table>
              <thead>
                <tr><th>Estado</th><th>Paciente</th><th>Modalidad</th><th>Último registro</th><th>Cumplimiento</th><th>Alertas abiertas</th><th><span className="sr-only">Acciones</span></th></tr>
              </thead>
              <tbody>
                {!list.data ? (
                  Array.from({ length: 5 }, (_, i) => <tr key={i}><td colSpan={7}><Skeleton height={36} /></td></tr>)
                ) : list.data.results.length === 0 ? (
                  <tr><td colSpan={7}><Empty>{query ? 'Ningún paciente coincide con la búsqueda.' : filter === 'all' ? 'Aún no tienes pacientes. Invita al primero.' : 'Ningún paciente en este grupo.'}</Empty></td></tr>
                ) : list.data.results.map((p) => {
                  const stale = !p.ultimo_registro || Date.now() - new Date(p.ultimo_registro).getTime() > 48 * 3600000
                  return (
                    <tr key={p.id} className="clickable" onClick={() => router.push(`/pacientes/${p.id}`)}>
                      <td><Status value={p.estado} /></td>
                      <td>
                        <div className="who">
                          <Avatar id={p.id} name={p.nombre} />
                          <span>
                            <b>{p.nombre}</b>
                            <span className="sub" style={{ display: 'block', fontSize: 12 }}>
                              {p.edad !== null ? `${p.edad} años · ` : ''}cuidador: {p.cuidador ? p.cuidador.nombre : 'Sin cuidador'}
                            </span>
                          </span>
                        </div>
                      </td>
                      <td>{modalityLabel(p.modalidad)}</td>
                      <td className={stale ? 'late' : undefined}>{fmtAgo(p.ultimo_registro)}</td>
                      <td>
                        {p.cumplimiento_pct === null ? <span className="sub">—</span> : (
                          <><span className="mini"><i style={{ width: `${p.cumplimiento_pct}%` }} /></span>{p.cumplimiento_pct} %</>
                        )}
                      </td>
                      <td>{p.alertas_pendientes ? <span className="pill att" title={p.alertas_urgentes ? `${p.alertas_urgentes} urgente(s)` : undefined}>{p.alertas_pendientes}</span> : <span className="sub">—</span>}</td>
                      <td>
                        <button className="link" onClick={(event) => { event.stopPropagation(); router.push(`/pacientes/${p.id}`) }}>Abrir</button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {list.data && pages > 1 && (
          <div className="pager">
            <span>Página {page} de {pages}</span>
            <button className="btn sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</button>
            <button className="btn sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Siguiente</button>
          </div>
        )}
      </section>

      {inviting && <InviteModal onClose={() => setInviting(false)} />}
    </div>
  )
}

function InviteModal({ onClose }: { onClose: () => void }) {
  const toast = useToast()
  const [nombre, setNombre] = useState('')
  const [correo, setCorreo] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [created, setCreated] = useState<Invitation | null>(null)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      setCreated(await api<Invitation>('/api/accounts/invitations/', {
        method: 'POST',
        body: { nombre: nombre.trim(), correo: correo.trim(), rol_destino: 'paciente' },
      }))
    } catch (err) {
      setError(err instanceof ApiError && Object.keys(err.fields).length ? Object.values(err.fields)[0] : errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  if (created?.codigo) {
    const code = created.codigo
    return (
      <Modal title="Invitar por código" onClose={onClose}>
        <p className="sub">Comparte este código con {created.nombre || 'el paciente'}. Lo escribe en la app al registrarse. Solo se muestra esta vez.</p>
        <div className="code-box" aria-live="polite">{code}</div>
        <p className="sub" style={{ fontSize: 12 }}>Vence en 72 horas. También lo enviamos a {created.correo}.</p>
        <div className="modal-actions">
          <button className="btn" onClick={() => navigator.clipboard?.writeText(code).then(() => toast('Código copiado'), () => undefined)}>
            <Icon name="copy" size={16} />Copiar
          </button>
          <button className="btn primary" onClick={onClose}>Listo</button>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title="Invitar paciente" onClose={onClose}>
      <p className="sub">El paciente activa su cuenta en la app DP-Hogar con el código que se genera.</p>
      <form className="stack" style={{ gap: 14 }} onSubmit={submit}>
        <div className="field">
          <label htmlFor="inv-name">Nombre completo</label>
          <div className="inp"><input id="inv-name" value={nombre} onChange={(e) => setNombre(e.target.value)} required autoComplete="off" /></div>
        </div>
        <div className="field">
          <label htmlFor="inv-mail">Correo electrónico</label>
          <div className="inp"><input id="inv-mail" type="email" value={correo} onChange={(e) => setCorreo(e.target.value)} required autoComplete="off" /></div>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="modal-actions">
          <button type="button" className="btn" onClick={onClose}>Cancelar</button>
          <button className="btn primary" disabled={busy || !nombre.trim() || !correo.trim()}>{busy ? 'Generando…' : 'Generar código'}</button>
        </div>
      </form>
    </Modal>
  )
}
