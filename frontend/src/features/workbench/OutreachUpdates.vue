<script setup lang="ts">
import { computed } from 'vue'
import type { LocalSnapshot } from '@/types/local'
const props = defineProps<{ local: LocalSnapshot }>()
const updates = computed(() => props.local.outreach?.roles.filter((r) => r.tracking) || [])
</script>
<template>
  <section v-if="updates.length" class="glass updates" aria-label="Simulated conversations">
    <h2>Outreach · Disposable simulation</h2>
    <p>Private review only. No applications or calendar events were created.</p>
    <RouterLink v-for="d in updates" :key="d.key" :to="{ path: '/outreach', query: { key: d.key } }">
      {{ d.company }} · {{ d.tracking }}
    </RouterLink>
  </section>
</template>
<style scoped>
.updates {
  margin-block: 1rem;
  padding: 1.2rem;
  border-radius: 1.4rem;
  overflow-wrap: anywhere;
}
a {
  display: block;
  min-height: 44px;
  padding-block: 0.75rem;
  text-decoration: underline;
  text-underline-offset: 0.2em;
}
</style>
