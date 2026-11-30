import { Pending } from '@/components/dp/Pending'

export default function ReportsPage() {
  return (
    <Pending
      title="Reportes"
      description="Resumen del paciente para llevar a la consulta."
      icon="file"
      items={['Elegir paciente y período', 'Promedios del período', 'Serie de peso', 'Copiar CSV']}
    />
  )
}
