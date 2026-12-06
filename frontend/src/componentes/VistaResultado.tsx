// Shows a result using the visualization suggested by the backend (dominio/visualizacion.py):
// big number, bars, lines or table. It can always be switched to the table view.

import { useId, useMemo, useState, type CSSProperties } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import type { Resultado } from '../api/tipos'
import { useApariencia } from '../tema/apariencia'
import { esNumero, etiquetaPeriodo, formatear } from '../util/formato'

const MAX_SERIES = 4 // more series than validated colors → the table is shown

// Recharts draws SVG with colors in attributes, where var(--x) does not work. The CSS tokens
// are read and resolved to a final color with a probe element (the theme tokens contain
// calc() and var(), which an SVG attribute does not understand).
let prueba: HTMLElement | null = null
function resolver(token: string) {
  if (!prueba) {
    prueba = document.createElement('span')
    prueba.style.display = 'none'
    document.body.append(prueba)
  }
  prueba.style.color = `var(${token})`
  return getComputedStyle(prueba).color
}

// `_tema` only identifies the current appearance (for useMemo): values are read from CSS.
function leerColores(_tema: string) {
  return {
    // Several series: fixed categorical palette, validated for color blindness. The color identifies
    // each series, so it does NOT change with the theme.
    series: [1, 2, 3, 4].map((i) => resolver(`--serie-${i}`)),
    // A single series: the theme color (index.css defines --grad-a and --grad-b equal, solid).
    degradado: [resolver('--grad-a'), resolver('--grad-b')],
    texto: resolver('--texto-2'),
    rejilla: resolver('--rejilla'),
    eje: resolver('--eje'),
    superficie: resolver('--superficie-solida'),
  }
}

// Re-read when the appearance changes (mode, hue or intensity).
function useColores() {
  const ap = useApariencia()
  const clave = `${ap.oscuro}-${ap.matiz}-${ap.intensidad}`
  return useMemo(() => leerColores(clave), [clave])
}

// Valid id inside url(#…): useId may return characters such as «:» or «».
const useIdSvg = () => 'g' + useId().replace(/[^a-zA-Z0-9]/g, '')

function Degradado({ id, colores, usuario }: { id: string; colores: string[]; usuario?: boolean }) {
  return (
    <defs>
      <linearGradient
        id={id}
        x1="0%"
        y1="0"
        x2="100%"
        y2="0"
        // Lines: chart coordinates (a flat line has height 0 and its box is useless).
        gradientUnits={usuario ? 'userSpaceOnUse' : 'objectBoundingBox'}
      >
        <stop offset="0%" stopColor={colores[0]} />
        <stop offset="100%" stopColor={colores[1]} />
      </linearGradient>
    </defs>
  )
}

type Fila = Record<string, unknown>

function aObjetos(r: Resultado): Fila[] {
  return r.filas.map((f) => Object.fromEntries(r.columnas.map((c, i) => [c, f[i]])))
}

interface PropsTooltip {
  active?: boolean
  label?: unknown
  payload?: { name?: unknown; value?: unknown; color?: string }[]
  periodo?: boolean
}

function CajaTooltip({ active, label, payload, periodo }: PropsTooltip) {
  if (!active || !payload?.length) return null
  return (
    <div className="tooltip">
      <strong>{periodo ? etiquetaPeriodo(label) : formatear(label)}</strong>
      {payload.map((p) => (
        <div key={String(p.name)} className="numeros">
          {/* With a gradient, p.color is "url(#…)": the swatch uses the theme color */}
          <span style={{ color: p.color?.startsWith('url(') ? 'var(--acento)' : p.color }}>■</span>{' '}
          {String(p.name)}: {formatear(p.value)}
        </div>
      ))}
    </div>
  )
}

function Leyenda({ series, colores }: { series: string[]; colores: string[] }) {
  if (series.length < 2) return null // a single series: the column title is enough
  return (
    <div className="leyenda">
      {series.map((s, i) => (
        <span key={s} style={{ '--color-serie': colores[i] } as CSSProperties}>
          {s}
        </span>
      ))}
    </div>
  )
}

