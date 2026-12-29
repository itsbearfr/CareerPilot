<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { computed, nextTick, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { AgendaEntry, LocalSnapshot } from '@/types/local'
import { api, message } from '@/api/local'
import { useLocal } from '../workbench/useLocal'
import LocalRecords from './LocalRecords.vue'

const props = defineProps<{ local: LocalSnapshot }>()
import PracticePack from './PracticePack.vue'
import OutcomeReport from './OutcomeReport.vue'
import SkillDemand from './SkillDemand.vue'
const route = useRoute()
const { busy, run, issue } = useLocal()
const mode = ref('Agenda'),
  kind = ref(''),
  title = ref(''),
  newKind = ref('review'),
  value = ref(''),
  zone = ref(props.local.timezone)
const notice = ref(''),
  selected = ref(''),
  offset = ref(0),
  editing = ref(''),
  minutes = ref(60)
keepView('agenda', { kind, title, newKind, value, zone, offset, minutes })
const entries = computed(() => props.local.agenda?.entries ?? [])
const kinds = ['interview', 'assessment', 'deadline', 'availability', 'document', 'review']
const month = computed(() => {
  const start = new Date(props.local.agenda!.today.slice(0, 7) + '-01T12:00Z')
  start.setUTCMonth(start.getUTCMonth() + offset.value)
  return start
})
const matching = computed(() =>
  entries.value.filter(
    (e) =>
      (!kind.value || e.kind === kind.value) &&
      (!selected.value || e.day === selected.value) &&
      (mode.value !== 'Inbox' || e.open) &&
      (mode.value !== 'Month' || e.day?.startsWith(month.value.toISOString().slice(0, 7))) &&
      (mode.value !== 'Agenda' ||
        (e.state !== 'cancelled' && (!e.day || e.day >= props.local.agenda!.today))),
  ),
)
const displayed = computed(() => matching.value.slice(0, limit.value))
const limit = ref(25)
const days = computed(() => {
  const d = new Date(month.value),
    rows = []
  while (d.getUTCMonth() === month.value.getUTCMonth()) {
    const day = d.toISOString().slice(0, 10)
    rows.push({
      day,
      n: d.getUTCDate(),
      count: entries.value.filter(
        (e) =>
          e.day === day && (!kind.value || e.kind === kind.value) && e.state !== 'cancelled' && !e.done,
      ).length,
    })
    d.setUTCDate(d.getUTCDate() + 1)
  }
  return rows
})
const calendarTabs = ref<HTMLElement>()
async function showInbox() {
  kind.value = ''
  select('Inbox')
  await nextTick()
  const selectedTab = calendarTabs.value?.querySelector<HTMLElement>('button[aria-pressed="true"]')
  selectedTab?.focus()
  selectedTab?.scrollIntoView({ block: 'center', behavior: 'instant' })
}
function select(tab: string) {
  mode.value = tab
  selected.value = ''
  limit.value = 25
}
async function act(action: string, e?: AgendaEntry) {
  notice.value = ''
  const result = await run('/agenda', {
    action,
    id: e?.id ?? '',
    revision: e?.revision ?? 0,
    title: title.value,
    kind: newKind.value,
    value: value.value,
    zone: zone.value,
    minutes: minutes.value,
  })
  if (result) {
    notice.value = 'Saved in this workspace only.'
    editing.value = ''
    value.value = ''
    title.value = ''
  } else if (action === 'correct' && !issue.value.includes('expired'))
    issue.value =
      'Check the current revision and enter an exact date and time with UTC offset. Repeated or skipped local times require review.'
}
async function download(e: AgendaEntry) {
  try {
    const result = await api<{ ics: string }>(
      '/agenda/' + encodeURIComponent(e.id) + '/selection?revision=' + e.revision,
      'GET',
    )
    const link = document.createElement('a')
    const url = window.URL.createObjectURL(new window.Blob([result.ics], { type: 'text/calendar' }))
    link.href = url
    link.download = 'careerpilot-event.ics'
    link.click()
    setTimeout(() => window.URL.revokeObjectURL(url), 1000)
  } catch (error) {
    issue.value = message(error)
  }
}
function shift(n: number) {
  offset.value += n
  selected.value = ''
}
function details(e: AgendaEntry) {
  editing.value = editing.value === e.id ? '' : e.id
  value.value = ''
  zone.value = props.local.timezone
}
function snooze(e: AgendaEntry) {
  minutes.value = 60
  void act('snooze', e)
}
</script>
<template>
  <section v-if="local.agenda" class="studio diary" aria-label="Private calendar">
    <PracticePack v-if="local.agenda.preparation && route.query.prepare" :key="route.fullPath" />
    <SkillDemand v-if="local.agenda.preparation" />
    <details class="glass" v-if="local.report" :open="!!route.query.report">
      <summary>Analytics and private status</summary>
      <OutcomeReport :initial="local.report" :key="local.version" />
    </details>
    <div class="bar">
      <h2>Calendar &amp; actions</h2>
      <span>{{ local.timezone }} · Local only</span>
    </div>
    <p>Mailbox coverage · {{ local.agenda.coverage }}. No RSVP, booking or application changes.</p>
    <div class="cluster" ref="calendarTabs">
      <button
        v-for="tab in ['Agenda', 'Month', 'Inbox', 'History']"
        :key="tab"
        :aria-pressed="mode === tab"
        @click="select(tab)"
      >
        {{ tab }}
      </button>
      <label
        >Filter by type<select v-model="kind">
          <option value="">All events</option>
          <option v-for="k in kinds" :key="k">{{ k }}</option>
        </select></label
      >
    </div>
    <p role="status">
      {{ notice }} {{ matching.length }} calendar records · {{ local.counts.outstanding }} outstanding
      actions
    </p>
    <p v-if="issue" role="alert">{{ issue }}</p>
    <details class="glass">
      <summary>Add personal reminder</summary>
      <form class="studio" @submit.prevent="act('add')">
        <label>Reminder title<input v-model="title" required maxlength="120" /></label>
        <label
          >Reminder type<select v-model="newKind">
            <option v-for="k in kinds" :key="k">{{ k }}</option>
          </select></label
        >
        <label>ISO date or time<input v-model="value" placeholder="2027-01-11T16:00" /></label>
        <label>Original timezone<input v-model="zone" required /></label>
        <button :disabled="busy">Save personal reminder</button>
      </form>
    </details>
    <div v-if="mode === 'Month'" class="glass studio">
      <div class="bar">
        <button @click="shift(-1)">Previous</button><strong>{{ month.toISOString().slice(0, 7) }}</strong
        ><button @click="shift(1)">Next</button>
      </div>
      <div class="month-grid">
        <span v-for="day in ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa']" :key="day">{{ day }}</span>
        <button
          v-for="d in days"
          :key="d.day"
          :aria-pressed="selected === d.day"
          :style="{ gridColumnStart: d.n === 1 ? month.getUTCDay() + 1 : undefined }"
          :aria-label="d.day + ', ' + d.count + ' events'"
          @click="selected = selected === d.day ? '' : d.day"
        >
          {{ d.n }}<small v-if="d.count">{{ d.count }}</small>
        </button>
      </div>
    </div>
    <p v-if="!matching.length">
      No local records in this selection. Check coverage before assuming there are no requests.
    </p>
    <article
      v-for="e in displayed"
      :key="e.id"
      class="glass studio"
      :class="{ linked: route.query.event === e.id }"
    >
      <div class="bar">
        <h3>{{ e.title }}</h3>
        <span class="tag">{{ e.state }} · v{{ e.revision }}</span>
      </div>
      <strong>{{ e.local }} {{ e.at ? local.timezone : '' }}</strong>
      <RouterLink
        v-if="local.agenda.preparation && e.role && e.kind === 'interview'"
        :to="{ path: '/calendar', query: { prepare: '1', event: e.id } }"
        >Prepare for interview</RouterLink
      >
      <p v-if="e.reminder">Local reminder · {{ e.reminder }}</p>
      <p v-if="e.open">Review requested · Check the source, time and timezone.</p>
      <p v-if="e.done">Completed locally</p>
      <p v-else-if="e.ack">Acknowledged locally</p>
      <p v-if="e.snooze">Snoozed until {{ e.snooze }}</p>
      <details>
        <summary>Source &amp; changes</summary>
        <p>
          {{ e.source }} · {{ e.originalZone }} · {{ e.precision }}
          <span v-if="e.received">· Received {{ e.received }}</span>
        </p>
        <p v-if="e.ref">Reference {{ e.ref.slice(0, 16) }}</p>
        <RouterLink v-if="e.review" :to="{ path: '/outreach', query: { key: e.review } }"
          >Open enquiry</RouterLink
        >
        <RouterLink v-else-if="e.application" to="/applications">Open applications</RouterLink>
        <RouterLink v-else-if="e.role" to="/discover">View opportunities</RouterLink>
        <p v-for="h in e.history" :key="h.revision">
          v{{ h.revision }} · {{ h.state }} · {{ h.at || h.date || 'Unresolved' }}
        </p>
      </details>
      <div class="cluster">
        <template v-if="!e.done && e.state !== 'cancelled'">
          <button :disabled="busy" @click="details(e)">Review details</button>
          <button v-if="e.open" :disabled="busy" @click="act('acknowledge', e)">Acknowledge</button>
          <button v-if="e.open" :disabled="busy" @click="snooze(e)">Snooze 1 hour</button>
          <button :disabled="busy" @click="act('complete', e)">Complete locally</button>
        </template>
        <button
          v-if="e.day && ['personal', 'due', 'confirmed', 'rescheduled', 'cancelled'].includes(e.state)"
          @click="download(e)"
        >
          Export selected ICS
        </button>
      </div>
      <form v-if="editing === e.id" class="studio" @submit.prevent="act('correct', e)">
        <label
          >Correct date or time<input v-model="value" placeholder="2027-01-11T10:30Z" required
        /></label>
        <label>Time zone<input v-model="zone" required /></label>
        <button :disabled="busy">Save personal correction</button>
        <button v-if="e.day" type="button" :disabled="busy" @click="act('confirm', e)">
          Confirm details locally
        </button>
        <template v-if="e.at"
          ><label
            >Minutes before<input v-model.number="minutes" type="number" min="0" max="10080" /></label
          ><button type="button" :disabled="busy" @click="act('remind', e)">
            Set local reminder
          </button></template
        >
        <button v-if="e.state === 'personal'" type="button" :disabled="busy" @click="act('cancel', e)">
          Cancel reminder
        </button>
      </form>
    </article>
    <button v-if="matching.length > limit" @click="limit += 25">Show more records</button>
    <LocalRecords :local="local" view="actions">
      <template #calendar-action>
        <button type="button" @click="showInbox">Review local actions</button>
      </template>
    </LocalRecords>
  </section>
</template>
<style scoped>
.diary article {
  padding: 1rem;
  overflow-wrap: anywhere;
}
.diary .linked {
  outline: 2px solid var(--accent);
}
.diary button {
  min-height: 44px;
}
.diary .cluster {
  flex-wrap: wrap;
}
.diary input,
.diary select {
  max-width: 100%;
}
</style>
