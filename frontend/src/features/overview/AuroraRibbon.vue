<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { backingWidth, draw } from './ribbon'
const canvas = ref<HTMLCanvasElement>()
const ready = ref(false)
let observer: ResizeObserver | undefined
let frame = 0
let pending = 0

function paint() {
  const el = canvas.value
  const ctx = el?.getContext('2d')
  if (!el || !ctx) return
  const width = backingWidth(el.clientWidth, el.clientHeight, window.devicePixelRatio)
  if (width === pending) return
  pending = width
  window.cancelAnimationFrame(frame)
  const image = ctx.createImageData(width, Math.round((width * 246) / 488))
  el.dataset.pending = 'true'
  const work = draw(image)
  function advance() {
    if (!work.next().done) frame = window.requestAnimationFrame(advance)
    else if (el && ctx) {
      el.width = width
      el.height = image.height
      ctx.putImageData(image, 0, 0)
      delete el.dataset.pending
      ready.value = true
    }
  }
  frame = window.requestAnimationFrame(advance)
}

onMounted(() => {
  observer = new window.ResizeObserver(paint)
  observer.observe(canvas.value!)
  window.addEventListener('resize', paint)
})
onBeforeUnmount(() => {
  observer?.disconnect()
  window.removeEventListener('resize', paint)
  window.cancelAnimationFrame(frame)
})
</script>
<template>
  <div class="ribbon" aria-hidden="true">
    <canvas ref="canvas" :class="{ invisible: !ready }" width="488" height="246" />
  </div>
</template>
