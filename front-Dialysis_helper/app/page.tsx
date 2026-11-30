'use client'

import { useState } from 'react'
import useSWR from 'swr'
import {
  ArrowRight, Bell, CalendarDays, ChevronRight, CircleHelp, HeartPulse, LayoutDashboard,
  LogOut, MailPlus, ShieldCheck, UserCog, UserRound, Users, X,
} from 'lucide-react'
import { InviteModal, InvitationsView } from '@/components/views/InvitationsView'
import { AlertsView } from '@/components/views/AlertsView'
import { DoctorDashboard } from '@/components/views/DoctorDashboard'
import { ExchangesView } from '@/components/views/ExchangesView'
import { PatientDetail } from '@/components/views/PatientDetail'
import { PatientHome } from '@/components/views/PatientHome'
import { PatientsView } from '@/components/views/PatientsView'
import { ProfileView } from '@/components/views/ProfileView'
import { StatusView } from '@/components/views/StatusView'
import { UsersView } from '@/components/views/UsersView'
import { Loading, Notice, useEscape } from '@/components/kit'
import { API_BASE_URL, apiGet } from '@/lib/dialysis-api'
import { initials, roleLabels } from '@/lib/format'
import { getErrorMessage, IDLE_MINUTES, SessionProvider, useApi, useIdleTimeout, useSession } from '@/lib/session'
import type { RoleCode, Summary } from '@/lib/types'

type Section = 'Resumen' | 'Pacientes' | 'Sesiones' | 'Alertas' | 'Invitaciones' | 'Usuarios' | 'Mi perfil'

const NAV: { id: Section; icon: typeof LayoutDashboard; roles: (RoleCode | 'anon')[] }[] = [
  { id: 'Resumen', icon: LayoutDashboard, roles: ['anon', 'administrador', 'doctor', 'paciente', 'cuidador'] },
  { id: 'Pacientes', icon: Users, roles: ['anon', 'administrador', 'doctor'] },
  { id: 'Sesiones', icon: CalendarDays, roles: ['anon', 'administrador', 'doctor'] },
  { id: 'Alertas', icon: Bell, roles: ['administrador', 'doctor', 'paciente', 'cuidador'] },
  { id: 'Invitaciones', icon: MailPlus, roles: ['administrador', 'doctor'] },
  { id: 'Usuarios', icon: UserCog, roles: ['administrador'] },
  { id: 'Mi perfil', icon: UserRound, roles: ['anon', 'administrador', 'doctor', 'paciente', 'cuidador'] },
]

export default function Page() {
  return (
    <SessionProvider>
      <App />
    </SessionProvider>
  )
}

