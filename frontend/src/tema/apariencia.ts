// Appearance preferences: mode (light, dark or system) and theme color.
//
// It is a minimal external "store": a value, a list of listeners and useSyncExternalStore so
// React re-renders whoever uses it. No Context is needed: the theme is applied in the DOM
// (data-theme attribute and --h and --i variables on <html>) and CSS does the rest.
//
// The inline script in index.html applies the same thing BEFORE React loads, so the page
// does not flash light when opened in dark mode. The key and format must match in both places.

import { useSyncExternalStore } from 'react'

export type Modo = 'claro' | 'oscuro' | 'sistema'

export interface Apariencia {
  modo: Modo
  matiz: number // 0–360: angle on the color wheel (OKLCH)
  intensidad: number // 0–150 (%): 0 = gray, 100 = normal, 150 = very saturated
}

// Teal blue by default (like notebook ink), away from the blue-violet that most
// interfaces use.
export const PREDETERMINADA: Apariencia = { modo: 'sistema', matiz: 215, intensidad: 100 }
export const CLAVE = 'consulta.apariencia'

const sistemaOscuro = window.matchMedia('(prefers-color-scheme: dark)')

function cargar(): Apariencia {
  try {
    const p = JSON.parse(localStorage.getItem(CLAVE) ?? '{}') as Partial<Apariencia>
    return {
      modo: p.modo === 'claro' || p.modo === 'oscuro' ? p.modo : 'sistema',
      matiz: typeof p.matiz === 'number' ? ((p.matiz % 360) + 360) % 360 : PREDETERMINADA.matiz,
      intensidad:
        typeof p.intensidad === 'number'
          ? Math.min(150, Math.max(0, p.intensidad))
          : PREDETERMINADA.intensidad,
    }
  } catch {
    return PREDETERMINADA // localStorage blocked (private mode) or broken JSON
  }
}

type Estado = Apariencia & { oscuro: boolean } // oscuro = already resolved mode
const resolver = (p: Apariencia): Estado => ({
  ...p,
  oscuro: p.modo === 'oscuro' || (p.modo === 'sistema' && sistemaOscuro.matches),
})

let estado = resolver(cargar())
const oyentes = new Set<() => void>()

function aplicar() {
  const raiz = document.documentElement
  raiz.dataset.theme = estado.oscuro ? 'dark' : 'light'
  raiz.style.setProperty('--h', String(estado.matiz))
  raiz.style.setProperty('--i', String(estado.intensidad / 100))
}

export function cambiarApariencia(cambios: Partial<Apariencia>) {
  const { modo, matiz, intensidad } = { ...estado, ...cambios }
  estado = resolver({ modo, matiz, intensidad }) // new object: React detects the change
  aplicar()
  try {
    localStorage.setItem(CLAVE, JSON.stringify({ modo, matiz, intensidad }))
  } catch {
    /* no storage: the change only applies to this tab */
  }
  oyentes.forEach((avisar) => avisar())
}

// In "sistema" mode, follow the operating system if it changes while the page is open.
sistemaOscuro.addEventListener('change', () => {
  if (estado.modo === 'sistema') cambiarApariencia({})
})

aplicar()

function suscribir(avisar: () => void) {
  oyentes.add(avisar)
  return () => oyentes.delete(avisar)
}

export function useApariencia(): Estado {
  return useSyncExternalStore(suscribir, () => estado)
}
