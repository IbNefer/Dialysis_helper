'use client'

import { useState } from 'react'
import { ArrowRight, KeyRound, LogOut, ShieldCheck } from 'lucide-react'
import { ErrorCard, Field, Loading, PageHeading } from '@/components/kit'
import { ApiError, getRoleLabel, type UserProfile } from '@/lib/dialysis-api'
import { initials } from '@/lib/format'
import { getErrorMessage, IDLE_MINUTES, useSession } from '@/lib/session'

export function ProfileView({ onNotice, onSignOut }: { onNotice: (message: string) => void; onSignOut: () => void }) {
  const { api, user, userLoading, userError, reloadUser } = useSession()
  const [editing, setEditing] = useState(false)
  const [nombre, setNombre] = useState('')
  const [telefono, setTelefono] = useState('')
  const [busy, setBusy] = useState(false)

  function startEditing() {
    setNombre(user?.nombre ?? '')
    setTelefono(user?.telefono ?? '')
    setEditing(true)
  }

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    try {
      await api<UserProfile>('/api/accounts/me/', { method: 'PATCH', body: { nombre, telefono } })
      await reloadUser()
      setEditing(false)
      onNotice('Perfil actualizado correctamente.')
    } catch (error) {
      onNotice(`No se pudo actualizar el perfil: ${getErrorMessage(error)}`)
    } finally {
      setBusy(false)
    }
  }

  const doctor = user?.perfil_doctor as { especialidad?: string; centro?: string } | null | undefined

  return (
    <section className="profile-view">
      <PageHeading eyebrow="CUENTA Y PREFERENCIAS" title="Mi perfil" description={<>La información se consulta y actualiza a través de <code>/api/accounts/me/</code>.</>} />
      {userError ? <ErrorCard error={userError} onRetry={() => reloadUser()} title="No se pudo cargar el perfil" /> : (
        <div className="profile-card">
          <div className="profile-header">
            <div className="avatar profile-avatar">{initials(user?.nombre)}</div>
            <div><h2>{userLoading ? 'Cargando perfil…' : user?.nombre || 'Usuario'}</h2><p>{user?.correo || '—'}</p></div>
            <span className="verified-pill"><ShieldCheck size={14} /> Datos de la API</span>
          </div>
          {userLoading ? <Loading /> : editing ? (
            <form className="profile-form" onSubmit={save}>
              <label>Nombre completo<input value={nombre} onChange={(e) => setNombre(e.target.value)} required autoComplete="name" /></label>
              <label>Teléfono<input value={telefono} onChange={(e) => setTelefono(e.target.value)} autoComplete="tel" /></label>
              <div className="form-actions">
                <button className="secondary-button" type="button" onClick={() => setEditing(false)}>Cancelar</button>
                <button className="primary-button" disabled={busy}>{busy ? 'Guardando…' : 'Guardar cambios'} <ArrowRight size={15} /></button>
              </div>
            </form>
          ) : (
            <div className="profile-details">
              <div><span>Correo electrónico</span><strong>{user?.correo || '—'}</strong></div>
              <div><span>Teléfono</span><strong>{user?.telefono || 'No indicado'}</strong></div>
              <div><span>Rol asignado</span><strong>{getRoleLabel(user?.rol) || 'No indicado'}</strong></div>
              <div><span>Estado de cuenta</span><strong className="status-text"><i className={`status-indicator ${user?.activo === false ? 'disconnected' : 'connected'}`} />{user?.activo === false ? 'Inactiva' : 'Activa'}</strong></div>
              {doctor && <div><span>Especialidad</span><strong>{doctor.especialidad || '—'}</strong></div>}
              {doctor && <div><span>Centro</span><strong>{doctor.centro || '—'}</strong></div>}
              <button className="primary-button edit-button" onClick={startEditing}>Editar perfil <ArrowRight size={15} /></button>
            </div>
          )}
        </div>
      )}
      <PasswordCard onNotice={onNotice} />
      <div className="signout-card">
        <div>
          <strong>Cerrar sesión</strong>
          <span>Invalida tu sesión en el servidor. La sesión también se cierra sola tras {IDLE_MINUTES} minutos sin actividad.</span>
        </div>
        <button className="secondary-button" onClick={onSignOut}><LogOut size={14} /> Cerrar sesión</button>
      </div>
    </section>
  )
}

function PasswordCard({ onNotice }: { onNotice: (message: string) => void }) {
  const { api } = useSession()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setFields({})
    if (next !== confirm) {
      setFields({ confirm: 'Las contraseñas no coinciden.' })
      return
    }
    setBusy(true)
    try {
      await api('/api/accounts/me/password/', { method: 'POST', body: { password_actual: current, password_nueva: next } })
      setCurrent(''); setNext(''); setConfirm('')
      onNotice('Contraseña actualizada.')
    } catch (error) {
      if (error instanceof ApiError && error.fields && Object.keys(error.fields).length) setFields(error.fields)
      else onNotice(getErrorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="profile-card">
      <div className="profile-header">
        <span className="metric-icon metric-blue"><KeyRound size={16} /></span>
        <div><h2>Cambiar contraseña</h2><p>Mínimo 8 caracteres, no solo números ni parecida a tus datos.</p></div>
      </div>
      <form className="profile-form" onSubmit={submit}>
        <Field label="Contraseña actual" error={fields.password_actual} wide>
          <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} required autoComplete="current-password" />
        </Field>
        <Field label="Nueva contraseña" error={fields.password_nueva}>
          <input type="password" value={next} onChange={(e) => setNext(e.target.value)} required autoComplete="new-password" />
        </Field>
        <Field label="Repite la nueva contraseña" error={fields.confirm}>
          <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required autoComplete="new-password" />
        </Field>
        <div className="form-actions"><button className="primary-button" disabled={busy}>{busy ? 'Guardando…' : 'Actualizar contraseña'} <ArrowRight size={15} /></button></div>
      </form>
    </div>
  )
}
