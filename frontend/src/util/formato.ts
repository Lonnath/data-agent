// Value formatting for display (numbers with Spanish separators, short dates).

const numero = new Intl.NumberFormat('es', { maximumFractionDigits: 2 })
const fechaHora = new Intl.DateTimeFormat('es', { dateStyle: 'short', timeStyle: 'short' })

export const esNumero = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)

export function formatear(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (esNumero(v)) return numero.format(v)
  if (typeof v === 'boolean') return v ? 'sí' : 'no'
  return String(v)
}

export function formatearFecha(iso: string | null): string {
  return iso ? fechaHora.format(new Date(iso)) : '—'
}

/** "2025-03-01" → "mar 2025" for time-series axes. */
export function etiquetaPeriodo(v: unknown): string {
  if (typeof v !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(v)) return formatear(v)
  const [a, m, d] = v.slice(0, 10).split('-').map(Number)
  const f = new Date(a, m - 1, d)
  return d === 1
    ? f.toLocaleDateString('es', { month: 'short', year: 'numeric' })
    : f.toLocaleDateString('es', { day: 'numeric', month: 'short', year: 'numeric' })
}
