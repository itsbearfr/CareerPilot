<script setup lang="ts">
import { keepView } from '@/composables/viewInputs'
import { ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { api, WorkspaceError } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import Sources from '../workbench/Sources.vue'
import LocalSearch from './LocalSearch.vue'
import type { WorkspaceData } from '@/types/demo'
defineProps<{ data: WorkspaceData }>()
interface Employer {
  company: string
  sources: string[]
  applications: string[]
  outreach: string[]
  contacts: string[]
  count: number
}
const store = useWorkspace()
const name = ref(''),
  term = ref(''),
  page = ref(1),
  selected = ref('')
keepView('companies', { name, page })
term.value = name.value.trim()
watch(name, (v, _, cleanup) => {
  const timer = setTimeout(() => {
    term.value = v.trim()
    page.value = 1
    selected.value = ''
  }, 200)
  cleanup(() => clearTimeout(timer))
})
const {
  data: result,
  isError,
  error,
  refetch,
} = useQuery({
  queryKey: ['companies', term, page, () => store.versions],
  gcTime: 0,
  retry: false,
  queryFn: ({ signal }) =>
    api<{ items: Employer[]; total: number }>(
      '/companies',
      'POST',
      { ...store.versions, text: term.value, page: page.value },
      signal,
    ),
})
const client = useQueryClient()
watch(error, (e) => {
  if (e instanceof WorkspaceError && e.status === 409)
    void client.invalidateQueries({ queryKey: ['aurora'] })
})
watch(result, (data) => {
  if (data && page.value > 1 && (page.value - 1) * 12 >= data.total)
    page.value = Math.max(1, Math.ceil(data.total / 12))
})
function go(n: number) {
  page.value += n
  selected.value = ''
}
</script>
<template>
  <section class="inner-page studio">
    <h1>Companies</h1>
    <Sources />
    <p class="hint">
      Catalogue coverage before personal filters. Contact status alone cannot authorize outreach.
    </p>
    <label>Company search<input v-model="name" type="search" maxlength="100" /></label>
    <button v-if="isError" @click="refetch()">Directory unavailable · Try again</button>
    <p v-else-if="!result" role="status">Loading companies…</p>
    <template v-else
      ><div class="bar">
        <span role="status">{{ result.total }} companies</span>
        <div class="cluster">
          <button :disabled="page === 1" @click="go(-1)">Previous</button
          ><button :disabled="page * 12 >= result.total" @click="go(1)">Next</button>
        </div>
      </div>
      <div v-for="c in result.items" :key="c.company" class="glass studio">
        <div class="bar">
          <div>
            <h2>{{ c.company }}</h2>
            <p class="hint">
              {{ c.count }} listings · {{ c.sources.join(', ') || 'Source unavailable' }}
            </p>
          </div>
          <button
            :aria-expanded="selected === c.company"
            @click="selected = selected === c.company ? '' : c.company"
          >
            {{ selected === c.company ? 'Close' : 'Explore company' }}
          </button>
        </div>
        <template v-if="selected === c.company"
          ><dl class="facts">
            <dt>Applications</dt>
            <dd>{{ c.applications.join(', ') || 'None recorded' }}</dd>
            <dt>Outreach</dt>
            <dd>{{ c.outreach.join(', ') || 'None recorded' }}</dd>
            <dt>Contacts</dt>
            <dd>{{ c.contacts.join(', ') || 'Unknown' }}</dd>
          </dl>
          <h3>Matching roles</h3>
          <LocalSearch :company="c.company"
        /></template></div
    ></template>
  </section>
</template>
