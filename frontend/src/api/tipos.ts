// Types mirroring the API DTOs (src/consulta/adaptadores/entrada/http/esquemas.py).
// The API does not expose the generated SQL: there is no `sql` event and no `sql` fields.

export interface Salud {
  status: string
  modelo: string // 'local' (rules, no AI) | 'gemini'
}

export interface Mensaje {
  rol: 'usuario' | 'asistente'
  contenido: string
  creado_en: string | null
}

export interface Conversacion {
  id: number
  titulo: string
  creada_en: string
  dataset: string | null // null until the agent infers it from the first question
  mensajes: Mensaje[]
}

export interface Dataset {
  nombre: string
  descripcion: string | null
  n_tablas: number
}

export interface Columna {
  nombre: string
  tipo: string
  nulable: boolean
}

export interface Tabla {
  nombre: string
  descripcion: string | null
  columnas: Columna[]
  claves_foraneas: { columnas: string[]; tabla_destino: string; columnas_destino: string[] }[]
}

export interface Esquema {
  dataset: string
  tablas: Tabla[]
}

export interface EntradaAuditoria {
  pregunta: string
  estado: 'ejecutada' | 'rechazada' | 'error' | 'sin_sql'
  conversacion_id: number | null
  dataset: string | null
  motivo: string | null
  filas: number | null
  duracion_ms: number | null
  creada_en: string | null
}

export type Visualizacion = 'numero' | 'barras' | 'lineas' | 'tabla'

export interface Resultado {
  columnas: string[]
  tipos: string[]
  filas: unknown[][]
  truncado: boolean
  duracion_ms: number
  visualizacion: Visualizacion
}

// SSE events emitted by POST /api/conversaciones/{id}/preguntas
export type EventoPregunta =
  | { tipo: 'estado'; datos: { mensaje: string } }
  | { tipo: 'dataset'; datos: { dataset: string; descripcion: string | null } }
  | { tipo: 'resultado'; datos: Resultado }
  | { tipo: 'texto'; datos: { fragmento: string } }
  | { tipo: 'aclaracion' | 'fuera_de_alcance' | 'rechazo' | 'error'; datos: { mensaje: string } }
  | { tipo: 'sugerencias'; datos: { preguntas: string[] } }
  | { tipo: 'fin'; datos: Record<string, never> }
