// Sample questions per dataset. They are checked against the local model (rules), so
// they work without Gemini. A new dataset without samples uses the generic ones.

export const EJEMPLOS: Record<string, string[]> = {
  empleo: [
    '¿Qué 5 ciudades tienen más vacantes?',
    'Vacantes por modalidad',
    'Salario promedio por seniority',
    'Postulaciones por mes',
  ],
  pagila: [
    '¿Cuántas películas hay por categoría?',
    'Los 10 clientes con más alquileres',
    'Pagos por mes',
  ],
  chinook: ['Canciones por género', 'Facturas por país', 'Los 5 artistas con más álbumes'],
  northwind: ['Productos por categoría', '¿Cuántos pedidos hay por país?', 'Pedidos por mes'],
}

export interface Ejemplo {
  texto: string
  dataset: string // which dataset it comes from (shown next to it when none is selected)
}

export function ejemplosDe(dataset: string | null): Ejemplo[] {
  if (dataset) return (EJEMPLOS[dataset] ?? []).map((texto) => ({ texto, dataset }))
  // No dataset selected: one from each, to show that the agent infers which one to use.
  return Object.entries(EJEMPLOS).map(([d, lista]) => ({ texto: lista[0], dataset: d }))
}
