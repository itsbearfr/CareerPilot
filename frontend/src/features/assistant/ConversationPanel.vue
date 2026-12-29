<script setup lang="ts">
import { computed, ref, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { ArrowUp, Maximize2, Minimize2, Plus, Sparkles, X, History } from '@lucide/vue'
import { useConversation, type Message } from '@/stores/conversation'
import { useWorkspace } from '@/stores/workspace'
import type { WorkspaceData } from '@/types/demo'
import { api, message, WorkspaceError, scope } from '@/api/local'
import type { LocalSnapshot } from '@/types/local'
import LocalMessage from './LocalMessage.vue'
const props = defineProps<{ local: LocalSnapshot }>()
const client = useQueryClient(),
  store = useWorkspace(),
  chat = useConversation()
const { data, isError, refetch, isFetching } = useQuery({
  queryKey: ['conversations', scope ?? 'operator'],
  queryFn: ({ signal }) =>
    api<{ turns: Message[]; titles: Record<string, string> }>('/assistant', 'GET', undefined, signal),
  gcTime: 0,
  retry: false,
})
const log = ref<HTMLElement>(),
  composer = ref<HTMLTextAreaElement>(),
  box = ref<HTMLDialogElement>()
const wide = window.matchMedia('(min-width: 901px)')
const mobile = ref(!wide.matches),
  expanded = computed(() => chat.full || mobile.value)
const search = ref(''),
  showHistory = ref(false),
  title = ref(''),
  editing = ref(''),
  notice = ref(''),
  size = ref(1)
let pending: AbortController | undefined
let activeOperation: string | undefined
let opener: HTMLElement | null = null
const shown = ref(8)
const partial = ref('')
const historyLimit = ref(10)
watch(search, () => (historyLimit.value = 10))
const turns = computed(() => data.value?.turns.filter((t) => t.thread === chat.thread) ?? [])
const threads = computed(() => {
  const all = new Map<string, { title: string; last: Message; match: boolean }>()
  const q = search.value.toLowerCase()
  for (const t of data.value?.turns ?? []) {
    const old = all.get(t.thread)
    const name = data.value?.titles[t.thread] || old?.title || t.question.slice(0, 64)
    all.delete(t.thread)
    all.set(t.thread, {
      title: name,
      last: t,
      match: old?.match || [name, t.question, t.text].some((v) => v.toLowerCase().includes(q)),
    })
  }
  return [...all].reverse()
})
const current = computed(() => threads.value.find(([id]) => id === chat.thread)?.[1])
const prompts = computed(() =>
  chat.context?.kind === 'role'
    ? ['Explain my eligibility and gaps', 'Draft enquiry']
    : chat.context?.kind === 'profile'
      ? ['Show profile skills']
      : chat.context?.kind === 'application'
        ? ['Application status']
        : ['Saved opportunities', 'Upcoming interviews', 'My profile'],
)
function removeContext() {
  chat.context = null
  chat.cleared = true
}
function resize() {
  mobile.value = !wide.matches
}
function focus() {
  nextTick(() => {
    if (log.value) log.value.scrollTop = log.value.scrollHeight
    composer.value?.focus({ preventScroll: true })
  })
}
function display() {
  const el = box.value
  if (!el) return
  el.close()
  if (expanded.value) el.showModal()
  else el.show()
  focus()
}
function select(t?: Message) {
  chat.select(t?.thread, t?.context)
  shown.value = 8
  editing.value = ''
  showHistory.value = false
  notice.value = ''
  focus()
}
// Search queries include the planning revision. The new overview will re-key
// them automatically. A broad refetch would submit the obsolete revision.
async function refreshThread() {
  await Promise.all(
    ['aurora', 'conversations'].map((key) => client.invalidateQueries({ queryKey: [key] })),
  )
}
let composerVersion = 0
const followUp = ref<{ revision: number; input: string }>()
const originalQuestion = ref('')
const canFollow = computed(
  () =>
    !!partial.value &&
    !!chat.input.trim() &&
    chat.input.trim() !== originalQuestion.value &&
    !followUp.value,
)
function takeFollowUp() {
  const request = followUp.value
  followUp.value = undefined
  return request
}
function edited() {
  composerVersion++
  followUp.value = undefined
}
function submitQuestion() {
  if (!chat.busy) return change('ask')
  if (canFollow.value && activeOperation)
    followUp.value = { revision: composerVersion, input: chat.input }
}
async function change(action: 'ask' | 'rename' | 'delete', prompt?: string) {
  const text = (
    prompt ?? (action === 'ask' ? chat.input : action === 'rename' ? title.value : 'Delete')
  ).trim()
  if (!text || chat.busy || !store.versions || isError.value) return
  // Read-only conversation remains available under STOP. Never carry an
  // explicit follow-up across a change in the workspace's stop state.
  const initialStop = props.local.planningStopped
  const submitted = chat.input,
    submittedVersion = composerVersion
  originalQuestion.value = text
  followUp.value = undefined
  chat.busy = true
  notice.value = ''
  const ctx = chat.context
  const thread = chat.thread,
    guard = new AbortController()
  pending = guard
  const operation = window.crypto.randomUUID()
  activeOperation = action === 'ask' ? operation : undefined
  try {
    const result = await api<{ version: number; id: string }>(
      '/assistant',
      'POST',
      {
        operation,
        clear: chat.cleared,
        ...store.versions,
        action,
        text,
        thread: chat.thread,
        context: action === 'ask' && ctx ? { kind: ctx.kind, key: ctx.key } : null,
      },
      guard.signal,
      action === 'ask'
        ? (value) => {
            if (pending === guard && !guard.signal.aborted && chat.thread === thread)
              partial.value = value
          }
        : undefined,
    )
    if (guard.signal.aborted || thread !== chat.thread) return
    if (action === 'ask') {
      // A streamed answer may finish after the student starts writing the next question.
      if (prompt === undefined && submittedVersion === composerVersion && chat.input === submitted)
        chat.input = ''
      chat.cleared = false
    }
    editing.value = ''
    client.setQueryData<WorkspaceData>(['aurora', scope ?? 'local'], (old) =>
      old?.local && result.version > old.local.version
        ? { ...old, local: { ...old.local, version: result.version } }
        : old,
    )
    const updated = await refetch()
    if (guard.signal.aborted || thread !== chat.thread) return
    partial.value = ''
    if (updated.isError) notice.value = 'Check history before trying again.'
    const turn = updated.data?.turns.find((t) => t.id === result.id)
    const request = takeFollowUp()
    const confirmed =
      request &&
      request.revision > submittedVersion &&
      request.revision === composerVersion &&
      request.input === chat.input &&
      turn &&
      turn.thread === thread &&
      chat.context === ctx &&
      action === 'ask' &&
      !updated.isError &&
      updated.data?.turns.filter((t) => t.thread === thread).at(-1)?.id === result.id &&
      chat.opened &&
      props.local.planningStopped === initialStop &&
      pending === guard &&
      store.versions?.version === result.version
    if (turn && action === 'ask') chat.context = turn.context
    chat.busy = false
    if (confirmed) {
      void change('ask')
      return
    }
    if (request && !notice.value)
      notice.value = 'Check the conversation before sending the next question.'
    if (action === 'delete') select()
    else focus()
  } catch (error) {
    if (guard.signal.aborted || thread !== chat.thread) return
    // A write may have succeeded even if its response was lost.
    if (error instanceof WorkspaceError && error.status === 409) {
      chat.context = null
      notice.value = 'The workspace changed. Check the conversation and reselect any context.'
      await refreshThread()
    } else if (action === 'ask' && !(error instanceof WorkspaceError)) {
      partial.value = ''
      notice.value = 'Reply interrupted. Check history before asking again.'
      await refreshThread()
    } else store.fail(error)
  } finally {
    if (pending === guard) {
      followUp.value = undefined
      partial.value = ''
      chat.busy = false
      pending = undefined
      activeOperation = undefined
    }
  }
}
function cancel() {
  followUp.value = undefined
  if (!pending) return
  if (activeOperation) {
    void api('/assistant/cancel', 'POST', { operation: activeOperation }).catch(() => {
      // A completed turn remains in the authenticated log even if cancellation raced it.
    })
    activeOperation = undefined
  }
  pending.abort()
  partial.value = ''
  pending = undefined
  chat.busy = false
  notice.value = 'Stopped waiting. Check history before asking again. No message was sent.'
  void refreshThread()
}
watch(expanded, display)
watch(
  () => chat.context,
  () => {
    showHistory.value = false
    editing.value = ''
    focus()
  },
)
watch(
  () => [chat.quick, data.value],
  () => {
    if (chat.quick && data.value) {
      chat.quick = false
      void change('ask')
    }
  },
  { immediate: true },
)
watch(data, (_, prev) => {
  if (!prev) focus()
})
onMounted(() => {
  opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
  wide.addEventListener('change', resize)
  display()
})
onBeforeUnmount(() => {
  wide.removeEventListener('change', resize)
  cancel()
  box.value?.close()
  opener?.focus()
})
function rename(name: string) {
  title.value = name
  editing.value = 'rename'
}
</script>
<template>
  <dialog
    ref="box"
    class="conversation"
    :class="{ expanded }"
    :data-size="size"
    aria-label="Local assistant"
    @cancel.prevent="chat.opened = false"
    @keydown.esc.prevent="chat.opened = false"
  >
    <div class="chat-header">
      <Sparkles :size="19" />
      <h2>Assistant</h2>
      <button
        aria-label="Conversation history"
        :aria-expanded="showHistory"
        class="history-button"
        @click="showHistory = !showHistory"
      >
        <History :size="18" />
      </button>
      <button aria-label="New conversation" :disabled="chat.busy" @click="select()">
        <Plus :size="19" />
      </button>
      <button
        v-if="!mobile"
        :aria-label="expanded ? 'Dock assistant' : 'Expand assistant'"
        @click="chat.full = !chat.full"
      >
        <Minimize2 v-if="expanded" :size="18" /><Maximize2 v-else :size="18" />
      </button>
      <button aria-label="Close assistant" @click="chat.opened = false"><X :size="20" /></button>
    </div>
    <section class="room" :class="{ browsing: showHistory }">
      <aside aria-label="Conversations">
        <h3>History</h3>
        <input
          v-model="search"
          type="search"
          aria-label="Search conversations"
          placeholder="Search conversations"
        />
        <button
          v-for="[id, item] in threads.filter(([, v]) => v.match).slice(0, historyLimit)"
          :key="id"
          :aria-current="chat.thread === id"
          :disabled="chat.busy"
          @click="select(item.last)"
        >
          {{ item.title }}
        </button>
        <button
          v-if="threads.filter(([, v]) => v.match).length > historyLimit"
          @click="historyLimit += 10"
        >
          More conversations
        </button>
        <p v-if="!threads.some(([, v]) => v.match)">No conversations found.</p>
      </aside>
      <div class="chat">
        <div class="scroll" ref="log" tabindex="0" role="region" aria-label="Messages">
          <div class="reading">
            <p v-if="isError" role="alert">
              {{ message(null) }} <button @click="refetch()">Retry history</button>
            </p>
            <div v-else-if="current">
              <h3>{{ current.title }}</h3>
              <div v-if="!editing" class="controls">
                <button @click="rename(current.title)">Rename</button
                ><button v-if="turns.every((t) => t.local)" @click="editing = 'delete'">
                  Delete conversation
                </button>
              </div>
              <form class="controls" v-else-if="editing === 'rename'" @submit.prevent="change('rename')">
                <input required maxlength="80" aria-label="Conversation title" v-model="title" /><button
                  :disabled="!title.trim() || chat.busy"
                >
                  Save title</button
                ><button type="button" @click="editing = ''">Cancel</button>
              </form>
              <div class="controls" v-else>
                Remove this conversation permanently?<button
                  :disabled="chat.busy"
                  @click="change('delete')"
                >
                  Confirm deletion</button
                ><button @click="editing = ''">Cancel</button>
              </div>
              <button v-if="turns.length > shown" @click="shown += 8">Earlier messages</button>
              <LocalMessage
                v-for="(t, i) in turns.slice(-shown)"
                :key="t.id || chat.thread + i"
                :latest="i === Math.min(turns.length, shown) - 1"
                @ask="change('ask', $event)"
                :turn="t"
                :outreach="local.outreach?.enabled"
                :zone="local.timezone"
              />
            </div>
            <div v-else-if="data" class="intro">
              <Sparkles :size="28" />
              <h3>What would you like to explore?</h3>
              <p>
                Use your local records to check fit, review upcoming events or prepare an unsent enquiry.
              </p>
            </div>
            <div v-if="partial" class="partial-reply" aria-busy="true">
              <strong>Receiving reply…</strong>
              <p>{{ partial }}</p>
            </div>
            <p v-if="notice" role="alert">{{ notice }}</p>
            <div class="controls" v-if="data && !isError">
              <button v-for="p in prompts" :key="p" :disabled="chat.busy" @click="change('ask', p)">
                {{ p }}
              </button>
            </div>
          </div>
        </div>
        <div class="composer-area">
          <div class="reading">
            <div v-if="chat.context" class="context">
              <details>
                <summary>{{ chat.context.kind }} · {{ chat.context.label }}</summary>
                {{ chat.context.label }}
              </details>
              <button aria-label="Remove context" :disabled="chat.busy" @click="removeContext">
                <X :size="16" />
              </button>
            </div>
            <form class="question-box" @submit.prevent="submitQuestion">
              <textarea
                ref="composer"
                rows="2"
                aria-label="Ask local assistant"
                v-model="chat.input"
                @input="edited"
                maxlength="3000"
                placeholder="Ask about your workspace…"
                @keydown.enter.exact="
                  (e) => {
                    if (!e.isComposing) {
                      e.preventDefault()
                      submitQuestion()
                    }
                  }
                "
              />
              <button
                aria-label="Ask question"
                :disabled="!data || isError || !chat.input.trim() || (chat.busy && !canFollow)"
              >
                <ArrowUp :size="18" />
              </button>
            </form>
            <div class="caption">
              <button v-if="chat.busy" @click="cancel">Stop waiting</button>
              <span role="status"
                >{{
                  followUp
                    ? 'Waiting for this reply. Edit your next question to cancel.'
                    : chat.busy
                      ? 'Updating conversation…'
                      : isFetching
                        ? 'Loading messages…'
                        : 'Local tools · Live AI and sending disabled'
                }}{{ local.planningStopped ? ' · STOP' : '' }}</span
              >
              <input
                v-if="!expanded"
                type="range"
                min="0"
                max="2"
                aria-label="Assistant width"
                v-model.number="size"
              />
            </div>
          </div>
        </div>
      </div>
    </section>
  </dialog>
</template>
<style scoped src="./conversation.css"></style>
