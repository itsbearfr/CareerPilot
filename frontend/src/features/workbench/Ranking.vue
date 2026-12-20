<script setup lang="ts">
import { ref } from 'vue'
import { api } from '@/api/local'
import { useQuery } from '@tanstack/vue-query'
import { useLocal } from './useLocal'
const { run, busy, issue } = useLocal()
type Spec = Record<string, number | string | string[] | boolean | null>
type Item = {
  key: string
  company: string
  title: string
  matched: string[]
  unconfirmed: string[]
  projects: string[]
  reasons: string[]
  scoreVersion: string
  preference: string[]
  priority: number
  observed: string
  source: string
  days: number | null
}
const fields = {
  roles: 'Roles',
  required: 'Required listing terms',
  preferred: 'Preferred terms',
  locations: 'Locations',
  exclude: 'Excluded companies',
}
const values = ref<Record<string, string>>({
  currency: 'INR',
  period: 'month',
  unknown_pay: 'review',
  unpaid: 'include',
  retrieval: 'keyword',
})
const name = ref(''),
  results = ref<Record<string, Item[]>>(),
  feedback = ref('')
const expanded = ref(false)
const { data } = useQuery({
  enabled: expanded,
  queryKey: ['aurora', 'rank-history'],
  queryFn: ({ signal }) =>
    api<{ methods: string[]; saved: Record<string, Spec>; recent: Spec[] }>(
      '/ranking',
      'GET',
      undefined,
      signal,
    ),
  gcTime: 0,
})
function restore(q: Spec, label = '') {
  values.value = Object.fromEntries(
    Object.entries(q).map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : String(v ?? '')]),
  )
  name.value = label
  results.value = undefined
}
async function find() {
  const spec: Spec = {}
  for (const [k, v] of Object.entries(values.value)) {
    if (!v) continue
    spec[k] =
      k in fields
        ? v
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean)
        : ['amount', 'graduate', 'limit', 'lookback', 'minimum_months'].includes(k)
          ? Number(v)
          : k === 'paid_only'
            ? v === 'true'
            : v
  }
  results.value = await run<Record<string, Item[]>>('/ranking', { spec, save_as: name.value.trim() })
}
async function note(key: string, answer: string) {
  if (await run('/feedback', { key, answer }, 'PUT')) feedback.value = 'Feedback recorded locally.'
}
</script>
<template>
  <details class="refine" @toggle="expanded = ($event.target as HTMLDetailsElement).open">
    <summary>Personalised search &amp; match evidence</summary>
    <p>
      Separate multiple terms with commas. Required terms must all appear in the listing. A blank name
      keeps this in recent searches only.
    </p>
    <button v-for="(q, n) in data?.saved" :key="n" @click="restore(q, String(n))">{{ n }}</button>
    <button v-for="(q, i) in data?.recent" :key="i" @click="restore(q)">Recent {{ i + 1 }}</button>
    <form @submit.prevent="find">
      <label
        v-for="(label, k) in {
          ...fields,
          country: 'Eligible country',
          industry: 'Industry',
          employer_type: 'Employer type',
          currency: 'Currency',
        }"
        :key="k"
        >{{ label }}<input v-model="values[k]"
      /></label>
      <label
        v-for="(label, k) in {
          graduate: 'Graduation year',
          amount: 'Minimum pay',
          lookback: 'Days since contact',
          minimum_months: 'Minimum months',
          limit: 'Limit per group',
        }"
        :key="k"
        >{{ label
        }}<input
          :value="values[k]"
          type="number"
          min="0"
          @input="values[k] = ($event.target as HTMLInputElement).value"
      /></label>
      <label>Posted since<input v-model="values.after" type="date" /></label>
      <label
        v-for="(opts, k) in {
          mode: ['', 'remote', 'onsite', 'hybrid'],
          period: ['month', 'year', 'once', 'hour'],
          unpaid: ['include', 'exclude'],
          unknown_pay: ['review', 'exclude', 'include'],
          retrieval: data?.methods ?? ['keyword', 'bm25'],
        }"
        :key="k"
        >{{ k.replace('_', ' ')
        }}<select v-model="values[k]">
          <option v-for="v in opts" :key="v" :value="v">{{ v || 'Any' }}</option>
        </select></label
      >
      <label>Save as<input v-model="name" maxlength="60" /></label>
      <button :disabled="busy">Check matches</button>
    </form>
    <p role="status">{{ issue || feedback }}</p>
    <section v-for="(items, bucket) in results" :key="bucket">
      <h3>{{ bucket }} · {{ items.length }}</h3>
      <details v-for="job in items" :key="job.key">
        <summary>{{ job.company }} · {{ job.title }} · Priority {{ job.priority }}</summary>
        <p>
          {{ job.reasons.join(' · ') || 'Passes the selected filters' }}. Review required before acting.
        </p>
        <p>
          Skills supported by your profile — {{ job.matched.join(', ') || 'None recorded' }}. Unconfirmed
          — {{ job.unconfirmed.join(', ') || 'None listed' }}. Preferred terms —
          {{ job.preference.join(', ') || 'None' }}. Related projects — {{ job.projects.length }}.
        </p>
        <p>
          {{ job.source }} · {{ job.observed || 'Observation time missing' }} · {{ job.scoreVersion }}
        </p>
        <button
          v-for="a in ['relevant', 'wrong location', 'duplicate', 'no longer interested']"
          :key="a"
          :disabled="busy"
          @click="note(job.key, a)"
        >
          {{ a }}
        </button>
      </details>
    </section>
  </details>
</template>
<style scoped>
.refine {
  margin-block: 1rem;
  overflow-wrap: anywhere;
}
form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
  gap: 0.65rem;
}
label {
  display: grid;
  gap: 0.25rem;
  min-width: 0;
}
summary,
button {
  cursor: pointer;
  min-height: 44px;
  padding: 0.65rem;
}
button,
input,
select {
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  border-radius: 0.7rem;
  padding: 0.6rem;
  min-width: 0;
}
button:hover {
  background: color-mix(in srgb, currentColor 10%, transparent);
}
button {
  margin: 0.2rem;
}
option {
  background: Canvas;
  color: CanvasText;
}
</style>
