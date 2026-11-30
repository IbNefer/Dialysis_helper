'use client'

import { ArrowRight, BookOpen, Check, PlugZap, RefreshCw, ShieldCheck } from 'lucide-react'
import type { SWRResponse } from 'swr'
import { API_BASE_URL } from '@/lib/dialysis-api'
import { getErrorMessage } from '@/lib/session'

// Rutas del contrato (docs/openapi.yaml), agrupadas para la portada pública.
export const endpoints = [
  { method: 'GET', path: '/api/health/', title: 'Estado del servidor', auth: false },
  { method: 'POST', path: '/api/accounts/token/', title: 'Iniciar sesión', auth: false },
  { method: 'POST', path: '/api/accounts/invitations/activate/', title: 'Activar cuenta por invitación', auth: false },
  { method: 'GET / PATCH', path: '/api/accounts/me/', title: 'Perfil de usuario', auth: true },
  { method: 'GET / POST', path: '/api/accounts/invitations/', title: 'Invitaciones', auth: true },
  { method: 'GET / POST', path: '/api/accounts/consents/', title: 'Consentimiento informado', auth: true },
  { method: 'GET', path: '/api/clinical/summary/', title: 'Resumen del panel', auth: true },
  { method: 'GET / PATCH', path: '/api/clinical/patients/', title: 'Pacientes', auth: true },
  { method: 'GET / POST', path: '/api/clinical/patients/{id}/exchanges/', title: 'Intercambios de diálisis', auth: true },
  { method: 'GET / POST', path: '/api/clinical/patients/{id}/vitals/', title: 'Signos vitales', auth: true },
  { method: 'GET / PUT', path: '/api/clinical/patients/{id}/prescription/', title: 'Prescripción', auth: true },
  { method: 'GET / POST', path: '/api/clinical/alerts/', title: 'Alertas clínicas', auth: true },
]

export function StatusView({ health, apiConnected, onLogin }: {
  health: SWRResponse<unknown>
  apiConnected: boolean
  onLogin: () => void
}) {
  return (
    <>
      <div className="page-heading">
        <div>
          <span className="eyebrow">ESTADO DE SERVICIOS</span>
          <h1>Dialysis_helper<span className="heading-dot">.</span></h1>
          <p>Ayudando a otros es como crecemos</p>
        </div>
        <button className="date-button" onClick={() => health.mutate()} disabled={health.isValidating}>
          <RefreshCw className={health.isValidating ? 'spin' : ''} size={15} /> Comprobar API
        </button>
      </div>

      <section className={`connection-card main-connection-card ${apiConnected ? 'connection-ok' : 'connection-error'}`} aria-live="polite">
        <span className="connection-icon"><PlugZap size={22} /></span>
        <div className="connection-copy">
          <span className="section-kicker">VERIFICACIÓN EN VIVO · GET /api/health/</span>
          <h2>{health.isLoading ? 'Comprobando el backend…' : apiConnected ? 'El backend respondió correctamente' : 'No se pudo contactar el backend'}</h2>
          <p>{health.isLoading ? 'Consultando el endpoint de salud.' : apiConnected ? 'El endpoint de salud está accesible desde este frontend.' : getErrorMessage(health.error)}</p>
          <code>{API_BASE_URL}</code>
        </div>
        <span className={`large-status ${apiConnected ? 'large-status-ok' : health.isLoading ? 'large-status-pending' : 'large-status-error'}`}>
          <i />{health.isLoading ? 'Comprobando' : apiConnected ? 'En línea' : 'Sin conexión'}
        </span>
      </section>

      <section className="endpoints-section">
        <div className="section-heading endpoint-heading">
          <div><span className="section-kicker">INTEGRACIÓN REST</span><h2>Endpoints conectados</h2></div>
          <span className="endpoint-count"><Check size={13} /> {endpoints.length} grupos de rutas</span>
        </div>
        <div className="endpoint-grid">
          {endpoints.map((endpoint) => (
            <article className="endpoint-card" key={endpoint.path + endpoint.method}>
              <div className="endpoint-card-top">
                <span className={`method-badge method-${endpoint.method.startsWith('GET') ? 'get' : endpoint.method === 'PATCH' ? 'patch' : 'post'}`}>{endpoint.method}</span>
                <span className={endpoint.auth ? 'auth-label' : 'public-label'}>{endpoint.auth ? 'Con token' : 'Público'}</span>
              </div>
              <h3>{endpoint.title}</h3>
              <code>{endpoint.path}</code>
            </article>
          ))}
        </div>
      </section>

      <section className="lower-grid integration-notes">
        <article className="sessions-card api-details-card">
          <div className="section-heading">
            <div><span className="section-kicker">AUTENTICACIÓN</span><h2>Sesión protegida</h2></div>
            <span className="metric-icon metric-blue"><ShieldCheck size={17} /></span>
          </div>
          <ul className="integration-list">
            <li><Check size={15} /> Login con correo y contraseña (JWT)</li>
            <li><Check size={15} /> Renovación del access token al recibir HTTP 401</li>
            <li><Check size={15} /> Permisos por rol: administrador, doctor, paciente y cuidador</li>
            <li><Check size={15} /> Tokens guardados solo en memoria del navegador</li>
          </ul>
          <button className="primary-button api-action" onClick={onLogin}>Iniciar sesión <ArrowRight size={14} /></button>
        </article>
        <article className="team-card docs-card">
          <div className="section-heading team-heading">
            <div><span className="section-kicker">REFERENCIA API</span><h2>Documentación</h2></div>
            <BookOpen size={17} />
          </div>
          <p>Consulta los esquemas y respuestas reales que expone el backend.</p>
          <a className="docs-link" href={`${API_BASE_URL}/api/docs/`} target="_blank" rel="noreferrer">Abrir /api/docs/ <ArrowRight size={14} /></a>
          <div className="cors-note"><strong>Si la API está en otro origen</strong><span>Permite el dominio de este frontend en la configuración CORS del backend.</span></div>
        </article>
      </section>
    </>
  )
}
