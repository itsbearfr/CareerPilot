// Interpolate light across a continuous mesh instead of stacking individually
// shaded strips. The inner crossing is drawn first. One backing image per draw.
const { sin, cos, PI } = Math
const length = 320
const bands = 32

export function backingWidth(cssWidth: number, cssHeight: number, dpr: number) {
  const fit = Math.min(cssWidth, (cssHeight * 488) / 246)
  return Math.max(2, Math.min(1464, Math.round(fit * Math.max(2.5, dpr * 1.6))))
}

function vertex(t: number, u: number, scale: number) {
  const dx = 178 * cos(t) + 28 * cos(2 * t)
  const dy = -116 * cos(2 * t) - 27 * cos(t)
  const twist = 2 * t + 0.63
  const width = (29 * cos(twist) * u + 8 * (u * u - 0.45) * sin(twist)) / Math.hypot(dx, dy)
  const x = 244 + 178 * sin(t) + 14 * sin(2 * t) - dy * width + 26 * u * sin(twist)
  const y = 123 - 58 * sin(2 * t) - 27 * sin(t) + dx * width - 7 * u * sin(twist)
  const tint = sin(2 * t + 0.3) * 0.75 + sin(4 * t + u) * 0.25
  const blue = Math.max(-tint, 0)
  const violet = Math.max(tint, 0)
  const shade = 0.88 + 0.19 * cos(3 * t + 1.7 * u) + 0.09 * cos(t)
  const reflection = Math.abs(cos(2 * t + u * 1.5)) ** 10
  const shine = 0.72 * reflection + 0.33 * u ** 10 + 0.09 * Math.abs(sin(3 * u - 2 * t)) ** 4
  function light(value: number) {
    return value * shade * (1 - shine) + 245 * shine
  }
  return {
    x: x * scale,
    y: y * scale,
    r: light(78 + 95 * violet - 52 * blue),
    g: light(83 + 116 * blue - 15 * violet),
    b: light(255),
  }
}
type Vertex = ReturnType<typeof vertex>

// Barycentric interpolation gives adjoining triangles the same edge colors.
// Sample at pixel centers. The browser downsamples the oversampled image.
function triangle(image: ImageData, a: Vertex, b: Vertex, c: Vertex) {
  const bx = b.x - a.x,
    by = b.y - a.y,
    cx = c.x - a.x,
    cy = c.y - a.y
  const area = bx * cy - by * cx
  if (Math.abs(area) < 1e-6) return
  const left = Math.max(0, Math.ceil(Math.min(a.x, b.x, c.x) - 0.5))
  const right = Math.min(image.width - 1, Math.floor(Math.max(a.x, b.x, c.x) - 0.5))
  const top = Math.max(0, Math.ceil(Math.min(a.y, b.y, c.y) - 0.5))
  const bottom = Math.min(image.height - 1, Math.floor(Math.max(a.y, b.y, c.y) - 0.5))
  const { data, width } = image
  for (let y = top; y <= bottom; y++) {
    const dy = y + 0.5 - a.y
    for (let x = left; x <= right; x++) {
      const dx = x + 0.5 - a.x
      const v = (dx * cy - dy * cx) / area
      const w = (dy * bx - dx * by) / area
      const u = 1 - v - w
      if (u < -1e-7 || v < -1e-7 || w < -1e-7) continue
      const p = 4 * (y * width + x)
      data[p] = a.r * u + b.r * v + c.r * w
      data[p + 1] = a.g * u + b.g * v + c.g * w
      data[p + 2] = a.b * u + b.b * v + c.b * w
      data[p + 3] = 255
    }
  }
}

export function* draw(image: ImageData) {
  const slice = (i: number) =>
    Array.from({ length: bands + 1 }, (_, j) =>
      vertex(PI * (0.84 + (2 * i) / length), (j * 2) / bands - 1, image.width / 488),
    )
  let prev = slice(0)
  for (let i = 1; i <= length; i++) {
    const next = slice(i)
    for (let j = 0; j < bands; j++) {
      triangle(image, prev[j]!, prev[j + 1]!, next[j]!)
      triangle(image, next[j]!, prev[j + 1]!, next[j + 1]!)
    }
    prev = next
    if (i % 80 === 0 && i < length) yield
  }
}
