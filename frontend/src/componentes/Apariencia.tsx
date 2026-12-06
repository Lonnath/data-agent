// "Appearance" button in the top bar and its panel: light/dark/system mode and theme color.
//
// The full color range can be picked in three ways that stay in sync:
//   1. Preset colors (shortcuts).
//   2. The browser's native picker (<input type="color">): any color.
//   3. Hue (the full wheel, 0–360°) and intensity sliders.
// Only the hue and intensity of the choice are stored; lightness is set by CSS according to the
// mode, so text is always readable (see tema/color.ts).

import { useEffect, useRef, useState, type CSSProperties } from 'react'
import {
  cambiarApariencia,
  PREDETERMINADA,
  useApariencia,
  type Modo,
} from '../tema/apariencia'
import { hexAOklch, oklchAHex } from '../tema/color'

const MODOS: { valor: Modo; texto: string; icono: string }[] = [
  { valor: 'claro', texto: 'Claro', icono: '☀' },
  { valor: 'oscuro', texto: 'Oscuro', icono: '☾' },
  { valor: 'sistema', texto: 'Sistema', icono: '◐' },
]

const PREDEFINIDOS = [
  { nombre: 'Rojo', matiz: 25 },
  { nombre: 'Naranja', matiz: 50 },
  { nombre: 'Ámbar', matiz: 80 },
  { nombre: 'Lima', matiz: 125 },
  { nombre: 'Verde', matiz: 150 },
  { nombre: 'Turquesa', matiz: 180 },
  { nombre: 'Cian', matiz: 215 },
  { nombre: 'Azul', matiz: 255 },
  { nombre: 'Índigo', matiz: 280 },
  { nombre: 'Violeta', matiz: 305 },
  { nombre: 'Magenta', matiz: 335 },
  { nombre: 'Rosa', matiz: 0 },
]

const CROMA_BASE = 0.13 // chroma at 100 % intensity (same as --c in index.css)

export function Apariencia() {
  const ap = useApariencia()
  const [abierto, setAbierto] = useState(false)
  const caja = useRef<HTMLDivElement>(null)

  // Close with Escape or by clicking outside. Only listened to while the panel is open.
  useEffect(() => {
    if (!abierto) return
    const alTeclear = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setAbierto(false)
    }
    const alPulsar = (e: PointerEvent) => {
      if (!caja.current?.contains(e.target as Node)) setAbierto(false)
    }
    document.addEventListener('keydown', alTeclear)
    document.addEventListener('pointerdown', alPulsar)
    return () => {
      document.removeEventListener('keydown', alTeclear)
      document.removeEventListener('pointerdown', alPulsar)
    }
  }, [abierto])

  const hex = oklchAHex({ l: 0.6, c: (CROMA_BASE * ap.intensidad) / 100, h: ap.matiz })

  function desdeHex(valor: string) {
    const { c, h } = hexAOklch(valor)
    // A gray has no hue: the current one is kept and only the intensity goes down.
    cambiarApariencia({
      matiz: c < 0.015 ? ap.matiz : Math.round(h),
      intensidad: Math.min(150, Math.round((c / CROMA_BASE) * 100)),
    })
  }

  return (
    <div className="apariencia" ref={caja}>
      <button
        className="boton boton-apariencia"
        aria-expanded={abierto}
        aria-haspopup="dialog"
        onClick={() => setAbierto(!abierto)}
      >
        <span className="muestra-tema" aria-hidden />
        Apariencia
      </button>

      {abierto && (
        <div className="panel-apariencia" role="dialog" aria-label="Apariencia">
          <h2>Modo</h2>
          <div className="segmentado" role="group" aria-label="Modo de color">
            {MODOS.map((m) => (
              <button
                key={m.valor}
                aria-pressed={ap.modo === m.valor}
                className={ap.modo === m.valor ? 'activo' : ''}
                onClick={() => cambiarApariencia({ modo: m.valor })}
              >
                <span aria-hidden>{m.icono}</span> {m.texto}
              </button>
            ))}
          </div>
          {ap.modo === 'sistema' && (
            <p className="tenue nota">Ahora: {ap.oscuro ? 'oscuro' : 'claro'} (según tu sistema)</p>
          )}

          <h2>Color</h2>
          <div className="predefinidos">
            {PREDEFINIDOS.map((p) => (
              <button
                key={p.nombre}
                title={p.nombre}
                aria-label={`Color ${p.nombre}`}
                aria-pressed={ap.matiz === p.matiz}
                className={ap.matiz === p.matiz ? 'activo' : ''}
                style={{ '--m': p.matiz } as CSSProperties}
                onClick={() => cambiarApariencia({ matiz: p.matiz, intensidad: Math.max(ap.intensidad, 60) })}
              />
            ))}
          </div>

          <label className="fila-color">
            <input type="color" value={hex} onChange={(e) => desdeHex(e.target.value)} />
            <span>
              Cualquier color
              <span className="tenue numeros"> · {hex.toUpperCase()}</span>
            </span>
          </label>

          <label className="deslizador">
            <span>
              Matiz <span className="tenue numeros">{ap.matiz}°</span>
            </span>
            <input
              type="range"
              className="pista-matiz"
              min={0}
              max={359}
              value={ap.matiz}
              onChange={(e) => cambiarApariencia({ matiz: Number(e.target.value) })}
            />
          </label>

          <label className="deslizador">
            <span>
              Intensidad <span className="tenue numeros">{ap.intensidad} %</span>
            </span>
            <input
              type="range"
              className="pista-intensidad"
              min={0}
              max={150}
              step={5}
              value={ap.intensidad}
              onChange={(e) => cambiarApariencia({ intensidad: Number(e.target.value) })}
            />
          </label>

          <div className="vista-previa" aria-hidden>
            <span className="boton primario">Botón</span>
            <span className="chip activo">Chip</span>
            <span className="texto-degradado">Acento</span>
          </div>

          <button
            className="boton chico"
            onClick={() => cambiarApariencia({ matiz: PREDETERMINADA.matiz, intensidad: PREDETERMINADA.intensidad })}
          >
            Restablecer color
          </button>
        </div>
      )}
    </div>
  )
}
