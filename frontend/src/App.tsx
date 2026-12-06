import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router'
import { Layout } from './componentes/Layout'

// Lazy loading (code splitting): each page is a separate JS file downloaded when
// visited. Recharts (heavy) is only needed by the chat.
const Chat = lazy(() => import('./paginas/Chat').then((m) => ({ default: m.Chat })))
const Esquema = lazy(() => import('./paginas/Esquema').then((m) => ({ default: m.Esquema })))
const Auditoria = lazy(() => import('./paginas/Auditoria').then((m) => ({ default: m.Auditoria })))

// Nested routes: they all share <Layout /> (top bar) and render inside its <Outlet />.
export default function App() {
  return (
    <Suspense fallback={<p className="tenue">Cargando…</p>}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Chat />} />
          <Route path="c/:id" element={<Chat />} />
          <Route path="esquema" element={<Esquema />} />
          <Route path="auditoria" element={<Auditoria />} />
          <Route path="*" element={<p>Página no encontrada.</p>} />
        </Route>
      </Routes>
    </Suspense>
  )
}
