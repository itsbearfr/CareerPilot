<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { computed, ref, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api, personal, scope } from '@/api/local'
import { useLocal } from './useLocal'

const props = defineProps<{ text: string }>()
const { run, busy, issue, store } = useLocal()
type Spec = Record<string, string | string[] | number | boolean | null>
type Item = {
  key: string
  canonicalId: string
  title: string
  company: string
  matched: string[]
  unconfirmed: string[]
  projects: string[]
  preference: string[]
  priority: number
  reasons: string[]
  days: number | null
  observed: string | null
  fresh: boolean
  weights: Record<string, number | null>
  scoreVersion: string
  assessment: {
    rerankScore?: number
    version: string
    eligibility: string
    applicationReadiness: string
    technicalFit: number | null
    preferenceFit: { settings: string[] }
    pay: string
    location: string
    mode: string
    sourceLabel: string
    upstream: string | null
    profileSignals: { kind: string; source: string; status: string }[]
    evidence: { code: string; state: string; value: string; reason: string; source: string }[]
  }
}
type Results = {
  groups: Record<string, Item[]>
  info: {
    totals: Record<string, number>
    offset: number
    limit: number
    method: string
    fallback?: string
    rerankFallback?: string
    reranked?: number
    rerankRevision?: string
  }
  profileVersion: number | null
  spec: Spec
}
const labels: Record<string, string> = {
  matches: 'Matches',
  review: 'Missing evidence',
  excluded: 'Excluded',
}
const lists = {
  roles: 'Roles · any',
  required: 'Required listing terms · all',
  preferred: 'Preferred terms',
  locations: 'Locations',
  exclude: 'Excluded companies',
}
const initial = {
  currency: 'INR',
  period: 'month',
  unknown_pay: 'review',
  unknowns: 'review',
  unpaid: 'include',
  retrieval: 'keyword',
}
const values = ref<Record<string, string>>({ ...initial })
const expanded = ref(false),
  name = ref(''),
  message = ref(''),
  results = ref<Results>()
