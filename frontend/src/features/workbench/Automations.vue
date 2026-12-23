<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import JobPanel from './JobPanel.vue'
import SimulationReviews from './SimulationReviews.vue'
import { useRoute } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { api, message, WorkspaceError } from '@/api/local'
import { useConversation } from '@/stores/conversation'
import { useWorkspace } from '@/stores/workspace'

type Plan = {
  days: number[]
  hour: number
  minute: number
  zone: string
  expires_days: number
  steps: string[]
  capacity: number
  recent: boolean
  pending: string[]
  spec: {
    roles: string[]
    mode: string
    country: string
    graduate: number | null
    amount: number | null
    limit: number
    unpaid: string
    lookback: number
  }
}
type Proposal = { summary: string; rule: Plan; question: string; blocked: string }
type Preview = Proposal & {
  stamp: string
  upcoming: string[]
  rows: number
  raw: Record<string, number>
  duplicates: number
  observed: string
  cutoff: string
  coverage: number
  counts: Record<string, number>
  samples: Record<string, { key: string; company: string; title: string; reason: string }[]>
}
type Version = { name: string; revision: number; created: string; expires: string; rule: Plan }
type Saved = {
  uid: string
  version: number
  versions: Version[]
  summary: string
  expired: boolean
  status: string
  upcoming: string[]
}
type Run = {
  review?: {
    days: number
    pending: number
    urgent: number
    unresolved: number
    links: { id: string; kind: string; day: string }[]
    upcoming: number
    dates: string[]
    changes: string[]
    month: { simulation: boolean; cohort: { originals: number; responders: number | null } }
  }
  packs?: string[]
  name: string
  id: string
  job: string
  mode: string
  status: string
  revision: number
  at: string
  started?: string
  completed?: string
  steps: Record<string, string>
  info?: Preview
  outputs: string[]
  holds: { key: string; reason: string }[]
  digest?: { shortlist: string[]; events: Record<string, number> }
  task: { error?: string; progress: number; cancellable: boolean; resumable: boolean }
}
type Index = {
  reports?: boolean
  practice?: boolean
  simulation: boolean
  asOf: string
  runs: Run[]
  templates: Record<string, Proposal>
  rules: Saved[]
  previews: number
}
const route = useRoute(),
  chat = useConversation(),
  client = useQueryClient(),
  store = useWorkspace()
const data = ref<Index>(),
  rule = ref<Plan>(),
  preview = ref<Preview>(),
  base = ref<Saved>(),
  restore = ref(0)
const prompt = ref(''),
  title = ref('Morning review'),
  thread = ref(''),
  summary = ref(''),
  issue = ref(''),
  notice = ref(''),
  busy = ref(false)
const errorBox = ref<HTMLElement>(),
  editor = ref<HTMLElement>()
