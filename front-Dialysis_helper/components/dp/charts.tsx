'use client'

// Gráficos SVG/CSS propios del prototipo: barras tipo cápsula y dona. Sin librerías.

import { useEffect, useState } from 'react'
import { fmtDayMonth } from '@/lib/format'
import type { PatientStatus } from '@/lib/types'

/** Dispara la transición después del primer pintado (las barras y la dona "crecen"). */
function useGrow(deps: unknown[]) {
  const [grown, setGrown] = useState(false)
  useEffect(() => {
    setGrown(false)
    let inner = 0
    const outer = requestAnimationFrame(() => { inner = requestAnimationFrame(() => setGrown(true)) })
    return () => { cancelAnimationFrame(outer); cancelAnimationFrame(inner) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return grown
}

export function CapsuleBars({ days }: { days: { fecha: string; registros: number }[] }) {
  const [selected, setSelected] = useState(days.length - 1)
  const grown = useGrow([days])
  // Máximo redondeado a múltiplos de 20: las marcas del eje (¼, ½, ¾) quedan en números enteros.
  const max = Math.max(20, Math.ceil(Math.max(...days.map((d) => d.registros)) / 20) * 20)
  return (
    <div className="caps">
      <div className="grid">
        {[1, 0.75, 0.5, 0.25, 0].map((k) => <span key={k}><em>{Math.round(max * k)}</em></span>)}
      </div>
      {days.map((day, i) => {
        const pct = (day.registros / max) * 100
        const today = i === days.length - 1
        const label = today ? 'Hoy' : fmtDayMonth(day.fecha).replace('.', '')
        const short = today ? 'Hoy' : String(Number(day.fecha.slice(8, 10)))
        return (
          <button
            key={day.fecha}
            className={`cap ${i === selected ? 'on' : ''} ${i >= days.length - 2 ? 'cap-end' : ''}`}
            onClick={() => setSelected(i)}
            aria-label={`${label}: ${day.registros} registros`}
            aria-pressed={i === selected}
          >
            <span className="tag" style={{ bottom: `calc(${pct}% * .86 + 34px)` }}>{day.registros} registros</span>
            <span className="bar" style={{ height: grown ? `calc(${pct}% - 28px)` : 0 }} />
            <span className="lab"><span className="lab-long">{label}</span><span className="lab-short" aria-hidden="true">{short}</span></span>
          </button>
        )
      })}
    </div>
  )
}

const DONUT_COLORS: Record<PatientStatus, string> = { estable: '#34D399', atencion: '#FBBF24', urgente: '#F87171' }

export function Donut({ counts }: { counts: Record<PatientStatus, number> }) {
  const grown = useGrow([counts.estable, counts.atencion, counts.urgente])
  const total = counts.estable + counts.atencion + counts.urgente
  const R = 70
  const C = 2 * Math.PI * R
  const gap = 6
  let offset = 0
  const segments = (['estable', 'atencion', 'urgente'] as const).flatMap((key) => {
    const value = counts[key]
    if (!value || !total) return []
    const length = Math.max(0, (value / total) * C - gap)
    const segment = { key, length, offset }
    offset += (value / total) * C
    return [segment]
  })
  return (
    <div className="donut">
      <svg width="170" height="170" viewBox="0 0 170 170" role="img" aria-label={`${counts.estable} estables, ${counts.atencion} en atención, ${counts.urgente} urgentes`}>
        <circle cx="85" cy="85" r={R} fill="none" stroke="rgba(11,42,38,.08)" strokeWidth="16" />
        {segments.map((s) => (
          <circle
            key={s.key}
            className="seg"
            cx="85"
            cy="85"
            r={R}
            fill="none"
            stroke={DONUT_COLORS[s.key]}
            strokeWidth="16"
            strokeLinecap="round"
            strokeDasharray={`${grown ? s.length : 0} ${C}`}
            strokeDashoffset={-s.offset}
          />
        ))}
      </svg>
      <div className="c"><span className="sub" style={{ fontSize: 12 }}>Pacientes</span><b>{total}</b></div>
    </div>
  )
}
