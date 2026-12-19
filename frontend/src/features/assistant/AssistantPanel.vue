<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { motion, useReducedMotion } from 'motion-v'
import { Sparkles } from '@lucide/vue'
import { useWorkspace } from '@/stores/workspace'
import type { WorkspaceData } from '@/types/demo'
import CommandBar from './CommandBar.vue'
const props = defineProps<{ data: WorkspaceData }>()
const store = useWorkspace()
const reduced = useReducedMotion()
const feed = ref<HTMLElement>()
function find(id: string) {
  return props.data.roles.find((r) => r.id === id)!
}
async function scroll() {
  await nextTick()
  if (feed.value) feed.value.scrollTop = feed.value.scrollHeight
}
onMounted(() => {
  void scroll()
  if (window.matchMedia('(pointer: fine)').matches) document.getElementById('followup')?.focus()
})
watch(() => store.turns.length, scroll)
</script>
<template>
  <div class="assistant-panel">
    <p class="demo-note">Synthetic demo · No AI requests or messages are sent.</p>
    <div ref="feed" class="feed" role="log" aria-label="Demo conversation" tabindex="0">
      <div v-if="!store.turns.length" class="assistant-intro">
        <Sparkles :size="30" />
        <h3>How can I help?</h3>
        <p>Try a suggested prompt with your sample opportunities.</p>
      </div>
      <motion.div
        v-for="(turn, i) of store.turns"
        :key="i"
        class="exchange"
        :initial="reduced ? false : { opacity: 0, y: 5 }"
        :animate="{ opacity: 1, y: 0 }"
        :transition="{ duration: 0.18 }"
      >
        <p class="question">{{ turn.question }}</p>
        <span class="speaker"><Sparkles :size="15" />CareerPilot</span>
        <p>{{ turn.text }}</p>
        <div v-if="turn.draft" class="draft">
          <strong>Draft preview · Unsent</strong>
          <p>{{ turn.draft }}</p>
        </div>
        <button
          v-for="id in turn.roles"
          :key="id"
          class="answer-link"
          @click="store.open('detail', find(id))"
        >
          {{ find(id).title }} · {{ find(id).company }}
        </button>
      </motion.div>
    </div>
    <p v-if="store.selected" class="context">
      About {{ store.selected.title }} · {{ store.selected.company }}
    </p>
    <CommandBar compact @ask="(q) => store.ask(q, data, store.selected)" />
  </div>
</template>
