// A conversation turn: the user's bubble or the assistant's answer with all
// its parts (dataset, status, notice, result, explanation and suggestions). The generated SQL is
// not shown: the API does not send it.

import type { Turno as TipoTurno, TipoAviso } from '../chat/turnos'
import { TextoEnriquecido } from './TextoEnriquecido'
import { VistaResultado } from './VistaResultado'

const AVISOS: Record<TipoAviso, { icono: string; titulo: string }> = {
  aclaracion: { icono: '?', titulo: 'Antes de seguir, una duda' },
  fuera_de_alcance: { icono: 'i', titulo: 'Eso no lo puedo responder con estos datos' },
  rechazo: { icono: '!', titulo: 'No ejecuté esa consulta' },
  error: { icono: '×', titulo: 'Algo falló' },
}

interface Props {
  turno: TipoTurno
  alPreguntar: (texto: string) => void
  ocupado: boolean
}

export function Turno({ turno, alPreguntar, ocupado }: Props) {
  if (turno.rol === 'usuario') return <div className="burbuja-usuario">{turno.texto}</div>

  const t = turno
  const aviso = t.aviso && AVISOS[t.aviso.tipo]
  return (
    <div className="respuesta">
      {t.dataset && (
        <span className="etiqueta-dataset" title={t.dataset.descripcion ?? undefined}>
          datos de {t.dataset.nombre}
        </span>
      )}

      {t.estado && !t.terminado && (
        <div className="estado" role="status">
          <span className="trabajando" aria-hidden>
            <span />
            <span />
            <span />
          </span>{' '}
          {t.estado}
        </div>
      )}

      {t.aviso && aviso && (
        <div className={`aviso ${t.aviso.tipo}`}>
          <span className="icono" aria-hidden>{aviso.icono}</span>
          <div>
            <strong>{aviso.titulo}</strong>
            <div>{t.aviso.mensaje}</div>
          </div>
        </div>
      )}

      {t.resultado && <VistaResultado r={t.resultado} />}

      {t.texto && <TextoEnriquecido texto={t.texto} escribiendo={!t.terminado} />}

      {t.terminado && t.sugerencias.length > 0 && (
        <div className="sugerencias">
          {t.sugerencias.map((s) => (
            <button key={s} className="chip" disabled={ocupado} onClick={() => alPreguntar(s)}>
              {s}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
