'use client'

import { useState } from 'react'
import { ArrowRight, Check, Copy, MailPlus, Ban } from 'lucide-react'
import { Card, ConfirmDialog, Field, Modal, Notice, PageHeading, Pagination, Remote, StatusChip } from '@/components/kit'
import { ApiError } from '@/lib/dialysis-api'
import { fmtDateTime, invitationStatusClass, invitationStatusLabels, roleLabels } from '@/lib/format'
import { getErrorMessage, useApi, useSession } from '@/lib/session'
import type { Invitation, Paginated, PatientListItem, RoleCode } from '@/lib/types'

export function InviteModal({ onClose, onCreated, presetRole = 'paciente', patientId }: {
  onClose: () => void
  onCreated?: () => void
  presetRole?: RoleCode
  patientId?: string
}) {
  const { api, role } = useSession()
  const [form, setForm] = useState({
    correo: '',
    nombre: '',
    rol_destino: presetRole,
    paciente: patientId ?? '',
    relacion: '',
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [created, setCreated] = useState<Invitation | null>(null)
  const [copied, setCopied] = useState(false)
  const patients = useApi<Paginated<PatientListItem>>(form.rol_destino === 'cuidador' && !patientId ? '/api/clinical/patients/?activo=true' : null)

  const roles: RoleCode[] = role === 'administrador' ? ['paciente', 'cuidador', 'doctor'] : ['paciente', 'cuidador']

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setFields({})
    try {
      const body: Record<string, string> = { correo: form.correo, nombre: form.nombre, rol_destino: form.rol_destino }
      if (form.rol_destino === 'cuidador') {
        body.paciente = form.paciente
        body.relacion = form.relacion
      }
      setCreated(await api<Invitation>('/api/accounts/invitations/', { method: 'POST', body }))
      onCreated?.()
    } catch (err) {
      setError(getErrorMessage(err))
      if (err instanceof ApiError && err.fields) setFields(err.fields)
    } finally {
      setBusy(false)
    }
  }

  async function copy() {
    if (!created?.codigo) return
    try {
      await navigator.clipboard.writeText(created.codigo)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  if (created) {
    return (
      <Modal title="Invitación creada" eyebrow="CÓDIGO DE ACTIVACIÓN" onClose={onClose}>
        <p className="modal-lead">Comparte este código con {created.nombre || created.correo}. Solo se muestra una vez y vence el {fmtDateTime(created.expira_en)}.</p>
        <div className="code-display" aria-live="polite">{created.codigo}</div>
        <div className="form-actions">
          <button className="secondary-button" onClick={copy}>{copied ? <Check size={14} /> : <Copy size={14} />} {copied ? 'Copiado' : 'Copiar código'}</button>
          <button className="primary-button" onClick={onClose}>Listo <ArrowRight size={14} /></button>
        </div>
        <p className="login-note">En desarrollo el correo con el código se imprime en la consola del backend.</p>
      </Modal>
    )
  }

  return (
    <Modal title="Nueva invitación" eyebrow="ACCESO POR INVITACIÓN" onClose={onClose}>
      <p className="modal-lead">La persona activará su cuenta en la app con el código que se genere.</p>
      <form className="form-grid" onSubmit={submit}>
        <Field label="Tipo de cuenta" error={fields.rol_destino}>
          <select value={form.rol_destino} disabled={Boolean(patientId)} onChange={(e) => setForm({ ...form, rol_destino: e.target.value as RoleCode })}>
            {roles.map((r) => <option key={r} value={r}>{roleLabels[r]}</option>)}
          </select>
        </Field>
        <Field label="Nombre completo" error={fields.nombre}>
          <input value={form.nombre} onChange={(e) => setForm({ ...form, nombre: e.target.value })} required autoComplete="off" />
        </Field>
        <Field label="Correo electrónico" error={fields.correo} wide>
          <input type="email" value={form.correo} onChange={(e) => setForm({ ...form, correo: e.target.value })} required autoComplete="off" placeholder="nombre@correo.com" />
        </Field>
        {form.rol_destino === 'cuidador' && (
          <>
            {!patientId && (
              <Field label="Paciente que cuidará" error={fields.paciente}>
                <select value={form.paciente} onChange={(e) => setForm({ ...form, paciente: e.target.value })} required>
                  <option value="">Selecciona…</option>
                  {patients.data?.results.map((p) => <option key={p.id} value={p.id}>{p.nombre}</option>)}
                </select>
              </Field>
            )}
            <Field label="Relación con el paciente" error={fields.relacion}>
              <input value={form.relacion} onChange={(e) => setForm({ ...form, relacion: e.target.value })} placeholder="Hija, esposo, vecina…" />
            </Field>
          </>
        )}
        {error && <p className="form-error field-wide" role="alert">{error}</p>}
        <div className="form-actions">
          <button type="button" className="secondary-button" onClick={onClose}>Cancelar</button>
          <button className="primary-button" disabled={busy}>{busy ? 'Creando…' : 'Crear invitación'} <ArrowRight size={14} /></button>
        </div>
      </form>
    </Modal>
  )
}

export function InvitationsView() {
  const { api } = useSession()
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState(false)
  const [notice, setNotice] = useState('')
  const [revoking, setRevoking] = useState<Invitation | null>(null)
  const invitations = useApi<Paginated<Invitation>>(`/api/accounts/invitations/?page=${page}`, { keepPreviousData: true })

  return (
    <>
      <PageHeading
        eyebrow="ACCESO POR INVITACIÓN"
        title="Invitaciones"
        description="Pacientes y cuidadores solo pueden crear su cuenta con un código que generas aquí."
        actions={<button className="primary-button" onClick={() => setOpen(true)}><MailPlus size={14} /> Nueva invitación</button>}
      />
      <Notice message={notice} onClose={() => setNotice('')} />
      <Card kicker="HISTORIAL" title="Invitaciones enviadas">
        <div className="table-scroll">
          <Remote query={invitations} empty={(d) => d.results.length === 0} emptyText="Todavía no has creado invitaciones.">
            {(data) => (
              <table className="data-table">
                <thead><tr><th>Persona</th><th>Tipo</th><th>Paciente</th><th>Estado</th><th>Vencimiento</th><th /></tr></thead>
                <tbody>
                  {data.results.map((inv) => (
                    <tr key={inv.id}>
                      <td><strong>{inv.nombre || '—'}</strong><small>{inv.correo}</small></td>
                      <td>{roleLabels[inv.rol_destino]}</td>
                      <td>{inv.paciente_nombre ?? '—'}{inv.relacion && <small>{inv.relacion}</small>}</td>
                      <td><StatusChip tone={invitationStatusClass[inv.estado]}>{invitationStatusLabels[inv.estado] ?? inv.estado}</StatusChip></td>
                      <td>
                        {inv.estado === 'usada' ? `Usada ${fmtDateTime(inv.usada_en)}` : inv.estado === 'revocada' ? `Revocada ${fmtDateTime(inv.revocada_en)}` : fmtDateTime(inv.expira_en)}
                        <small>Creada por {inv.creada_por_nombre}</small>
                      </td>
                      <td className="cell-actions">
                        {inv.estado === 'pendiente' && <button className="text-action danger-action" onClick={() => setRevoking(inv)}><Ban size={12} /> Revocar</button>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Remote>
        </div>
        {invitations.data && <Pagination page={page} count={invitations.data.count} onPage={setPage} label="invitaciones" />}
      </Card>
      {open && <InviteModal onClose={() => setOpen(false)} onCreated={() => invitations.mutate()} />}
      {revoking && (
        <ConfirmDialog
          title="Revocar invitación"
          message={<>¿Revocar la invitación de <strong>{revoking.nombre || revoking.correo}</strong>? El código dejará de funcionar y habrá que generar uno nuevo.</>}
          confirmLabel="Revocar"
          danger
          onConfirm={async () => {
            await api(`/api/accounts/invitations/${revoking.id}/revoke/`, { method: 'POST' })
            setNotice('Invitación revocada.')
            await invitations.mutate()
          }}
          onClose={() => setRevoking(null)}
        />
      )}
    </>
  )
}
