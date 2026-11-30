'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useRef, useState, type ClipboardEvent, type FormEvent, type KeyboardEvent } from 'react'
import { Icon } from '@/components/dp/Icon'
import { useToast } from '@/components/dp/ui'
import { api, ApiError, errorMessage } from '@/lib/api'
import { IDLE_MINUTES, useSession } from '@/lib/session'
import type { MfaSetup } from '@/lib/types'

type Step =
  | { kind: 'credentials' }
  | { kind: 'otp'; desafio: string; configurado: boolean }
  | { kind: 'app' }

export default function LoginPage() {
  const router = useRouter()
  const { status } = useSession()
  const [step, setStep] = useState<Step>({ kind: 'credentials' })
  const [notice, setNotice] = useState('')

  useEffect(() => {
    if (status === 'in') router.replace('/panel')
  }, [status, router])

  useEffect(() => {
    // Motivo del cierre (solo un código, nunca datos de salud).
    if (new URLSearchParams(window.location.search).get('motivo') === 'inactividad') {
      setNotice(`Tu sesión se cerró tras ${IDLE_MINUTES} minutos sin actividad.`)
    }
  }, [])

  return (
    <div className="login">
      {step.kind === 'credentials' && (
        <CredentialsForm notice={notice} onChallenge={(desafio, configurado) => setStep({ kind: 'otp', desafio, configurado })} onPatient={() => setStep({ kind: 'app' })} />
      )}
      {step.kind === 'otp' && (
        <OtpForm
          desafio={step.desafio}
          configurado={step.configurado}
          onBack={(message) => { setNotice(message ?? ''); setStep({ kind: 'credentials' }) }}
        />
      )}
      {step.kind === 'app' && <UseTheApp onBack={() => setStep({ kind: 'credentials' })} />}
    </div>
  )
}

function Brand() {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
      <span className="logo" aria-hidden="true"><Icon name="drop" size={24} /></span>
      <span><b style={{ fontSize: 20 }}>DP-Hogar</b><span className="sub" style={{ display: 'block' }}>Panel clínico · solo personal autorizado</span></span>
    </div>
  )
}

