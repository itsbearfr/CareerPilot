<script setup lang="ts">
import { computed, defineAsyncComponent, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { PanelLeft, Menu, Search, Bell, Sparkles, FlaskConical, Database } from '@lucide/vue'
import { useDashboard } from '@/composables/dashboard'
import { useQueryClient } from '@tanstack/vue-query'
import { checkSession, workspaceUpdates, connected, personal, WorkspaceError } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import { useDisplay } from '@/composables/display'
import QueryState from '@/components/ui/QueryState.vue'
import { Button } from '@/components/ui/button'
import Sidebar from './Sidebar.vue'

import { useConversation } from '@/stores/conversation'
const chat = useConversation()
const ConversationPanel = defineAsyncComponent(
  () => import('@/features/assistant/ConversationPanel.vue'),
)
const Panels = defineAsyncComponent(() => import('./Panels.vue'))
const { data, isError, issue } = useDashboard()
// A failed dynamic import may be cached for the lifetime of the document.
function reloadDashboard() {
  window.location.reload()
}
const store = useWorkspace()
watch(
  () => store.panel,
  (panel) => {
    if (panel !== 'assistant' || !data.value?.local?.localAssistant) return
    const role = store.selected
    store.close()
    chat.start(
      role ? { kind: 'role', key: role.id, label: role.title + ' · ' + role.company } : undefined,
    )
  },
)
const { collapsed } = useDisplay()
const route = useRoute()
const label = computed(() => String(route.name ?? 'Overview'))
function skip() {
  document.getElementById('main')?.focus()
}
function shortcuts(e: KeyboardEvent) {
  if (!data.value || store.panel || e.isComposing || document.querySelector('dialog:modal')) return
  if (
    data.value.local?.localAssistant &&
    e.altKey &&
    (e.code === 'KeyJ' || e.key.toLowerCase() === 'j')
  ) {
    e.preventDefault()
    chat.start()
    return
  }
  if (e.altKey) return
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    store.open('search')
  } else if (
    e.key === '/' &&
    !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)
  ) {
    e.preventDefault()
    const field = document.querySelector<HTMLInputElement>('#command')
    if (field) field.focus()
    else store.open('assistant')
  }
}
function resize() {
  if (store.panel === 'menu' && window.innerWidth > 900) store.close()
}
const client = useQueryClient()
const student = connected && document.documentElement.dataset.student === 'yes'
let heartbeat: number | undefined
async function syncTabs(event: { data: unknown }) {
  if (event.data !== 'refresh' || !store.versions || store.problem) return
  store.searchPauses++
  try {
    await client.cancelQueries({ queryKey: ['local-search'] })
    await client.invalidateQueries({ queryKey: ['aurora'] })
    if (!store.versions || store.problem) return
    await Promise.all(
      ['conversations', 'boards', 'sources'].map((key) => client.invalidateQueries({ queryKey: [key] })),
    )
  } finally {
    store.searchPauses--
  }
}
function expire() {
  store.fail(new WorkspaceError(401))
  store.turns = []
  store.writing = ''
  store.versions = undefined
  store.findText = ''
  store.viewedUpdates = false
  store.toast = ''
  chat.$reset()
  client.clear()
  if (student) window.location.replace('/student')
}
function leave(event: PageTransitionEvent) {
  if (connected && event.persisted) expire()
}
function resume(event: PageTransitionEvent) {
  if (connected && event.persisted) reloadDashboard()
}
onMounted(() => {
  workspaceUpdates?.addEventListener('message', syncTabs)
  window.addEventListener('aurora-expired', expire)
  if (student || personal) heartbeat = window.setInterval(checkSession, 4000)
  window.addEventListener('focus', checkSession)
  document.addEventListener('visibilitychange', checkSession)
  window.addEventListener('pagehide', leave)
  window.addEventListener('pageshow', resume)
  window.addEventListener('keydown', shortcuts)
  window.addEventListener('resize', resize)
})
onUnmounted(() => {
  workspaceUpdates?.removeEventListener('message', syncTabs)
  window.clearInterval(heartbeat)
  window.removeEventListener('aurora-expired', expire)
  window.removeEventListener('focus', checkSession)
  document.removeEventListener('visibilitychange', checkSession)
  window.removeEventListener('pagehide', leave)
  window.removeEventListener('pageshow', resume)
  window.removeEventListener('keydown', shortcuts)
  window.removeEventListener('resize', resize)
})
watch(
  () => route.path,
  async () => {
    store.close()
    await nextTick()
    document.getElementById('main')?.focus({ preventScroll: true })
  },
)
</script>
<template>
  <a tabindex="0" class="skip" href="#main" @click.prevent="skip">Skip to content</a>
  <div class="shell" :class="{ collapsed }">
    <aside class="desktop-sidebar"><Sidebar v-if="data" :name="data.name" /></aside>
    <div class="workspace">
      <header class="topbar">
        <div class="flex items-center gap-3">
          <Button
            variant="ghost"
            size="icon"
            class="desktop-only"
            :aria-label="collapsed ? 'Expand sidebar' : 'Collapse sidebar'"
            :aria-expanded="!collapsed"
            @click="collapsed = !collapsed"
            ><PanelLeft :size="19"
          /></Button>
          <Button
            variant="ghost"
            size="icon"
            class="mobile-only"
            aria-label="Open navigation"
            :disabled="!data"
            @click="store.open('menu')"
            ><Menu :size="20"
          /></Button>
          <span class="divider"></span><span class="crumb">{{ label }}</span>
        </div>
        <div class="tools" v-if="data">
          <a v-if="student" href="/student" aria-label="Workspaces and sign out">Account</a>
          <span v-else-if="personal" class="demo-tag" title="Personal workspace saved on this computer"
            ><Database :size="14" />Personal</span
          >
          <span v-else-if="connected" class="demo-tag" title="Connected to the local workspace"
            ><Database :size="14" />Local</span
          >
          <span v-else class="demo-tag" title="Synthetic demonstration data"
            ><FlaskConical :size="14" />Demo<span> data</span></span
          >
          <button
            class="quick-search"
            title="Quick search"
            aria-keyshortcuts="Control+k Meta+k"
            @click="store.open('search')"
          >
            <Search :size="16" /><span>Search</span><kbd>Ctrl K</kbd>
          </button>
          <Button
            variant="ghost"
            size="icon"
            class="notify"
            aria-label="Notifications"
            @click="store.open('updates')"
            ><Bell :size="19" /><i
              v-if="!store.viewedUpdates && (!data.local || data.local.counts.outstanding)"
            ></i
          ></Button>
          <Button
            variant="ghost"
            size="icon"
            class="mobile-only"
            aria-label="Open AI Assistant"
            @click="store.open('assistant')"
            ><Sparkles :size="19"
          /></Button>
        </div>
      </header>
      <main id="main" tabindex="-1">
        <RouterView v-if="data" v-slot="{ Component }"
          ><component :is="Component" :key="route.path" :data="data"
        /></RouterView>
        <QueryState
          v-else
          :failed="isError || !!issue"
          :issue="issue"
          :local="connected"
          @retry="reloadDashboard"
        />
      </main>
    </div>
    <ConversationPanel v-if="data?.local?.localAssistant && chat.opened" :local="data.local" />
    <Panels v-if="store.panel && data" :data="data" />
    <div class="toast-region" role="status">
      <span v-if="store.toast">{{ store.toast }}</span>
    </div>
  </div>
</template>
