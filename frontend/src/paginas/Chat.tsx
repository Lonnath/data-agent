// Chat page: conversation list on the left and the conversation on the right.
// Routes: "/" = new conversation (not in the database yet) · "/c/:id" = saved conversation.
//
// Pattern used: the conversation panel is "reset" by changing its `key`. That way its state
// (turns, text…) starts from scratch when another conversation is opened, with no effects copying state.

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { api, preguntar } from '../api/cliente'
import type { Conversacion } from '../api/tipos'
import {
  aplicarEvento,
  nuevoTurnoAsistente,
  turnosDesdeMensajes,
  type Turno as TipoTurno,
  type TurnoAsistente,
} from '../chat/turnos'
import { ejemplosDe } from '../chat/ejemplos'
import { ElegirDataset } from '../componentes/ElegirDataset'
import { ListaConversaciones } from '../componentes/ListaConversaciones'
import { Turno } from '../componentes/Turno'

export function Chat() {
  const { id } = useParams()
  const convId = id ? Number(id) : null
  const navegar = useNavigate()
  const ubicacion = useLocation()

  // Conversation created from the current panel: its URL changes, but the panel is NOT reset
  // (its turns, with results and charts, are already on screen and the streaming continues).
  const [creada, setCreada] = useState<number | null>(null)
  const [vista, setVista] = useState({ convId, clave: 0 })
  if (vista.convId !== convId) {
    // State adjustment during render (the pattern React recommends instead of an effect).
    const propia = convId !== null && convId === creada
    setVista({ convId, clave: propia ? vista.clave : vista.clave + 1 })
    if (!propia && creada !== null) setCreada(null) // when going back to it, it will be loaded from the database
  }

  const cargar = convId !== null && convId !== creada
  const conversacion = useQuery({
    queryKey: ['conversacion', convId],
    queryFn: () => api.conversacion(convId!),
    enabled: cargar,
    gcTime: 0, // it is fetched again when reopened: always with the latest messages
  })

  let panel
  if (!cargar) {
    panel = (
      <PanelConversacion
        key={vista.clave}
        inicial={null}
        datasetInicial={(ubicacion.state as { dataset?: string } | null)?.dataset ?? null}
        alCrear={(nueva) => {
          setCreada(nueva)
          navegar(`/c/${nueva}`)
        }}
        idCreada={creada}
      />
    )
  } else if (conversacion.error) {
    panel = <p className="error">{conversacion.error.message}</p>
  } else if (!conversacion.data) {
    panel = <p className="tenue">Abriendo la conversación…</p>
  } else {
    panel = (
      <PanelConversacion key={vista.clave} inicial={conversacion.data} datasetInicial={null} alCrear={() => {}} idCreada={null} />
    )
  }

  return (
    <div className="chat">
      <aside className="lateral">
        <button className="boton primario" onClick={() => navegar('/')}>
          Nueva pregunta
        </button>
        <p className="rotulo">Conversaciones</p>
        <ListaConversaciones actual={convId} alEliminarActual={() => navegar('/', { replace: true })} />
      </aside>
      {panel}
    </div>
  )
}

interface PropsPanel {
  inicial: Conversacion | null // null = new conversation
  datasetInicial: string | null // e.g. when coming from "Preguntar sobre…" on the Schema page
  alCrear: (id: number) => void
  idCreada: number | null
}

