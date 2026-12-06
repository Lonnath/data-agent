# Frontend: Data analysis chat

UI for the data analysis chat. **React 19 + Vite + TypeScript**, with React Router, React Query
(server data) and Recharts (charts).

## Pages

| Route | Page | What it does |
|---|---|---|
| `/` and `/c/:id` | Sidebar list | Saved conversations; × button (on hover) to delete, with confirmation |
| `/` | Chat (new) | Welcome, dataset picker ("let the agent infer it") and sample questions |
| `/c/:id` | Chat | Saved conversation: streamed answer, dataset (selectable if the agent could not infer it, and changeable with "Change"), chart or table, explanation, suggestions and Stop button |
| `/esquema` | Schema | Tables, columns, types and foreign keys of each dataset; filter and "Ask about…" |
| `/auditoria` | Audit | Count by status, filters (status, dataset, text) and detail with the reason |

The API does not send the generated SQL, so the UI does not show it on any page.

**Appearance** (button in the top bar): light, dark or system mode, and a theme color across the
full hue range (12 presets, free picker, hue and intensity). The chosen color is the **accent**
(solid) and is recomputed in OKLCH; the paper and ink of the "analyst's notebook" stay fixed.
Teal blue by default. Saved in the browser (`localStorage`).

## Structure

```
src/
├── api/
│   ├── cliente.ts         # api.* (fetch) and preguntar(): reads the SSE stream with fetch + ReadableStream
│   └── tipos.ts           # DTO types and each SSE event (discriminated union)
├── chat/
│   ├── turnos.ts          # state of each turn and aplicarEvento() (pure function)
│   └── ejemplos.ts        # sample questions per dataset
├── tema/
│   ├── apariencia.ts      # mode, hue and intensity: store + localStorage + applied on <html>
│   └── color.ts           # hex ↔ OKLCH conversion
├── componentes/
│   ├── Layout.tsx         # navigation bar + connected model + <Outlet />
│   ├── Apariencia.tsx     # theme panel (light/dark/system and color)
│   ├── ListaConversaciones.tsx # sidebar list; delete with confirmation (useMutation)
│   ├── ElegirDataset.tsx  # choose/change the dataset of an existing conversation
│   ├── Turno.tsx          # user bubble or assistant answer
│   ├── VistaResultado.tsx # number / bars / lines / table (Recharts)
│   └── TextoEnriquecido.tsx # **bold** and _italic_ without HTML
├── paginas/               # Chat, Esquema, Auditoria (lazy-loaded)
├── util/formato.ts        # numbers and dates in Spanish
├── App.tsx                # routes
├── main.tsx               # QueryClient + BrowserRouter + fonts (Fontsource)
└── index.css              # OKLCH theme tokens (light and dark) and styles
```
