import { useQuery } from '@tanstack/react-query'
import { NavLink, Outlet, useLocation } from 'react-router'
import { api } from '../api/cliente'
import { Apariencia } from './Apariencia'

const enlaces = [
  { a: '/', texto: 'Chat', exacto: false },
  { a: '/esquema', texto: 'Esquema', exacto: true },
  { a: '/auditoria', texto: 'Auditoría', exacto: true },
]

const NOMBRES_MODELO: Record<string, string> = {
  local: 'responde: reglas locales',
  gemini: 'responde: Gemini',
  ollama: 'responde: Ollama, en este equipo',
}

export function Layout() {
  // /api/salud reports which ModeloLenguaje adapter is wired in the container.
  const salud = useQuery({ queryKey: ['salud'], queryFn: api.salud })
  const { pathname } = useLocation()

  return (
    <div className="layout">
      <header className="barra">
        <span className="marca">
          Consulta<small>cuaderno de datos</small>
        </span>
        <nav>
          {enlaces.map((e) => (
            <NavLink
              key={e.a}
              to={e.a}
              end={e.exacto}
              // "Chat" also stays active on /c/:id
              className={({ isActive }) =>
                isActive || (e.a === '/' && pathname.startsWith('/c/')) ? 'active' : ''
              }
            >
              {e.texto}
            </NavLink>
          ))}
        </nav>
        {/* The colored dot repeats the status in the text: color is never the only signal */}
        <span className={`insignia ${salud.isError ? 'sin-conexion' : salud.data ? '' : 'conectando'}`}>
          {salud.isError
            ? 'sin conexión con la API'
            : salud.data
              ? (NOMBRES_MODELO[salud.data.modelo] ?? `responde: ${salud.data.modelo}`)
              : 'conectando…'}
        </span>
        <Apariencia />
      </header>
      <main className="contenido">
        <Outlet />
      </main>
    </div>
  )
}
