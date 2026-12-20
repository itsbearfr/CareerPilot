<script setup lang="ts">
import { ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/local'
import { useLocal } from './useLocal'
const props = defineProps<{ roleKey: string }>()
const { run, busy, issue } = useLocal()
type Practice = {
  company: string
  title: string
  source: string
  projects: string[]
  questions: string[]
  plan: string[]
  base: { version: number } | null
}
const days = ref('7'),
  title = ref(''),
  kind = ref('review'),
  excerpt = ref(''),
  practice = ref<Practice>()
const { data, isError } = useQuery({
  queryKey: ['aurora', 'insights', days],
  queryFn: ({ signal }) =>
    api<{
      start: string
      end: string
      zone: string
      submitted: number
      saved: number
      demand: {
        skills: { label: string; count: number; unconfirmed: boolean }[]
        sample: number
        eligible: number
      }
      events: { id: string; title: string; kind: string; at: string | null; excerpt?: string }[]
    }>('/insights?days=' + days.value, 'GET', undefined, signal),
  gcTime: 0,
})
watch(
  () => props.roleKey,
  () => (practice.value = undefined),
)
async function add() {
  if (await run('/reminders', { kind: kind.value, title: title.value, excerpt: excerpt.value })) {
    title.value = ''
    excerpt.value = ''
  }
}
async function prepare() {
  practice.value = await run<Practice>(
    '/practice/' + encodeURIComponent(props.roleKey),
    {},
    'POST',
    false,
  )
}
</script>
<template>
  <div v-if="isError" role="alert">Insights unavailable.</div>
  <p role="status">{{ issue }}</p>
  <template v-if="data"
    ><section class="glass studio">
      <h2>Activity digest</h2>
      <label
        >Rolling window<select v-model="days">
          <option value="1">Day</option>
          <option value="7">Week</option>
          <option value="30">30 days</option>
        </select></label
      >
      <p>
        {{ new Date(data.start).toLocaleString(undefined, { timeZone: data.zone }) }} to
        {{ new Date(data.end).toLocaleString(undefined, { timeZone: data.zone }) }} · {{ data.zone }}
      </p>
      <p>
        {{ data.submitted }} confirmed submissions in this window · {{ data.saved }} saved across all
        dates. Mail outcomes unavailable.
      </p>
      <p>
        Observed listings · {{ data.demand.sample }} unique, {{ data.demand.eligible }} recorded as
        eligible. Undated records excluded.
      </p>
      <p v-for="s in data.demand.skills" :key="s.label">
        {{ s.label }} · {{ s.count }} listings ·
        {{ s.unconfirmed ? 'Verify experience or practise' : 'Supported by profile' }}
      </p>
      <RouterLink to="/discover">Review opportunities</RouterLink>
    </section>
    <section class="glass studio">
      <h2>Action inbox</h2>
      <form class="studio" @submit.prevent="add">
        <label>Event title<input v-model="title" required maxlength="120" /></label>
        <label
          >Type<select v-model="kind">
            <option v-for="v in ['deadline', 'interview', 'assessment', 'review', 'document']" :key="v">
              {{ v }}
            </option>
          </select></label
        >
        <label
          >Supporting text with one ISO date and timezone<textarea
            v-model="excerpt"
            required
            placeholder="Review by 2027-01-08T18:00+05:30"
            maxlength="500"
          ></textarea>
        </label>
        <button :disabled="busy">Add to inbox</button>
      </form>
      <p v-for="e in data.events" :key="e.id">
        {{ e.title }} · {{ e.kind }} ·
        {{
          e.at
            ? new Date(e.at).toLocaleString(undefined, { timeZone: data.zone }) + ' ' + data.zone
            : 'Time unresolved · ' + e.excerpt
        }}
      </p>
      <a href="/api/v2/aurora/events.ics" download>Download dated events (.ics)</a>
    </section>
    <section class="glass studio">
      <h2>Interview practice</h2>
      <button :disabled="busy || !roleKey" @click="prepare">Prepare for selected opportunity</button>
      <template v-if="practice"
        ><h3>{{ practice.company }} · {{ practice.title }}</h3>
        <p>{{ practice.source }} · CV {{ practice.base?.version ?? 'unselected' }}</p>
        <p v-for="line in practice.projects" :key="line">{{ line }}</p>
        <details v-for="q in practice.questions" :key="q">
          <summary>{{ q }}</summary>
          <label>Practise privately. This answer will be discarded.<textarea rows="4"></textarea></label>
        </details>
        <p v-for="(step, i) in practice.plan" :key="i">Day {{ i + 1 }} · {{ step }}</p></template
      >
    </section></template
  >
</template>