const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const roles = 'ai backend frontend ml data design software nlp devops marketing'.split(' ')
const current = (r: Saved) => r.versions[r.versions.length - 1]!
const selected = computed(() =>
  Object.values(data.value?.templates ?? {}).find(
    (t) => t.rule.steps.join() === rule.value?.steps.join(),
  ),
)
function invalidate() {
  preview.value = undefined
  summary.value = ''
  notice.value = ''
  restore.value = 0
}
watch([rule, title], invalidate, { deep: true, flush: 'sync' })
async function run(fn: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  issue.value = ''
  notice.value = ''
  try {
    await fn()
  } catch (e) {
    issue.value =
      e instanceof WorkspaceError && e.status === 422
        ? 'Check the schedule, timezone, role filters and limits. Enquiries require a contact lookback.'
        : e instanceof WorkspaceError && e.status === 409
          ? 'Inputs or revision changed. Reload and preview again.'
          : message(e)
  } finally {
    busy.value = false
    if (issue.value) {
      await nextTick()
      errorBox.value?.focus()
    }
  }
}
function open(plan: Plan, name: string, proposal = '', saved?: Saved, revision = 0) {
  rule.value = JSON.parse(JSON.stringify(plan))
  title.value = name
  base.value = saved
  restore.value = revision
  summary.value = proposal
  issue.value = ''
  void nextTick(() => editor.value?.focus())
}
async function load() {
  data.value = await api<Index>('/automations', 'GET')
}
watch(
  () => route.query.turn,
  (turn) =>
    run(async () => {
      await load()
      if (turn) {
        const log = await api<{ turns: { id: string; thread: string; automation?: Proposal }[] }>(
          '/assistant',
          'GET',
        )
        const found = log.turns.find((t) => t.id === turn)
        if (!found?.automation) {
          issue.value = 'Proposal unavailable. Reopen your conversation.'
          return
        }
        thread.value = found.thread
        open(found.automation.rule, 'Morning review', found.automation.summary)
      }
    }),
  { immediate: true },
)
const post = <T,>(action: string, body: object) => api<T>('/automations', 'POST', { action, ...body })
function interpret() {
  void run(async () => {
    const p = await post<Proposal>('compile', { prompt: prompt.value, rule: rule.value })
    if (!p.rule) {
      issue.value = p.question
      return
    }
    open(p.rule, title.value, p.summary, base.value)
    prompt.value = ''
  })
}
function normalize() {
  const p = rule.value!
  p.days.sort((a, b) => a - b)
  p.spec.limit = p.capacity
  p.spec.unpaid = p.spec.amount ? 'exclude' : 'include'
  if ((p.spec.amount as unknown) === '') p.spec.amount = null
  if ((p.spec.graduate as unknown) === '') p.spec.graduate = null
  return p
}
function choose(steps: string[]) {
  const p = rule.value!
  p.steps = steps.slice()
  p.pending = p.pending.filter((x) => x !== 'draft')
}
function confirmZone() {
  if (rule.value) rule.value.pending = rule.value.pending.filter((x) => x !== 'zone')
}
function apply(action: string) {
  void run(async () => {
    const plan = normalize()
    const params = {
      rule: plan,
      uid: base.value?.uid ?? '',
      version: base.value?.version ?? 0,
      name: title.value,
      restore: restore.value,
    }
    if (action === 'chat') {
      const id = thread.value || window.crypto.randomUUID()
      await api('/assistant', 'POST', {
        ...store.versions,
        thread: id,
        text: 'Review my edited automation',
        automation: plan,
        operation: window.crypto.randomUUID(),
      })
      await Promise.all(
        ['aurora', 'conversations'].map((k) => client.invalidateQueries({ queryKey: [k] })),
      )
      thread.value = id
      chat.select(id)
      chat.start()
    } else if (action === 'preview') {
      preview.value = await post<Preview>(action, params)
      summary.value = preview.value.summary
      notice.value = 'Preview ready. No jobs or drafts created.'
    } else {
      await post(action, { ...params, stamp: preview.value?.stamp })
      rule.value = undefined
      preview.value = undefined
      base.value = undefined
      await load()
      notice.value = 'Saved inactive. No schedule enabled.'
    }
  })
}
function control(action: string, r: Saved) {
  void run(async () => {
    await post(action, { uid: r.uid, version: r.version })
    if (base.value?.uid === r.uid) rule.value = undefined
    await load()
    notice.value = 'Rule updated. Scheduling stays off.'
  })
}
function differences(r: Saved, v: Version) {
  const a = current(r).rule,
    b = v.rule
  return (
    (Object.keys(a) as (keyof Plan)[])
      .filter((k) => JSON.stringify(a[k]) !== JSON.stringify(b[k]))
      .map((k) => (k === 'spec' ? 'filters' : k))
      .join(', ') || 'same criteria'
  )
}
const panel = ref<InstanceType<typeof JobPanel>>()
function refresh() {
  return run(async () => {
    await load()
    await panel.value?.refresh()
  })
}
function locate(id: string) {
  const card = document.getElementById('job-' + id)
  const target = card ?? document.querySelector<HTMLElement>('.job-list')
  target?.scrollIntoView({ block: 'center' })
  target?.focus()
  if (!card) notice.value = 'Use Older jobs to find ' + id.slice(0, 8)
}
function jobAction(id: string, action: string) {
  void run(async () => {
    await api('/jobs/' + id + '/' + action, 'POST')
    await load()
    await panel.value?.refresh()
  })
}
function rehearse(r: Saved) {
  void run(async () => {
    const outcome = await api<{ replay: boolean }>('/automations/simulate', 'POST', {
      uid: r.uid,
      revision: r.versions.length,
      at: data.value!.asOf,
    })
    await load()
    await panel.value?.refresh()
    notice.value = outcome.replay
      ? 'Reopened existing rehearsal.'
      : 'Simulation recorded. Follow progress in Local jobs.'
  })
}
</script>
<template>
  <section class="inner-page studio automations">
    <header>
      <h1>Automations</h1>
      <p>Stored catalogue · No refresh · Scheduling off</p>
      <p>Review only. No sends, applications or approvals.</p>
    </header>
    <p v-if="issue" ref="errorBox" role="alert" tabindex="-1">
      {{ issue }} <button @click="run(load)">Reload</button>
    </p>
    <p role="status">{{ notice }}</p>
    <template v-if="data">
      <p v-if="data.simulation">Disposable simulation · Test clock {{ data.asOf }}</p>
      <SimulationReviews
        v-if="data.simulation && route.query.trial"
        :run-id="String(route.query.trial)"
      />
      <article class="glass studio">
        <h2>Describe a rule</h2>
        <label
          >Request or clarification<textarea
            rows="3"
            v-model="prompt"
            maxlength="1500"
            placeholder="Every weekday at 8 AM India time, find…"
          ></textarea>
        </label>
        <button :disabled="busy || !prompt.trim()" @click="interpret">Interpret request</button>
        <details>
          <summary>Start from a template</summary>
          <div class="cluster">
            <button
              v-for="(p, label) in data.templates"
              :key="label"
              :disabled="busy"
              @click="open(p.rule, String(label), p.summary)"
            >
              {{ label }}
            </button>
          </div>
        </details>
      </article>
      <form v-if="rule" class="glass studio" @submit.prevent="apply('preview')">
        <h2 ref="editor" tabindex="-1">
          {{ restore ? 'Restore revision ' + restore : 'Proposed rule' }}
        </h2>
        <p v-if="summary">{{ summary }}</p>
        <fieldset :disabled="busy" class="studio">
          <label>Revision name<input v-model="title" maxlength="60" required /></label>
          <strong v-if="rule.pending.includes('draft')"
            >Which drafts should I prepare for review?</strong
          >
          <div class="cluster">
            <button
              type="button"
              :aria-pressed="rule.steps.includes('draft')"
              @click="choose(['find', 'draft'])"
            >
              Unsent enquiry drafts</button
            ><button
              type="button"
              :aria-pressed="rule.steps.includes('cv')"
              @click="choose(['find', 'cv'])"
            >
              Separate CV drafts
            </button>
          </div>
          <label
            >Ordered actions<select
              :value="rule.steps.join()"
              @change="choose(($event.target as HTMLSelectElement).value.split(','))"
            >
              <option v-for="(p, key) in data.templates" :key="key" :value="p.rule.steps.join()">
                {{ key }} · {{ p.rule.steps.join(' → ') }}
              </option>
            </select></label
          >
          <p v-if="rule.steps.includes('interview') && data.practice">
            Requires one confirmed round and a reviewed CV choice. Rehearses a private copy.
          </p>
          <p v-if="selected?.blocked">{{ selected.blocked }}</p>
          <p v-if="rule.steps.includes('draft')">
            Requires current enquiry permission, contact clearance and complete history.
          </p>
          <p v-if="rule.steps.includes('cv')">Confirmed profile facts only. No attachments.</p>
          <fieldset>
            <legend>Repeat on</legend>
            <div class="cluster">
              <label v-for="(d, i) in days" :key="d"
                ><input type="checkbox" v-model="rule.days" :value="i" />{{ d }}</label
              >
            </div>
          </fieldset>
          <div class="fields">
            <label
              >Hour<input type="number" min="0" max="23" required v-model.number="rule.hour"
            /></label>
            <label
              >Minute<input type="number" min="0" max="59" required v-model.number="rule.minute"
            /></label>
            <label>Timezone<input required v-model="rule.zone" @change="confirmZone" /></label>
            <label
              >Valid for days<input
                type="number"
                min="1"
                max="90"
                required
                v-model.number="rule.expires_days"
            /></label>
          </div>
          <button v-if="rule.pending.includes('zone')" type="button" @click="confirmZone">
            Confirm timezone
          </button>
          <fieldset>
            <legend>Any selected role family</legend>
            <div class="cluster">
              <label v-for="r in roles" :key="r"
                ><input type="checkbox" v-model="rule.spec.roles" :value="r" />{{ r }}</label
              >
            </div>
          </fieldset>
          <div class="fields">
            <label
              >Work mode<select v-model="rule.spec.mode">
                <option value="">Any</option>
                <option>remote</option>
                <option>hybrid</option>
                <option>onsite</option>
              </select></label
            >
            <label
              >Open to<select v-model="rule.spec.country">
                <option value="">Any</option>
                <option>India</option>
              </select></label
            >
            <label
              >Graduation year<input
                v-model.number="rule.spec.graduate"
                type="number"
                min="1950"
                max="2150"
            /></label>
            <label
              >Minimum INR per month<input v-model.number="rule.spec.amount" type="number" min="1"
            /></label>
            <label
              >Exclude contacts within days<input
                type="number"
                min="0"
                max="365"
                required
                v-model.number="rule.spec.lookback"
            /></label>
            <label
              >Result cap<input type="number" min="1" max="20" required v-model.number="rule.capacity"
            /></label>
          </div>
          <label><input type="checkbox" v-model="rule.recent" /> Posted within 7 days</label>
          <p>Review unknown eligibility or pay separately. One result per company.</p>
          <div class="cluster">
            <button :disabled="!!rule.pending.length">Preview rule</button>
            <button type="button" @click="apply('chat')">Review in chat</button>
          </div>
        </fieldset>
        <section v-if="preview" class="studio" aria-label="Preview results">
          <h3>Projected dates · {{ rule.zone }}</h3>
          <p v-for="at in preview.upcoming" :key="at">{{ at.replace('T', ' ').slice(0, 16) }}</p>
          <p>
            {{ preview.rows }} rows · {{ preview.duplicates }} duplicates · Latest observation
            {{ preview.observed || 'unknown' }}
          </p>
          <p v-if="preview.cutoff">
            Contact cutoff {{ preview.cutoff }} · {{ preview.coverage }} companies marked complete.
            Partial coverage holds affected drafts.
          </p>
          <p>
            R5 · {{ preview.raw.matches }} matches · {{ preview.raw.review }} review ·
            {{ preview.raw.excluded }} excluded
          </p>
          <details v-for="(items, key) in preview.samples" :key="key" :open="key === 'selected'">
            <summary>{{ key }} · {{ preview.counts[key] }}</summary>
            <p v-for="i in items" :key="i.key">{{ i.company }} · {{ i.title }} · {{ i.reason }}</p>
          </details>
          <button type="button" :disabled="busy" @click="apply('save')">Save inactive</button>
        </section>
      </form>
      <h2>Saved rules</h2>
      <p v-if="!data.rules.length">No saved rules.</p>
      <article class="glass studio" v-for="r in data.rules" :key="r.uid">
        <h3>
          {{ current(r).name }} · v{{ r.versions.length }} · {{ r.expired ? 'expired' : r.status }}
        </h3>
        <p>{{ r.summary }}</p>
        <p>Valid until {{ current(r).expires }}</p>
        <p v-if="r.status === 'test eligible' && r.upcoming.length">
          Next eligible test slot · {{ r.upcoming[0] }}
        </p>
        <button
          v-if="
            data.simulation &&
            r.status === 'inactive' &&
            !r.expired &&
            (['find', 'digest', 'draft', 'cv'].includes(current(r).rule.steps.at(-1)!) ||
              (data.practice && current(r).rule.steps.at(-1) === 'interview') ||
              (data.reports && current(r).rule.steps.at(-1) === 'analytics'))
          "
          :disabled="busy"
          @click="rehearse(r)"
        >
          Simulate once
        </button>
        <template v-if="r.status !== 'cancelled'">
          <div class="cluster">
            <button :disabled="busy" @click="open(current(r).rule, current(r).name, r.summary, r)">
              Revise
            </button>
            <button
              v-for="a in [r.status === 'paused' ? 'resume' : 'pause', 'cancel']"
              :key="a"
              :disabled="busy"
              @click="control(a, r)"
            >
              {{ a }}
            </button>
          </div>
          <details>
            <summary>Revision history</summary>
            <section v-for="v in r.versions" :key="v.revision">
              <p>v{{ v.revision }} · {{ v.name }} · {{ v.created }} · {{ differences(r, v) }}</p>
              <button
                v-if="v.revision !== r.versions.length"
                :disabled="busy"
                @click="open(v.rule, v.name, '', r, v.revision)"
              >
                Restore v{{ v.revision }} as new
              </button>
            </section>
          </details>
        </template>
      </article>
      <section v-if="data.simulation" aria-label="Rehearsal history" class="studio">
        <div class="cluster">
          <h2>Rehearsal history</h2>
          <button :disabled="busy" @click="refresh">Refresh runs</button>
        </div>
        <p v-if="!data.runs.length">No runs yet. Previews do not run jobs.</p>
        <article class="glass studio" v-for="item in data.runs" :key="item.id">
          <h3>{{ item.name }} · v{{ item.revision }} · {{ item.status }}</h3>
          <p>{{ item.mode === 'manual' ? 'Manual simulation' : 'Synthetic trigger' }} · {{ item.at }}</p>
          <p>
            Started {{ item.started || 'pending' }} ·
            {{ item.completed ? 'Finished ' + item.completed : 'Not completed' }}
          </p>
          <div class="cluster">
            <strong v-for="(status, step) in item.steps" :key="step">{{ step }} · {{ status }}</strong>
          </div>
          <template v-if="item.info">
            <p>
              {{ item.info.raw.matches }} search matches · {{ item.info.counts.selected }} selected ·
              {{ item.info.counts.beyond }} beyond limit · {{ item.info.counts.review }} to check ·
              {{ item.info.counts.excluded }} excluded · {{ item.info.counts.held }} held
            </p>
            <p>
              {{ item.info.rows }} stored rows · {{ item.info.duplicates }} duplicates ·
              {{ item.info.coverage }} companies with complete records
            </p>
            <details v-for="group in ['held', 'excluded', 'review']" :key="group">
              <summary>{{ group }} · {{ item.info.counts[group] }}</summary>
              <p v-for="entry in item.info.samples[group]" :key="entry.key">
                {{ entry.company }} · {{ entry.reason }}
              </p>
            </details>
          </template>
          <p v-for="hold in item.holds" :key="hold.key">Held · {{ hold.reason }}</p>
          <RouterLink
            v-for="id in item.packs"
            :key="id"
            :to="{ path: '/calendar', query: { prepare: '1', event: id } }"
            >Open reviewed interview pack</RouterLink
          >
          <div v-if="item.review">
            <strong
              >Private {{ item.review.days === 1 ? 'daily' : 'weekly' }} review ·
              {{ item.review.pending }} open actions · {{ item.review.upcoming }} upcoming</strong
            >
            <p>
              {{ item.review.urgent }} due today · {{ item.review.unresolved }} unresolved dates ·
              Changes
              {{ item.review.changes.join(', ') || 'None recorded' }}
            </p>
            <div class="cluster">
              <RouterLink to="/calendar">Review agenda and action inbox</RouterLink>
              <RouterLink
                v-for="e in item.review.links"
                :key="e.id"
                :to="{ path: '/calendar', query: { event: e.id } }"
                >{{ e.kind }} · {{ e.day }}</RouterLink
              >
            </div>
            <RouterLink to="/calendar?report=1"
              >Inspect analytics · {{ item.review.month.cohort.originals }} originals this month ·
              {{ item.review.month.cohort.responders ?? 'Unknown' }} responding threads</RouterLink
            >
          </div>
          <p v-if="item.digest">
            Private digest · {{ item.digest.shortlist.length }} shortlisted ·
            {{ Object.values(item.digest.events).reduce((a, b) => a + b, 0) }} local events
          </p>
          <RouterLink
            v-if="item.outputs.length && !item.steps.interview"
            :to="{ path: item.steps.cv ? '/automations' : '/outreach', query: { trial: item.id } }"
            >{{ item.steps.cv ? 'Open CV drafts' : 'Open in Outreach' }} ·
            {{ item.outputs.length }}</RouterLink
          >
          <div class="cluster">
            <button @click="locate(item.job)">
              Local jobs · {{ item.job.slice(0, 8) }} · {{ item.task.progress }}%
            </button>
            <button v-if="item.task.resumable" :disabled="busy" @click="jobAction(item.job, 'resume')">
              Resume safe work
            </button>
            <button v-if="item.task.cancellable" :disabled="busy" @click="jobAction(item.job, 'cancel')">
              Cancel job
            </button>
          </div>
          <p v-if="item.task.error">Check Local jobs · {{ item.task.error.replaceAll('_', ' ') }}</p>
        </article>
        <JobPanel ref="panel" @settled="refresh" />
      </section>
    </template>
  </section>
</template>
<style scoped>
.automations {
  max-width: 58rem;
  margin: auto;
  overflow-wrap: anywhere;
}
.fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr));
  gap: 1rem;
}
fieldset {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
}
label,
button,
summary {
  min-height: 44px;
}
.cluster label {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}
input[type='checkbox'] {
  width: 1.2rem;
  min-height: 1.2rem;
}
input,
select,
textarea {
  min-width: 0;
  max-width: 100%;
}
button[aria-pressed='true'] {
  outline: 2px solid currentColor;
}
:focus-visible {
  outline: 3px solid currentColor;
  outline-offset: 3px;
}
</style>
