import { Icon, type IconName } from './Icon'

/** Vista que todavía no tiene backend: estado vacío, nunca datos inventados. */
export function Pending({ title, description, icon, items }: {
  title: string
  description: string
  icon: IconName
  items: string[]
}) {
  return (
    <div className="stack">
      <div className="hrow rise">
        <div><h1>{title}</h1><p className="sub">{description}</p></div>
      </div>
      <section className="card rise" style={{ animationDelay: '.06s', alignItems: 'center', textAlign: 'center', padding: '40px 18px' }}>
        <span className="logo" style={{ width: 56, height: 56, borderRadius: 18, background: 'var(--blue-soft)', color: 'var(--blue)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <Icon name={icon} size={26} />
        </span>
        <h2>Disponible en la próxima entrega</h2>
        <p className="sub" style={{ maxWidth: 520 }}>Esta sección todavía no está conectada al servidor. Cuando lo esté, aquí verás:</p>
        <div className="chips" style={{ justifyContent: 'center' }}>
          {items.map((item) => <span key={item} className="pill ghost">{item}</span>)}
        </div>
      </section>
    </div>
  )
}