function PanelConversacion({ inicial, datasetInicial, alCrear, idCreada }: PropsPanel) {
  const qc = useQueryClient()
  const datasets = useQuery({ queryKey: ['datasets'], queryFn: api.datasets })

  const [idConv, setIdConv] = useState<number | null>(inicial?.id ?? idCreada)
  const [titulo, setTitulo] = useState(inicial?.titulo ?? null)
  const [turnos, setTurnos] = useState<TipoTurno[]>(() => turnosDesdeMensajes(inicial?.mensajes ?? []))
  const [dataset, setDataset] = useState<string | null>(inicial ? inicial.dataset : datasetInicial)
  const [texto, setTexto] = useState('')
  const [ocupado, setOcupado] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const control = useRef<AbortController | null>(null) // to stop the streaming
  const final = useRef<HTMLDivElement>(null)

  // On unmount: stop the streaming. An effect can only return its cleanup function.
  useEffect(() => () => control.current?.abort(), [])
  // Follow the end of the conversation. With braces: scrollIntoView() returns a Promise in
  // recent browsers, and if the effect returned it React would treat it as the cleanup.
  useEffect(() => {
    final.current?.scrollIntoView({ block: 'end' })
  }, [turnos])

  async function enviar(pregunta: string) {
    const limpia = pregunta.trim()
    if (!limpia || ocupado) return
    setOcupado(true)
    setError(null)
    setTexto('')

    let id = idConv
    if (id === null) {
      try {
        // The conversation is created with the first question, which serves as its title.
        const c = await api.crearConversacion(limpia.slice(0, 80), dataset ?? undefined)
        id = c.id
        setIdConv(c.id)
        setTitulo(c.titulo)
        alCrear(c.id)
      } catch (e) {
        setError((e as Error).message)
        setOcupado(false)
        return
      }
    }

    const idTurno = `t${Date.now()}`
    setTurnos((ts) => [...ts, { rol: 'usuario', id: `${idTurno}u`, texto: limpia }, nuevoTurnoAsistente(idTurno)])
    const actualizar = (cambio: (t: TurnoAsistente) => TurnoAsistente) =>
      setTurnos((ts) => ts.map((t) => (t.id === idTurno && t.rol === 'asistente' ? cambio(t) : t)))

    const ctrl = new AbortController()
    control.current = ctrl
    try {
      await preguntar(
        id,
        limpia,
        (evento) => {
          actualizar((t) => aplicarEvento(t, evento))
          if (evento.tipo === 'dataset') setDataset(evento.datos.dataset)
        },
        ctrl.signal,
      )
    } catch (e) {
      const mensaje = ctrl.signal.aborted ? 'Respuesta detenida.' : (e as Error).message
      actualizar((t) => ({ ...t, aviso: { tipo: 'error', mensaje } }))
    } finally {
      actualizar((t) => ({ ...t, estado: null, terminado: true }))
      if (control.current === ctrl) control.current = null
      setOcupado(false)
      // The list (inferred dataset) and the audit log changed: React Query refetches them.
      void qc.invalidateQueries({ queryKey: ['conversaciones'] })
      void qc.invalidateQueries({ queryKey: ['auditoria'] })
    }
  }

  const borrador = idConv === null && turnos.length === 0

  // Conversation created but without a dataset: the agent could not infer it and asked for clarification.
  // The picker is shown instead of forcing a text reply.
  const [cambiando, setCambiando] = useState(false)
  const sinDataset = idConv !== null && dataset === null
  // Question left unanswered for lack of a dataset. It is only repeated if the agent asked
  // to clarify the dataset ("aclaracion" notice) or if it comes from the history (unknown outcome). If it was
  // small talk ("hola", "gracias") it already got its answer: repeating it makes no sense.
  const ultimoAsistente = [...turnos].reverse().find((t) => t.rol === 'asistente')
  const quedoPendiente =
    ultimoAsistente?.rol === 'asistente' &&
    (ultimoAsistente.aviso?.tipo === 'aclaracion' || ultimoAsistente.historico)
  const ultimaPregunta = quedoPendiente
    ? ([...turnos].reverse().find((t) => t.rol === 'usuario')?.texto ?? null)
    : null

  async function elegirDataset(nombre: string) {
    if (idConv === null) return
    try {
      await api.cambiarDataset(idConv, nombre)
    } catch (e) {
      setError((e as Error).message)
      return
    }
    const repetir = sinDataset ? ultimaPregunta : null // it was left unanswered: asked again
    setDataset(nombre)
    setCambiando(false)
    setError(null)
    const d = datasets.data?.find((x) => x.nombre === nombre)
    // Local turn that records the change (shows "Conjunto de datos: …").
    setTurnos((ts) => [
      ...ts,
      { ...nuevoTurnoAsistente(`d${Date.now()}`), estado: null, terminado: true, dataset: { nombre, descripcion: d?.descripcion ?? null } },
    ])
    void qc.invalidateQueries({ queryKey: ['conversaciones'] })
    if (repetir) void enviar(repetir)
  }

  return (
    <section className="conversacion">
      <div className="hilo">
        {borrador ? (
          <div className="bienvenida">
            {datasets.data && (
              <p className="antetitulo">
                {datasets.data.length} conjuntos de datos ·{' '}
                {datasets.data.reduce((n, d) => n + d.n_tablas, 0)} tablas · solo lectura
              </p>
            )}
            <h1>
              Pregunta como se lo preguntarías <em>a un colega</em>.
            </h1>
            <p>
              Escribe en español y respondo con la cifra, una gráfica si ayuda y una explicación
              corta. Yo elijo de qué conjunto de datos sacarlo; nunca modifico nada. Si prefieres,
              escribe directamente un <code>SELECT</code>.
            </p>
            <label className="fila-controles" style={{ margin: 0 }}>
              <span className="tenue">Buscar en</span>
              <select className="campo" value={dataset ?? ''} onChange={(e) => setDataset(e.target.value || null)}>
                <option value="">el conjunto que mejor encaje</option>
                {datasets.data?.map((d) => (
                  <option key={d.nombre} value={d.nombre}>
                    {d.nombre} ({d.n_tablas} tablas)
                  </option>
                ))}
              </select>
            </label>
            <h2>Para empezar, prueba con una de estas</h2>
            <ol className="ejemplos">
              {ejemplosDe(dataset).map((e) => (
                <li key={e.texto}>
                  <button onClick={() => enviar(e.texto)} disabled={ocupado}>
                    {e.texto}
                    {!dataset && <span className="de">{e.dataset}</span>}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        ) : (
          <>
            <h2 className="titulo-conversacion">
              {titulo ?? 'Conversación'}{' '}
              {dataset ? (
                <span className="etiqueta-dataset">{dataset}</span>
              ) : (
                <span className="etiqueta-dataset pendiente">sin conjunto de datos</span>
              )}
              {dataset && !cambiando && (
                <button className="boton chico" disabled={ocupado} onClick={() => setCambiando(true)}>
                  Cambiar
                </button>
              )}
            </h2>
            {turnos.map((t) => (
              <Turno key={t.id} turno={t} alPreguntar={enviar} ocupado={ocupado} />
            ))}
            {((sinDataset && !ocupado) || cambiando) && datasets.data && (
              <ElegirDataset
                datasets={datasets.data}
                actual={dataset}
                pendiente={sinDataset ? ultimaPregunta : null}
                ocupado={ocupado}
                alElegir={(d) => void elegirDataset(d)}
                alCancelar={cambiando ? () => setCambiando(false) : undefined}
              />
            )}
          </>
        )}
        {error && <p className="error">{error}</p>}
        <div ref={final} />
      </div>

      <form
        className="compositor"
        onSubmit={(e) => {
          e.preventDefault()
          void enviar(texto)
        }}
      >
        <textarea
          value={texto}
          rows={1}
          placeholder={borrador ? 'Por ejemplo: ¿qué país compra más?' : 'Sigue preguntando: «¿y por mes?», «solo los 5 primeros»…'}
          aria-describedby="ayuda-teclado"
          onChange={(e) => setTexto(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              void enviar(texto)
            }
          }}
          maxLength={2000}
          aria-label="Pregunta"
        />
        {ocupado ? (
          <button type="button" className="boton" onClick={() => control.current?.abort()}>
            Detener
          </button>
        ) : (
          <button type="submit" className="boton primario" disabled={!texto.trim()}>
            Enviar
          </button>
        )}
      </form>
      <p id="ayuda-teclado" className="ayuda-teclado">
        Enter envía · Mayús+Enter, nueva línea
      </p>
    </section>
  )
}
