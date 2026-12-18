<script setup lang="ts">
import { ref } from 'vue'
import { Sparkles, ArrowUp, Globe2, ScanSearch, CalendarClock, PenLine, Bookmark } from '@lucide/vue'
import { prompts } from './respond'
const props = defineProps<{ compact?: boolean }>()
const emit = defineEmits<{ ask: [query: string] }>()
const question = ref('')
const icons = [Globe2, ScanSearch, CalendarClock, PenLine, Bookmark]
function submit() {
  const q = question.value.trim()
  if (!q) return
  emit('ask', q)
  question.value = ''
}
</script>
<template>
  <div :class="['composer', { compact: props.compact }]">
    <form class="command" aria-label="Demo command" @submit.prevent="submit">
      <Sparkles class="spark" :size="22" aria-hidden="true" />
      <input
        :id="compact ? 'followup' : 'command'"
        v-model="question"
        :data-initial="compact ? '' : undefined"
        maxlength="300"
        autocomplete="off"
        aria-label="Ask CareerPilot"
        :placeholder="compact ? 'Ask a follow-up…' : 'Ask CareerPilot anything…'"
      />
      <kbd v-if="!compact && !question">/</kbd>
      <button class="send" type="submit" aria-label="Ask demo assistant" :disabled="!question.trim()">
        <ArrowUp :size="21" />
      </button>
    </form>
    <div class="prompts">
      <button v-for="(p, i) in prompts.slice(0, compact ? 5 : 4)" :key="p" @click="emit('ask', p)">
        <component :is="icons[i]" :size="15" />{{ p }}
      </button>
    </div>
  </div>
</template>