function Barras({ r }: { r: Resultado }) {
  const c = useColores()
  const id = useIdSvg()
  const [categoria, ...series] = r.columnas
  const datos = aObjetos(r)
  const alto = Math.max(140, datos.length * (series.length * 18 + 12) + 40)
  const relleno = (i: number) => (series.length === 1 ? `url(#${id})` : c.series[i])
  return (
    <>
      <Leyenda series={series} colores={c.series} />
      <ResponsiveContainer width="100%" height={alto}>
        {/* Horizontal bars: long labels (city names, titles) remain readable */}
        <BarChart data={datos} layout="vertical" margin={{ left: 8, right: 24 }} barGap={2}>
          <Degradado id={id} colores={c.degradado} />
          <CartesianGrid horizontal={false} stroke={c.rejilla} />
          <XAxis type="number" tickFormatter={formatear} stroke={c.eje} tick={{ fill: c.texto, fontSize: 12 }} />
          <YAxis
            type="category"
            dataKey={categoria}
            width={150}
            stroke={c.eje}
            tick={{ fill: c.texto, fontSize: 12 }}
            tickFormatter={(v) => (String(v).length > 22 ? `${String(v).slice(0, 21)}…` : String(v))}
          />
          <Tooltip content={<CajaTooltip />} cursor={{ fill: c.rejilla, opacity: 0.4 }} isAnimationActive={false} />
          {/* No entry animation: the report appears already drawn, like a printed one */}
          {series.map((s, i) => (
            <Bar key={s} dataKey={s} name={s} fill={relleno(i)} radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </>
  )
}

function Lineas({ r }: { r: Resultado }) {
  const c = useColores()
  const id = useIdSvg()
  const [periodo, ...series] = r.columnas
  const una = series.length === 1
  return (
    <>
      <Leyenda series={series} colores={c.series} />
      <ResponsiveContainer width="100%" height={280}>
        <LineChart data={aObjetos(r)} margin={{ left: 8, right: 24, top: 8 }}>
          <Degradado id={id} colores={c.degradado} usuario />
          <CartesianGrid vertical={false} stroke={c.rejilla} />
          <XAxis dataKey={periodo} tickFormatter={etiquetaPeriodo} stroke={c.eje} tick={{ fill: c.texto, fontSize: 12 }} minTickGap={24} />
          <YAxis tickFormatter={formatear} stroke={c.eje} tick={{ fill: c.texto, fontSize: 12 }} width={60} />
          <Tooltip content={<CajaTooltip periodo />} cursor={{ stroke: c.eje }} isAnimationActive={false} />
          {series.map((s, i) => (
            <Line
              key={s}
              dataKey={s}
              name={s}
              stroke={una ? `url(#${id})` : c.series[i]}
              strokeWidth={una ? 2.5 : 2}
              dot={false}
              activeDot={{ r: 5, fill: una ? c.degradado[1] : c.series[i], stroke: c.superficie, strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </>
  )
}

export function TablaDatos({ r }: { r: Resultado }) {
  const numericas = r.columnas.map((_, i) => r.filas.some((f) => esNumero(f[i])))
  return (
    <div className="tabla-datos">
      <table>
        <thead>
          <tr>
            {r.columnas.map((c, i) => (
              <th key={c} className={numericas[i] ? 'num' : undefined}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {r.filas.map((f, j) => (
            <tr key={j}>
              {f.map((v, i) => (
                <td key={i} className={numericas[i] ? 'num' : undefined}>{formatear(v)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function VistaResultado({ r }: { r: Resultado }) {
  const grafica = (r.visualizacion === 'barras' || r.visualizacion === 'lineas') && r.columnas.length - 1 <= MAX_SERIES
  const [vista, setVista] = useState<'grafica' | 'tabla'>(grafica ? 'grafica' : 'tabla')

  const meta = (
    <span className="tenue numeros" style={{ fontSize: '0.8rem' }}>
      {formatear(r.filas.length)} {r.filas.length === 1 ? 'fila' : 'filas'}
      {r.truncado && ' (truncado)'} · {formatear(r.duracion_ms)} ms
    </span>
  )

  if (r.visualizacion === 'numero') {
    return (
      <div className="tarjeta resultado">
        <div className="tenue">{r.columnas[0]}</div>
        <div className="numero-grande numeros">{formatear(r.filas[0][0])}</div>
        {meta}
      </div>
    )
  }

  return (
    <div className="tarjeta resultado">
      <div className="cabecera">
        {meta}
        {grafica && (
          <div className="conmutador" role="group" aria-label="Tipo de vista">
            <button className={vista === 'grafica' ? 'activo' : ''} onClick={() => setVista('grafica')}>
              Gráfica
            </button>
            <button className={vista === 'tabla' ? 'activo' : ''} onClick={() => setVista('tabla')}>
              Tabla
            </button>
          </div>
        )}
      </div>
      {r.filas.length === 0 ? (
        <p className="tenue">La consulta funcionó, pero no encontró ninguna fila con esas condiciones.</p>
      ) : vista === 'tabla' ? (
        <TablaDatos r={r} />
      ) : r.visualizacion === 'barras' ? (
        <Barras r={r} />
      ) : (
        <Lineas r={r} />
      )}
    </div>
  )
}
