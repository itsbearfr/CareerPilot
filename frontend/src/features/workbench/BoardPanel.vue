<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { RefreshCw, Radio, Bell, ChevronDown } from '@lucide/vue'
import { api, message, scope, stamp } from '@/api/local'
import Sources from './Sources.vue'

const props = defineProps<{ timezone: string; configured: boolean; warnings: number }>()
type Outcome = {
  status: string
  received?: number
  attempts?: number
  valid?: number
  qualifying?: number
  totalStatus?: string
  reportedTotal?: number | null
  responseCoverage?: string
  inserted?: number
  existing?: number
  changed?: number
  unchanged?: number
  skipped?: number
  closed?: number
  reopened?: number
  filtered?: number
  incompleteReviews?: number
  manualReviews?: number
  newAlerts?: number
}
type Board = {
  id: string
  provider: string
  company: string
  board: string
  region: string
  mode: string
  canRefresh: boolean
  permitted: boolean
  reason: string | null
  status: string
  error: string | null
  lastAttempt: string | null
  lastSuccess: string | null
  nextAllowed: string | null
  coverage: string
  outcome: Outcome | null
  operation: string | null
  launchOperation?: string | null
}
type BoardList = {
  boards: Board[]
  notifications: { id: string; title: string; company: string; source: string; at: string }[]
}
const expanded = ref(false)
const choice = ref('')
const pending = ref('')
const operation = ref('')
const issue = ref('')
const feedback = ref('')
const client = useQueryClient()
const { data, refetch, isError, isPending } = useQuery({
  queryKey: ['boards', scope ?? 'operator'],
  queryFn: ({ signal }) => api<BoardList>('/boards', 'GET', undefined, signal),
  enabled: computed(() => expanded.value && props.configured),
  gcTime: 0,
  retry: false,
  refetchInterval: (q) =>
    q.state.data?.boards.some((b) => b.status === 'running' || b.reason === 'cooldown') ? 5000 : false,
})
const boards = computed(() => data.value?.boards ?? [])
const active = computed(() => boards.value.find((b) => b.id === choice.value) ?? boards.value[0])
watch(boards, (latest, prior) => {
  if (
    !pending.value &&
    prior.some(
      (old) => old.status === 'running' && latest.some((b) => b.id === old.id && b.status !== 'running'),
    )
  )
    void client.invalidateQueries({ queryKey: ['aurora'] })
})
watch(active, (b) => {
  if (b) choice.value = b.id
})
const date = (v: string | null) =>
  v ? stamp(v, props.timezone, { dateStyle: 'medium', timeStyle: 'medium' }) : '—'
