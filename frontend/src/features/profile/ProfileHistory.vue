<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { api } from '@/api/local'
import type { Profile, Save, Snapshot, Fact } from './types'
const props = defineProps<{ profile: Profile; save: Save }>()
type Version = { revision: number; reason: string; created_at: string }
const revision = ref(0),
  approved = ref(false)
const { data: history, isError } = useQuery({
  queryKey: ['revisions', props.profile.revision],
  queryFn: ({ signal }) => api<Version[]>('/api/v2/profile/versions', 'GET', undefined, signal),
  gcTime: 0,
  retry: false,
})
const { data: diff, isError: failed } = useQuery({
  queryKey: ['comparison', props.profile.revision, revision],
  enabled: computed(() => revision.value > 0),
  queryFn: ({ signal }) =>
    api<{ before: Snapshot; after: Snapshot; added: Fact[]; removed: Fact[] }>(
      '/api/v2/profile/compare?first=' + props.profile.revision + '&second=' + revision.value,
      'GET',
      undefined,
      signal,
    ),
  gcTime: 0,
  retry: false,
})
watch(revision, () => (approved.value = false))
</script>
<template>
  <div class="glass studio">
    <h2>Revision history</h2>
    <p v-if="isError || failed" role="alert">
      Could not load revision history. Reopen History to retry.
    </p>
    <label
      >Preview earlier revision<select v-model.number="revision">
        <option :value="0">Select revision</option>
        <option
          v-for="row in history"
          :key="row.revision"
          :value="row.revision"
          :disabled="row.revision === profile.revision"
        >
          Revision {{ row.revision }} · {{ row.reason }} ·
          {{ new Date(row.created_at).toLocaleString() }}
        </option>
      </select></label
    >
    <template v-if="diff"
      ><h3>Restoration preview · {{ profile.revision }} → {{ revision }}</h3>
      <p v-if="diff.before.timezone !== diff.after.timezone">
        Time zone · {{ diff.before.timezone }} → {{ diff.after.timezone }}
      </p>
      <template v-for="side in ['removed', 'added'] as const" :key="side"
        ><p v-for="f in diff[side]" :key="f.id" class="brief-row">
          <strong>{{ side }} · {{ f.kind }} · {{ f.value }}</strong
          ><span>{{ f.status }} · {{ f.source }}</span>
        </p></template
      >
      <div v-if="JSON.stringify(diff.before.windows) !== JSON.stringify(diff.after.windows)">
        <h3>Availability will change</h3>
        <div v-for="(snapshot, i) in [diff.before, diff.after]" :key="i">
          <strong>{{ i ? 'Restored' : 'Current' }}</strong>
          <p v-for="(w, j) in snapshot.windows" :key="j">
            {{ w.track }} · {{ w.start }} – {{ w.end }} · {{ w.locations.join(', ') }} ·
            {{ w.work_mode }} · {{ w.max_hours_per_week }} h/week
          </p>
        </div>
      </div>
      <label class="consent"
        ><input type="checkbox" v-model="approved" />Restore facts, time zone and availability as a new
        revision. Keep current preferences and documents.</label
      >
      <button
        class="primary"
        :disabled="!approved"
        @click="save('profile/restore', 'POST', { revision })"
      >
        Confirm restoration
      </button></template
    >
  </div>
</template>
