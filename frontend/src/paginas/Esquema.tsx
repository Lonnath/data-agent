// Schema explorer: picks a dataset and shows its tables, columns and relationships.
// It is the same thing the agent hands to the model as context.

import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { api } from '../api/cliente'

export function Esquema() {
  const navegar = useNavigate()
  const datasets = useQuery({ queryKey: ['datasets'], queryFn: api.datasets })
  const [elegido, setElegido] = useState<string | null>(null)
  const [filtro, setFiltro] = useState('')
  const actual = elegido ?? datasets.data?.[0]?.nombre ?? null

  // Dependent queries: the schema is not requested until the dataset to show is known.
  const esquema = useQuery({
    queryKey: ['esquema', actual],
    queryFn: () => api.esquema(actual!),
    enabled: actual !== null,
  })

  if (datasets.isPending) return <p>Cargando…</p>
  if (datasets.error) return <p className="error">{datasets.error.message}</p>
  if (datasets.data.length === 0)
    return <p>No hay conjuntos de datos cargados. Se cargan con <code>db/datasets/cargar.py</code>.</p>

  const info = datasets.data.find((d) => d.nombre === actual)
  const f = filtro.trim().toLowerCase()
  const tablas = (esquema.data?.tablas ?? []).filter(
    (t) => !f || t.nombre.includes(f) || t.columnas.some((c) => c.nombre.includes(f)),
  )

  return (
    <div className="pagina">
      <h1>Esquema</h1>
      <p className="entradilla">
        Las tablas y columnas que puedo consultar. Es lo mismo que leo antes de responderte: si
        algo no está aquí, no lo puedo saber.
      </p>
      <div className="fila-controles">
        {datasets.data.map((d) => (
          <button
            key={d.nombre}
            className={`chip ${d.nombre === actual ? 'activo' : ''}`}
            onClick={() => setElegido(d.nombre)}
          >
            {d.nombre} · {d.n_tablas} tablas
          </button>
        ))}
      </div>

      {info && (
        <div className="tarjeta fila-controles" style={{ justifyContent: 'space-between' }}>
          <span>{info.descripcion ?? 'Sin descripción.'}</span>
          <button className="boton primario" onClick={() => navegar('/', { state: { dataset: info.nombre } })}>
            Preguntar sobre {info.nombre}
          </button>
        </div>
      )}

      <div className="fila-controles">
        <input
          className="campo"
          placeholder="Filtrar tablas o columnas…"
          value={filtro}
          onChange={(e) => setFiltro(e.target.value)}
        />
        {esquema.data && <span className="tenue">{tablas.length} tablas</span>}
      </div>

      {esquema.isPending && <p>Cargando tablas…</p>}
      {esquema.error && <p className="error">{esquema.error.message}</p>}

      <div className="tablas">
        {tablas.map((t) => (
          <article key={t.nombre} id={`tabla-${t.nombre}`} className="tarjeta">
            <h2>{t.nombre}</h2>
            {t.descripcion && <div className="tenue" style={{ fontSize: '0.85rem' }}>{t.descripcion}</div>}
            <ul className="columnas">
              {t.columnas.map((c) => (
                <li key={c.nombre}>
                  <span>
                    {c.nombre}
                    {!c.nulable && <span className="tenue" title="NOT NULL"> *</span>}
                  </span>
                  <span className="tipo">{c.tipo}</span>
                </li>
              ))}
            </ul>
            {t.claves_foraneas.length > 0 && (
              <div className="fk">
                {t.claves_foraneas.map((fk) => (
                  <div key={fk.columnas.join()}>
                    {fk.columnas.join(', ')} →{' '}
                    {/* Anchor to the target table's card (highlighted with :target) */}
                    <a href={`#tabla-${fk.tabla_destino}`}>
                      {fk.tabla_destino}({fk.columnas_destino.join(', ')})
                    </a>
                  </div>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>
    </div>
  )
}
