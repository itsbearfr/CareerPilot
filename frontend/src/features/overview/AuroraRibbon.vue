<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'

const canvas = ref<HTMLCanvasElement>()
const ready = ref(false)
let frame = 0
onMounted(() => {
  const ctx = canvas.value?.getContext('2d')
  if (!ctx) return
  // Give the dashboard its first paint, then build one static image in small
  // batches. Nothing keeps running once the band is drawn or the route changes.
  const drawing = draw(ctx)
  function advance() {
    if (drawing.next().done) ready.value = true
    else frame = window.requestAnimationFrame(advance)
  }
  frame = window.requestAnimationFrame(() => {
    frame = window.requestAnimationFrame(advance)
  })
})
onBeforeUnmount(() => window.cancelAnimationFrame(frame))

// Sample a twisted band along a tilted figure eight, back to front.
function* draw(ctx: CanvasRenderingContext2D) {
  ctx.scale(3, 3)
  const { sin, cos, PI } = Math
  function point(t: number, u: number) {
    const x = 178 * sin(t) + 14 * sin(2 * t)
    const y = -58 * sin(2 * t) - 27 * sin(t)
    const dx = 178 * cos(t) + 28 * cos(2 * t)
    const dy = -116 * cos(2 * t) - 27 * cos(t)
    const twist = 2 * t + 0.63
    const depth = cos(twist)
    const width = (29 * depth * u + 8 * (u * u - 0.45) * sin(twist)) / Math.hypot(dx, dy)
    return [
      244 + x - dy * width + 26 * u * sin(twist),
      123 + y + dx * width - 7 * u * sin(twist),
    ] as const
  }
  const segments = 360
  const start = PI * 0.62
  const step = (2 * PI) / segments
  for (let i = 0; i < segments; i++) {
    if (i && i % 60 === 0) yield
    const t = start + i * step
    const next = t + step * 1.36
    const gradient = ctx.createLinearGradient(...point(t, -1), ...point(t, 1))
    for (let j = 0; j <= 48; j++) {
      const u = j / 24 - 1
      const shine = Math.pow(Math.abs(cos(t * 2.2 + u * 1.5)), 12)
      const silk = Math.pow(Math.abs(sin(u * 27 + t * 3)), 10)
      const rim = Math.pow(Math.abs(u), 11)
      const shade = cos(2.9 * t + 1.7 * u)
      const hue = 235 + 30 * sin(2 * t + 0.3) + 14 * sin(4 * t + u)
      const light = Math.min(96, 55 + 11 * shade + 6 * cos(t) + 28 * shine + 14 * rim + 6 * silk)
      gradient.addColorStop(j / 48, `hsl(${hue} ${89 - shine * 36}% ${light}%)`)
    }
    ctx.fillStyle = gradient
    ctx.beginPath()
    ctx.moveTo(...point(t, -1))
    ctx.lineTo(...point(t, 1))
    ctx.lineTo(...point(next, 1))
    ctx.lineTo(...point(next, -1))
    ctx.closePath()
    ctx.fill()
  }
  // Fine, reflective edge threads continue beyond the band at the bends.
  for (const u of [-1.22, -1.09, 1.08, 1.26]) {
    ctx.beginPath()
    for (let i = 0; i <= segments; i++) ctx.lineTo(...point(start + i * step, u))
    ctx.strokeStyle = 'rgba(140,161,255,.4)'
    ctx.lineWidth = 0.65
    ctx.stroke()
  }
}
</script>
<template>
  <div class="ribbon" aria-hidden="true">
    <canvas ref="canvas" :class="{ invisible: !ready }" width="1464" height="738" />
  </div>
</template>