function CredentialsForm({ notice, onChallenge, onPatient }: {
  notice: string
  onChallenge: (desafio: string, configurado: boolean) => void
  onPatient: () => void
}) {
  const { login } = useSession()
  const toast = useToast()
  const [correo, setCorreo] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (busy) return
    if (!correo.trim() || !password) {
      setError('Escribe tu correo y tu contraseña.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const result = await login(correo.trim(), password)
      if ('mfa_requerido' in result) {
        onChallenge(result.desafio, result.mfa_configurado)
      } else {
        // Paciente o cuidador: no entran al panel. Se invalida la sesión recién creada.
        await api('/api/accounts/logout/', { method: 'POST', body: { refresh: result.refresh }, noRefresh: true }).catch(() => undefined)
        onPatient()
      }
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? 'Correo o contraseña incorrectos.' : errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card rise" onSubmit={submit} noValidate>
      <Brand />
      {notice && <p className="note-box" role="status"><Icon name="shield" size={18} /><span>{notice}</span></p>}
      <div className="field">
        <label htmlFor="le">Correo institucional</label>
        <div className="inp"><input id="le" type="email" autoComplete="username" required value={correo} onChange={(e) => setCorreo(e.target.value)} autoFocus /></div>
      </div>
      <div className="field">
        <label htmlFor="lp">Contraseña</label>
        <div className="inp"><input id="lp" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="btn primary" type="submit" style={{ height: 48 }} disabled={busy}>
        {busy ? 'Verificando…' : 'Continuar'}
      </button>
      <button type="button" className="link" style={{ alignSelf: 'center' }} onClick={() => toast('La recuperación de contraseña llega en la próxima entrega')}>
        Olvidé mi contraseña
      </button>
      <p className="sub" style={{ fontSize: 12, textAlign: 'center' }}>Tu sesión se cerrará tras {IDLE_MINUTES} minutos sin actividad.</p>
    </form>
  )
}

function OtpForm({ desafio, configurado, onBack }: { desafio: string; configurado: boolean; onBack: (message?: string) => void }) {
  const { setup, verify } = useSession()
  const router = useRouter()
  const toast = useToast()
  const [digits, setDigits] = useState<string[]>(Array(6).fill(''))
  const [qr, setQr] = useState<MfaSetup | null>(null)
  const [qrError, setQrError] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inputs = useRef<(HTMLInputElement | null)[]>([])

  useEffect(() => {
    inputs.current[0]?.focus()
    if (configurado) return
    setup(desafio).then(setQr).catch((err) => setQrError(errorMessage(err)))
  }, [configurado, desafio, setup])

  function setDigit(index: number, value: string) {
    const digit = value.replace(/\D/g, '').slice(-1)
    const next = [...digits]
    next[index] = digit
    setDigits(next)
    if (digit && index < 5) inputs.current[index + 1]?.focus()
  }

  function onKeyDown(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Backspace' && !digits[index] && index > 0) inputs.current[index - 1]?.focus()
  }

  function onPaste(event: ClipboardEvent<HTMLInputElement>) {
    const text = event.clipboardData.getData('text').replace(/\D/g, '').slice(0, 6)
    if (!text) return
    event.preventDefault()
    const next = Array(6).fill('').map((_, i) => text[i] ?? '')
    setDigits(next)
    inputs.current[Math.min(text.length, 6) - 1]?.focus()
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    const code = digits.join('')
    if (busy) return
    if (code.length !== 6) {
      setError('Escribe los 6 dígitos del código.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await verify(desafio, code)
      toast('Sesión iniciada de forma segura')
      router.replace('/panel')
    } catch (err) {
      const code = err instanceof ApiError ? err.code : undefined
      if (code === 'mfa_challenge_invalid' || code === 'mfa_too_many_attempts') {
        onBack(errorMessage(err))
        return
      }
      setError(code === 'mfa_code_invalid' ? 'El código no es correcto. Revisa e inténtalo otra vez.' : errorMessage(err))
      setDigits(Array(6).fill(''))
      inputs.current[0]?.focus()
      setBusy(false)
    }
  }

  return (
    <form className="card rise" onSubmit={submit} noValidate>
      <span className="eyebrow">Verificación en dos pasos</span>
      {configurado ? (
        <>
          <h2 style={{ fontSize: 22 }}>Escribe el código de 6 dígitos</h2>
          <p className="sub">Ábrelo en tu aplicación de autenticación (Google Authenticator, Microsoft Authenticator u otra).</p>
        </>
      ) : (
        <>
          <h2 style={{ fontSize: 22 }}>Configura tu aplicación de autenticación</h2>
          <p className="sub">Es la primera vez que entras. Escanea el código QR con tu aplicación y escribe el código de 6 dígitos que te muestre.</p>
          {qr ? (
            <>
              {/* SVG generado por el backend (segno), no contenido de usuario. */}
              <div className="qr" dangerouslySetInnerHTML={{ __html: qr.qr_svg }} role="img" aria-label="Código QR para la aplicación de autenticación" />
              <p className="sub secret">¿No puedes escanear? Escribe esta clave: <b style={{ color: 'var(--text)' }}>{qr.secreto.match(/.{1,4}/g)?.join(' ')}</b></p>
            </>
          ) : qrError ? <p className="form-error" role="alert">{qrError}</p> : <div className="qr"><span className="skel" style={{ width: 180, height: 180 }} /></div>}
        </>
      )}
      <div className="otp">
        {digits.map((digit, i) => (
          <input
            key={i}
            ref={(el) => { inputs.current[i] = el }}
            inputMode="numeric"
            autoComplete={i === 0 ? 'one-time-code' : 'off'}
            maxLength={1}
            aria-label={`Dígito ${i + 1}`}
            value={digit}
            onChange={(e) => setDigit(i, e.target.value)}
            onKeyDown={(e) => onKeyDown(i, e)}
            onPaste={onPaste}
          />
        ))}
      </div>
      {error && <p className="form-error" role="alert">{error}</p>}
      <button className="btn primary" type="submit" style={{ height: 48 }} disabled={busy}>
        {busy ? 'Verificando…' : 'Verificar y entrar'}
      </button>
      <button type="button" className="link" style={{ alignSelf: 'center' }} onClick={() => onBack()}>Volver</button>
    </form>
  )
}

function UseTheApp({ onBack }: { onBack: () => void }) {
  return (
    <div className="card rise">
      <Brand />
      <span className="eyebrow">Pacientes y cuidadores</span>
      <h2 style={{ fontSize: 22 }}>Usa la app DP-Hogar</h2>
      <p className="sub">
        Este panel es solo para el equipo de salud. Tus registros, alertas y mensajes están en la app
        DP-Hogar de tu teléfono, con el mismo correo y contraseña.
      </p>
      <div className="note-box"><Icon name="phone" size={18} /><span>Si tienes una duda sobre tu tratamiento, avisa a tu equipo de salud.</span></div>
      <button className="btn" onClick={onBack}>Volver</button>
    </div>
  )
}
