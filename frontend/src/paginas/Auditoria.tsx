// Audit: every question that reached the agent and what happened to it. The generated SQL is
// stored in the database (auditoria_consulta table) but the API does not expose it.
// Filtering happens in the browser over the last N entries (GET /api/auditoria).

import { useQuery } from '@tanstack/react-query'
import { Fragment, useMemo, useState } from 'react'
import { Link } from 'react-router'
import { api } from '../api/cliente'
import type { EntradaAuditoria } from '../api/tipos'
import { formatear, formatearFecha } from '../util/formato'

type Estado = EntradaAuditoria['estado']

// Color + icon + text: status is never conveyed by color alone.
const ESTADOS: Record<Estado, { icono: string; texto: string }> = {
  ejecutada: { icono: '✓', texto: 'Ejecutada' },
  rechazada: { icono: '!', texto: 'Rechazada' },
  error: { icono: '×', texto: 'Error' },
  sin_sql: { icono: '?', texto: 'Sin consulta' }, // clarification or out of scope
}

function Insignia({ estado }: { estado: Estado }) {
  return (
    <span className={`estado-badge ${estado}`}>
      <span aria-hidden>{ESTADOS[estado].icono}</span> {ESTADOS[estado].texto}
    </span>
  )
}

export function Auditoria() {
  const [limite, setLimite] = useState(100)
  const [estado, setEstado] = useState<Estado | null>(null)
  const [dataset, setDataset] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const [abierta, setAbierta] = useState<number | null>(null)

  const consulta = useQuery({ queryKey: ['auditoria', limite], queryFn: () => api.auditoria(limite) })
  const entradas = useMemo(() => consulta.data ?? [], [consulta.data])

  const conteo = useMemo(() => {
    const c: Record<Estado, number> = { ejecutada: 0, rechazada: 0, error: 0, sin_sql: 0 }
    for (const e of entradas) c[e.estado]++
    return c
  }, [entradas])
  const datasets = [...new Set(entradas.map((e) => e.dataset).filter((d): d is string => !!d))].sort()

  const filtradas = entradas.filter(
    (e) =>
      (!estado || e.estado === estado) &&
      (!dataset || e.dataset === dataset) &&
      (!busqueda || e.pregunta.toLowerCase().includes(busqueda.toLowerCase())),
  )

  return (
    <div className="pagina">
      <div className="fila-controles" style={{ justifyContent: 'space-between' }}>
        <h1 style={{ margin: 0 }}>Auditoría</h1>
        <button className="boton" onClick={() => consulta.refetch()} disabled={consulta.isFetching}>
          {consulta.isFetching ? 'Actualizando…' : 'Actualizar'}
        </button>
      </div>
      <p className="entradilla">
        Cada pregunta que me hicieron y qué pasó con ella. Toca una fila para ver el motivo.
      </p>

      <div className="resumen">
        {(Object.keys(ESTADOS) as Estado[]).map((e) => (
          <button
            key={e}
            className={`tarjeta chip ${estado === e ? 'activo' : ''}`}
            style={{ borderRadius: 'var(--radio)' }}
            onClick={() => setEstado(estado === e ? null : e)}
            aria-pressed={estado === e}
          >
            <Insignia estado={e} />
            <div className="valor numeros">{formatear(conteo[e])}</div>
          </button>
        ))}
      </div>

      <div className="fila-controles">
        <input
          className="campo"
          placeholder="Buscar en las preguntas…"
          value={busqueda}
          onChange={(e) => setBusqueda(e.target.value)}
        />
        <select className="campo" value={dataset} onChange={(e) => setDataset(e.target.value)}>
          <option value="">Todos los datasets</option>
          {datasets.map((d) => (
            <option key={d}>{d}</option>
          ))}
        </select>
        <select className="campo" value={limite} onChange={(e) => setLimite(Number(e.target.value))}>
          {[50, 100, 250, 500].map((n) => (
            <option key={n} value={n}>
              Últimas {n}
            </option>
          ))}
        </select>
        <span className="tenue">{filtradas.length} entradas</span>
      </div>

      {consulta.isPending && <p>Cargando…</p>}
      {consulta.error && <p className="error">{consulta.error.message}</p>}
      {consulta.data && entradas.length === 0 && (
        <p className="tenue">Todavía no hay nada que auditar: las preguntas aparecen aquí apenas se hacen.</p>
      )}
      {entradas.length > 0 && filtradas.length === 0 && (
        <p className="tenue">Ninguna pregunta coincide con esos filtros.</p>
      )}

      {filtradas.length > 0 && (
        <div className="tarjeta" style={{ padding: 0, overflow: 'auto' }}>
          <table className="tabla">
            <thead>
              <tr>
                <th>Fecha</th>
                <th>Estado</th>
                <th>Dataset</th>
                <th>Pregunta</th>
                <th className="num">Filas</th>
                <th className="num">ms</th>
              </tr>
            </thead>
            <tbody>
              {filtradas.map((e, i) => (
                <Fragment key={i}>
                  <tr className="clic" onClick={() => setAbierta(abierta === i ? null : i)} aria-expanded={abierta === i}>
                    <td>{formatearFecha(e.creada_en)}</td>
                    <td><Insignia estado={e.estado} /></td>
                    <td>{e.dataset ?? '—'}</td>
                    <td className="pregunta">{e.pregunta}</td>
                    <td className="num">{formatear(e.filas)}</td>
                    <td className="num">{formatear(e.duracion_ms)}</td>
                  </tr>
                  {abierta === i && (
                    <tr className="detalle">
                      <td colSpan={6}>
                        <p>
                          <strong>Motivo:</strong> {e.motivo ?? 'Ninguno: la consulta se ejecutó sin problemas.'}
                        </p>
                        {e.conversacion_id && (
                          <p>
                            <Link to={`/c/${e.conversacion_id}`}>Abrir la conversación</Link>
                          </p>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
