<script setup lang="ts">
import { useRoute } from 'vue-router'
import type { Demo } from '@/types/demo'
import ActivityTimeline from './ActivityTimeline.vue'
defineProps<{ data: Demo }>()
const calendar = useRoute().name === 'Calendar'
</script>
<template>
  <section class="inner-page">
    <h1>{{ calendar ? 'Calendar' : 'Applications' }}</h1>
    <p>
      {{
        calendar
          ? 'Your demo schedule for June 8–9, 2026.'
          : 'Sample application activity. Drafts and approvals are read-only.'
      }}
    </p>
    <template v-if="calendar">
      <div v-for="day in ['Today', 'Tomorrow']" :key="day" class="agenda glass">
        <h2>{{ day }} · {{ day === 'Today' ? 'Jun 8' : 'Jun 9' }}</h2>
        <ActivityTimeline :data="data" :events="data.activities.filter((a) => a.when === day)" />
      </div>
    </template>
    <div v-else class="agenda glass">
      <h2>In progress · Today</h2>
      <ActivityTimeline :data="data" :events="data.activities.filter((a) => a.kind !== 'Deadline')" />
    </div>
  </section>
</template>
