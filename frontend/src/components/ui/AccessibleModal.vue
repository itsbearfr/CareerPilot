<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { X } from '@lucide/vue'
import { Button } from './button'
defineProps<{ title: string; drawer?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => {
  const el = dialog.value!
  el.showModal()
  const initial = el.querySelector<HTMLElement>('[data-initial]')
  initial?.focus()
})
onBeforeUnmount(() => dialog.value?.close())
function backdrop(e: MouseEvent) {
  const el = dialog.value!
  if (e.target !== el) return
  const rect = el.getBoundingClientRect()
  if (e.clientX < rect.left || e.clientX > rect.right || e.clientY < rect.top || e.clientY > rect.bottom)
    emit('close')
}
</script>
<template>
  <dialog
    ref="dialog"
    :class="{ drawer }"
    :aria-label="title"
    @cancel.prevent="emit('close')"
    @click="backdrop"
  >
    <header class="modal-top">
      <h2>{{ title }}</h2>
      <Button variant="ghost" size="icon" aria-label="Close" @click="emit('close')"
        ><X :size="20"
      /></Button>
    </header>
    <slot />
  </dialog>
</template>
