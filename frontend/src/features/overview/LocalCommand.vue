<script setup lang="ts">
import { ref } from 'vue'
import { ArrowUp, Search, Sparkles, Bookmark, CalendarDays, ClipboardList } from '@lucide/vue'
import { useWorkspace } from '@/stores/workspace'
import { useConversation } from '@/stores/conversation'
defineProps<{ assistant?: boolean }>()
const chat = useConversation()
const store = useWorkspace()
const text = ref('')
function submit() {
  store.open('search')
  store.findText = text.value.trim()
}
function ask() {
  chat.start(undefined, text.value.trim())
  text.value = ''
}
</script>
<template>
  <div class="composer">
    <form class="command" aria-label="Workspace search" @submit.prevent="submit">
      <Sparkles class="spark" :size="22" aria-hidden="true" />
      <input
        id="command"
        v-model="text"
        maxlength="100"
        autocomplete="off"
        aria-label="Search local opportunities"
        placeholder="Search opportunities…"
      />
      <kbd v-if="!text">/</kbd>
      <button class="send" type="submit" aria-label="Open results"><ArrowUp :size="21" /></button>
    </form>
    <div class="prompts">
      <button
        v-if="assistant"
        aria-keyshortcuts="Alt+j"
        title="Ask local assistant (Alt J)"
        @click="ask"
      >
        <Sparkles :size="15" />Ask assistant
      </button>
      <button @click="store.open('search')"><Search :size="15" />Quick search</button>
      <button @click="$router.push('/saved')"><Bookmark :size="15" />Saved</button>
      <button @click="$router.push('/calendar')"><CalendarDays :size="15" />Calendar</button>
      <button @click="store.open('updates')"><ClipboardList :size="15" />Review actions</button>
    </div>
  </div>
</template>