function App() {
  const { tokens, user, role, signIn, signOut } = useSession()
  const [active, setActive] = useState<Section>('Resumen')
  const [patientId, setPatientId] = useState<string | null>(null)
  const [loginOpen, setLoginOpen] = useState(false)
  const [inviteOpen, setInviteOpen] = useState(false)
  const [notice, setNotice] = useState('')

  const health = useSWR('/api/health/', apiGet, { refreshInterval: 30000, revalidateOnFocus: true, shouldRetryOnError: false })
  const apiConnected = health.data !== undefined && !health.error
  const isTeam = role === 'doctor' || role === 'administrador'
  const summary = useApi<Summary>(isTeam ? '/api/clinical/summary/' : null, { refreshInterval: 60000 })
  const navRole = tokens ? role : 'anon'
  const nav = NAV.filter((item) => navRole && item.roles.includes(navRole))
  const statusClass = apiConnected ? 'connected' : health.isLoading ? 'checking' : 'disconnected'

  function navigate(section: Section) {
    setActive(section)
    setPatientId(null)
    setNotice('')
    if (!tokens && section !== 'Resumen') setLoginOpen(true)
  }

  function openPatient(id: string) {
    setActive(isTeam ? 'Pacientes' : 'Resumen')
    setPatientId(id)
  }

  async function handleSignOut(message = 'Sesión cerrada.') {
    setInviteOpen(false)
    await signOut()
    setActive('Resumen')
    setPatientId(null)
    setNotice(message)
  }

  useIdleTimeout(Boolean(tokens), () => {
    handleSignOut(`Sesión cerrada tras ${IDLE_MINUTES} minutos sin actividad para proteger los datos clínicos.`)
  })

  function renderContent() {
    if (!tokens) {
      if (active === 'Resumen') return <StatusView health={health} apiConnected={apiConnected} onLogin={() => setLoginOpen(true)} />
      return <LoginRequired section={active} onLogin={() => setLoginOpen(true)} />
    }
    if (!role) return <Loading label="Cargando tu cuenta…" />
    if (active === 'Mi perfil') return <ProfileView onNotice={setNotice} onSignOut={() => handleSignOut()} />
    if (active === 'Alertas') return <AlertsView onOpenPatient={isTeam ? openPatient : undefined} />
    if (!isTeam) return <PatientHome />
    if (patientId) return <PatientDetail patientId={patientId} onBack={() => setPatientId(null)} />
    switch (active) {
      case 'Pacientes': return <PatientsView onOpenPatient={openPatient} onInvite={() => setInviteOpen(true)} />
      case 'Sesiones': return <ExchangesView onOpenPatient={openPatient} />
      case 'Invitaciones': return <InvitationsView />
      case 'Usuarios': return role === 'administrador' ? <UsersView /> : null
      default: return <DoctorDashboard onOpenPatient={openPatient} onNavigate={navigate} />
    }
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#inicio" aria-label="Dialysis_helper, inicio" onClick={() => navigate('Resumen')}>
          <span className="brand-mark"><HeartPulse size={22} /></span>
          <span className="brand-name">Dialysis_helper<span>Gestión de diálisis</span></span>
        </a>
        <div className="workspace-label">PLATAFORMA CLÍNICA</div>
        <div className="api-mini-status">
          <span className={`status-indicator ${statusClass}`} />
          <span><strong>{health.isLoading ? 'Comprobando API' : apiConnected ? 'API conectada' : 'API sin conexión'}</strong><small>{API_BASE_URL}</small></span>
        </div>
        <div className="nav-caption">MENÚ PRINCIPAL</div>
        <nav className="main-nav" aria-label="Navegación principal">
          {nav.map(({ id, icon: Icon }) => (
            <button key={id} className={`nav-item ${active === id ? 'nav-active' : ''}`} aria-current={active === id ? 'page' : undefined} onClick={() => navigate(id)}>
              <Icon size={18} /><span>{id}</span>
              {id === 'Alertas' && summary.data && summary.data.alertas_pendientes.total > 0 && (
                <span className={`nav-count ${summary.data.alertas_pendientes.urgent ? 'nav-count-urgent' : ''}`}>{summary.data.alertas_pendientes.total}</span>
              )}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="help-card">
            <span className="help-icon"><CircleHelp size={18} /></span>
            <strong>Conexión segura</strong>
            <p>Las solicitudes autenticadas usan tokens Bearer. Los tokens solo permanecen en memoria.</p>
            <a className="team-link help-link" href={`${API_BASE_URL}/api/docs/`} target="_blank" rel="noreferrer">Abrir documentación <ArrowRight size={14} /></a>
          </div>
          {tokens
            ? <button className="nav-item settings-item" onClick={() => handleSignOut()}><LogOut size={18} /><span>Cerrar sesión</span></button>
            : <button className="nav-item settings-item" onClick={() => setLoginOpen(true)}><ShieldCheck size={18} /><span>Iniciar sesión</span></button>}
          <div className="sidebar-footer"><span className={`status-indicator ${statusClass}`} /> Estado del backend <ShieldCheck size={14} /></div>
        </div>
      </aside>

      <section className="main-panel">
        <header className="topbar">
          <div className="breadcrumb">Dialysis_helper <ChevronRight size={14} /><strong>{active}</strong>{patientId && <><ChevronRight size={14} /><strong>Ficha</strong></>}</div>
          <div className="top-actions">
            <span className={`connection-pill ${apiConnected ? 'pill-connected' : health.isLoading ? 'pill-checking' : 'pill-disconnected'}`}>
              <span className="status-indicator" />{health.isLoading ? 'Comprobando' : apiConnected ? 'API disponible' : 'API no disponible'}
            </span>
            {tokens ? (
              <button className="account-button" onClick={() => navigate('Mi perfil')}>
                <span className="avatar avatar-user">{initials(user?.nombre)}</span>
                <span className="account-copy"><strong>{user?.nombre || 'Cuenta autenticada'}</strong><small>{role ? roleLabels[role] : 'Usuario'}</small></span>
                <ChevronRight size={14} />
              </button>
            ) : (
              <button className="primary-button compact-button" onClick={() => setLoginOpen(true)}>Iniciar sesión <ArrowRight size={14} /></button>
            )}
          </div>
        </header>

        <div className="content-wrap">
          <Notice message={notice} onClose={() => setNotice('')} />
          {renderContent()}
          <footer className="page-footer">
            <span>Dialysis_helper · DP-Hogar · Solo datos de prueba en desarrollo.</span>
            <span><ShieldCheck size={13} /> Tokens no persistidos en el navegador</span>
          </footer>
        </div>
      </section>

      {loginOpen && (
        <LoginModal
          onClose={() => setLoginOpen(false)}
          onSubmit={async (correo, password) => {
            await signIn(correo, password)
            setLoginOpen(false)
            setNotice('Sesión iniciada.')
          }}
        />
      )}
      {inviteOpen && <InviteModal onClose={() => setInviteOpen(false)} />}
    </main>
  )
}

function LoginRequired({ section, onLogin }: { section: Section; onLogin: () => void }) {
  return (
    <section className="unavailable-view">
      <div className="page-heading"><div><span className="eyebrow">MÓDULO DE {section.toUpperCase()}</span><h1>{section}</h1><p>Este módulo muestra datos clínicos protegidos.</p></div></div>
      <div className="connection-card">
        <span className="unavailable-icon"><ShieldCheck size={20} /></span>
        <div>
          <h2>Inicia sesión para continuar</h2>
          <p>Los datos se consultan en la API con tu cuenta y solo ves los pacientes que te corresponden según tu rol.</p>
          <button className="primary-button inline-action" onClick={onLogin}>Iniciar sesión <ArrowRight size={14} /></button>
        </div>
      </div>
    </section>
  )
}

function LoginModal({ onClose, onSubmit }: { onClose: () => void; onSubmit: (correo: string, password: string) => Promise<void> }) {
  const [correo, setCorreo] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEscape(onClose)

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await onSubmit(correo, password)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
      <section className="login-modal" role="dialog" aria-modal="true" aria-labelledby="login-title">
        <button className="modal-close" aria-label="Cerrar inicio de sesión" onClick={onClose}><X size={18} /></button>
        <div className="login-brand"><span className="brand-mark"><HeartPulse size={22} /></span><span className="brand-name">Dialysis_helper<span>Gestión de diálisis</span></span></div>
        <span className="eyebrow">ACCESO A LA API</span>
        <h2 id="login-title">Iniciar sesión</h2>
        <p>La autenticación se valida en el backend.</p>
        <form className="login-form" onSubmit={submit}>
          <label htmlFor="correo">Correo electrónico</label>
          <input id="correo" type="email" autoComplete="username" autoFocus placeholder="nombre@centro.com" value={correo} onChange={(e) => setCorreo(e.target.value)} required />
          <label htmlFor="password">Contraseña</label>
          <input id="password" type="password" autoComplete="current-password" placeholder="Tu contraseña" value={password} onChange={(e) => setPassword(e.target.value)} required />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="primary-button login-submit" disabled={busy}>{busy ? 'Conectando…' : 'Iniciar sesión'} <ArrowRight size={15} /></button>
        </form>
        <div className="login-security"><ShieldCheck size={15} /> POST /api/accounts/token/</div>
        <p className="login-note">El token se mantiene en memoria y se elimina al cerrar sesión o recargar la página.</p>
      </section>
    </div>
  )
}
