<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { ref, computed } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { api } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import type { Filters, SavedSearch } from '@/types/local'
const props = defineProps<{ searches?: SavedSearch[]; savedOnly?: boolean }>()
const emit = defineEmits<{ clear: [] }>()
const filters = defineModel<Filters>('filters', { required: true })
const text = defineModel<string>('text', { required: true })
const mode = defineModel<string>('mode', { required: true })
const store = useWorkspace(),
  client = useQueryClient()
const name = ref(''),
  id = ref(''),
  busy = ref(false),
  confirm = ref(false)
keepView(props.savedOnly ? 'savedName' : 'discoverName', { name })
const free = ['role', 'company', 'location', 'skill', 'source', 'category', 'track'] as const
const options = {
  stipend: ['paid', 'unpaid', 'unknown'],
  eligibility: ['eligible', 'potentially_eligible', 'ineligible', 'unconfirmed', 'unknown'],
  freshness: ['recent', 'older', 'unknown'],
  saved: ['yes', 'no'],
  status: [
    'none',
    'discovered',
    'evaluating',
    'eligible',
    'ineligible',
    'needs_information',
    'prepared',
    'approved',
    'processing',
    'submitted',
    'blocked',
    'failed',
    'needs_verification',
    'assessment',
    'interview',
    'rejected',
    'offer',
    'closed',
  ],
}
const current = computed(() => props.searches?.find((r) => r.id === id.value))
function restore() {
  confirm.value = false
  const row = current.value
  name.value = row?.name || ''
  if (row) {
    text.value = row.criteria.text
    mode.value = row.criteria.mode
    filters.value = { ...row.criteria.filters }
  }
}
async function save(remove = false) {
  if (busy.value) return
  busy.value = true
  try {
    await api('/searches', 'PUT', {
      ...store.versions,
      name: name.value.trim(),
      id: id.value,
      delete: remove,
      criteria: { text: text.value, mode: mode.value, filters: filters.value },
    })
    await client.invalidateQueries({ queryKey: ['aurora'] })
    id.value = ''
    restore()
    store.notify(remove ? 'Search deleted' : 'Search saved')
  } catch (e) {
    store.fail(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <details class="glass">
    <summary>Advanced filters</summary>
    <div class="fields">
      <label v-for="key in free" :key="key"
        >{{ key[0]!.toUpperCase() + key.slice(1) }}<input v-model="filters[key]" maxlength="100"
      /></label>
      <label
        >Duration in months<input v-model="filters.duration" inputmode="numeric" maxlength="3"
      /></label>
      <label
        >Minimum score<input
          type="number"
          min="0"
          :value="filters.minimum"
          @input="
            filters.minimum =
              ($event.target as HTMLInputElement).value === ''
                ? null
                : Number(($event.target as HTMLInputElement).value)
          "
      /></label>
      <label>Posted since<input type="date" v-model="filters.posted" /></label
      ><label>Deadline by<input type="date" v-model="filters.due" /></label>
      <template v-for="(values, key) in options" :key="key">
        <label v-if="key !== 'saved' || !savedOnly"
          >{{ key === 'status' ? 'Application status' : key[0]!.toUpperCase() + key.slice(1) }}
          <select v-model="filters[key]">
            <option value="">Any</option>
            <option v-for="v in values" :key="v" :value="v">{{ v.replaceAll('_', ' ') }}</option>
          </select></label
        >
      </template>
    </div>
    <p class="hint">
      Recent means observed within 24 hours. Unknown values are excluded from date and score ranges.
    </p>
    <button @click="emit('clear')">Reset filters</button>
  </details>
  <details v-if="!savedOnly && searches" class="glass">
    <summary>Saved searches · {{ searches.length }}</summary>
    <div class="fields">
      <label
        >Restore filters<select v-model="id" @change="restore">
          <option value="">New search</option>
          <option v-for="s in searches" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select></label
      >
      <label>Search name<input v-model="name" maxlength="100" /></label>
    </div>
    <div class="cluster">
      <button :disabled="busy || !name.trim() || (!id && searches.length >= 40)" @click="save()">
        {{ id ? 'Update name and filters' : 'Save search' }}
      </button>
      <button v-if="id" :disabled="busy" @click="confirm ? save(true) : (confirm = true)">
        {{ confirm ? 'Confirm deletion' : 'Delete search' }}
      </button>
    </div>
    <p class="hint">Up to 40 local configurations. Saving never schedules discovery.</p>
  </details>
</template>
