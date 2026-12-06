import type {
  Conversacion,
  Dataset,
  EntradaAuditoria,
  Esquema,
  EventoPregunta,
  Salud,
} from './tipos'

const BASE = '/api'

async function pedir<T>(ruta: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${BASE}${ruta}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!r.ok) {
    const cuerpo = await r.json().catch(() => ({}))
    throw new Error(cuerpo.detail ?? `Error ${r.status}`)
  }
  if (r.status === 204) return undefined as T // 204 No Content: response without a body
  return r.json() as Promise<T>
}

export const api = {
  salud: () => pedir<Salud>('/salud'),
  datasets: () => pedir<Dataset[]>('/datasets'),
  esquema: (dataset: string) =>
    pedir<Esquema>(`/datasets/${encodeURIComponent(dataset)}/esquema`),
  conversaciones: () => pedir<Conversacion[]>('/conversaciones'),
  conversacion: (id: number) => pedir<Conversacion>(`/conversaciones/${id}`),
  // Without `dataset`, the agent infers it from the first question.
  crearConversacion: (titulo?: string, dataset?: string) =>
    pedir<Conversacion>('/conversaciones', {
      method: 'POST',
      body: JSON.stringify({ titulo, dataset }),
    }),
  // Sets or changes the dataset (when the agent could not infer it or the user wants another one).
  cambiarDataset: (id: number, dataset: string) =>
    pedir<Conversacion>(`/conversaciones/${id}`, {
      method: 'PATCH',
      body: JSON.stringify({ dataset }),
    }),
  // Deletes the conversation and its messages; the audit log is kept without a link.
  eliminarConversacion: (id: number) => pedir<void>(`/conversaciones/${id}`, { method: 'DELETE' }),
  auditoria: (limite = 50) => pedir<EntradaAuditoria[]>(`/auditoria?limite=${limite}`),
}

/**
 * Sends a question and delivers each SSE event as it arrives.
 * Uses fetch + ReadableStream (EventSource does not support POST).
 *
 * Example:
 *   await preguntar(id, '¿Cuántos clientes hay?', (e) => { if (e.tipo === 'texto') ... }, señal)
 */
export async function preguntar(
  conversacionId: number,
  texto: string,
  alEvento: (evento: EventoPregunta) => void,
  senal?: AbortSignal,
): Promise<void> {
  const r = await fetch(`${BASE}/conversaciones/${conversacionId}/preguntas`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify({ texto }),
    signal: senal,
  })
  if (!r.ok || !r.body) {
    const cuerpo = await r.json().catch(() => ({}))
    throw new Error(cuerpo.detail ?? `Error ${r.status}`)
  }

  const lector = r.body.pipeThrough(new TextDecoderStream()).getReader()
  let pendiente = ''
  for (;;) {
    const { value, done } = await lector.read()
    if (done) break
    pendiente += value.replace(/\r\n/g, '\n')
    let corte: number
    while ((corte = pendiente.indexOf('\n\n')) >= 0) {
      const bloque = pendiente.slice(0, corte)
      pendiente = pendiente.slice(corte + 2)
      const evento = parsearBloque(bloque)
      if (evento) alEvento(evento)
    }
  }
}

function parsearBloque(bloque: string): EventoPregunta | null {
  let tipo = ''
  const datos: string[] = []
  for (const linea of bloque.split('\n')) {
    if (linea.startsWith('event:')) tipo = linea.slice(6).trim()
    else if (linea.startsWith('data:')) datos.push(linea.slice(5).trimStart())
  }
  if (!tipo) return null // keep-alive comments / pings
  return { tipo, datos: datos.length ? JSON.parse(datos.join('\n')) : {} } as EventoPregunta
}
