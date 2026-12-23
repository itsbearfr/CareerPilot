<script setup lang="ts">
import OutreachUpdates from '@/features/workbench/OutreachUpdates.vue'
import DailyBrief from './DailyBrief.vue'
import { useQueryClient, useIsFetching } from '@tanstack/vue-query'
import { stamp } from '@/api/local'
import EmptyState from '@/components/ui/EmptyState.vue'
import LocalRecords from '@/features/planner/LocalRecords.vue'
import LocalCommand from './LocalCommand.vue'
import { computed } from 'vue'
import { ArrowRight, CalendarDays } from '@lucide/vue'
import type { WorkspaceData } from '@/types/demo'
import { useWorkspace } from '@/stores/workspace'
import ActivityTimeline from '@/features/planner/ActivityTimeline.vue'
import OpportunityList from '@/features/opportunities/OpportunityList.vue'
import CommandBar from '@/features/assistant/CommandBar.vue'
import AuroraRibbon from './AuroraRibbon.vue'
const props = defineProps<{ data: WorkspaceData }>()
const store = useWorkspace()
const client = useQueryClient()
const pendingReads = useIsFetching()
const local = computed(() => props.data.local)
const greeting = computed(() => {
  if (!local.value) return 'Good morning'
  const hour = Number(
    stamp(local.value.asOf, local.value.timezone, { hour: 'numeric', hourCycle: 'h23' }),
  )
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
})
const today = computed(() => props.data.activities.filter((a) => a.when === 'Today'))
const pending = computed(
  () => today.value.filter((a) => a.kind === 'Draft' || a.kind === 'Approval').length,
)
const deadlines = computed(() => today.value.filter((a) => a.kind === 'Deadline').length)
const interviews = computed(() => today.value.filter((a) => a.kind === 'Interview').length)
const fresh = computed(() => props.data.roles.filter((r) => r.newMatch).length)
</script>
<template>
  <div class="overview">
    <section class="welcome">
      <div class="welcome-copy">
        <p class="date"><CalendarDays :size="15" />{{ data.date }}</p>
        <h1>
          {{ greeting
          }}<template v-if="data.name"
            >, <span>{{ data.name.split(' ')[0] }}.</span></template
          ><template v-else>.</template>
        </h1>
        <template v-if="local">
          <p class="summary">
            Today ·
            <strong
              >{{ local.counts.interviews }}
              {{ local.counts.interviews === 1 ? 'interview' : 'interviews' }}</strong
            >,
            <strong
              >{{ local.counts.deadlines }}
              {{ local.counts.deadlines === 1 ? 'deadline' : 'deadlines' }}</strong
            >
            and
            <strong
              >{{ local.counts.assessments }}
              {{ local.counts.assessments === 1 ? 'assessment' : 'assessments' }}</strong
            >
          </p>
          <p class="as-of">
            As of {{ stamp(local.asOf, local.timezone, { timeStyle: 'short' }) }} · {{ local.timezone }}
            <button class="text-action" :disabled="!!pendingReads" @click="client.invalidateQueries()">
              {{ pendingReads ? 'Refreshing…' : 'Refresh' }}
            </button>
            <button class="text-action" @click="$router.push('/profile')">
              {{ local.completion != null ? 'Profile ' + local.completion + '%' : 'Set up profile' }}
            </button>
          </p>
        </template>
        <p v-else class="summary">
          You have <strong>{{ fresh }} new matches</strong>,
          <strong>{{ deadlines }} deadlines</strong> and
          <strong>{{ interviews }} interview</strong> today.
        </p>
      </div>
      <AuroraRibbon />
    </section>
    <LocalCommand v-if="local" :assistant="local.localAssistant" />
    <CommandBar v-else @ask="(q) => store.ask(q, data)" />
    <OutreachUpdates v-if="local" :local="local" />
    <RouterLink class="glass studio" v-if="local?.report" to="/calendar?report=1">
      <strong
        >{{ local.report.simulation ? 'Simulation · ' : '' }}This month ·
        {{ local.report.cohort.originals }} first enquiries ·
        {{ local.report.cohort.responders ?? 'Unknown' }} responding threads</strong
      >
      <span
        >{{ local.report.counts.submissions }} supported applications ·
        {{ local.report.counts.interviews }} confirmed interviews · Inspect analytics</span
      ></RouterLink
    >
    <DailyBrief v-if="local" :local="local" />
    <div class="overview-grid">
      <section>
        <div class="section-top">
          <h2>{{ local ? 'Opportunities · ' + local.total : 'Recommended for you' }}</h2>
          <RouterLink to="/discover">View all <ArrowRight :size="15" /></RouterLink>
        </div>
        <OpportunityList v-if="data.roles.length" :roles="data.roles.slice(0, 3)" />
        <EmptyState
          v-else
          title="No matching opportunities"
          detail="No active listings match the current local catalogue and preferences."
          ><a href="/">Open original workspace</a></EmptyState
        >
      </section>
      <section class="up-next">
        <div class="section-top">
          <h2>{{ local ? 'Agenda' : 'Up next' }}</h2>
          <RouterLink to="/calendar" aria-label="View calendar"><CalendarDays :size="17" /></RouterLink>
        </div>
        <div v-if="local" class="agenda glass"><LocalRecords :local="local" view="today" /></div>
        <div v-else class="agenda glass">
          <div class="day-heading">
            <strong>Today</strong><span>{{ pending }} pending actions</span>
          </div>
          <ActivityTimeline :data="data" :events="today" />
        </div>
      </section>
    </div>
  </div>
</template>
