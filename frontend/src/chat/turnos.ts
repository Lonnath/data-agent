// On-screen conversation state and how it changes with each SSE event.
// `aplicarEvento` is a pure function (like a reducer): it takes the turn and an event and
// returns a NEW turn. React detects the change because it is a different object.

import type { EventoPregunta, Mensaje, Resultado } from '../api/tipos'

export type TipoAviso = 'aclaracion' | 'fuera_de_alcance' | 'rechazo' | 'error'

export interface TurnoUsuario {
  rol: 'usuario'
  id: string
  texto: string
}

export interface TurnoAsistente {
  rol: 'asistente'
  id: string
  estado: string | null // "Generando la consulta"… while processing
  dataset: { nombre: string; descripcion: string | null } | null
  resultado: Resultado | null
  texto: string // explanation (concatenated chunk by chunk)
  aviso: { tipo: TipoAviso; mensaje: string } | null
  sugerencias: string[]
  terminado: boolean
  historico: boolean // comes from the database: only the text is stored, not the result
}

export type Turno = TurnoUsuario | TurnoAsistente

export function nuevoTurnoAsistente(id: string): TurnoAsistente {
  return {
    rol: 'asistente',
    id,
    estado: 'Enviando la pregunta',
    dataset: null,
    resultado: null,
    texto: '',
    aviso: null,
    sugerencias: [],
    terminado: false,
    historico: false,
  }
}

export function aplicarEvento(t: TurnoAsistente, e: EventoPregunta): TurnoAsistente {
  switch (e.tipo) {
    case 'estado':
      return { ...t, estado: e.datos.mensaje }
    case 'dataset':
      return { ...t, dataset: { nombre: e.datos.dataset, descripcion: e.datos.descripcion } }
    case 'resultado':
      return { ...t, resultado: e.datos, estado: 'Redactando la explicación' }
    case 'texto':
      return { ...t, texto: t.texto + e.datos.fragmento, estado: null }
    case 'aclaracion':
    case 'fuera_de_alcance':
    case 'rechazo':
    case 'error':
      return { ...t, aviso: { tipo: e.tipo, mensaje: e.datos.mensaje } }
    case 'sugerencias':
      return { ...t, sugerencias: e.datos.preguntas }
    case 'fin':
      return { ...t, estado: null, terminado: true }
  }
}

/** Converts the messages stored in the database into turns for display. */
export function turnosDesdeMensajes(mensajes: Mensaje[]): Turno[] {
  return mensajes.map((m, i): Turno => {
    const id = `h${i}`
    if (m.rol === 'usuario') return { rol: 'usuario', id, texto: m.contenido }
    return { ...nuevoTurnoAsistente(id), estado: null, texto: m.contenido, terminado: true, historico: true }
  })
}