const readable = (v: string) => v.replaceAll('_', ' ')
const reasons: Record<string, string> = {
  http_429: 'Rate limited. Retrieval stopped.',
  pilot_scope_changed: 'The reviewed search has changed. A new review is required.',
  policy_inconclusive: 'The read policy could not be established.',
  journal_unavailable: 'No request sent. Check that the private workspace path is short and writable.',
  journal_review_required:
    'Journal update failed. A request may have started. Stop and review the local evidence.',
  aggregator_schema_or_filter_mismatch:
    'The provider response or applied filters could not be verified.',
  source_timeout: 'The board timed out.',
  source_time_budget: 'The time limit was reached.',
  incomplete_payload: 'The reported total did not match the response.',
  invalid_json: 'The board returned invalid JSON.',
  response_too_large: 'The response exceeded the size limit.',
  not_permitted: 'No permission for this board.',
  permission_reference_required: 'A source permission record is missing.',
  written_permission_required: 'Written permission is required.',
  disabled: 'Automatic retrieval is disabled.',
  previously_denied_source: 'Access was previously denied.',
  source_access_blocked: 'Source access is blocked. Use reviewed import only if permitted.',
  robots_disallowed: 'Public policy disallows this request.',
  all_records_invalid: 'The response contained no valid listings.',
  http_404: 'The configured board was unavailable.',
  interrupted: 'The previous check was interrupted. Review before trying again.',
  busy: 'A refresh is running.',
  cooldown: 'Waiting for the next allowed refresh.',
}
function reason(v: string) {
  return reasons[v] ?? readable(v)
}
async function invalidate() {
  await client.invalidateQueries({ queryKey: ['aurora'] })
  await Promise.all(
    ['boards', 'conversations', 'local-search', 'sources'].map((k) =>
      client.invalidateQueries({ queryKey: [k] }),
    ),
  )
}
async function refresh(board: Board) {
  if (pending.value || !board.canRefresh) return
  const id = board.launchOperation ?? window.crypto.randomUUID()
  pending.value = board.id
  operation.value = id
  feedback.value = 'Checking ' + board.company + '… Earlier results remain available.'
  issue.value = ''
  try {
    const result = await api<Outcome>('/boards/refresh', 'POST', { source: board.id, operation: id })
    feedback.value = board.company + ' · ' + readable(result.status)
  } catch (e) {
    feedback.value = ''
    issue.value = message(e) + ' Check the board status.'
  } finally {
    await invalidate()
    pending.value = ''
    operation.value = ''
  }
}
async function cancel(board: Board) {
  try {
    await api('/boards/cancel', 'POST', {
      source: board.id,
      operation: operation.value || board.operation,
    })
    feedback.value = 'Cancelled. A request already sent cannot be recalled.'
    await invalidate()
  } catch (e) {
    issue.value = message(e)
  }
}
function resetFeedback() {
  issue.value = ''
  feedback.value = ''
}
</script>
<template>
  <details
    class="glass studio board-panel"
    @toggle="expanded = ($event.target as HTMLDetailsElement).open"
  >
    <summary>
      <Radio :size="18" aria-hidden="true" />Sources
      <span v-if="warnings" class="warning"
        >{{ warnings }} {{ warnings === 1 ? 'board needs' : 'boards need' }} attention</span
      >
      <span v-else class="hint">Boards &amp; watchlist</span
      ><ChevronDown :size="17" aria-hidden="true" />
    </summary>
    <div v-if="expanded" class="board-body">
      <div class="board-heading">
        <h2>Employer boards</h2>
        <span class="hint">Manual refresh only</span>
      </div>
      <p v-if="!configured">
        Board retrieval is off in this workspace. Watch a company or review a manual import below.
      </p>
      <p v-else-if="isError" role="alert">
        Board status unavailable. <button @click="refetch()">Retry status</button>
      </p>
      <p v-else-if="isPending" role="status">Loading board status…</p>
      <div v-else-if="active" class="board-info">
        <label
          >Source
          <select v-model="choice" :disabled="!!pending" @change="resetFeedback">
            <option v-for="b in boards" :key="b.id" :value="b.id">
              {{ b.company }} · {{ b.provider }} · {{ readable(b.status) }}
            </option>
          </select>
        </label>
        <div class="board-heading">
          <strong>{{ active.provider }} / {{ active.board }} · {{ active.region }}</strong>
          <span class="chip">{{
            active.mode === 'recorded'
              ? 'Recorded · offline'
              : active.launchOperation
                ? 'Personal · one use'
                : 'Configured · live unverified'
          }}</span>
        </div>
        <p class="hint">
          {{
            active.reason === 'pilot_spent'
              ? 'One-use search closed'
              : active.permitted
                ? 'Permitted for this workspace'
                : 'Unavailable'
          }}
          · {{ readable(active.status) }} · {{ readable(active.coverage) }} coverage
        </p>
        <p v-if="active.launchOperation">
          FreeHire India · One private search sample of up to 25 results. The catalogue may contain more.
          Verify each lead with the employer. Refresh checks robots first, then reads at most one page.
        </p>
        <p v-if="active.outcome?.attempts !== undefined" class="hint">
          {{ active.outcome.attempts }} HTTP attempts including policy
          {{ active.mode === 'recorded' ? '· simulated' : '' }}
        </p>
        <dl class="timings">
          <div>
            <dt>Last attempt</dt>
            <dd>{{ date(active.lastAttempt) }}</dd>
          </div>
          <div>
            <dt>Last full check</dt>
            <dd>{{ date(active.lastSuccess) }}</dd>
          </div>
          <div>
            <dt>Next allowed</dt>
            <dd>
              {{ active.permitted ? (active.canRefresh ? 'Now' : date(active.nextAllowed)) : '—' }}
            </dd>
          </div>
        </dl>
        <small>Times in {{ timezone }}. Checks only cover this board.</small>
        <div
          v-if="active.error || ['partial', 'interrupted', 'cancelled'].includes(active.status)"
          class="warning"
          role="alert"
        >
          {{
            active.error
              ? reason(active.error)
              : active.status === 'partial'
                ? 'Coverage is incomplete.'
                : 'Check ' + active.status + '.'
          }}
          Earlier results are retained. Verify availability before relying on them.
        </div>
        <div v-if="active.outcome?.received !== undefined" class="counts">
          <strong
            >{{ active.outcome.received }} received · {{ active.outcome.inserted }} inserted ·
            {{ active.outcome.existing }} existing</strong
          >
          <p v-if="active.outcome.valid !== undefined">
            {{ active.outcome.valid }} valid · {{ active.outcome.qualifying }} qualifying
            {{ active.outcome.qualifying === 1 ? 'internship' : 'internships' }} ·
            {{ active.outcome.responseCoverage }} response
          </p>
          <p v-if="active.outcome.totalStatus">
            Provider total {{ active.outcome.reportedTotal ?? 'unknown' }}
            <template v-if="active.outcome.reportedTotal != null"
              >({{ active.outcome.totalStatus }})</template
            >
          </p>
          <p>
            {{ active.outcome.changed }} changed · {{ active.outcome.unchanged }} unchanged ·
            {{ active.outcome.skipped }} skipped · {{ active.outcome.closed }} closed ·
            {{ active.outcome.reopened }} reopened · {{ active.outcome.newAlerts }} new
            {{ active.outcome.newAlerts === 1 ? 'notice' : 'notices' }}
          </p>
          <p v-if="active.outcome.manualReviews || active.outcome.incompleteReviews">
            {{ active.outcome.manualReviews }} possible duplicates for manual review.
            {{ active.outcome.incompleteReviews }} incomplete checks. No automatic merge.
          </p>
          <p v-if="active.outcome.filtered">
            {{ active.outcome.filtered }} outside internship scope or past deadline.
          </p>
          <small
            >Discover applies your search filters, profile preferences and eligibility
            constraints.</small
          >
        </div>
        <div class="bar">
          <button
            class="primary refresh-board"
            :disabled="!!pending || !active.canRefresh"
            @click="refresh(active)"
          >
            <RefreshCw :size="16" aria-hidden="true" />{{ pending ? 'Checking…' : 'Refresh now' }}
          </button>
          <button v-if="pending || active.operation" @click="cancel(active)">Cancel refresh</button>
          <button v-if="active.status === 'interrupted' || issue" @click="refetch()">
            Check status
          </button>
          <span v-if="active.reason && active.reason !== 'pilot_spent'">{{
            reason(active.reason)
          }}</span>
        </div>
      </div>
      <p v-else>No configured boards. Use the reviewed import below.</p>
      <p role="status" aria-live="polite">{{ feedback }}</p>
      <p v-if="issue" role="alert">{{ issue }}</p>
      <details v-if="data?.notifications.length" class="notices">
        <summary>
          <Bell :size="17" aria-hidden="true" />Watched vacancies ·
          {{ data.notifications.length }} recent
        </summary>
        <p v-for="n in data.notifications" :key="n.id">
          {{ n.title }} · {{ n.company }} · {{ date(n.at) }}
        </p>
      </details>
      <p class="hint">
        Watching a company enables local vacancy notices. It does not authorize retrieval.
      </p>
      <Sources />
    </div>
  </details>
