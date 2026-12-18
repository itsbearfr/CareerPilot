<script setup lang="ts">
import { computed } from 'vue'
import { ArrowRight, CalendarDays } from '@lucide/vue'
import type { Demo } from '@/types/demo'
import { useWorkspace } from '@/stores/workspace'
import ActivityTimeline from '@/features/planner/ActivityTimeline.vue'
import OpportunityList from '@/features/opportunities/OpportunityList.vue'
import CommandBar from '@/features/assistant/CommandBar.vue'
import AuroraRibbon from './AuroraRibbon.vue'
const props = defineProps<{ data: Demo }>()
const store = useWorkspace()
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
          Good morning, <span>{{ data.name.split(' ')[0] }}.</span>
        </h1>
        <p class="summary">
          You have <strong>{{ fresh }} new matches</strong>,
          <strong>{{ deadlines }} deadlines</strong> and
          <strong>{{ interviews }} interview</strong> today.
        </p>
      </div>
      <AuroraRibbon />
    </section>
    <CommandBar @ask="(q) => store.ask(q, data)" />
    <div class="overview-grid">
      <section>
        <div class="section-top">
          <h2>Recommended for you</h2>
          <RouterLink to="/discover">View all <ArrowRight :size="15" /></RouterLink>
        </div>
        <OpportunityList :roles="data.roles.slice(0, 3)" />
      </section>
      <section class="up-next">
        <div class="section-top">
          <h2>Up next</h2>
          <RouterLink to="/calendar" aria-label="View calendar"><CalendarDays :size="17" /></RouterLink>
        </div>
        <div class="agenda glass">
          <div class="day-heading">
            <strong>Today</strong><span>{{ pending }} pending actions</span>
          </div>
          <ActivityTimeline :data="data" :events="today" />
        </div>
      </section>
    </div>
  </div>
</template>
