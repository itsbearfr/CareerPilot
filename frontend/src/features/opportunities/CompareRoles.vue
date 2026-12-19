<script setup lang="ts">
import type { Opportunity } from '@/types/demo'
const props = defineProps<{ items: Opportunity[] }>()
const fields = [
  'title',
  'company',
  'location',
  'mode',
  'compensation',
  'duration',
  'due',
  'required',
  'eligibility',
  'match',
  'evidence',
  'qualifications',
  'route',
] as const
type Attribute = (typeof fields)[number]
function value(r: Opportunity, k: Attribute) {
  const x = r[k]
  return Array.isArray(x) ? x.join(', ') || 'Unknown' : x === 0 ? '0' : x || 'Unknown'
}
function differs(k: Attribute) {
  return new Set(props.items.map((r) => value(r, k))).size > 1
}
</script>
<template>
  <section class="glass studio">
    <h2>Opportunity comparison</h2>
    <div class="compare-grid">
      <div v-for="row in items" :key="row.id">
        <h3>{{ row.company }}</h3>
        <dl>
          <template v-for="f in fields" :key="f"
            ><dt>{{ f === 'duration' ? 'Duration (months)' : f === 'due' ? 'Deadline' : f }}</dt>
            <dd :class="{ different: differs(f) }">{{ value(row, f) }}</dd></template
          >
        </dl>
      </div>
    </div>
    <p class="hint">Highlighted fields differ. Scores use recorded track evidence.</p>
  </section>
</template>
