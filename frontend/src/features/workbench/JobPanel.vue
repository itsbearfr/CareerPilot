<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { api, message } from '@/api/local'

type Job = {
  automation?: boolean
  id: string
  status: string
  progress: number
  queue: string
  attempts: number
  created: string
  error: string | null
  cancellable: boolean
  resumable: boolean
  retryAt: string | null
  summary: Record<string, number> | null
}
type Page = {
  mode: string
  broker: string
  unread: number
  snapshot: string
  jobs: Job[]
  before: string | null
}
const props = defineProps<{ version?: string; binding?: string; locked?: boolean }>()
const emit = defineEmits<{ available: [value: boolean]; settled: [] }>()
const client = useQueryClient()
const cursor = ref('')
const busy = ref(false)
const issue = ref('')
const checks = ref(0)
const labels: Record<string, string> = {
  discovery: 'Reviewed import',
  documents: 'Résumé export',
  notifications: 'Local digest',
  executor: 'Outreach rehearsal',
}
const reasons: Record<string, string> = {
  reconciliation: 'Check the original review and ledger. Automatic retry is blocked.',
  review_required: 'The source or version changed. Review the current input again.',
  timeout: 'The time limit was reached.',
  queue_busy: 'Waiting for another job to finish.',
  temporary: 'Temporary interruption. Resume when the delay ends.',
  invalid_work: 'The input could not be processed. Review the source.',
  delivery_exhausted: 'Delivery attempts exhausted. Inspect the source before preparing new work.',
}
function active(row: Job) {
  return row.cancellable || row.status === 'dispatched'
}
const { data, isError, refetch } = useQuery({
  queryKey: ['local-jobs', cursor],
  queryFn: ({ signal }) => {
    // Identical responses are structurally shared, so count requests rather than data mutations.
    checks.value++
    return api<Page>('/jobs' + (cursor.value ? '?before=' + cursor.value : ''), 'GET', undefined, signal)
  },
  retry: false,
  gcTime: 0,
  refetchInterval: (query) => (checks.value < 30 && query.state.data?.jobs.some(active) ? 2000 : false),
})
const enabled = computed(() => !!data.value && data.value.mode !== 'disabled')
watch(enabled, (value) => emit('available', value), { immediate: true })
watch(data, (next, prev) => {
  if (!next || !enabled.value) return
  if (
    next.jobs.some(
      (row) => row.status === 'done' && !prev?.jobs.some((p) => p.id === row.id && p.status === 'done'),
    ) &&
    prev
  ) {
    emit('settled')
    void client.invalidateQueries({ queryKey: ['aurora'] })
  }
})
async function refresh(next = '') {
  checks.value = 0
  if (cursor.value !== next) cursor.value = next
  else await refetch()
}
async function submit(path: string, body?: object) {
  if (busy.value) return
  busy.value = true
  issue.value = ''
  try {
    const result = await api<Job>('/jobs/' + path, 'POST', body)
    await refresh()
    if (result.status === 'done') emit('settled')
  } catch (e) {
    issue.value = message(e) + ' Refresh jobs before trying again.'
    await refresh()
  } finally {
    busy.value = false
  }
}
defineExpose({ refresh })
</script>
<template>
  <section v-if="enabled && data" class="glass studio job-list" aria-label="Local jobs">
    <div class="bar">
      <component :is="version ? 'h4' : 'h2'">Local jobs</component>
      <button :disabled="busy" @click="refresh()">Refresh jobs</button>
    </div>
    <p v-if="data.broker === 'degraded'" role="status">
      Broker unavailable. Repeatable work can run locally. Outreach stays on hold for explicit review.
    </p>
    <p v-else>
      {{
        data.mode === 'broker'
          ? 'Broker · ' + data.broker
          : data.mode === 'local'
            ? 'Local background processing'
            : 'Local inline processing'
      }}
      · No schedules
    </p>
    <p v-if="issue || isError" role="alert">
      {{ issue || 'Job status unavailable. Refresh to check again.' }}
    </p>
    <button
      v-if="version"
      :disabled="busy || locked"
      @click="submit('documents', { version: props.version, binding: props.binding })"
    >
      Queue reviewed export
    </button>
    <button
      v-else-if="data.unread"
      :disabled="busy"
      @click="submit('notifications', { snapshot: data.snapshot })"
    >
      Create local digest · {{ data.unread }} unread
    </button>
    <p v-if="!data.jobs.length">No jobs yet. Local digests stay in this workspace.</p>
    <p role="status" aria-live="polite" v-else>
      {{ data.jobs[0]!.automation ? 'Automation rehearsal' : labels[data.jobs[0]!.queue] }} ·
      {{ data.jobs[0]!.status }} · {{ data.jobs[0]!.progress }}%
    </p>
    <article v-for="row in data.jobs" :key="row.id" :id="'job-' + row.id" tabindex="-1">
      <strong
        >{{ row.automation ? 'Automation rehearsal' : labels[row.queue] }} · {{ row.status
        }}{{ row.automation ? ' · ' + row.id.slice(0, 8) : '' }}</strong
      >
      <p>{{ new Date(row.created).toLocaleString() }} · Attempts {{ row.attempts }}</p>
      <progress
        v-if="active(row)"
        :aria-label="(row.automation ? 'Automation rehearsal' : labels[row.queue]) + ' progress'"
        :value="row.progress"
        max="100"
      />
      <p v-if="row.error">{{ reasons[row.error] || 'Unable to finish. Check the original record.' }}</p>
      <p v-if="row.summary">
        {{
          Object.entries(row.summary)
            .map(([label, n]) => n + ' ' + label)
            .join(' · ')
        }}
      </p>
      <p v-if="row.cancellable && !row.resumable && row.retryAt">
        Recovery available after {{ new Date(row.retryAt).toLocaleTimeString() }}
      </p>
      <div class="bar">
        <button v-if="row.resumable" :disabled="busy" @click="submit(row.id + '/resume')">
          Resume job
        </button>
        <button
          v-if="row.resumable && data.mode === 'broker'"
          :disabled="busy"
          @click="submit(row.id + '/local')"
        >
          Finish locally
        </button>
        <button v-if="row.cancellable" :disabled="busy" @click="submit(row.id + '/cancel')">
          Cancel job
        </button>
      </div>
    </article>
    <p v-if="checks >= 30 && data.jobs.some(active)">
      Automatic checks paused. Refresh jobs for the latest status.
    </p>
    <button v-if="data.before" :disabled="busy" @click="refresh(data.before)">Older jobs</button>
  </section>
</template>
<style scoped>
.job-list article {
  padding-block: 0.7rem;
  border-top: 1px solid currentColor;
  overflow-wrap: anywhere;
}
.job-list button {
  min-height: 44px;
}
.job-list progress {
  width: 100%;
  accent-color: currentColor;
}
</style>
