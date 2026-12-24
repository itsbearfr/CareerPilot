<script setup lang="ts">
import SimulationReviews from './SimulationReviews.vue'
import { computed, ref, watch, onBeforeUnmount, nextTick } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { api, message } from '@/api/local'
import { useConversation } from '@/stores/conversation'

type Evidence = {
  source?: string
  observed?: string
  reason?: string
  purpose?: string
  skills?: string[]
}
type Decision = 'approve' | 'simulate' | 'recover' | 'reconcile' | 'reply' | 'poll'
type Draft = {
  approvedUntil?: string
  rawHash?: string
  packageHash?: string
  changedFields?: string[]
  receipt?: string
  delivery?: string
  accepted?: boolean
  timeline?: {
    coverage: string
    checked?: string
    decision: string
    recovery?: string
    watch: string
    watchExpiry?: string
    events: {
      id: string
      at: string
      human: boolean
      category: string
      date?: { original: string; timezone?: string; needs_review: boolean }
      suggestion?: string
      reminder?: string
    }[]
    proposals?: { sequence: number; due_at: string }[]
  }
  key?: string
  revision?: number
  status?: string
  roleKey: string
  thread?: string
  turn?: string
  binding: string
  title: string
  company: string
  route: string
  kind: string
  recipient: string
  subject: string
  alternative: string
  body: string
  grounded: string
  cover: string
  sender?: string
  profileVersion: number
  listingAt?: string
  proof: Evidence
  holds: string[]
  expires?: string
  remaining: number
  invitation?: string
  instruction?: string
  optional: boolean
  documents: { id: string; version: number; base: boolean }[]
  claims: { text: string; source: string; id: string }[]
  attachment?: { version: number; sha256: string; size_bytes: number }
  verifiedSubject: string
  history?: {
    action?: string
    at?: string
    revision: number
    binding: string
    attachment?: { sha256: string }
  }[]
  scope: {
    followup?: {
      days: number[]
      maximum: number
      zone: string
      window: string[]
      monitorSeconds: number
      perCycle: number
    }
    calendar?: string
    proposal: boolean
    role: string
    location: string
    version: number
  }
}
type Queue = {
  version: number
  simulation: boolean
  items: Draft[]
  activeReviews: number
  watch: { key: string; company: string }[]
}
const route = useRoute(),
  router = useRouter(),
  client = useQueryClient(),
  chat = useConversation()
const queue = ref<Queue>(),
  preview = ref<Draft>(),
  busy = ref(false),
  issue = ref(''),
  notice = ref('')
const editor = ref<HTMLElement>()
const key = computed(() => String(route.query.key || ''))
const saved = computed(() => queue.value?.items.find((v) => v.key === key.value))
const form = ref({
  subject: '',
  body: '',
  recipient: '',
  document: '',
  role: '',
  location: '',
  calendar: '',
})
const checked = ref(''),
  stored = ref('')
