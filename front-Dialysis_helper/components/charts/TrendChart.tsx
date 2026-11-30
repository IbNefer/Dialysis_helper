'use client'

import type { HistoryPoint } from '@/lib/types'

/** Peso diario (línea) y balance de ultrafiltración (barras) en SVG, sin dependencias. */
export function TrendChart({ points }: { points: HistoryPoint[] }) {
  const width = 640
  const height = 190
  const pad = { top: 16, right: 44, bottom: 24, left: 40 }
  const innerW = width - pad.left - pad.right
  const innerH = height - pad.top - pad.bottom
  const step = innerW / Math.max(1, points.length)

  const weights = points.map((p) => (p.peso_kg === null ? null : Number(p.peso_kg)))
  const known = weights.filter((w): w is number => w !== null)
  const wMin = known.length ? Math.floor(Math.min(...known) - 1) : 0
  const wMax = known.length ? Math.ceil(Math.max(...known) + 1) : 1
  const balances = points.map((p) => p.balance_ml)
  const bAbs = Math.max(200, ...balances.map(Math.abs))

  const x = (i: number) => pad.left + step * i + step / 2
  const yW = (w: number) => pad.top + innerH - ((w - wMin) / (wMax - wMin || 1)) * innerH
  const zero = pad.top + innerH / 2
  const yB = (b: number) => zero - (b / bAbs) * (innerH / 2)

  let path = ''
  weights.forEach((w, i) => {
    if (w === null) return
    path += `${path && weights[i - 1] !== null ? 'L' : 'M'}${x(i).toFixed(1)},${yW(w).toFixed(1)} `
  })

  const labelEvery = Math.ceil(points.length / 7)

  return (
    <figure className="trend-chart">
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Peso diario y balance de ultrafiltración">
        <line x1={pad.left} x2={width - pad.right} y1={zero} y2={zero} className="chart-zero" />
        {balances.map((b, i) => (
          <rect
            key={`b-${points[i].fecha}`}
            x={x(i) - step * 0.28}
            width={step * 0.56}
            y={Math.min(zero, yB(b))}
            height={Math.max(1, Math.abs(yB(b) - zero))}
            rx={2}
            className={b < 0 ? 'chart-bar chart-bar-negative' : 'chart-bar'}
          >
            <title>{`${points[i].fecha}: balance ${b} ml`}</title>
          </rect>
        ))}
        <path d={path} className="chart-line" />
        {weights.map((w, i) => w !== null && (
          <circle key={`w-${points[i].fecha}`} cx={x(i)} cy={yW(w)} r={3} className="chart-dot">
            <title>{`${points[i].fecha}: ${w} kg`}</title>
          </circle>
        ))}
        <text x={pad.left - 8} y={pad.top + 4} className="chart-axis" textAnchor="end">{wMax} kg</text>
        <text x={pad.left - 8} y={pad.top + innerH} className="chart-axis" textAnchor="end">{wMin} kg</text>
        <text x={width - pad.right + 8} y={pad.top + 4} className="chart-axis">+{bAbs} ml</text>
        <text x={width - pad.right + 8} y={pad.top + innerH} className="chart-axis">−{bAbs} ml</text>
        {points.map((p, i) => i % labelEvery === 0 && (
          <text key={`l-${p.fecha}`} x={x(i)} y={height - 6} className="chart-axis" textAnchor="middle">
            {p.fecha.slice(8, 10)}/{p.fecha.slice(5, 7)}
          </text>
        ))}
      </svg>
      <figcaption className="chart-legend">
        <span><i className="legend-line" /> Peso (kg)</span>
        <span><i className="legend-bar" /> Balance del día (ml)</span>
        <span><i className="legend-bar legend-negative" /> Balance negativo</span>
      </figcaption>
    </figure>
  )
}
