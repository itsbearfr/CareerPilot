<script setup lang="ts">
import { computed } from 'vue'
import {
  Video,
  Clock3,
  CalendarCheck,
  FilePenLine,
  ShieldCheck,
  ClipboardList,
  AlertCircle,
} from '@lucide/vue'
import { stamp } from '@/api/local'
import type { LocalSnapshot } from '@/types/local'

const props = defineProps<{
  local: LocalSnapshot
  view: 'today' | 'actions' | 'calendar' | 'applications'
}>()
const labels = {
  interview: 'Interview',
  deadline: 'Deadline',
  assessment: 'Assessment',
  draft: 'Draft review',
  approval: 'Approval pending',
  confirmation: 'Confirmation needed',
  reconciliation: 'Reconciliation required · Held',
}
const icons = {
  interview: Video,
  deadline: Clock3,
  assessment: CalendarCheck,
  draft: FilePenLine,
  approval: ShieldCheck,
  confirmation: ClipboardList,
  reconciliation: AlertCircle,
}
const events = computed(() => props.local.events.filter((e) => props.view === 'calendar' || e.today))
function time(at: string, day = false) {
  return stamp(at, props.local.timezone, {
    month: day ? 'short' : undefined,
    day: day ? 'numeric' : undefined,
    year: day ? 'numeric' : undefined,
    hour: 'numeric',
    minute: '2-digit',
  })
}
</script>
<template>
  <section v-if="view === 'today' || view === 'calendar'" class="record-group">
    <div class="day-heading">
      <strong>{{ view === 'today' ? 'Today' : 'From today' }}</strong><span
        >{{ view === 'today' ? local.counts.scheduled : events.length }} scheduled</span
      >
    </div>
    <ol v-if="events.length" class="timeline">
      <li v-for="event in events" :key="event.id" class="record">
        <span class="event-icon" :data-kind="labels[event.kind]"
          ><component :is="icons[event.kind]" :size="17"
        /></span>
        <div class="event-body">
          <time class="event-time" :datetime="event.at"
            >{{ event.local || time(event.at, view === 'calendar')
            }}{{ Date.parse(local.asOf) > Date.parse(event.at) ? ' · Earlier' : '' }}</time
          >
          <strong>{{ labels[event.kind] }} {{ event.state }}</strong
          ><span>{{ event.title }}</span>
        </div>
      </li>
    </ol>
    <p v-else>No recorded events {{ view === 'today' ? 'today' : 'from today onwards' }}.</p>
  </section>
  <section v-if="view !== 'calendar'" class="record-group">
    <div class="day-heading">
      <strong>Outstanding actions</strong><span>{{ local.counts.outstanding }} open</span>
    </div>
    <p>
      {{ local.counts.approvals }} pending
      {{ local.counts.approvals === 1 ? 'approval' : 'approvals' }} · {{ local.counts.drafts }} draft
      {{ local.counts.drafts === 1 ? 'review' : 'reviews' }}
    </p>
    <ol v-if="local.actions.length" class="timeline">
      <li v-for="action in local.actions" :key="action.id" class="record">
        <span class="event-icon"><component :is="icons[action.kind]" :size="17" /></span>
        <div class="event-body">
          <strong>{{ labels[action.kind] }}</strong><span
            >{{ action.title }} · {{ action.company }}</span
          >
        </div>
      </li>
    </ol>
    <div class="record-actions">
      <RouterLink v-if="local.actions.some((a) => a.id.startsWith('desk-'))" to="/desk">
        Review pending drafts
      </RouterLink>
      <slot v-if="local.agenda" name="calendar-action">
        <RouterLink to="/calendar">Review local actions</RouterLink>
      </slot>
      <a v-else-if="local.actions.some((a) => !a.id.startsWith('desk-'))" href="/">
        Review in original workspace
      </a>
    </div>
  </section>
  <section v-if="view === 'applications'" class="record-group">
    <div class="day-heading">
      <strong>Assisted applications</strong><span>{{ local.applications.length }} recorded</span>
    </div>
    <ol v-if="local.applications.length" class="timeline">
      <li v-for="item in local.applications" :key="item.id" class="record">
        <div class="event-body">
          <time :datetime="item.at">{{ time(item.at, true) }}</time><strong
            >{{ item.title }} · {{ item.company }}</strong
          ><span>{{ item.status.replaceAll('_', ' ') }}</span>
        </div>
      </li>
    </ol>
    <p v-else>No assisted applications recorded.</p>
  </section>
</template>