const fingerprint = computed(() => JSON.stringify(form.value))
const changed = computed(() => checked.value !== fingerprint.value)
const dirty = computed(() => !!preview.value && stored.value !== fingerprint.value)
let controller: AbortController | undefined
function restore(d: Draft) {
  form.value.body = d.grounded
  form.value.subject = d.verifiedSubject
}
function reset(d: Draft) {
  form.value = {
    subject: d.subject,
    body: d.body,
    recipient: d.recipient,
    document: d.attachment?.sha256 || '',
    role: d.scope.proposal ? d.scope.role : '',
    calendar: d.scope.calendar || '',
    location: d.scope.proposal ? d.scope.location : '',
  }
}
function payload() {
  const f = form.value
  return {
    key: key.value,
    version: queue.value?.version,
    revision: saved.value?.revision ?? 0,
    turn: route.query.turn || null,
    subject: f.subject || null,
    body: f.body || null,
    recipient: f.recipient,
    document: f.document || null,
    role: f.role,
    location: f.location,
    calendar: f.calendar,
  }
}
async function load() {
  controller?.abort()
  const guard = (controller = new AbortController())
  busy.value = true
  issue.value = ''
  preview.value = undefined
  queue.value = undefined
  try {
    const data = await api<Queue>('/outreach', 'GET', undefined, guard.signal)
    if (guard.signal.aborted) return
    queue.value = data
    if (key.value) {
      const existing = saved.value
      if (existing) reset(existing)
      const target = existing
        ? payload()
        : { key: key.value, turn: route.query.turn || null, version: data.version }
      const d =
        existing && existing.status !== 'review' && existing.status !== 'paused'
          ? existing
          : await api<Draft>('/outreach', 'POST', target, guard.signal)
      if (guard.signal.aborted) return
      preview.value = d
      reset(d)
      stored.value = checked.value = fingerprint.value
      await nextTick()
      editor.value?.focus()
    }
  } catch (e) {
    if (!guard.signal.aborted) issue.value = message(e)
  } finally {
    if (!guard.signal.aborted) busy.value = false
  }
}
watch(
  () => route.fullPath,
  () => {
    notice.value = ''
    void load()
  },
  { immediate: true },
)
onBeforeUnmount(() => controller?.abort())
onBeforeRouteLeave(() => !dirty.value || window.confirm('Discard your unsaved changes?'))
function jump(id: string) {
  if (!dirty.value || window.confirm('Discard your unsaved changes?'))
    void router.push({ path: '/outreach', query: { key: id } })
}
async function update(action: 'inspect' | 'save' | 'pause' | 'withdraw') {
  if (!preview.value || busy.value) return
  if (
    action !== 'inspect' &&
    action !== 'save' &&
    dirty.value &&
    !window.confirm('Discard your unsaved changes?')
  )
    return
  const guard = controller
  busy.value = true
  issue.value = ''
  notice.value = ''
  try {
    const d = await api<Draft>(
      '/outreach',
      'POST',
      {
        ...payload(),
        action,
        operation: action === 'inspect' ? null : window.crypto.randomUUID(),
        binding: preview.value.binding,
      },
      guard?.signal,
    )
    if (guard?.signal.aborted) return
    if (action === 'inspect') {
      preview.value = d
      checked.value = fingerprint.value
      notice.value = 'Evidence rechecked. Review any holds before saving.'
    } else {
      stored.value = fingerprint.value
      await client.invalidateQueries({ queryKey: ['aurora'] })
      if (guard?.signal.aborted) return
      if (d.key !== key.value) await router.replace({ path: '/outreach', query: { key: d.key } })
      else await load()
      notice.value = 'Review updated. No message sent.'
    }
  } catch (e) {
    if (!guard?.signal.aborted) issue.value = message(e)
  } finally {
    if (!guard?.signal.aborted) busy.value = false
  }
}
const differences = computed(() => {
  const d = saved.value
  if (!d) return []
  return Array.from(
    new Set([
      ...(preview.value?.changedFields || []),
      ...(['subject', 'body', 'recipient'] as const).filter((k) => form.value[k] !== d[k]),
      ...(form.value.document !== (d.attachment?.sha256 || '') ? ['attachment'] : []),
    ]),
  )
})
async function decide(action: Decision) {
  const item = saved.value,
    guard = controller
  if (!item || !queue.value?.simulation || busy.value || dirty.value || !guard) return
  busy.value = true
  issue.value = notice.value = ''
  try {
    if (action === 'reply' || action === 'poll')
      await api(
        '/outreach/monitor',
        'POST',
        { action, key: item.key, version: queue.value.version },
        guard.signal,
      )
    else
      await api<Draft>(
        '/outreach/simulation',
        'POST',
        {
          action,
          key: item.key,
          version: queue.value.version,
          revision: item.revision,
          binding: item.binding,
          operation: window.crypto.randomUUID(),
        },
        guard.signal,
      )
    if (guard.signal.aborted) return
    await client.invalidateQueries({ queryKey: ['aurora'] })
    if (!guard.signal.aborted) await load()
  } catch (e) {
    if (!guard.signal.aborted) issue.value = message(e)
  } finally {
    if (!guard.signal.aborted) busy.value = false
  }
}
function back(d: Draft) {
  if (!d.thread || dirty.value) return
  chat.select(d.thread)
  chat.start()
}
</script>
<template>
  <section class="inner-page outreach">
    <header>
      <RouterLink to="/desk">Review desk</RouterLink>
      <h1>Outreach</h1>
      <RouterLink to="/calendar">Calendar and actions</RouterLink>
      <strong v-if="queue?.simulation" class="tag">Disposable simulation · No real email</strong>
      <p v-else>Draft only · Sending disabled</p>
    </header>
    <p v-if="issue" role="alert">{{ issue }} <button @click="load">Reload reviews</button></p>
    <p role="status" aria-live="polite">{{ busy ? 'Checking local evidence…' : notice }}</p>
    <SimulationReviews v-if="route.query.trial" :run-id="String(route.query.trial)" />
    <div v-else-if="queue" class="columns">
      <aside class="glass">
        <h2>Review queue · {{ queue.activeReviews }}</h2>
        <p>All pending desk drafts</p>
        <button
          v-for="d in queue.items"
          :key="d.key"
          :disabled="busy"
          :aria-pressed="key === d.key"
          @click="jump(d.key!)"
        >
          {{ d.company }} · {{ d.status }} · v{{ d.revision }}
        </button>
        <button v-for="c in queue.watch" :key="c.key" @click="jump(c.key)">
          {{ c.company }} · General enquiry
        </button>
        <RouterLink to="/discover">Choose an opportunity</RouterLink>
      </aside>
      <article v-if="preview" ref="editor" tabindex="-1" class="glass" :aria-busy="busy">
        <h2>{{ preview.company }}</h2>
        <p>{{ preview.title }} · {{ preview.kind }} · {{ preview.route }}</p>
        <p>
          <strong>{{
            saved && saved.status !== 'review'
              ? saved.status === 'paused'
                ? 'Paused'
                : saved.status
              : preview.holds.length
                ? 'Blocked'
                : saved
                  ? 'Ready for review'
                  : 'Draft'
          }}</strong>
          · Profile version {{ preview.profileVersion ?? 'unavailable' }}
        </p>
        <button v-if="preview.thread" :disabled="dirty || busy" @click="back(preview)">
          Return to conversation
        </button>
        <p v-if="preview.invitation">{{ preview.invitation }} · {{ preview.instruction }}</p>
        <ul v-if="preview.holds.length" aria-label="Review holds">
          <li v-for="h in preview.holds" :key="h">{{ h }}</li>
        </ul>
        <p v-if="!preview.body">
          Check the original source manually in <RouterLink to="/discover">Discover</RouterLink>.
        </p>
        <template v-else>
          <details v-if="saved?.history?.length">
            <summary>Review history</summary>
            <p v-for="entry in saved.history" :key="entry.revision">
              v{{ entry.revision }} · {{ entry.action || 'revision' }} {{ entry.at }}
              <span v-if="entry.attachment"> · PDF SHA-256 {{ entry.attachment.sha256 }}</span>
            </p>
          </details>
          <div v-if="preview.scope.followup && !changed" role="status">
            <strong
              >{{ preview.scope.calendar === 'all_days' ? 'All days' : 'Weekdays' }} ·
              {{ saved?.status === 'withdrawn' ? 'Withdrawn' : 'Proposal only' }}</strong
            >
            <p>
              Day {{ preview.scope.followup.days.join(' and Day ') }} · Maximum
              {{ preview.scope.followup.maximum }} · {{ preview.scope.followup.window.join('–') }}
              {{ preview.scope.followup.zone }}. Up to {{ preview.scope.followup.perCycle }} per cycle
              within shared capacity. Requires a clear thread monitored within
              {{ preview.scope.followup.monitorSeconds }} seconds. No schedule or send permission.
            </p>
          </div>
          <h3>Why this contact</h3>
          <p>{{ preview.proof.reason || 'No verified contact evidence' }}</p>
          <p>
            {{ preview.proof.purpose?.replaceAll('_', ' ') }} · {{ preview.proof.skills?.join(', ') }}
          </p>
          <p>
            {{ preview.proof.source }} · Observed {{ preview.proof.observed || 'unknown' }} · Clearance
            expires {{ preview.expires || 'unknown' }}
          </p>
          <p>
            From {{ preview.sender || 'No authorized sender' }} · Remaining capacity
            {{ preview.remaining }}
          </p>
          <p>
            Policy · {{ queue.simulation ? 'Local simulation only' : 'Draft only' }}.
            {{ preview.optional ? 'An attachment is optional.' : 'A PDF is required.' }}
          </p>
          <fieldset :disabled="busy || (!!saved && !['review', 'paused'].includes(saved.status || ''))">
            <label>Recipient<input v-model="form.recipient" autocomplete="off" /></label>
            <label>Subject<input v-model="form.subject" maxlength="200" /></label>
            <button @click="form.subject = preview.alternative">
              Use alternative · {{ preview.alternative }}
            </button>
            <label>Message<textarea v-model="form.body" rows="9" maxlength="5000"></textarea></label>
            <button @click="restore(preview)">Restore verified wording</button>
            <details>
              <summary>Claim evidence and cover letter</summary>
              <p>Listing · {{ preview.company }} · {{ preview.listingAt || 'No vacancy assumed' }}</p>
              <p v-for="c in preview.claims" :key="c.id">{{ c.text }} · {{ c.source }} · {{ c.id }}</p>
              <pre>{{ preview.cover }}</pre>
            </details>
            <label
              >Résumé<select v-model="form.document" aria-label="Résumé">
                <option value="">No attachment</option>
                <option v-for="d in preview.documents" :key="d.id" :value="d.id">
                  CV v{{ d.version }} {{ d.base ? '· Current base' : '' }} · {{ d.id.slice(0, 10) }}
                </option>
              </select></label
            >
            <p v-if="saved && form.document !== (saved.attachment?.sha256 || '')" role="status">
              Attachment changed. Saving clears the previous approval. Revalidate and review the new
              package.
            </p>
            <p v-if="preview.attachment && !changed">
              CV v{{ preview.attachment.version }} · {{ preview.attachment.size_bytes }} bytes · SHA-256
              {{ preview.attachment.sha256 }}
            </p>
            <details>
              <summary>Propose a new scope or follow-up policy</summary>
              <p>Proposal v{{ preview.scope.version }} · Draft only. Existing grants stay unchanged.</p>
              <label>Proposed role<input v-model="form.role" :placeholder="preview.scope.role" /></label>
              <label
                >Proposed location<input v-model="form.location" :placeholder="preview.scope.location"
              /></label>
              <label
                >Proposed follow-up calendar
                <select v-model="form.calendar" aria-label="Proposed follow-up calendar">
                  <option value="">Keep existing policy</option>
                  <option value="weekdays">Weekdays · Day 4 and Day 9</option>
                  <option value="all_days">All days · Day 4 and Day 9</option>
                </select></label
              >
            </details>
            <p v-if="dirty" role="status">
              Unsaved changes{{ changed ? ' · Revalidate before saving' : '' }}
            </p>
            <div class="buttons">
              <button @click="update('inspect')">Revalidate</button>
              <button
                :disabled="changed || !form.body.trim() || !form.subject.trim()"
                @click="update('save')"
              >
                {{ saved ? 'Save revision' : 'Save local review' }}
              </button>
              <button v-if="saved" :disabled="saved.status === 'paused'" @click="update('pause')">
                Pause review
              </button>
              <button v-if="saved" @click="update('withdraw')">Withdraw</button>
            </div>
          </fieldset>
          <section v-if="saved && queue.simulation" aria-label="Simulation controls">
            <h3>Disposable simulation · v{{ saved.revision }}</h3>
            <p v-if="differences.length">
              Changed fields · {{ differences.join(', ') }}. Review and save again before approval.
            </p>
            <p v-if="saved.approvedUntil">Approved saved version until {{ saved.approvedUntil }}</p>
            <details v-if="saved.packageHash">
              <summary>Approved fingerprints</summary>
              <p>Package · {{ saved.packageHash }}</p>
              <p>Encoded message · {{ saved.rawHash }}</p>
            </details>
            <template v-if="saved.status === 'review'">
              <p>
                One simulated message. Approval lasts at most ten minutes. Saving a revision clears
                approval.
              </p>
              <button
                :disabled="
                  busy ||
                  dirty ||
                  !!differences.length ||
                  !!preview.holds.length ||
                  !!saved.holds.length ||
                  !preview.remaining
                "
                @click="decide(saved.approvedUntil ? 'simulate' : 'approve')"
              >
                {{ saved.approvedUntil ? 'Simulate send' : 'Approve this simulation' }}
              </button>
            </template>
            <template v-else-if="saved.status === 'reserved'">
              <p>Capacity reserved. Verify that the previous worker stopped before recovery.</p>
              <button :disabled="busy || !!saved.holds.length" @click="decide('recover')">
                Authorize reservation recovery
              </button>
            </template>
            <template v-else-if="saved.status === 'uncertain'">
              <p>Uncertain outcome. Capacity held. No automatic retry.</p>
              <button :disabled="busy" @click="decide('reconcile')">
                Check exact simulated acceptance
              </button>
            </template>
            <template v-else-if="saved.accepted">
              <p role="status">Simulated acceptance · {{ saved.receipt }}</p>
              <p>Delivery {{ saved.delivery }} · No application submission recorded</p>
              <section v-if="saved.timeline" aria-label="Private timeline">
                <h3>Conversation timeline</h3>
                <p>Known thread and delivery notices · Coverage {{ saved.timeline.coverage }}</p>
                <p>
                  Last successful check · {{ saved.timeline.checked || 'Never' }} · Watch
                  {{ saved.timeline.watch }} {{ saved.timeline.watchExpiry }}
                </p>
                <p v-if="saved.timeline.recovery">{{ saved.timeline.recovery }}</p>
                <p role="status">
                  <strong>{{ saved.timeline.decision }}</strong>
                </p>
                <ol>
                  <li v-for="e in saved.timeline.events" :key="e.id">
                    <strong>{{ e.category.replaceAll('_', ' ') }}</strong> · {{ e.at }} ·
                    {{ e.human ? 'Possible human reply' : 'Review evidence' }}
                    <p v-if="e.date">
                      {{ e.date.original }} · {{ e.date.timezone || 'Time zone unknown' }} · Confirm
                      before acting
                    </p>
                    <p v-if="e.suggestion">Suggested reply · {{ e.suggestion }}</p>
                    <p v-if="e.reminder">{{ e.reminder }}</p>
                    <small>Private evidence · {{ e.id }}</small>
                  </li>
                </ol>
                <details v-if="saved.timeline.proposals?.length">
                  <summary>Original follow-up proposal · Weekdays</summary>
                  <p v-for="entry in saved.timeline.proposals" :key="entry.sequence">
                    Day {{ entry.sequence === 1 ? 4 : 9 }} · {{ entry.due_at }} ·
                    {{ saved.timeline.decision }}
                  </p>
                </details>
                <div class="buttons">
                  <button :disabled="busy" @click="decide('poll')">Check simulated history</button>
                  <button :disabled="busy" @click="decide('reply')">
                    {{
                      saved.timeline.events.length
                        ? 'Replay fictional reply'
                        : 'Add fictional recruiter reply'
                    }}
                  </button>
                </div>
              </section>
            </template>
          </section>
        </template>
      </article>
      <p v-else-if="!busy && !issue">
        Select a private review, a watchlist company or an opportunity to begin.
      </p>
    </div>
  </section>
