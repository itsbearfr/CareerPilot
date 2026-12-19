<script setup lang="ts">
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { Search } from '@lucide/vue'
import { WorkspaceError, searchLocal } from '@/api/local'
import { useWorkspace } from '@/stores/workspace'
import { Button } from '@/components/ui/button'
import EmptyState from '@/components/ui/EmptyState.vue'
import QueryState from '@/components/ui/QueryState.vue'
import OpportunityList from './OpportunityList.vue'

const props = defineProps<{ savedOnly?: boolean; compact?: boolean }>()
const store = useWorkspace()
const term = ref(props.compact ? store.findText : '')
const text = ref(term.value.trim())
const mode = ref('')
const page = ref(1)
let timer: ReturnType<typeof setTimeout>
watch(term, (value) => {
  clearTimeout(timer)
  timer = setTimeout(() => {
    text.value = value.trim()
    page.value = 1
  }, 180)
})
onBeforeUnmount(() => clearTimeout(timer))
watch(mode, () => {
  page.value = 1
})
const key = computed(
  () => ['local-search', store.versions, text.value, mode.value, !!props.savedOnly, page.value] as const,
)
const { data, isError, error, refetch } = useQuery({
  queryKey: key,
  queryFn: ({ queryKey: [, version, query, work, saved, index], signal }) =>
    searchLocal(version!, query, work, saved, index, signal),
  enabled: computed(() => Boolean(store.versions)),
  retry: false,
  gcTime: 0,
})
watch(error, (e) => {
  if (e instanceof WorkspaceError && [401, 409].includes(e.status)) store.fail(e)
})
const waiting = computed(() => text.value !== term.value.trim())
function choose() {
  if (props.compact && !waiting.value && data.value?.items[0]) store.open('detail', data.value.items[0])
}
function clear() {
  term.value = ''
  mode.value = ''
}
</script>
<template>
  <div class="filters">
    <label class="search-field"
      ><Search :size="18" /><input
        v-model="term"
        :data-initial="compact ? '' : undefined"
        aria-label="Search opportunities"
        placeholder="Search roles, locations or companies"
        maxlength="100"
        type="search"
        autocomplete="off"
        @keydown.enter.prevent="choose"
    /></label>
    <select v-if="!compact" v-model="mode" aria-label="Work mode">
      <option value="">All locations</option>
      <option value="remote">Remote</option>
      <option value="hybrid">Hybrid</option>
      <option value="onsite">On-site</option>
    </select>
  </div>
  <QueryState
    v-if="waiting || !data || isError"
    local
    :failed="isError"
    issue="The local search failed. Try again."
    @retry="refetch()"
  />
  <template v-else>
    <div class="pagination">
      <span role="status"
        >{{ data.total }} {{ data.total === 1 ? 'opportunity' : 'opportunities' }}</span
      >
      <div v-if="data.pages > 1">
        <Button size="sm" variant="ghost" :disabled="data.page <= 1" @click="page = data.page - 1"
          >Previous</Button
        >{{ data.page }} / {{ data.pages
        }}<Button
          size="sm"
          variant="ghost"
          :disabled="data.page >= data.pages"
          @click="page = data.page + 1"
          >Next</Button
        >
      </div>
    </div>
    <EmptyState
      v-if="!data.items.length"
      :title="savedOnly && !store.saved.length ? 'No saved roles yet' : 'No matches'"
      detail="Try another filter or check the local catalogue."
    >
      <Button v-if="text || mode" @click="clear">Clear filters</Button>
      <RouterLink v-else-if="savedOnly" to="/discover">Explore internships</RouterLink>
    </EmptyState>
    <template v-else-if="compact">
      <button v-for="job in data.items" :key="job.id" class="lookup" @click="store.open('detail', job)">
        <span
          >{{ job.title
          }}<small>{{ job.company }} · {{ job.location || 'Location unlisted' }}</small></span
        >
      </button>
    </template>
    <template v-else>
      <h2 class="sr-only">Search results</h2>
      <OpportunityList :roles="data.items" />
    </template>
  </template>
</template>
