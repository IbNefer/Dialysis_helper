'use client'

import { useRouter } from 'next/navigation'
import { useEffect, type ReactNode } from 'react'
import { Shell } from '@/components/dp/Shell'
import { useSession } from '@/lib/session'

const STAFF = ['doctor', 'administrador']

/** Solo doctores y administradores con sesión entran al panel. */
export default function PanelLayout({ children }: { children: ReactNode }) {
  const { status, user } = useSession()
  const router = useRouter()

  useEffect(() => {
    if (status === 'anon') router.replace('/login')
  }, [status, router])

  if (status !== 'in' || !user) {
    return <div className="boot" role="status">Cargando tu sesión segura…</div>
  }
  if (!STAFF.includes(user.rol?.codigo ?? '')) {
    // Defensa adicional: el backend ya no entrega sesión web a pacientes ni cuidadores.
    return <div className="boot">Usa la app DP-Hogar.</div>
  }
  return <Shell>{children}</Shell>
}
