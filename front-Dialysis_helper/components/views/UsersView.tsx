'use client'

import { useState } from 'react'
import { Search } from 'lucide-react'
import { Card, ConfirmDialog, Notice, PageHeading, Pagination, Remote, StatusChip, Tabs } from '@/components/kit'
import { avatarTone, fmtDateTime, fmtRelative, initials, roleLabels } from '@/lib/format'
import { useApi, useSession } from '@/lib/session'
import type { AdminUser, DoctorListItem, Paginated, RoleCode } from '@/lib/types'

type AdminTab = 'usuarios' | 'doctores'

/** Administración: cuentas de la plataforma y directorio de doctores (solo administradores). */
export function UsersView() {
  const [tab, setTab] = useState<AdminTab>('usuarios')
  const [notice, setNotice] = useState('')

  return (
    <>
      <PageHeading eyebrow="ADMINISTRACIÓN" title="Usuarios" description="Cuentas de la plataforma. Las cuentas nuevas se crean por invitación." />
      <Notice message={notice} onClose={() => setNotice('')} />
      <Tabs<AdminTab>
        active={tab}
        onChange={setTab}
        tabs={[{ id: 'usuarios', label: 'Cuentas' }, { id: 'doctores', label: 'Doctores' }]}
      />
      {tab === 'usuarios' ? <AccountsTable onNotice={setNotice} /> : <DoctorsTable />}
    </>
  )
}

function AccountsTable({ onNotice }: { onNotice: (message: string) => void }) {
  const { api, user: me } = useSession()
  const [q, setQ] = useState('')
  const [rol, setRol] = useState<RoleCode | ''>('')
  const [page, setPage] = useState(1)
  const [toggling, setToggling] = useState<AdminUser | null>(null)
  const params = new URLSearchParams({ page: String(page) })
  if (q.trim()) params.set('q', q.trim())
  if (rol) params.set('rol', rol)
  const users = useApi<Paginated<AdminUser>>(`/api/accounts/users/?${params}`, { keepPreviousData: true })

  return (
    <Card kicker="CUENTAS" title="Usuarios registrados">
      <div className="table-toolbar">
        <label className="search-box"><Search size={13} /><input placeholder="Buscar por nombre o correo" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} aria-label="Buscar usuarios" /></label>
        <select className="compact-select" aria-label="Rol" value={rol} onChange={(e) => { setRol(e.target.value as RoleCode | ''); setPage(1) }}>
          <option value="">Todos los roles</option>
          {Object.entries(roleLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </div>
      <div className="table-scroll">
        <Remote query={users} empty={(d) => d.results.length === 0} emptyText="No hay usuarios con estos filtros.">
          {(data) => (
            <table className="data-table">
              <thead><tr><th>Nombre</th><th>Rol</th><th>Teléfono</th><th>Último acceso</th><th>Estado</th><th /></tr></thead>
              <tbody>
                {data.results.map((u) => (
                  <tr key={u.id}>
                    <td><strong>{u.nombre}</strong><small>{u.correo}</small></td>
                    <td>{roleLabels[u.rol] ?? u.rol}</td>
                    <td>{u.telefono || '—'}</td>
                    <td title={u.last_login ? fmtDateTime(u.last_login) : undefined}>{u.last_login ? fmtRelative(u.last_login) : 'Nunca'}</td>
                    <td><StatusChip tone={u.activo ? 'status-mint' : 'status-lavender'}>{u.activo ? 'Activa' : 'Inactiva'}</StatusChip></td>
                    <td className="cell-actions">
                      {u.id !== me?.id && <button className={`text-action ${u.activo ? 'danger-action' : ''}`} onClick={() => setToggling(u)}>{u.activo ? 'Desactivar' : 'Activar'}</button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Remote>
      </div>
      {users.data && <Pagination page={page} count={users.data.count} onPage={setPage} label="usuarios" />}
      {toggling && (
        <ConfirmDialog
          title={toggling.activo ? 'Desactivar cuenta' : 'Activar cuenta'}
          message={toggling.activo
            ? <>¿Desactivar la cuenta de <strong>{toggling.nombre}</strong>? No podrá iniciar sesión hasta que la actives de nuevo. Sus registros se conservan.</>
            : <>¿Activar la cuenta de <strong>{toggling.nombre}</strong>? Podrá volver a iniciar sesión.</>}
          confirmLabel={toggling.activo ? 'Desactivar' : 'Activar'}
          danger={toggling.activo}
          onConfirm={async () => {
            await api(`/api/accounts/users/${toggling.id}/`, { method: 'PATCH', body: { activo: !toggling.activo } })
            onNotice(`Cuenta de ${toggling.nombre} ${toggling.activo ? 'desactivada' : 'activada'}.`)
            await users.mutate()
          }}
          onClose={() => setToggling(null)}
        />
      )}
    </Card>
  )
}

function DoctorsTable() {
  const [page, setPage] = useState(1)
  const doctors = useApi<Paginated<DoctorListItem>>(`/api/accounts/doctors/?page=${page}`, { keepPreviousData: true })

  return (
    <Card kicker="EQUIPO CLÍNICO" title="Doctores activos">
      <p className="card-note">Para sumar un doctor, crea una invitación de tipo Doctor. Para reasignar pacientes, abre la ficha del paciente y usa «Editar ficha».</p>
      <div className="table-scroll">
        <Remote query={doctors} empty={(d) => d.results.length === 0} emptyText="No hay doctores activos.">
          {(data) => (
            <table className="data-table">
              <thead><tr><th /><th>Doctor</th><th>Especialidad</th><th>Centro</th><th>Pacientes</th></tr></thead>
              <tbody>
                {data.results.map((doc) => (
                  <tr key={doc.id}>
                    <td><span className={`avatar ${avatarTone(doc.id)}`}>{initials(doc.nombre)}</span></td>
                    <td><strong>{doc.nombre}</strong><small>{doc.correo}</small></td>
                    <td>{doc.especialidad || '—'}</td>
                    <td>{doc.centro || '—'}</td>
                    <td><StatusChip tone={doc.pacientes ? 'status-blue' : 'status-lavender'}>{doc.pacientes} {doc.pacientes === 1 ? 'paciente' : 'pacientes'}</StatusChip></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Remote>
      </div>
      {doctors.data && <Pagination page={page} count={doctors.data.count} onPage={setPage} label="doctores" />}
    </Card>
  )
}
