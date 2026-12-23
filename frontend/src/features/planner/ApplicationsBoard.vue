<script setup lang="ts">
import { ref, computed } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import type { LocalSnapshot, Tracked } from '@/types/local'
import { api, stamp, message, WorkspaceError } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import AccessibleModal from '@/components/ui/AccessibleModal.vue'
import { useConversation } from '@/stores/conversation'
const chat = useConversation()
const props = defineProps<{ local: LocalSnapshot }>()
const client = useQueryClient(),
  store = useWorkspace()
const selected = ref<Tracked>(),
  dragged = ref<Tracked>(),
  target = ref(''),
  note = ref(''),
  confirm = ref(false),
  busy = ref(false),
  error = ref('')
const search = ref(''),
  filter = ref(''),
  list = ref(false),
  order = ref('updated')
const stages = computed(() => [
  ...new Set(props.local.applications.flatMap((r) => [r.status, ...(r.targets || [])])),
])
const records = computed(() => {
  const rows = props.local.applications.filter(
    (a) =>
      (!filter.value || a.status === filter.value) &&
      (a.title + ' ' + a.company).toLowerCase().includes(search.value.toLowerCase().trim()),
  )
  return order.value === 'updated' ? rows : rows.sort((a, b) => a.company.localeCompare(b.company))
})
const columns = computed(() => (list.value ? ['all'] : filter.value ? [filter.value] : stages.value))
function open(a: Tracked, to = '') {
  selected.value = a
  target.value = to
  note.value = ''
  confirm.value = false
  error.value = ''
}
function drop(stage: string) {
  if (dragged.value?.targets?.includes(stage)) open(dragged.value, stage)
  dragged.value = undefined
}
function when(at?: string) {
  return at
    ? stamp(at, props.local.timezone, { dateStyle: 'medium', timeStyle: 'short' })
    : 'Not recorded'
}
async function report() {
  const row = selected.value
  if (!row || busy.value || !confirm.value || !target.value) return
  busy.value = true
  try {
    await api('/stage', 'POST', {
      id: row.id,
      version: row.version,
      target: target.value,
      note: note.value,
      confirm: true,
    })
    selected.value = undefined
    filter.value = ''
    store.notify('Stage recorded locally')
  } catch (e) {
    if (e instanceof WorkspaceError && e.status === 401) store.fail(e)
    error.value = message(e) + ' Review the current record before another change.'
    selected.value = undefined
  } finally {
    await client.invalidateQueries()
    busy.value = false
  }
}
function discuss(a: Tracked) {
  chat.start({ kind: 'application', key: a.id, label: a.title + ' · ' + a.company })
  selected.value = undefined
}
</script>
<template>
  <RouterLink v-if="local.agenda" to="/calendar"
    >Calendar · {{ local.counts.outstanding }} outstanding actions</RouterLink
  >
  <div class="bar">
    <div class="cluster">
      <button :aria-pressed="!list" @click="list = false">Board</button
      ><button :aria-pressed="list" @click="list = true">List</button>
    </div>
    <span role="status"
      >{{ records.length }} assisted {{ records.length === 1 ? 'application' : 'applications' }}</span
    >
  </div>
  <div class="fields">
    <label>Search applications<input type="search" v-model="search" /></label>
    <label
      >Stage<select v-model="filter">
        <option value="">All stages</option>
        <option v-for="stage in stages" :key="stage" :value="stage">
          {{ stage.replaceAll('_', ' ') }}
        </option>
      </select></label
    >
    <label
      >Order<select v-model="order">
        <option value="updated">Recently changed</option>
        <option value="company">Company</option>
      </select></label
    >
  </div>
  <p class="hint">
    Open a record to review its timeline and permitted changes. Dragging to a highlighted stage also
    opens confirmation.
  </p>
  <p v-if="error" role="alert">{{ error }}</p>
  <p v-if="!records.length" class="glass">No matching assisted applications.</p>
  <div
    v-else
    class="kanban"
    :class="{ stack: list }"
    tabindex="0"
    aria-label="Application stages"
    role="region"
  >
    <section
      v-for="stage in columns"
      :key="stage"
      class="lane"
      :class="{ allowed: dragged?.targets?.includes(stage) }"
      @dragover.prevent
      @drop.prevent="drop(stage)"
    >
      <h2>
        {{ stage.replaceAll('_', ' ') }} · {{ records.filter((a) => list || a.status === stage).length }}
      </h2>
      <button
        v-for="r in records.filter((a) => list || a.status === stage)"
        :key="r.id"
        class="app-card glass"
        :draggable="!!r.targets?.length"
        @dragstart="dragged = r"
        @dragend="dragged = undefined"
        @click="open(r)"
      >
        <strong>{{ r.title }}</strong><span>{{ r.company }}</span
        ><span class="hint">{{ r.status.replaceAll('_', ' ') }}</span
        ><small>{{ when(r.at) }}</small>
        <span v-if="r.status === 'needs_verification'">Held · Do not retry</span>
      </button>
    </section>
  </div>
  <AccessibleModal v-if="selected" title="Application record" @close="selected = undefined">
    <div class="panel-body studio">
      <h3>{{ selected.title }} · {{ selected.company }}</h3>
      <RouterLink
        v-if="local.agenda?.preparation"
        :to="{ path: '/calendar', query: { prepare: '1', application: selected.id } }"
        >Prepare for interview</RouterLink
      >
      <button v-if="local.localAssistant" class="text-action" @click="discuss(selected)">
        Ask about this application
      </button>
      <dl class="facts">
        <dt>Stage</dt>
        <dd>{{ selected.status.replaceAll('_', ' ') }}</dd>
        <dt>Method</dt>
        <dd>Assisted · {{ selected.owner }}</dd>
        <dt>Created</dt>
        <dd>{{ when(selected.created) }}</dd>
        <dt>Submission record</dt>
        <dd>
          {{ when(selected.submittedAt) }}{{ selected.submittedAt ? ' · See original evidence' : '' }}
        </dd>
        <dt>Résumé version</dt>
        <dd>{{ selected.resume || 'Not recorded' }}</dd>
      </dl>
      <h3>History</h3>
      <ol>
        <li v-for="(event, i) in selected.history" :key="i" class="brief-row">
          <strong>{{ event.to.replaceAll('_', ' ') }}</strong><span
            >{{ event.action.replaceAll('_', ' ') }} · {{ when(event.at) }}</span
          >
        </li>
      </ol>
      <a href="/">Review evidence and private notes in original workspace</a>
      <form v-if="selected.targets?.length" class="studio" @submit.prevent="report">
        <label
          >Record outcome<select
            aria-label="Record outcome"
            v-model="target"
            required
            @change="confirm = false"
          >
            <option value="">Choose stage</option>
            <option v-for="t in selected.targets" :key="t">{{ t }}</option>
          </select></label
        >
        <label
          >Evidence note<textarea v-model="note" maxlength="4000" required @input="confirm = false" />
        </label>
        <label class="consent"
          ><input type="checkbox" v-model="confirm" required />I confirm this reported outcome and note.
          This adds a permanent local history entry.</label
        >
        <button class="primary" :disabled="busy || !note.trim() || !target || !confirm">
          Confirm stage change
        </button>
      </form>
      <p v-else class="hint">
        {{
          selected.status === 'needs_verification'
            ? 'Held for manual reconciliation. Do not retry.'
            : 'No manual stage change available here.'
        }}
      </p>
    </div></AccessibleModal
  >
</template>
<style>
.kanban {
  display: flex;
  gap: 14px;
  align-items: stretch;
  overflow: auto;
  scroll-snap-type: x proximity;
  padding: 4px;
  min-width: 0;
}
.lane {
  display: flex;
  flex-direction: column;
  gap: 14px;
  background: var(--quiet);
  padding: 14px;
  border-radius: 18px;
  flex: 1 0 min(270px, 100%);
  scroll-snap-align: start;
  border: 1px solid var(--line);
  min-height: 160px;
}
.lane.allowed {
  border-color: var(--accent);
}
.lane h2 {
  font-size: 16px;
  text-transform: capitalize;
}
.kanban .lane .app-card {
  display: grid;
  text-align: left;
  gap: 8px;
  padding: 16px;
  background: var(--surface);
}
.app-card[draggable='true'] {
  cursor: grab;
}
.stack .lane {
  flex-basis: 100%;
}
.stack .lane .app-card {
  grid-template-columns: repeat(auto-fit, minmax(min(160px, 100%), 1fr));
}
.studio .consent {
  display: flex;
  gap: 10px;
  align-items: center;
  line-height: 1.6;
}
</style>