</template>
<style scoped>
.outreach {
  overflow-wrap: anywhere;
  padding-bottom: calc(4rem + env(safe-area-inset-bottom));
}
.columns {
  display: grid;
  grid-template-columns: minmax(12rem, 1fr) minmax(0, 2.7fr);
  gap: 1rem;
  align-items: start;
}
.glass {
  padding: clamp(0.85rem, 2vw, 1.6rem);
  border-radius: 1.4rem;
  min-width: 0;
}
fieldset {
  border: 0;
  min-width: 0;
  margin: 0;
  padding: 0;
}
label,
aside {
  display: grid;
  gap: 0.5rem;
}
label,
details {
  margin-block: 1rem;
}
button,
select,
textarea,
input,
.tag {
  border-radius: 0.9rem;
  padding: 0.7rem;
  background: color-mix(in srgb, currentColor 7%, transparent);
  color: inherit;
  font: inherit;
  border: 1px solid color-mix(in srgb, currentColor 23%, transparent);
  max-width: 100%;
  min-height: 44px;
}
input,
select,
textarea {
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
label {
  grid-template-columns: minmax(0, 1fr);
}
option {
  background: Canvas;
  color: CanvasText;
}
.tag {
  display: inline-block;
}
button:hover,
button[aria-pressed='true'] {
  background: color-mix(in srgb, currentColor 17%, transparent);
}
button:disabled {
  opacity: 0.62;
  cursor: not-allowed;
}
summary,
button {
  cursor: pointer;
}
:focus-visible {
  outline: 3px solid currentColor;
  outline-offset: 3px;
}
.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 0.6rem;
}
pre {
  white-space: pre-wrap;
  font: inherit;
}
@media (max-width: 740px) {
  .columns {
    display: flex;
    flex-direction: column;
  }
  .glass {
    width: 100%;
    box-sizing: border-box;
  }
  article {
    order: -1;
  }
}
</style>
