// Sidebar list of conversations, with two-step deletion (Eliminar → ¿Seguro?).
//
// Reading server data = useQuery. MODIFYING it = useMutation: it provides `mutate()` to run the
// operation, `isPending` while it runs and callbacks (onSuccess, onError) to react.

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { NavLink } from 'react-router'
import { api } from '../api/cliente'
import { formatearFecha } from '../util/formato'

interface Props {
  actual: number | null // open conversation
  alEliminarActual: () => void // e.g. go back to "/" if the open one is deleted
}

export function ListaConversaciones({ actual, alEliminarActual }: Props) {
  const qc = useQueryClient()
  const conversaciones = useQuery({ queryKey: ['conversaciones'], queryFn: () => api.conversaciones() })
  const [confirmando, setConfirmando] = useState<number | null>(null)

  const eliminar = useMutation({
    mutationFn: api.eliminarConversacion,
    onSuccess: (_, id) => {
      // Remove it from the cache immediately (without waiting to refetch the list)…
      qc.setQueryData(['conversaciones'], (lista: { id: number }[] | undefined) =>
        lista?.filter((c) => c.id !== id),
      )
      qc.removeQueries({ queryKey: ['conversacion', id] })
      // …and mark as stale the data that changed on the server.
      void qc.invalidateQueries({ queryKey: ['conversaciones'] })
      void qc.invalidateQueries({ queryKey: ['auditoria'] }) // loses the link to the conversation
    },
    onSettled: () => setConfirmando(null),
  })

  function confirmar(id: number) {
    // If it is the open one, leave it first: the panel unmounts and stops its streaming.
    if (id === actual) alEliminarActual()
    eliminar.mutate(id)
  }

  return (
    <>
      {conversaciones.error && <p className="error">{conversaciones.error.message}</p>}
      {eliminar.error && <p className="error">No se pudo eliminar: {eliminar.error.message}</p>}
      {conversaciones.data?.length === 0 && (
        <p className="tenue vacio">Todavía no has preguntado nada. Cada conversación queda guardada aquí.</p>
      )}
      <ul>
        {conversaciones.data?.map((c) => (
          <li key={c.id} className={confirmando === c.id ? 'confirmando' : undefined}>
            <NavLink to={`/c/${c.id}`}>
              <span className="titulo">{c.titulo}</span>
              <span className="meta">
                {c.dataset ?? 'sin dataset'} · {formatearFecha(c.creada_en)}
              </span>
            </NavLink>
            {confirmando === c.id ? (
              <div className="confirmar">
                <span>¿Eliminar esta conversación?</span>
                <button
                  className="boton chico peligro"
                  disabled={eliminar.isPending}
                  onClick={() => confirmar(c.id)}
                >
                  {eliminar.isPending ? 'Eliminando…' : 'Eliminar'}
                </button>
                <button className="boton chico" onClick={() => setConfirmando(null)}>
                  Cancelar
                </button>
              </div>
            ) : (
              <button
                className="borrar"
                title="Eliminar conversación"
                aria-label={`Eliminar la conversación «${c.titulo}»`}
                onClick={() => setConfirmando(c.id)}
              >
                ×
              </button>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}
