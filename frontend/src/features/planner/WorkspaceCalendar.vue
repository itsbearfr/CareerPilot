<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import AgendaPanel from './AgendaPanel.vue'
import { computed, ref } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { api, stamp, message, WorkspaceError } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import type { LocalSnapshot } from '@/types/local'
import LocalRecords from './LocalRecords.vue'
const props = defineProps<{ local: LocalSnapshot }>()
const client = useQueryClient(),
  store = useWorkspace()
const monthly = ref(false),
  offset = ref(0),
  selected = ref(''),
  title = ref(''),
  at = ref(''),
  kind = ref('interview'),
  busy = ref(false),
  error = ref('')
keepView('calendar', { monthly, offset, title, at, kind })
function key(instant: string) {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: props.local.timezone }).format(new Date(instant))
}
const first = computed(() => {
  const date = new Date(key(props.local.asOf) + 'T00:00:00Z')
  date.setUTCDate(1)
  date.setUTCMonth(date.getUTCMonth() + offset.value)
  return date
})
const days = computed(() => {
  const d = new Date(first.value),
    result = []
  while (d.getUTCMonth() === first.value.getUTCMonth()) {
    const date = d.toISOString().slice(0, 10)
    result.push({
      date,
      day: d.getUTCDate(),
      events: props.local.events.filter((e) => key(e.at) === date),
    })
    d.setUTCDate(d.getUTCDate() + 1)
  }
  return result
})
function move(delta: number) {
  offset.value += delta
  selected.value = ''
}
const selectedEvents = computed(() =>
  days.value.filter((d) => !selected.value || d.date === selected.value).flatMap((d) => d.events),
)
const preview = computed(() =>
  at.value && Number.isFinite(Date.parse(at.value))
    ? stamp(at.value, props.local.timezone, { dateStyle: 'full', timeStyle: 'short' })
    : '',
)
async function add() {
  if (!preview.value || busy.value || !title.value.trim()) return
  busy.value = true
  error.value = ''
  try {
    await api('/api/workflows', 'POST', {
      action: 'deadline',
      expected_version: store.versions?.version,
      payload: { title: title.value.trim(), at: new Date(at.value).toISOString(), kind: kind.value },
    })
    title.value = ''
    at.value = ''
    monthly.value = false
    store.notify('Local event recorded')
  } catch (e) {
    if (e instanceof WorkspaceError && e.status === 401) store.fail(e)
    error.value = message(e) + ' Check the agenda before entering another event.'
  } finally {
    await client.invalidateQueries()
    busy.value = false
  }
}
</script>
<template>
  <AgendaPanel v-if="local.agenda" :local="local" /><template v-else>
    <div class="bar">
      <div class="cluster">
        <button :aria-pressed="!monthly" @click="monthly = false">Agenda</button
        ><button :aria-pressed="monthly" @click="monthly = true">Month</button>
      </div>
      <span>{{ local.timezone }} · From today</span>
    </div>
    <details class="glass">
      <summary>Add local event</summary>
      <form class="studio" @submit.prevent="add">
        <div class="fields">
          <label>Event title<input required maxlength="199" v-model="title" /></label
          ><label
            >Type<select v-model="kind">
              <option>interview</option>
              <option>assessment</option>
              <option>deadline</option>
            </select></label
          >
          <label>Device time<input type="datetime-local" v-model="at" required /></label>
        </div>
        <p v-if="preview">{{ preview }} · {{ local.timezone }}</p>
        <p class="hint">No invitations or reminders. Earlier dates remain in the original workspace.</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="busy || !title.trim() || !preview">Save event</button>
      </form>
    </details>
    <div v-if="monthly" class="glass studio">
      <div class="bar">
        <button :disabled="!offset" @click="move(-1)">Previous</button>
        <h2>
          {{ first.toLocaleDateString('en-US', { timeZone: 'UTC', month: 'long', year: 'numeric' }) }}
        </h2>
        <button @click="move(1)">Next</button>
      </div>
      <div class="month-grid">
        <span v-for="d in ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa']" :key="d">{{ d }}</span>
        <button
          v-for="d in days"
          :key="d.date"
          :style="{ gridColumnStart: d.day === 1 ? first.getUTCDay() + 1 : undefined }"
          :aria-label="d.date + ', ' + d.events.length + ' events'"
          :aria-pressed="d.date === selected"
          @click="selected = selected === d.date ? '' : d.date"
        >
          {{ d.day }}<small v-if="d.events.length">● {{ d.events.length }}</small>
        </button>
      </div>
      <p v-if="!selectedEvents.length">No recorded events for this selection.</p>
      <p v-for="event in selectedEvents" :key="event.id">
        {{ stamp(event.at, local.timezone, { dateStyle: 'medium', timeStyle: 'short' }) }} ·
        {{ event.kind }} · {{ event.title }}
      </p>
    </div>
    <div v-else class="glass"><LocalRecords :local="local" view="calendar" /></div>
    <div class="glass"><LocalRecords :local="local" view="actions" /></div>
  </template>
</template>
<style>
.month-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  text-align: center;
}
.studio .month-grid button:not([data-slot]) {
  padding: 3px;
  border-radius: 9px;
  min-width: 0;
}
.month-grid small {
  display: block;
  color: var(--accent);
}
</style>
