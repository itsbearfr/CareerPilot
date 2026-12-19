<script setup lang="ts">
import { computed, ref } from 'vue'
import { stamp } from '@/api/local'
import type { LocalSnapshot } from '@/types/local'
const props = defineProps<{ local: LocalSnapshot }>()
const filter = ref('')
const recent = computed(() =>
  props.local.recent?.filter((r) => !filter.value || r.group === filter.value),
)
function when(at: string) {
  return stamp(at, props.local.timezone, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}
</script>
<template>
  <section class="brief glass" v-if="local.recent?.length || local.priorities?.length">
    <div>
      <h2>Daily priorities</h2>
      <p v-if="!local.priorities?.length">No open reviews or upcoming events within 72 hours.</p>
      <RouterLink v-for="(p, i) in local.priorities" :key="i" :to="p.to" class="brief-row">
        <strong>{{ p.title }}</strong><span
          >{{ p.reason }} {{ p.at ? '· ' + when(p.at) : '' }} ↗</span
        ></RouterLink
      >
    </div>
    <div>
      <div class="bar">
        <h2>Recent activity</h2>
        <select v-model="filter" aria-label="Activity type">
          <option value="">All activity</option>
          <option v-for="g in new Set(local.recent?.map((r) => r.group))" :key="g">{{ g }}</option>
        </select>
      </div>
      <p v-if="!recent?.length">No recent changes.</p>
      <div v-for="(r, i) in recent" :key="i" class="brief-row">
        <strong>{{ r.title }}</strong>
        <span>{{ r.group }} · {{ r.status.replaceAll('_', ' ') }} · {{ when(r.at) }}</span>
      </div>
    </div>
  </section>
</template>
