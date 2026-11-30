import { Pending } from '@/components/dp/Pending'

export default function SettingsPage() {
  return (
    <Pending
      title="Ajustes"
      description="Notificaciones y seguridad de tu cuenta."
      icon="gear"
      items={['Notificaciones por evento (web y correo)', 'Cierre por inactividad: 10, 15 o 30 min', 'Usuarios e invitaciones (administración)']}
    />
  )
}
