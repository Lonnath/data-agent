// Conversion between hex (sRGB) and OKLCH.
//
// OKLCH describes a color with three numbers designed around the human eye:
//   L = lightness (0 black … 1 white) · C = chroma, how much color it has (0 = gray)
//   H = hue, the angle on the color wheel (0–360: red ≈ 25, green ≈ 145, blue ≈ 255…)
// Unlike HSL, two colors with the same L look equally light regardless of hue.
// That is why the theme only stores H and an intensity (C): L is set by CSS according to the mode, and
// text contrast holds with any chosen color.
//
// OKLab formulas: Björn Ottosson (2020), https://bottosson.github.io/posts/oklab/

export interface Oklch {
  l: number
  c: number
  h: number
}

const lineal = (v: number) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)
const gamma = (v: number) => (v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055)

export function hexAOklch(hex: string): Oklch {
  const n = parseInt(hex.replace('#', ''), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => lineal(v / 255))
  const l = Math.cbrt(0.4122214708 * r + 0.5363433837 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const L = 0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s
  const A = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const B = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s
  const h = (Math.atan2(B, A) * 180) / Math.PI
  return { l: L, c: Math.hypot(A, B), h: (h + 360) % 360 }
}

function oklchARgb({ l, c, h }: Oklch): [number, number, number] {
  const a = c * Math.cos((h * Math.PI) / 180)
  const b = c * Math.sin((h * Math.PI) / 180)
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3
  return [
    4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  ]
}

const dentro = (rgb: number[]) => rgb.every((v) => v >= -1e-4 && v <= 1 + 1e-4)

/** OKLCH → hex. If the color does not fit in sRGB (happens with high chroma), lowers the chroma until it fits. */
export function oklchAHex(color: Oklch): string {
  let { c } = color
  if (!dentro(oklchARgb(color))) {
    let [bajo, alto] = [0, c]
    for (let i = 0; i < 20; i++) {
      c = (bajo + alto) / 2
      if (dentro(oklchARgb({ ...color, c }))) bajo = c
      else alto = c
    }
    c = bajo
  }
  return (
    '#' +
    oklchARgb({ ...color, c })
      .map((v) => Math.round(gamma(Math.min(1, Math.max(0, v))) * 255).toString(16).padStart(2, '0'))
      .join('')
  )
}
