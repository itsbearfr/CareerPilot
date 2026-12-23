<script setup lang="ts">
import { useQuery } from '@tanstack/vue-query'
import { onUnmounted, ref } from 'vue'
import { api } from '@/api/local'

type Metrics = {
  transport: string
  broker: string
  database: string
  migration: string
  queued: number
  oldest_seconds: number
  stalled: number
  held: number
  failed: number
  failedExports: number
  sources: number
  degraded: number
  overdue: number
  monitoring: string
  monitoringAgeSeconds: number | null
  backup: string
  simulation?: boolean
  alerts: string[]
  recent: {
    correlation: string
    queue: string
    status: string
    attempts: number | null
    ageSeconds: number | null
  }[]
}

const { data, isFetching, isError, refetch } = useQuery({
  queryKey: ['workspace-trace'],
  queryFn: ({ signal }) => api<Metrics>('/health/trace', 'GET', undefined, signal),
  retry: false,
  gcTime: 0,
  refetchOnWindowFocus: false,
})
const notice = ref('')
let active = true
onUnmounted(() => {
  active = false
})
async function update(download = false) {
  notice.value = ''
  const result = await refetch({ cancelRefetch: false })
  if (!active || result.isError || !result.data) return
  if (!download) {
    notice.value = 'Workspace checked.'
    return
  }
  let href = ''
  try {
    const trace = JSON.stringify(result.data, null, 2)
    href = window.URL.createObjectURL(new window.Blob([trace], { type: 'application/json' }))
    const link = document.createElement('a')
    link.href = href
    link.download = 'careerpilot-diagnostics.json'
    link.click()
    notice.value = 'Download requested. Keep this file private.'
  } catch {
    notice.value = 'Download unavailable. Check browser download permissions.'
  } finally {
    if (href) window.setTimeout(() => window.URL.revokeObjectURL(href), 1000)
  }
}
</script>
<template>
  <section class="glass studio workspace-trace" aria-labelledby="workspace-trace-title">
    <div class="bar">
      <h2 id="workspace-trace-title">Workspace health</h2>
      <button :disabled="isFetching" @click="update()">Check again</button>
    </div>
    <p v-if="isFetching" role="status">Checking local records…</p>
    <p v-else-if="isError" role="alert">
      Health unavailable. Check the local server and database, then try again.
    </p>
    <template v-else-if="data">
      <p>
        Database {{ data.database }} · Schema {{ data.migration }} · Backup freshness {{ data.backup }}
      </p>
      <dl class="health-grid">
        <div>
          <dt>In progress or queued</dt>
          <dd>{{ data.queued }}</dd>
        </div>
        <div>
          <dt>Expired leases</dt>
          <dd>{{ data.stalled }}</dd>
        </div>
        <div>
          <dt>Held for review</dt>
          <dd>{{ data.held }}</dd>
        </div>
        <div>
          <dt>Failed jobs</dt>
          <dd>{{ data.failed }}</dd>
        </div>
      </dl>
      <p>Oldest open job {{ data.oldest_seconds }} s · Failed exports {{ data.failedExports }}</p>
      <p>
        Worker mode {{ data.transport }} · Broker {{ data.broker
        }}<span v-if="data.broker === 'published'"> · Consumption unverified</span>
      </p>
      <p>
        Sources {{ data.sources }} · Degraded {{ data.degraded }} · Checks overdue {{ data.overdue }}
      </p>
      <p>
        {{ data.simulation ? 'Simulated reply monitoring' : 'Reply monitoring' }} · {{ data.monitoring
        }}<span v-if="data.monitoringAgeSeconds !== null">
          · Oldest check {{ data.monitoringAgeSeconds }} s ago</span
        >
      </p>
      <div v-if="data.alerts.length" class="health-alert" role="status">
        <strong>Needs attention</strong>
        <p v-if="data.held">
          Check the receipt before any further action. Never repeat an uncertain send.
        </p>
        <p v-if="data.failed || data.stalled">
          Inspect job details and confirm the cause before resuming work.
        </p>
        <p v-if="data.alerts.includes('broker')">
          Check the broker and inspect durable records for fallback results.
        </p>
        <p v-if="data.degraded || data.overdue">
          Review the source status under Companies before relying on availability.
        </p>
        <p v-if="data.alerts.includes('monitoring')">
          Reply coverage is incomplete. Keep follow-ups paused.
        </p>
      </div>
      <details>
        <summary>Recent job traces · {{ data.recent.length }}</summary>
        <p v-if="!data.recent.length">No recent job records in this workspace.</p>
        <article v-for="(job, index) in data.recent" :key="index">
          <strong>{{ job.queue }} · {{ job.status }}</strong>
          <p>
            Attempts {{ job.attempts ?? 'unknown' }} · Age
            {{ job.ageSeconds == null ? 'unknown' : job.ageSeconds + ' s' }}
          </p>
          <code>{{ job.correlation }}</code>
        </article>
      </details>
      <p>Includes local counts and up to 20 job references. No job contents or external telemetry.</p>
      <div class="bar">
        <button :disabled="isFetching" @click="update(true)">Download private diagnostics</button>
      </div>
    </template>
    <p v-if="notice && !isError" role="status">{{ notice }}</p>
  </section>
</template>
<style scoped>
.workspace-trace {
  min-width: 0;
  overflow-wrap: anywhere;
}
.health-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 9rem), 1fr));
  gap: 1rem;
  margin: 0;
}
.health-grid div {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border-inline-start: 2px solid var(--accent);
  padding-inline-start: 0.8rem;
}
.health-grid dd {
  margin: 0.3rem 0 0;
  font-size: 1.45rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.health-alert,
article {
  border-block-start: 1px solid currentColor;
  padding-block: 0.8rem;
}
article p {
  margin-block: 0.25rem;
}
</style>