</template>
<style scoped>
.board-panel {
  padding: 0.45rem clamp(0.95rem, 2.6vw, 1.45rem);
  margin: 1rem 0;
  overflow-wrap: anywhere;
  min-width: 0;
}
summary,
.board-heading,
.refresh-board {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex-wrap: wrap;
}
summary {
  cursor: pointer;
  min-height: 44px;
  font-weight: 600;
}
summary .hint,
.board-heading span {
  margin-left: auto;
}
.board-panel[open] > summary svg:last-child {
  transform: rotate(180deg);
}
.board-body,
.board-info {
  display: grid;
  gap: 0.8rem;
  grid-template-columns: minmax(0, 1fr);
}
.board-body {
  margin: 0.65rem 0 0.6rem;
}
.board-info {
  border-block: 1px solid var(--line);
  padding-block: 1rem;
}
.board-info select {
  width: 100%;
  min-width: 0;
}
.chip,
.warning {
  border: 1px solid currentColor;
  padding: 0.35rem 0.6rem;
  border-radius: 0.7rem;
  font-size: 0.9rem;
}
.chip {
  color: var(--accent);
  background: var(--active);
  border-color: transparent;
}
.warning {
  color: var(--warning);
  border-inline-start-width: 4px;
}
.timings,
.counts {
  background: var(--quiet);
  border-radius: 0.8rem;
  padding: 0.85rem 1rem;
}
.timings {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 185px), 1fr));
  gap: 0.8rem;
}
.timings dt,
small,
.hint {
  font-size: 0.9rem;
  color: var(--muted);
}
.timings dd {
  margin: 0;
  font-weight: 500;
}
.counts p,
.notices p {
  margin-block: 0.45rem;
}
.board-panel :is(button, select) {
  min-height: 44px;
}
.board-panel :focus-visible {
  outline: 3px solid var(--focus);
  outline-offset: 4px;
}
.board-panel [role='status']:empty {
  margin: 0;
  height: 0;
}
</style>
