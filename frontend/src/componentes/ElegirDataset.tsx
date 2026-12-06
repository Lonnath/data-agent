// Dataset picker inside an existing conversation. It appears:
//   - when the agent could not infer the dataset (the conversation was left without one), and
//   - when the user clicks "Cambiar" next to the current dataset.
// Without it, the only way out was replying with text and hoping the model understood.

import type { Dataset } from '../api/tipos'

interface Props {
  datasets: Dataset[]
  actual: string | null
  pendiente: string | null // question left unanswered: it will be asked again after choosing
  ocupado: boolean
  alElegir: (dataset: string) => void
  alCancelar?: () => void // only when changing (if the dataset is missing, one must be chosen)
}

export function ElegirDataset({ datasets, actual, pendiente, ocupado, alElegir, alCancelar }: Props) {
  return (
    <div className="elegir-dataset" role="group" aria-label="Elegir conjunto de datos">
      <div className="cabecera-elegir">
        <strong>{actual ? 'Cambiar el conjunto de datos' : 'Elige el conjunto de datos'}</strong>
        {alCancelar && (
          <button className="boton chico" onClick={alCancelar}>
            Cancelar
          </button>
        )}
      </div>
      {pendiente && (
        <p className="tenue">
          Al elegir, respondo de nuevo a: <em>«{pendiente}»</em>
        </p>
      )}
      <div className="opciones-dataset">
        {datasets.map((d) => (
          <button
            key={d.nombre}
            className={`opcion-dataset${d.nombre === actual ? ' activo' : ''}`}
            disabled={ocupado || d.nombre === actual}
            onClick={() => alElegir(d.nombre)}
          >
            <span className="nombre">{d.nombre}</span>
            <span className="descripcion">{d.descripcion ?? `${d.n_tablas} tablas`}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
