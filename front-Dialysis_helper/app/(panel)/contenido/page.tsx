import { Pending } from '@/components/dp/Pending'

export default function ContentPage() {
  return (
    <Pending
      title="Contenido educativo"
      description="El asistente de la app solo responde con textos validados."
      icon="book"
      items={['Validar o retirar textos', 'Versiones', 'Criterios de derivación (frases de alarma)']}
    />
  )
}