keepView('ranking', { values, name })
const pair = ref<Item[]>([])
const preview = ref<{ matches: Item[]; sends: number }>()
const { data, isError, refetch } = useQuery({
  enabled: expanded,
  queryKey: ['aurora', 'rank-history', scope ?? 'operator'],
  queryFn: ({ signal }) =>
    api<{
      methods: string[]
      reranker: boolean
      saved: Record<string, Spec>
      recent: Spec[]
      feedback: Record<string, string>
    }>('/ranking', 'GET', undefined, signal),
  gcTime: 0,
  retry: false,
})
const current = computed(() => results.value?.info)
const page = computed(() => (current.value ? 1 + current.value.offset / current.value.limit : 1))
const more = computed(
  () =>
    current.value && Math.max(...Object.values(current.value.totals)) > page.value * current.value.limit,
)
const readable = (text: string) => text.replaceAll('_', ' ')
const opted = ref(false)
const erase = ref(false)
const trialStatus = ref('')
const held: Record<string, string> = {
  provenance: 'Earlier labels lack current policy evidence. Relabel them or clear this trial.',
  minimum: 'At least 100 distinct labels are needed.',
  time: 'The oldest 80% must end before the newest 20% begins.',
  company: 'An employer appears on both sides of the split. Withdraw overlapping labels.',
  train: 'The earlier labels need both answers.',
  test: 'The later labels need both answers.',
}
async function experiment(
  action: 'label' | 'evaluate' | 'forget' | 'clear',
  key?: string,
  value?: number,
) {
  const snapshot = results.value
  trialStatus.value = ''
  const result = await run<{
    count: number
    held?: string
    weight: number
    train: number
    test: number
    held_out_error: number
    baseline: number
  }>(
    '/ranking/experiment',
    {
      action,
      key,
      value,
      consent: opted.value,
      ...(action === 'label' ? { spec: snapshot?.spec, profileVersion: snapshot?.profileVersion } : {}),
    },
    'POST',
    action !== 'evaluate',
  )
  if (!result) {
    if (issue.value.startsWith('Check the entered'))
      trialStatus.value =
        'Use a role or skill term, at most 500 matching manual records and at most 500 labels.'
    return
  }
  erase.value = false
  const total = result.count + (result.count === 1 ? ' label stored. ' : ' labels stored. ')
  if (action !== 'evaluate') {
    trialStatus.value = total
    return
  }
  trialStatus.value =
    total +
    (result.held
      ? held[result.held]
      : 'Fit on ' +
        result.train +
        ', checked on ' +
        result.test +
        '. Keyword weight ' +
        Math.round(100 * result.weight) +
        '%. Held-out mean squared error ' +
        result.held_out_error.toFixed(3) +
        ' versus ' +
        result.baseline.toFixed(3) +
        ' for keyword alone. Lower is better.')
}
function clear() {
  results.value = undefined
  preview.value = undefined
  pair.value = []
  message.value = ''
}
watch(values, clear, { deep: true, flush: 'sync' })
watch(() => store.versions?.profileVersion, clear, { flush: 'sync' })
watch(
  () => store.versions?.version,
  () => {
    if (!busy.value) clear()
  },
)
function restore(spec: Spec, label = '') {
  values.value = {
    ...initial,
    ...Object.fromEntries(
      Object.entries(spec).map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : String(v ?? '')]),
    ),
  }
  name.value = label
}
function form() {
  const spec: Spec = {}
  for (const [k, v] of Object.entries(values.value)) {
    if (!v) continue
    spec[k] =
      k in lists
        ? v
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean)
        : ['amount', 'graduate', 'limit', 'lookback', 'minimum_months', 'rerank_k'].includes(k)
          ? Number(v)
          : k === 'paid_only'
            ? v === 'true'
            : v
  }
  return spec
}
async function useText() {
  const spec = await run<Spec>('/ranking/interpret', { text: props.text }, 'POST', false)
  if (spec) restore(spec)
}
async function find(requestedPage?: number) {
  const index = requestedPage ?? 1
  const requestedName = requestedPage === undefined ? name.value.trim() : ''
  const spec = form(),
    stamp = JSON.stringify(spec)
  clear()
  const response = await run<Results>('/ranking', {
    spec,
    save_as: requestedName,
    page: index,
    details: true,
    profileVersion: store.versions?.profileVersion,
  })
  if (
    response &&
    stamp === JSON.stringify(form()) &&
    response.profileVersion === store.versions?.profileVersion
  ) {
    results.value = response
    if (requestedName) message.value = 'Search saved privately.'
  }
}
async function simulate() {
  const request = results.value
  if (!request) return
  const response = await run<{ matches: Item[]; sends: number }>(
    '/rules',
    {
      action: 'preview',
      profileVersion: request.profileVersion,
      rule: { hour: 8, capacity: Math.min(20, request.info.limit), steps: ['find'], spec: request.spec },
    },
    'POST',
    false,
  )
  if (request === results.value) preview.value = response
}
async function note(key: string, answer: string) {
  if (await run('/feedback', { key, answer }, 'PUT'))
    message.value = answer === 'clear' ? 'Feedback removed.' : 'Feedback recorded locally.'
}
async function forget(label = '') {
  if (await run('/ranking/forget', { name: label }, 'PUT')) {
    if (label === name.value) name.value = ''
    message.value = label ? 'Saved search removed.' : 'Recent searches cleared.'
  }
}
function compare(item: Item) {
  const id = item.canonicalId
  if (pair.value.some((j) => j.canonicalId === id))
    pair.value = pair.value.filter((j) => j.canonicalId !== id)
  else if (pair.value.length < 2) pair.value.push(item)
}
</script>
<template>
  <details class="refine glass" @toggle="expanded = ($event.target as HTMLDetailsElement).open">
    <summary><h2>Personalised search &amp; match evidence</h2></summary>
    <div class="inside">
      <p>
        Use commas to separate terms. Every required term must appear in the listing. Remote work alone
        does not establish country eligibility.
      </p>
      <div class="cluster">
        <RouterLink to="/profile">Edit profile preferences and availability</RouterLink>
        <button v-if="text" :disabled="busy" @click="useText">Use search box criteria</button>
      </div>
      <p v-if="isError" role="alert">
        Search history unavailable. <button @click="refetch()">Retry</button>
      </p>
      <div v-if="data && (data.recent.length || Object.keys(data.saved).length)">
        <strong>Private searches</strong>
        <div v-for="(q, n) in data.saved" :key="n" class="cluster">
          <button @click="restore(q, String(n))">{{ n }}</button>
          <button :disabled="busy" :aria-label="'Remove saved search ' + n" @click="forget(String(n))">
            Remove
          </button>
        </div>
        <details v-if="data.recent.length">
          <summary>Recent searches · {{ data.recent.length }}</summary>
          <button v-for="(q, i) in data.recent" :key="i" @click="restore(q)">
            Recent {{ i + 1 }} ·
            {{
              [q.mode, ...(Array.isArray(q.roles) ? q.roles : []), q.country, q.amount]
                .filter(Boolean)
                .join(' · ') || 'All roles'
            }}
          </button>
          <button :disabled="busy" @click="forget()">Clear recent searches</button>
        </details>
      </div>
      <details v-if="personal">
        <summary>Local relevance experiment</summary>
        <p>
          Choose a role or skill term and check matches. Label current manual matches below. Each choice
          saves a listing key, employer hash, time, policy and profile revision, two scores and your
          answer privately until you withdraw it. A new answer replaces the old one.
        </p>
        <p>
          Use at least 100 listings, with both answers in each time period and different employers across
          the split. The trial fits a keyword and BM25 blend on the earliest 80% and checks the rest.
          These are your own labels. Search stays unchanged.
        </p>
        <label
          ><input v-model="opted" type="checkbox" :disabled="busy" /> Allow local experiment labels and
          evaluation this session</label
        >
        <div class="cluster">
          <button :disabled="!opted || busy" @click="experiment('evaluate')">Evaluate labels</button>
          <button v-if="!erase" :disabled="busy" @click="erase = true">Clear experiment labels</button>
          <template v-else>
            <button :disabled="busy" @click="experiment('clear')">
              Confirm removal of all experiment labels
            </button>
            <button :disabled="busy" @click="erase = false">Cancel removal</button>
          </template>
        </div>
        <p role="status">{{ trialStatus }}</p>
      </details>
      <form @submit.prevent="find()">
        <fieldset :disabled="busy">
          <legend>Search criteria</legend>
          <div class="fields">
            <label
              v-for="(label, k) in {
                ...lists,
                country: 'Eligible country',
                authorization: 'Work permission country',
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
                :min="k === 'limit' || k === 'minimum_months' ? 1 : 0"
                :max="k === 'limit' ? 50 : undefined"
                @input="values[k] = ($event.target as HTMLInputElement).value"
            /></label>
            <label
              v-for="(label, k) in {
                after: 'Posted since',
                available_from: 'Available from',
                available_until: 'Available until',
              }"
              :key="k"
              >{{ label }}<input v-model="values[k]" type="date"
            /></label>
            <label
              v-for="(opts, k) in {
                mode: ['', 'remote', 'onsite', 'hybrid'],
                period: ['month', 'year', 'once', 'hour'],
                unpaid: ['include', 'exclude'],
                unknown_pay: ['review', 'exclude', 'include'],
                unknowns: ['review', 'exclude', 'include'],
                retrieval: data?.methods ?? ['keyword', 'bm25'],
              }"
              :key="k"
              >{{ k === 'unknowns' ? 'Other unknowns' : readable(k)
              }}<select v-model="values[k]">
                <option v-for="v in opts" :key="v" :value="v">{{ v || 'Any' }}</option>
              </select></label
            >
            <label
              >Local reranker · top matches (0–20)
              <input
                type="number"
                min="0"
                max="20"
                :disabled="!data?.reranker"
                :value="values.rerank_k || '0'"
                @input="values.rerank_k = ($event.target as HTMLInputElement).value"
              />
            </label>
            <label>Save as<input v-model="name" maxlength="60" placeholder="Optional name" /></label>
          </div>
          <p>
            Including unknowns keeps uncertain values visible. No currency or pay-period conversions are
            made.
          </p>
          <p v-if="data && !data.reranker" class="hint">
            No verified local reranker. Search keeps its usual ordering.
          </p>
          <p v-else-if="data?.reranker" class="hint">
            Optional reranking compares eligible matches with your search terms on this computer. Zero
            keeps the usual ordering.
          </p>
          <button type="submit" class="primary">Check matches</button>
          <button type="button" @click="restore({})">Reset criteria</button>
        </fieldset>
      </form>
      <p role="status" aria-live="polite">{{ busy ? 'Checking…' : issue || message }}</p>
      <template v-if="results && current">
        <div class="cluster">
          <strong>{{ current.method }} · page {{ page }}</strong>
          <button :disabled="busy || page === 1" @click="find(page - 1)">Previous group page</button>
          <button :disabled="busy || !more" @click="find(page + 1)">Next group page</button>
          <button :disabled="busy" @click="simulate">Preview inactive rule</button>
        </div>
        <p v-if="current.reranked" class="hint">
          Local model reordered the top {{ current.reranked }} eligible matches. Model revision
          {{ current.rerankRevision?.slice(0, 10) }}. Priority is unchanged.
        </p>
        <p v-if="current.rerankFallback" class="hint">
          Reranking unavailable · {{ readable(current.rerankFallback) }}
        </p>
        <p v-if="current.fallback" class="hint">Fallback · {{ readable(current.fallback) }}</p>
        <p class="hint">
          Priority orders local results. It does not predict selection or authorize an application.
        </p>
        <section v-if="preview">
          <h3>Inactive preview · {{ preview.sends }} sends</h3>
          <p>First page of matching roles. No schedule is created.</p>
          <p v-for="job in preview.matches" :key="job.canonicalId">
            {{ job.company }} · {{ job.title }}
          </p>
        </section>
        <div v-if="pair.length" class="pair">
          <section v-for="item in pair" :key="item.canonicalId">
            <h3>{{ item.company }} · {{ item.title }}</h3>
            <p>
              {{ item.assessment.location }} · {{ item.assessment.mode }} · {{ item.assessment.pay }}
            </p>
            <p>{{ readable(item.assessment.eligibility) }} · Priority {{ item.priority }}</p>
            <p>Supported skills · {{ item.matched.join(', ') || 'No overlap recorded' }}</p>
            <button @click="compare(item)">Remove from comparison</button>
          </section>
          <p v-if="pair.length === 1">Choose a second role to compare.</p>
        </div>
        <section v-for="(items, bucket) in results.groups" :key="bucket">
          <h3>{{ labels[bucket] }} · {{ current.totals[bucket] }}</h3>
          <p v-if="bucket === 'matches' && !current.totals[bucket]">
            No matches. Review missing evidence and exclusions below.
          </p>
          <details v-for="job in items" :key="job.canonicalId" class="decision">
            <summary>{{ job.company }} · {{ job.title }} · Priority {{ job.priority }}</summary>
            <strong>{{
              bucket === 'excluded'
                ? 'Why excluded?'
                : bucket === 'review'
                  ? 'What needs review?'
                  : 'Why this role?'
            }}</strong>
            <p>
              {{ job.reasons.join(' · ') || readable(job.assessment.eligibility) }} ·
              {{ job.assessment.pay }}
            </p>
            <ul>
              <li v-for="(e, i) in job.assessment.evidence" :key="i">
                {{ e.reason }} · {{ e.value }} · {{ e.source }} ({{ e.state }})
              </li>
            </ul>
            <p>
              Technical fit · {{ job.assessment.technicalFit ?? 'Unknown' }} · Supported skills —
              {{ job.matched.join(', ') || 'None recorded' }}. Missing evidence —
              {{ job.unconfirmed.join(', ') || 'None listed' }}.
            </p>
            <p>
              Preference fit ·
              {{
                [...job.preference, ...job.assessment.preferenceFit.settings].join(', ') ||
                'No preference signals'
              }}. Related projects inferred from term overlap · {{ job.projects.length }}.
            </p>
            <p>
              Eligibility · {{ readable(job.assessment.eligibility) }}. Application readiness ·
              {{ readable(job.assessment.applicationReadiness) }}.
            </p>
            <p>
              {{ job.assessment.sourceLabel || 'Source unverified' }} {{ job.assessment.upstream }} ·
              {{ job.observed || 'Observation time missing' }} ·
              {{ job.fresh ? 'Fresh' : 'Freshness unconfirmed or older' }} ·
              {{ job.days === null ? 'Deadline unknown' : job.days + ' days to deadline' }}
            </p>
            <p class="hint">
              <span v-if="job.assessment.rerankScore != null"
                >Local ordering score {{ job.assessment.rerankScore.toFixed(3) }} ·
              </span>
              {{ job.scoreVersion }} · {{ job.assessment.version }} ·
              <span v-for="(v, k) in job.weights" :key="k">{{ k }} {{ v ?? 'unknown' }} · </span>
            </p>
            <button
              :aria-pressed="pair.some((j) => j.canonicalId === job.canonicalId)"
              :disabled="pair.length === 2 && !pair.includes(job)"
              @click="compare(job)"
            >
              Compare role
            </button>
            <button
              v-for="a in ['relevant', 'wrong location', 'duplicate', 'no longer interested']"
              :key="a"
              :aria-pressed="data?.feedback[job.key] === a"
              :disabled="busy"
              @click="note(job.key, a)"
            >
              {{ a }}
            </button>
            <div
              v-if="personal && opted && bucket === 'matches' && job.assessment.sourceLabel === 'manual'"
              class="cluster"
            >
              <button :disabled="busy" @click="experiment('label', job.key, 1)">
                Relevant for experiment
              </button>
              <button :disabled="busy" @click="experiment('label', job.key, 0)">
                Not relevant for experiment
              </button>
              <button :disabled="busy" @click="experiment('forget', job.key)">
                Withdraw trial label
              </button>
            </div>
            <button v-if="data?.feedback[job.key]" :disabled="busy" @click="note(job.key, 'clear')">
              Undo feedback
            </button>
          </details>
        </section>
      </template>
    </div>
  </details>
</template>
<style scoped>
summary h2 {
  display: inline;
  font: inherit;
  margin: 0;
}
.refine {
  margin-block: 1rem;
  overflow-wrap: anywhere;
}
.refine {
  padding: 0.4rem clamp(0.7rem, 2vw, 1.5rem);
  min-width: 0;
}
.inside {
  padding: 0.5rem 0 1rem;
}
fieldset {
  margin: 0;
  padding: 0;
  min-width: 0;
  border: none;
}
legend {
  font-weight: 600;
  margin-bottom: 0.8rem;
}
.cluster {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.6rem;
}
.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  gap: 1rem;
}
.pair section,
.decision[open] {
  background: var(--quiet);
  padding: 0.9rem;
  border-radius: 1rem;
}
.decision {
  border-top: 1px solid var(--line);
  margin: 0.4rem 0;
}
.hint {
  color: var(--muted);
}
button[aria-pressed='true'] {
  background: var(--active);
  color: var(--accent);
}
:focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 3px;
}
.fields {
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
  max-width: calc(100% - 0.4rem);
  overflow-wrap: anywhere;
}
option {
  background: Canvas;
  color: CanvasText;
}
</style>
