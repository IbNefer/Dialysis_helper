import { Pending } from '@/components/dp/Pending'

export default function AlertsPage() {
  return (
    <Pending
      title="Alertas e incidencias"
      description="Cada alerta muestra el registro que la originó y la versión de la regla aplicada."
      icon="bell"
      items={['Filtro por severidad y estado', 'Marcar revisada o atendida', 'Reabrir', 'Acción tomada']}
    />
  )
}
