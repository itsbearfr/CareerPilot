<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { ref, onBeforeUnmount } from 'vue'
import { api, message, stamp } from '@/api/local'
import type { ActivityReport } from '@/types/local'
const props = defineProps<{ initial: ActivityReport }>()
type Row = {
  id: string
  kind: string
  link: string
  at: string
  company: string
  role: string
  resume: string
  strategy: string
  source: string
  outcomes: { kind: string; at: string; link: string }[]
}
type Detail = ActivityReport & { items: Row[]; groups: Record<string, number>; total: number }
const start = ref(props.initial.start),
  end = ref(props.initial.end),
  zone = ref(props.initial.zone)
const shown = ref('source'),
  metric = ref('originals'),
  group = ref('source'),
  page = ref(1),
  detail = ref<Detail>()
keepView('report', { start, end, zone, group })
const data = ref(props.initial),
  issue = ref(''),
  busy = ref(false)
const labels: Record<string, string> = {
  discoveries: 'Distinct observed roles',
  evaluated: 'Evaluated roles',
  eligible: 'Eligible roles',
  saved: 'Saved roles',
  drafts: 'Review drafts',
  submissions: 'Supported applications',
  originals: 'First enquiries',
  followups: 'Follow-ups',
  accepted: 'Provider acceptances',
  bounces: 'Bounced originals',
  human: 'Human messages',
  threads: 'Threads with a human reply',
  interviews: 'Confirmed interviews',
  offers: 'Offers',
}
let controller: AbortController | undefined
onBeforeUnmount(() => controller?.abort())
function time(at: string) {
  return stamp(at, data.value.zone, { dateStyle: 'medium', timeStyle: 'short' })
}
async function load(kind = metric.value, requestedPage?: number) {
  const n = requestedPage ?? 1
  controller?.abort()
  const req = new window.AbortController()
  controller = req
  busy.value = true
  issue.value = ''
  detail.value = undefined
  try {
    const query = new window.URLSearchParams({
      start: requestedPage === undefined ? start.value : data.value.start,
      end: requestedPage === undefined ? end.value : data.value.end,
      zone: requestedPage === undefined ? zone.value : data.value.zone,
      metric: kind,
      dimension: requestedPage === undefined ? group.value : shown.value,
      page: String(n),
    })
    const dimension = requestedPage === undefined ? group.value : shown.value
    const r = await api<Detail>('/reports/records?' + query, 'GET', undefined, req.signal)
    if (!req.signal.aborted) {
      detail.value = r
      data.value = r
      shown.value = dimension
      metric.value = kind
      page.value = n
    }
  } catch (e) {
    if (!req.signal.aborted) issue.value = message(e) + ' Check dates and timezone.'
  } finally {
    if (!req.signal.aborted) busy.value = false
  }
}
</script>
<template>
  <section class="glass studio outcomes" aria-label="Analytics">
    <div class="bar">
      <h2>Analytics</h2>
      <strong>{{ data.simulation ? 'Simulation · no real sends' : 'Local records' }}</strong>
    </div>
    <form class="studio" @submit.prevent="load()">
      <div class="fields">
        <label>From<input type="date" v-model="start" required /></label>
        <label>Until (exclusive)<input type="date" v-model="end" required /></label>
        <label>Reporting timezone<input v-model="zone" required maxlength="64" /></label>
        <label
          >Group by<select v-model="group">
            <option v-for="d in ['source', 'role', 'company', 'resume', 'strategy']" :key="d">
              {{ d }}
            </option>
          </select></label
        >
      </div>
      <button :disabled="busy">Review records</button>
    </form>
    <p role="alert" v-if="issue">{{ issue }}</p>
    <p role="status">
      {{ busy ? 'Loading…' : data.start + ' through ' + data.end + ' (exclusive) · ' + data.zone }} ·
      Observed through {{ time(data.cutoff) }}
    </p>
    <h3>First enquiries in this period</h3>
    <p>
      {{ data.cohort.responders ?? 'Unknown' }} / {{ data.cohort.originals }} replied ·
      {{ data.cohort.rate === null ? 'Rate not available' : (100 * data.cohort.rate).toFixed(1) + '%' }}
      · {{ data.cohort.pending ?? 'Unknown' }} pending
    </p>
    <p>
      Median first human response ·
      {{ data.cohort.medianHours === null ? 'Not available' : data.cohort.medianHours + ' hours' }}.
      {{ data.cohort.interviews }} linked interviews through observation. Bounced enquiries stay in the
      denominator.
    </p>
    <p>
      Monitoring · {{ data.coverage }}. Missing coverage limits conclusions. Acceptances do not confirm
      delivery. Small samples cannot establish cause.
    </p>
    <h3>Applications submitted in this period</h3>
    <p>
      {{ data.applications.submitted }} supported submissions · {{ data.applications.interviews }} with
      an interview · {{ data.applications.offers }} with an offer through observation. Application email
      replies are unavailable.
    </p>
    <h3>Within the period</h3>
    <p>Choose a measure to inspect its sources. Unknown means no verified count.</p>
    <div v-for="(label, k) in labels" :key="k" class="metric">
      <button :aria-pressed="metric === k" :disabled="busy" @click="load(String(k))">{{ label }}</button>
      <meter
        v-if="data.counts[k] != null"
        min="0"
        :max="Math.max(1, ...Object.values(data.counts).map((v) => v ?? 0))"
        :value="data.counts[k] ?? 0"
        :aria-label="label"
      ></meter
      ><span>{{ data.counts[k] ?? 'Unknown' }}</span>
    </div>
    <section v-if="detail" class="studio records">
      <h3>{{ labels[metric] }} · {{ detail.total }} recorded</h3>
      <table>
        <caption>
          Breakdown by
          {{
            shown
          }}
        </caption>
        <tbody>
          <tr v-for="(count, label) in detail.groups" :key="label">
            <th scope="row">{{ label }}</th>
            <td>{{ count }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!detail.items.length">No supporting records in this selection.</p>
      <article v-for="r in detail.items" :key="r.id">
        <RouterLink :to="r.link">{{ r.company }} · {{ r.role }}</RouterLink>
        <p>
          {{ time(r.at) }} · {{ r.id.slice(0, 12) }} · {{ r.source }} · CV {{ r.resume }} ·
          {{ r.strategy }}
        </p>
        <p v-for="(out, i) in r.outcomes" :key="i">
          <RouterLink :to="out.link">{{ out.kind }} · {{ time(out.at) }}</RouterLink>
        </p>
      </article>
      <div class="cluster">
        <button :disabled="page === 1 || busy" @click="load(metric, page - 1)">Previous records</button
        ><button :disabled="page * 30 >= detail.total || busy" @click="load(metric, page + 1)">
          More records
        </button>
      </div>
    </section>
    <details>
      <summary>Private status</summary>
      <p>
        {{ data.status.pending }} pending jobs · {{ data.status.held }} held or unresolved · Last
        completion {{ data.status.last ? time(data.status.last) : 'unavailable' }}
      </p>
      <p>
        Oldest monitoring check · {{ data.status.checked ? time(data.status.checked) : 'Unavailable' }}
      </p>
      <p>{{ data.status.unevaluated }} catalogue roles without a recorded eligibility decision</p>
      <p v-for="(n, k) in data.status.undated" :key="k">{{ k }} · {{ n }} undated</p>
      <RouterLink to="/automations">Private digests and Local jobs</RouterLink>
    </details>
  </section>
</template>
<style scoped>
.outcomes {
  padding: 1rem;
  overflow-wrap: anywhere;
  min-width: 0;
}
.metric {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(36px, 1fr) auto;
  align-items: center;
  gap: 0.6rem;
}
.metric button {
  text-align: left;
  white-space: normal;
  min-height: 42px;
}
.metric meter {
  width: 100%;
}
.outcomes input,
.outcomes select {
  max-width: 100%;
  min-width: 0;
}
.records article {
  padding: 0.8rem 0;
  border-top: 1px solid currentColor;
}
.records th {
  text-align: left;
}
</style>
